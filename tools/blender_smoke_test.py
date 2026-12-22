"""Small Blender 5.x runtime smoke test for release verification."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "tests"))

from sample_payloads import valid_rig  # noqa: E402
import blender_extension  # noqa: E402
from blender_extension import addon  # noqa: E402
from blender_extension.animation_export import export_active_action  # noqa: E402
from blender_extension.camera_export import export_camera_animation  # noqa: E402
from blender_extension.ik_setup import setup_automatic_ik  # noqa: E402
from blender_extension.rig_import import import_rig  # noqa: E402
from blender_extension.matrix_codec import ROBLOX_TO_BLENDER_BASIS  # noqa: E402
from blender_extension.studio_obj_import import (  # noqa: E402
    replace_proxies_from_studio_obj,
)


blender_extension.register()
try:
    assert "setup_automatic_ik" not in dir(bpy.ops.rrb)
    payload = valid_rig()
    payload["name"] = "RuntimeSmokeRig"
    payload["parts"][0]["name"] = "Torso"
    payload["parts"][0]["color"] = [0.15, 0.4, 0.85]
    payload["parts"][0]["material"] = "SmoothPlastic"
    payload["parts"][0]["texture_ref"] = "embedded:test"
    payload["parts"][0]["texture_id"] = "rbxassetid://1"
    payload["parts"][1]["name"] = "Left Arm"
    payload["parts"][1]["shape"] = "Ball"
    payload["parts"][1]["color"] = [0.9, 0.65, 0.45]
    payload["parts"][1]["material"] = "Metal"
    head_part = deepcopy(payload["parts"][1])
    head_part["id"] = "head"
    head_part["name"] = "Head"
    head_part["visual"] = {"kind": "special_mesh", "mesh_type": "Head", "scale": [1.25] * 3}
    head_part["decals"] = [{"face": "Front", "texture_ref": "embedded:test"}]
    head_part["cframe"][1] = 3.0
    payload["parts"].append(head_part)
    head_motor = deepcopy(payload["motors"][0])
    head_motor["id"] = "neck"
    head_motor["name"] = "Neck"
    head_motor["part1_id"] = "head"
    payload["motors"].append(head_motor)

    identity_rotation = payload["parts"][0]["cframe"][3:]

    def add_part(
        part_id: str,
        name: str,
        center_x: float,
        size_x: float,
    ) -> None:
        part = deepcopy(payload["parts"][1])
        part["id"] = part_id
        part["name"] = name
        part["shape"] = "Block"
        part["size"] = [size_x, 1.0, 1.0]
        part["cframe"] = [center_x, 0.0, 0.0, *identity_rotation]
        payload["parts"].append(part)

    def add_motor(
        motor_id: str,
        name: str,
        parent_id: str,
        child_id: str,
        parent_x: float,
        child_x: float,
    ) -> None:
        motor = deepcopy(payload["motors"][0])
        motor["id"] = motor_id
        motor["name"] = name
        motor["part0_id"] = parent_id
        motor["part1_id"] = child_id
        motor["c0"] = [parent_x, 0.0, 0.0, *identity_rotation]
        motor["c1"] = [child_x, 0.0, 0.0, *identity_rotation]
        payload["motors"].append(motor)

    add_part("right-upper", "RightUpperArm", 2.0, 2.0)
    add_part("right-lower", "RightLowerArm", 4.0, 2.0)
    add_part("right-hand", "RightHand", 5.5, 1.0)
    add_motor(
        "right-shoulder",
        "RightShoulder",
        "root",
        "right-upper",
        1.0,
        -1.0,
    )
    add_motor(
        "right-elbow",
        "RightElbow",
        "right-upper",
        "right-lower",
        1.0,
        -1.0,
    )
    add_motor(
        "right-wrist",
        "RightWrist",
        "right-lower",
        "right-hand",
        1.0,
        -0.5,
    )
    payload["textures"] = [
        {
            "id": "embedded:test",
            "width": 1,
            "height": 1,
            "rgba_base64": "/wAA/w==",
        }
    ]

    armature = import_rig(payload, move_to_origin=True)
    assert tuple(round(value, 6) for value in armature.location) == (
        0.0,
        0.0,
        0.0,
    )
    head = next(obj for obj in armature.children if obj.get("rrb_part_id") == "head")
    assert head.data.uv_layers.get("RRB_Decal_Front") is not None
    assert any(node.type == "TEX_IMAGE" and node.image.packed_file
               for node in head.data.materials[0].node_tree.nodes)
    bpy.context.view_layer.update()
    head_before = head.matrix_world.copy()
    rig_before = armature.matrix_world.copy()
    move = Matrix.Translation(Vector((4.0, -3.0, 2.0))) @ Matrix.Rotation(0.6, 4, "Z")
    armature.matrix_world = move @ rig_before
    bpy.context.view_layer.update()
    evaluated_head = head.evaluated_get(bpy.context.evaluated_depsgraph_get())
    vertex = head.data.vertices[0].co
    assert (evaluated_head.matrix_world @ evaluated_head.data.vertices[0].co
            - move @ head_before @ vertex).length < 1e-5
    armature.matrix_world = rig_before
    bpy.context.view_layer.update()
    hand_rest_matrix = armature.pose.bones["RightHand"].matrix.copy()
    assert setup_automatic_ik(armature) == 2
    upper_bone = armature.data.bones["RightUpperArm"]
    lower_bone = armature.data.bones["RightLowerArm"]
    hand_bone = armature.data.bones["RightHand"]
    assert (upper_bone.tail_local - lower_bone.head_local).length < 1e-6
    assert (lower_bone.tail_local - hand_bone.head_local).length < 1e-6
    right_constraints = [
        constraint
        for constraint in armature.pose.bones["RightLowerArm"].constraints
        if constraint.type == "IK"
    ]
    assert len(right_constraints) == 1
    right_ik = right_constraints[0]
    assert right_ik.chain_count == 2
    assert not right_ik.use_stretch
    assert right_ik.subtarget == "IK_RightHand"
    assert right_ik.pole_subtarget == "POLE_RightHand"
    assert not any(
        constraint.type == "IK"
        for constraint in armature.pose.bones["RightHand"].constraints
    )
    hand_rotation_constraints = [
        constraint
        for constraint in armature.pose.bones["RightHand"].constraints
        if constraint.type == "COPY_ROTATION"
    ]
    assert len(hand_rotation_constraints) == 1
    assert hand_rotation_constraints[0].subtarget == "IK_RightHand"
    bpy.context.view_layer.update()
    hand_pose = armature.pose.bones["RightHand"].matrix
    assert (
        hand_pose.to_translation() - hand_rest_matrix.to_translation()
    ).length < 1e-5
    assert hand_pose.to_quaternion().rotation_difference(
        hand_rest_matrix.to_quaternion()
    ).angle < 1e-5
    assert tuple(armature.pose.bones["IK_RightHand"].lock_scale) == (
        True,
        True,
        True,
    )

    torso_material = next(
        obj.data.materials[0]
        for obj in bpy.data.objects
        if obj.get("rrb_part_id") == "root"
    )
    assert torso_material.use_nodes
    texture_nodes = [
        node
        for node in torso_material.node_tree.nodes
        if node.type == "TEX_IMAGE"
    ]
    assert len(texture_nodes) == 1
    assert texture_nodes[0].image is not None
    assert texture_nodes[0].image.packed_file is not None
    exact_count = replace_proxies_from_studio_obj(
        armature,
        str(PROJECT_ROOT / "tests" / "fixtures" / "studio_exact_rig.obj"),
    )
    assert exact_count == 1
    exact_root = next(
        obj
        for obj in bpy.data.objects
        if obj.get("rrb_part_id") == "root"
    )
    assert exact_root.get("rrb_geometry_source") == "studio_obj"
    assert len(exact_root.data.vertices) == 3
    assert len(exact_root.vertex_groups) == 1
    assert exact_root.vertex_groups[0].name == "Torso"

    camera_data = bpy.data.cameras.new("RuntimeSmokeCamera")
    camera = bpy.data.objects.new("RuntimeSmokeCamera", camera_data)
    bpy.context.scene.collection.objects.link(camera)
    bpy.context.scene.camera = camera
    from blender_extension.addon import _reference_rig, RRB_OT_AttachStudioOBJ
    bpy.context.view_layer.objects.active = camera
    assert _reference_rig(bpy.context) == armature and RRB_OT_AttachStudioOBJ.poll(bpy.context)
    second = armature.copy()
    bpy.context.scene.collection.objects.link(second)
    assert _reference_rig(bpy.context) is None
    bpy.context.view_layer.objects.active = head
    assert _reference_rig(bpy.context) == armature
    bpy.data.objects.remove(second, do_unlink=True)
    bpy.context.view_layer.objects.active = armature
    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = 2
    camera.matrix_world = Matrix(ROBLOX_TO_BLENDER_BASIS)
    camera.matrix_world.translation = Vector((5.0, -8.0, 4.0))

    camera_payload = export_camera_animation(
        camera,
        mode="WORLD",
        armature_object=None,
        stud_scale=1.0,
    )
    assert camera_payload["kind"] == "camera_animation"
    assert len(camera_payload["keyframes"]) == 2
    world_cframe = camera_payload["keyframes"][0]["cframe"]
    expected_camera_rotation = [
        1.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
        0.0,
        0.0,
        1.0,
    ]
    assert all(
        abs(actual - expected) < 1e-5
        for actual, expected in zip(
            world_cframe[3:], expected_camera_rotation
        )
    ), world_cframe
    target_payload = export_camera_animation(
        camera,
        mode="TARGET",
        armature_object=armature,
        stud_scale=1.0,
    )
    assert target_payload["reference_part_name"] == "Torso"
    assert all(
        abs(actual - expected) < 1e-5
        for actual, expected in zip(
            target_payload["keyframes"][0]["cframe"][3:],
            expected_camera_rotation,
        )
    )
    first_person_payload = export_camera_animation(
        camera,
        mode="FIRST_PERSON",
        armature_object=armature,
        stud_scale=1.0,
    )
    assert first_person_payload["reference_part_name"] == "Head"
    assert all(
        abs(actual - expected) < 1e-5
        for actual, expected in zip(
            first_person_payload["keyframes"][0]["cframe"][3:],
            expected_camera_rotation,
        )
    )

    # The output rig may have no Action when all keys are on external controls.
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, 90
    scene.frame_set(2, subframe=.25)
    hold = export_camera_animation(camera, mode="WORLD", armature_object=None, stud_scale=1.0)
    external = bpy.data.objects.new("LookControl", None)
    scene.collection.objects.link(external)
    control_link = armature.pose.bones["Head"].constraints.new("COPY_ROTATION")
    control_link.target = external
    control_link.owner_space = control_link.target_space = "WORLD"
    for frame, angle in ((12, 0), (18, .48)):
        external.rotation_euler.z = angle
        external.keyframe_insert("rotation_euler", frame=frame)
    animation = export_active_action(armature)
    assert [k["frame"] for k in hold["keyframes"]] == [1, 90]
    assert scene.frame_current == 2 and scene.frame_subframe == .25
    assert [k["frame"] for k in animation["keyframes"]] == [1, *range(12, 19), 90]
    assert animation["keyframes"][-1]["time"] == hold["keyframes"][-1]["time"]
    head_keys = [next(p["transform"] for p in k["poses"] if p["part_id"] == "head")
                 for k in animation["keyframes"]]
    assert head_keys[0] == head_keys[1] and head_keys[-1] == head_keys[-2]
    assert max(abs(a-b) for a,b in zip(head_keys[0], head_keys[-1])) > .4
    control_animation = external.animation_data
    action = control_animation.action
    control_animation.action = None
    track = control_animation.nla_tracks.new()
    strip = track.strips.new("NLA Look", 12, action)
    strip.extrapolation = "HOLD"
    assert export_active_action(armature)["keyframes"] == animation["keyframes"]
    track.mute = True
    try:
        export_active_action(armature)
    except ValueError as exc:
        assert "no active Action" in str(exc)
    else:
        raise AssertionError("A muted control track was mistaken for a live animation")
    armature.pose.bones["Head"].constraints.remove(control_link)
    bpy.data.objects.remove(external, do_unlink=True)
    scene.frame_end = 2

    # Exercise the normal export operator on a rig without Roblox metadata.
    del armature["rrb_metadata_zlib_b64"]
    bpy.context.view_layer.objects.active = armature
    bpy.context.scene.rrb_settings.workflow = "LEGACY"
    control = armature.pose.bones["IK_RightHand"]
    control.keyframe_insert(data_path="location", frame=1)
    control.location.x += 0.3
    control.keyframe_insert(data_path="location", frame=3)
    bpy.context.scene.frame_set(2, subframe=0.25)
    assert bpy.ops.rrb.prepare_animation() == {"FINISHED"}
    clip = addon._ensure_state().latest_animation()
    assert clip["kind"] == "retarget_animation"
    assert bpy.context.scene.frame_current == 2 and bpy.context.scene.frame_subframe == 0.25
    assert not any(bone["name"].startswith(("IK_", "POLE_")) for bone in clip["bones"])
    first, last = (next(pose["transform"] for pose in keyframe["poses"] if pose["part_id"] == "RightHand")
                   for keyframe in (clip["keyframes"][0], clip["keyframes"][-1]))
    assert (Vector(last[:3]) - Vector(first[:3])).length > 0.05
finally:
    blender_extension.unregister()

print("RRB_BLENDER_SMOKE_OK")
