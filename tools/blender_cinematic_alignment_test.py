"""Independent R6 orientation and camera-space regression, in real Blender."""
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension import cinematic_camera as modes, cinematic_retarget as retarget
from blender_extension.cinematic_scene import import_cinematic_scene, export_cinematic_animation, add_camera
from blender_extension.camera_export import _part_pose_builder
from blender_extension.rig_import import import_rig, decode_metadata
from blender_extension.matrix_codec import ROBLOX_TO_BLENDER_BASIS, roblox_to_blender_matrix, roblox_camera_to_blender_matrix
from blender_extension.player_placeholder import player_placeholder_payload


def close(a, b, epsilon=5e-5):
    if isinstance(a, Matrix):
        a, b = [v for row in a for v in row], [v for row in b for v in row]
    assert max(abs(x-y) for x, y in zip(a, b)) < epsilon, (a, b)


def reconstruct(entry, frame, origin, scale):
    """The actual Roblox Motor6D equation, independent of the retarget sampler."""
    parts = {entry["root_motion"]["root_part_id"]: origin @ Matrix(roblox_to_blender_matrix(
        entry["root_motion"]["keyframes"][frame]["cframe"], scale))}
    poses = {p["part_id"]: p["transform"] for p in entry["animation"]["keyframes"][frame]["poses"]}
    pending = [p for p in entry["part_bindings"] if p.get("parent_id")]
    while pending:
        progressed = False
        for part in pending[:]:
            if part["parent_id"] not in parts:
                continue
            parts[part["id"]] = parts[part["parent_id"]] @ Matrix(roblox_to_blender_matrix(
                part["joint_c0"], scale)) @ Matrix(roblox_to_blender_matrix(
                poses[part["id"]], scale)) @ Matrix(roblox_to_blender_matrix(
                part["joint_c1"], scale)).inverted()
            pending.remove(part)
            progressed = True
        assert progressed
    return parts


blender_extension.register()
try:
    scene = bpy.context.scene
    payload = valid_scene()
    payload["actors"], payload["cameras"], payload["export_camera"] = [], [], False
    scale = .28
    origin = import_cinematic_scene(payload, stud_scale=scale)
    scene.frame_start, scene.frame_end = 0, 36
    data = bpy.data.armatures.new("Foreign_corrective_X90")
    actor = bpy.data.objects.new("IK_игрок_с_поворотом_объекта", data)
    scene.collection.objects.link(actor)
    actor.rotation_euler = (math.pi/2, 0, .37)
    actor.scale = (scale,)*3
    actor.location = (.7, 1.1, .3)
    actor.select_set(True)
    bpy.context.view_layer.objects.active = actor
    bpy.ops.object.mode_set(mode="EDIT")
    preset = player_placeholder_payload()
    source_basis = Matrix.Rotation(-math.pi/2, 4, "X")
    names = {p["id"]: p["name"] for p in preset["parts"]}
    for part in preset["parts"]:
        bone = data.edit_bones.new(part["name"])
        position = Matrix(roblox_to_blender_matrix(part["cframe"], 1)).translation
        bone.head = source_basis @ position
        bone.tail = source_basis @ (position + Vector((0, 0, .4)))
    for motor in preset["motors"]:
        data.edit_bones[names[motor["part1_id"]]].parent = data.edit_bones[names[motor["part0_id"]]]
    bpy.ops.object.mode_set(mode="OBJECT")
    root_bone = actor.pose.bones["HumanoidRootPart"]
    head = actor.pose.bones["Head"]
    root_bone.rotation_mode = head.rotation_mode = "QUATERNION"
    for frame, factor in ((0, 0), (36, 1)):
        root_bone.location.x = .8*factor
        root_bone.rotation_quaternion = Quaternion((0, 1, 0), .4*factor)
        root_bone.keyframe_insert("location", frame=frame)
        root_bone.keyframe_insert("rotation_quaternion", frame=frame)
        head.rotation_quaternion = Quaternion((1, 0, 0), .25*factor)
        head.keyframe_insert("rotation_quaternion", frame=frame)
    action, bones = actor.animation_data.action, tuple(data.bones.keys())
    scene.frame_set(0)
    settings = scene.rrb_cinematic_settings
    settings.player_rig = actor
    assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
    assert bpy.ops.rrb.cinematic_tool(tool="CAMERA") == {"FINISHED"}
    camera = settings.camera
    # These are FREE flight channels. They must not become head/root offsets.
    for frame, position in ((0, (9, -8, -11)), (36, (-13, 5, 17))):
        camera.location = position
        camera.keyframe_insert("location", frame=frame)
        camera.rotation_euler = (.9, -.3, .8)
        camera.keyframe_insert("rotation_euler", frame=frame)
    scene.frame_set(0)
    camera.rrb_cinematic_camera_style = "FIRST_PERSON"
    bpy.context.view_layer.update()
    rig = retarget.metadata(actor)
    parts = retarget.parts_at_frame(actor, rig, scale)
    actual_up = parts[rig["root_part_id"]].to_3x3() @ Vector((0, 0, 1))
    head_id = next(p["id"] for p in rig["parts"] if p["name"] == "Head")
    view = Matrix(roblox_camera_to_blender_matrix([0, .15, -.55, 1, 0, 0, 0, 1, 0, 0, 0, 1], scale))
    expected_camera = parts[head_id] @ view
    actual_camera = camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world
    print("Alignment diagnostic: root up", tuple(actual_up), "camera error", (actual_camera.translation-expected_camera.translation).length)
    # This physical assertion catches an upright mesh becoming a sideways R6.
    close(actual_up, Vector((0, 0, 1)))
    close(actual_camera, expected_camera)
    for frame, style in ((0, "FIRST_PERSON"), (12, "FREE"), (24, "FOLLOW"), (32, "FIRST_PERSON")):
        scene.frame_set(frame)
        camera.rrb_cinematic_camera_style = style
        assert bpy.ops.rrb.key_camera_style() == {"FINISHED"}
        assert camera.rrb_cinematic_camera_style == style, (frame, style, camera.rrb_cinematic_camera_style)
    # Replacing a mode key must not restore the old evaluated value during bind.
    scene.frame_set(24)
    for style in ("FIRST_PERSON", "FOLLOW"):
        camera.rrb_cinematic_camera_style = style
        # In the real UI Blender redraws/evaluates between the dropdown click
        # and pressing Key; the chosen value must survive that redraw.
        bpy.context.view_layer.update()
        assert camera.rrb_cinematic_camera_style == style, "Dropdown reverted before Key"
        assert bpy.ops.rrb.key_camera_style() == {"FINISHED"}
        assert camera.rrb_cinematic_camera_style == style
    for frame, fov in ((0, 70), (36, 48)):
        camera["rrb_cinematic_fov"] = fov
        camera.keyframe_insert('["rrb_cinematic_fov"]', frame=frame)
    exported = export_cinematic_animation(origin)
    entry = exported["actors"][0]
    # Scrub in arbitrary order, including boundaries and subframes.
    for frame in (36, 0, 24, 11, 32, 12, 31, 8, 20, 35):
        scene.frame_set(frame)
        style = "FIRST_PERSON" if frame < 12 or frame >= 32 else "FREE" if frame < 24 else "FOLLOW"
        assert camera.rrb_cinematic_camera_style == style
        parts = reconstruct(entry, frame, origin.matrix_world, scale)
        close(parts[rig["root_part_id"]].to_3x3() @ Vector((0, 0, 1)), Vector((0, 0, 1)))
        actual = camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world
        if style != "FREE":
            reference = parts[head_id if style == "FIRST_PERSON" else rig["root_part_id"]]
            offset = (0, .15, -.55) if style == "FIRST_PERSON" else (0, 1.5, 3)
            expected = reference @ Matrix(roblox_camera_to_blender_matrix(
                [*offset, 1, 0, 0, 0, 1, 0, 0, 0, 1], scale))
            close(actual, expected)
        else:
            close(actual, origin.matrix_world @ camera.matrix_basis)
    for frame, subframe, style in ((11, .99, "FIRST_PERSON"), (12, 0, "FREE"),
                                  (23, .99, "FREE"), (24, 0, "FOLLOW"), (31, .99, "FOLLOW"), (32, 0, "FIRST_PERSON")):
        scene.frame_set(frame, subframe=subframe)
        assert camera.rrb_cinematic_camera_style == style
    assert [k["frame"] for k in exported["cameras"][0]["keyframes"] if k.get("cut")] == [12, 24, 32]
    sparse = export_cinematic_animation(origin, sample_step=7)
    assert [k["frame"] for k in sparse["cameras"][0]["keyframes"] if k.get("cut")] == [12, 24, 32]
    close([exported["cameras"][0]["keyframes"][i]["field_of_view"] for i in (0, 36)], [70, 48])

    # .blend v1 migration uses rest data, never the pose on the current frame.
    binding = json.loads(actor[retarget.KEY])
    binding.pop("source_basis")
    binding["version"] = 1
    actor[retarget.KEY] = json.dumps(binding)
    scene.frame_set(35)
    close(Matrix(retarget.metadata(actor)["source_basis"]), source_basis)
    assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
    assert json.loads(actor[retarget.KEY])["version"] == 3

    # Migrate a legacy parent-frame binding while retaining all native channels.
    legacy = add_camera(origin, "Старая камера")
    legacy_frame = bpy.data.objects.new("Старая рамка камеры", None)
    scene.collection.objects.link(legacy_frame)
    legacy_frame.parent = origin
    legacy_frame["rrb_scene_role"] = "CAMERA_FRAME"
    legacy.parent = legacy_frame
    legacy.location = (7, -6, -9)
    legacy.keyframe_insert("location", frame=0)
    legacy_action = legacy.animation_data.action
    legacy_native = legacy.matrix_basis.copy()
    anchor, eye = [bpy.data.objects.new(n, None) for n in ("Старая привязка", "Старое смещение")]
    for obj in (anchor, eye):
        scene.collection.objects.link(obj)
        obj["rrb_scene_role"] = "CAMERA_HELPER"
    anchor.parent, eye.parent = origin, anchor
    for kind, suffix in (("COPY_LOCATION", "Location"), ("COPY_ROTATION", "Rotation")):
        c = legacy_frame.constraints.new(kind)
        c.name, c.target = modes.PREFIX + "FirstPerson" + suffix, eye
    legacy["rrb_camera_modes"] = json.dumps({"base": [list(row) for row in legacy_native], "actor": actor.name})
    retained = legacy.constraints.new("LIMIT_SCALE")
    retained.name = "Ограничение пользователя"
    modes.configure(origin, legacy, actor)
    assert not legacy_frame.constraints and legacy.constraints.get(retained.name) == retained
    assert legacy.animation_data.action == legacy_action
    close(legacy.matrix_basis, legacy_native)
    legacy.rrb_cinematic_camera_style = "FIRST_PERSON"
    bpy.context.view_layer.update()
    expected = retarget.parts_at_frame(actor, retarget.metadata(actor), scale)[head_id] @ view
    close(legacy.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world, expected)
    # Retire the second camera so the reference JSON retains a single master view.
    legacy["rrb_scene_role"] = "INACTIVE_CAMERA"
    expected_members = json.loads(origin["rrb_expected_members"])
    expected_members["CAMERA"].remove(legacy["rrb_scene_object_id"])
    origin["rrb_expected_members"] = json.dumps(expected_members)

    # Attached offsets/angles have their own keyed channels; FREE stays intact.
    scene.frame_set(0)
    camera_action = camera.animation_data.action
    free_basis = camera.matrix_basis.copy()
    position, rotation = modes.OFFSETS["FIRST_PERSON"]
    for frame, offset, angle in ((0, (0, .15, -.55), (0, 0, 0)), (36, (.2, .4, -.8), (.1, -.2, .3))):
        setattr(camera, position, offset)
        setattr(camera, rotation, angle)
        camera.keyframe_insert(position, frame=frame)
        camera.keyframe_insert(rotation, frame=frame)
    scene.frame_set(36)
    modes.configure(origin, camera, actor)
    parts = retarget.parts_at_frame(actor, retarget.metadata(actor), scale)
    offset = Matrix.Translation(Vector(getattr(camera, position))*scale) @ Euler(getattr(camera, rotation)).to_matrix().to_4x4()
    close(camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world,
          parts[head_id] @ Matrix(ROBLOX_TO_BLENDER_BASIS) @ offset)
    scene.frame_set(0)
    close(camera.matrix_basis, free_basis)
    assert camera.animation_data.action == camera_action
    with_offsets = export_cinematic_animation(origin)
    origin.matrix_world = Matrix.Translation((8300, 25, -4200)) @ Matrix.Rotation(.6, 4, "Z") @ Matrix.Rotation(.2, 4, "X")
    moved = export_cinematic_animation(origin)
    for key, moved_key in zip(with_offsets["cameras"][0]["keyframes"], moved["cameras"][0]["keyframes"]):
        close(key["cframe"][:3], moved_key["cframe"][:3], .015)
        close(key["cframe"][3:], moved_key["cframe"][3:])
    origin.matrix_world = Matrix.Identity(4)
    assert actor.animation_data.action == action and tuple(actor.data.bones.keys()) == bones
    (ROOT / "artifacts/cinematic_alignment_roundtrip.json").write_text(json.dumps(exported, ensure_ascii=False), encoding="utf-8")

    # Imported actors have joint-pivot bones too. The eye follows Head center.
    native = import_rig(player_placeholder_payload(), stud_scale=scale)
    native_rig = decode_metadata(native)
    native_rig["bone_name_by_part"] = dict(native_rig["bone_name_by_part"])
    from blender_extension.cinematic_ui import _attach_actor
    _attach_actor(origin, native, "ACTOR")
    native_camera = add_camera(origin, "Камера импортированного рига")
    modes.configure(origin, native_camera, native)
    native_camera.rrb_cinematic_camera_style = "FIRST_PERSON"
    native_head = next(p["id"] for p in native_rig["parts"] if p["name"] == "Head")
    native.pose.bones["Head"].rotation_mode = "XYZ"
    native.pose.bones["Head"].rotation_euler.x = .4
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    expected = _part_pose_builder(native.evaluated_get(graph), native_rig, scale)(native_head) @ view
    close(native_camera.evaluated_get(graph).matrix_world, expected)
    sparse_with_native = export_cinematic_animation(origin, sample_step=7)
    master_frames = [key["frame"] for key in sparse_with_native["cameras"][0]["keyframes"]]
    for entry in sparse_with_native["actors"]:
        assert [key["frame"] for key in entry["animation"]["keyframes"]] == master_frames
        assert [key["frame"] for key in entry["root_motion"]["keyframes"]] == master_frames

    # Persisted ID references, mode Actions and offset drivers survive reload.
    with tempfile.TemporaryDirectory(prefix="rrb-alignment-") as directory:
        path = str(Path(directory)/"camera.blend")
        camera_name, actor_name = camera.name, actor.name
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        scene = bpy.context.scene
        camera, actor = scene.objects[camera_name], scene.objects[actor_name]
        scene.frame_set(36)
        assert camera.rrb_cinematic_camera_style == "FIRST_PERSON"
        assert modes.player_binding(camera) == actor["rrb_scene_object_id"]
        assert all(f.driver.is_valid for f in camera.animation_data.drivers)
    print("RRB_ALIGNMENT_OK: corrective Armature X90, upright R6, independent head/HRP offsets, mode replacement/subframes/scrub, FOV, legacy migration, rotated far origin and .blend reload")
finally:
    blender_extension.unregister()
