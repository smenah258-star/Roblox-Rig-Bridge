"""Actual Blender scene-local round-trip and compatibility regression checks."""

from copy import deepcopy
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import blender_extension
from cinematic_samples import valid_scene
from blender_extension.animation_export import export_active_action
from blender_extension.camera_export import _part_pose_builder
from blender_extension.cinematic_protocol import local_cframe, placed_cframe
from blender_extension.cinematic_scene import (
    import_cinematic_scene, export_cinematic_animation, role_objects,
    rebase_scene, validate_blender_scene,
)
from blender_extension.matrix_codec import (
    cframe_to_matrix, matrix_to_cframe, matmul, rigid_inverse,
    roblox_to_blender_matrix, roblox_camera_to_blender_matrix,
)
from blender_extension.rig_import import decode_metadata
from blender_extension.cinematic_obj import replace_scene_geometry
from blender_extension.studio_obj_import import studio_object_token


def close(a, b, epsilon=3e-5):
    delta = max(abs(float(x)-float(y)) for x, y in zip(a, b))
    assert delta < epsilon, (delta, a, b)


def on_grid(keys, frames):
    """Only a strictly identical hold may omit a sample from the test grid."""
    retained = [k["frame"] for k in keys]
    assert retained == sorted(set(retained)) and set(retained) <= set(frames)
    assert retained[0] == frames[0] and retained[-1] == frames[-1]
    def state(key):
        return {k: v for k, v in key.items() if k not in {"time", "frame"}}
    result = []
    for frame in frames:
        left = max(i for i, f in enumerate(retained) if f <= frame)
        if retained[left] != frame:
            assert state(keys[left]) == state(keys[left+1]), (frame, retained)
        result.append(dict(keys[left], frame=frame, time=frame/30))
    return result


blender_extension.register()
try:
    scene = bpy.context.scene
    payload = valid_scene()
    camera_reference = payload["cameras"][0]
    payload["cameras"], payload["export_camera"] = [], False
    marker = scene.timeline_markers.new("Animator's shot note", frame=13)
    # Simulate Studio's origin:ToObjectSpace on a tilted room far from zero.
    tilt = Matrix.Rotation(math.radians(23), 4, "X") @ Matrix.Rotation(math.radians(61), 4, "Y")
    tilt.translation = Vector((8300, 25, -4200))
    authoring_origin = matrix_to_cframe(tilt)
    for actor in payload["actors"]:
        for part in actor["rig"]["parts"]:
            part["cframe"] = local_cframe(authoring_origin, placed_cframe(authoring_origin, part["cframe"]))
    for node in payload["environment"]["nodes"]:
        node["local_transform"] = local_cframe(authoring_origin, placed_cframe(authoring_origin, node["local_transform"]))
    origin = import_cinematic_scene(payload, stud_scale=0.28)
    assert list(scene.timeline_markers) == [marker], "Import modified authoring markers"
    assert validate_blender_scene(origin).ok, validate_blender_scene(origin).errors
    environment = role_objects(origin, "ENVIRONMENT")
    floor = next(obj for obj in environment if obj.type == "MESH")
    assert floor.hide_select
    assert not floor.modifiers and not floor.vertex_groups and floor.animation_data is None
    assert floor.parent.name == "Room"
    assert len(role_objects(origin, "ACTOR")) == 2
    assert len(role_objects(origin, "PROP")) == 1
    assert not role_objects(origin, "CAMERA")
    assert bpy.ops.rrb.cinematic_tool(tool="CAMERA") == {"FINISHED"}
    assert len(role_objects(origin, "CAMERA")) == 1
    camera = role_objects(origin, "CAMERA")[0]
    assert "rrb_cinematic_fov" in camera and camera.data.animation_data.drivers[0].driver.is_valid
    assert camera.data.animation_data.drivers[0].driver.is_simple_expression
    # Camera is Blender-native, never sent from Studio.
    expected_camera = Matrix(roblox_camera_to_blender_matrix(camera_reference["local_transform"], 0.28))
    camera.matrix_basis = expected_camera
    bpy.context.view_layer.update()
    close([v for row in camera.matrix_world for v in row], [v for row in expected_camera for v in row])
    rest_bundle = export_cinematic_animation(origin, sample_step=7)
    close([rest_bundle["cameras"][0]["keyframes"][0]["field_of_view"]], [70.0], 2e-5)
    for actor in rest_bundle["actors"]:
        for key in actor["animation"]["keyframes"]:
            for pose in key["poses"]:
                close(pose["transform"], [0,0,0,1,0,0,0,1,0,0,0,1])

    # Exact scene OBJ is already origin-local; static mesh and actor bindings
    # must survive replacement at a non-unit stud scale.
    out = ROOT / "artifacts"
    out.mkdir(exist_ok=True)
    obj_lines = []
    vertex_index = 1
    for identifier, transform in (("floor", payload["environment"]["nodes"][0]["local_transform"]),
                                   ("root", payload["actors"][0]["rig"]["parts"][0]["cframe"])):
        obj_lines.append("o " + studio_object_token(identifier))
        cf = cframe_to_matrix(transform)
        for vertex in ((0,0,0), (1,0,0), (0,1,0)):
            from blender_extension.matrix_codec import transform_point
            obj_lines.append("v " + " ".join(str(v) for v in transform_point(cf, vertex)))
        obj_lines.append(f"f {vertex_index} {vertex_index+1} {vertex_index+2}")
        vertex_index += 3
    exact_path = out / "cinematic_exact_fixture.obj"
    exact_path.write_text("\n".join(obj_lines), encoding="utf-8")
    assert replace_scene_geometry(str(exact_path), origin) == 2
    assert floor.hide_select and len(floor.data.vertices) == 3
    actor_root_proxy = next(obj for obj in role_objects(origin, "ACTOR_VISUAL") if obj["rrb_part_id"] == "root")
    assert len(actor_root_proxy.vertex_groups) == 1

    actors = role_objects(origin, "ACTOR")
    # Disjoint Actions must still export with common time zero and duration.
    for index, actor in enumerate(actors):
        metadata = decode_metadata(actor)
        root_bone = actor.pose.bones[metadata["bone_name_by_part"][metadata["root_part_id"]]]
        child_id = metadata["motors"][0]["part1_id"]
        child = actor.pose.bones[metadata["bone_name_by_part"][child_id]]
        root_bone.rotation_mode = child.rotation_mode = "QUATERNION"
        for frame, factor in ((5 + index*7, 0), (20 + index*7, 1)):
            child.rotation_quaternion = Quaternion((1, 0, 0), factor*0.4)
            child.keyframe_insert("rotation_quaternion", frame=frame)
            root_bone.location = (factor*0.35, 0, 0)
            root_bone.keyframe_insert("location", frame=frame)
            actor.location.x = actor.matrix_basis.translation.x + factor*0.2
            actor.keyframe_insert("location", frame=frame)
        actor.animation_data.action.name = f"ActorAction{index}"
    prop = role_objects(origin, "PROP")[0]
    for frame, x in ((0, 0.56), (30, 1.4)):
        prop.location.x = x
        prop.keyframe_insert("location", frame=frame)
    for frame, fov in ((0, 70), (30, 48)):
        camera.location.x = frame*0.01 + 0.84
        camera.keyframe_insert("location", frame=frame)
        camera["rrb_cinematic_fov"] = fov
        camera.keyframe_insert('["rrb_cinematic_fov"]', frame=frame)
    origin.matrix_world = Matrix.Translation((19, -8, 6)) @ Matrix.Rotation(0.71, 4, "Z")
    scene.frame_set(12, subframe=0.25)
    bundle = export_cinematic_animation(origin, sample_step=7)
    assert scene.frame_current == 12 and abs(scene.frame_subframe-0.25) < 1e-6
    assert "environment" not in bundle
    expected_frames = [0, 7, 14, 21, 28, 30]
    for actor in bundle["actors"]:
        for key in actor["animation"]["keyframes"]:
            assert abs(key["time"] - key["frame"]/30) < 1e-8
        assert actor["animation"]["keyframes"][0]["time"] == 0
        assert actor["animation"]["keyframes"][-1]["time"] == 1
    assert "events" not in bundle
    assert list(scene.timeline_markers) == [marker], "Export modified authoring markers"
    close([bundle["cameras"][0]["keyframes"][-1]["field_of_view"]], [48], 2e-5)
    for key in bundle["cameras"][0]["keyframes"]:
        scene.frame_set(key["frame"])
        evaluated = camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
        close([key["field_of_view"]], [evaluated["rrb_cinematic_fov"]], 2e-5)
        close([evaluated.data.lens], [24/(2*math.tan(math.radians(evaluated["rrb_cinematic_fov"])/2))], 2e-5)
    # Reconstruct Roblox Part1 from actor root and Motor6D poses and compare
    # with the actual evaluated Blender bone result for every sampled frame.
    for actor, entry in zip(actors, bundle["actors"]):
        metadata = decode_metadata(actor)
        motor = metadata["motors"][0]
        pose_keys = on_grid(entry["animation"]["keyframes"], expected_frames)
        root_keys = on_grid(entry["root_motion"]["keyframes"], expected_frames)
        for pose_key, root_key in zip(pose_keys, root_keys):
            scene.frame_set(root_key["frame"])
            graph = bpy.context.evaluated_depsgraph_get()
            evaluated = actor.evaluated_get(graph)
            child_world = _part_pose_builder(evaluated, metadata, 0.28)(motor["part1_id"])
            child_local = origin.matrix_world.inverted() @ child_world
            recovered_rb = matmul(matmul(matmul(cframe_to_matrix(root_key["cframe"]),
                cframe_to_matrix(motor["c0"])), cframe_to_matrix(pose_key["poses"][0]["transform"])),
                rigid_inverse(cframe_to_matrix(motor["c1"])))
            expected_bl = Matrix(roblox_to_blender_matrix(recovered_rb, 0.28))
            close([v for row in child_local for v in row], [v for row in expected_bl for v in row])
    scene.frame_set(12)
    before = export_cinematic_animation(origin, sample_step=7)
    rebase_scene(origin)
    after = export_cinematic_animation(origin, sample_step=7)
    for group in ("actors", "animated_props", "cameras"):
        for a, b in zip(before[group], after[group]):
            ka = a["root_motion"]["keyframes"] if group == "actors" else a["keyframes"]
            kb = b["root_motion"]["keyframes"] if group == "actors" else b["keyframes"]
            for x, y in zip(on_grid(ka, expected_frames), on_grid(kb, expected_frames)):
                close(x["cframe"], y["cframe"])
    assert tuple(origin.location) == (0, 0, 0)
    # A different procedural anchor changes only runtime placement.
    anchor = [2200, -9, 7100, 0,0,-1, 0,1,0, 1,0,0]
    for key in after["cameras"][0]["keyframes"]:
        placed = placed_cframe(anchor, key["cframe"])
        close(local_cframe(anchor, placed), key["cframe"])
    # Positive prop scale is valid, reflections are not.
    prop.scale = (2, 1, 1)
    bpy.context.view_layer.update()
    assert validate_blender_scene(origin).ok
    prop.scale = (-1, 1, 1)
    bpy.context.view_layer.update()
    assert not validate_blender_scene(origin).ok
    prop.scale = (1, 1, 1)
    # Legacy export still uses the actor's own Action range.
    legacy = export_active_action(actors[0])
    assert legacy["keyframes"][0]["frame"] == 5
    assert legacy["keyframes"][-1]["frame"] == 20
    # Scene import rejects invalid manifests without creating anything.
    count = len(bpy.data.objects)
    invalid = deepcopy(payload)
    invalid["scene_id"] = "invalid"
    invalid["environment"]["nodes"][0]["parent_id"] = "missing"
    try:
        import_cinematic_scene(invalid)
        raise AssertionError("invalid import was accepted")
    except ValueError:
        assert len(bpy.data.objects) == count
    # A late failure must also restore the previous scene, not leave partial rigs.
    stores = ("objects", "collections", "meshes", "armatures", "cameras", "materials", "images")
    snapshot = {name: set(getattr(bpy.data, name)) for name in stores}
    timeline = (scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base)
    markers = set(scene.timeline_markers)
    old_camera, old_active = scene.camera, bpy.context.view_layer.objects.active
    old_selected = set(bpy.context.selected_objects)
    failed = deepcopy(payload)
    failed["scene_id"] = "late-failure"
    def fail_after_import(level, message, correlation=None):
        if message.startswith("Imported cutscene"):
            raise RuntimeError("intentional late import failure")
    try:
        import_cinematic_scene(failed, stud_scale=0.28, log=fail_after_import)
        raise AssertionError("failure hook was not reached")
    except RuntimeError as error:
        assert str(error) == "intentional late import failure"
    for name in stores:
        assert set(getattr(bpy.data, name)) == snapshot[name], name
    assert (scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base) == timeline
    assert set(scene.timeline_markers) == markers
    assert scene.camera == old_camera and bpy.context.view_layer.objects.active == old_active
    assert set(bpy.context.selected_objects) == old_selected
    assert scene["rrb_active_cinematic"] == origin["rrb_scene_id"]
    (out / "cinematic_roundtrip.json").write_text(json.dumps(after, indent=2), encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "cinematic_smoke.blend"))
    # Adopt an existing Blender-native camera through the actual UI operator.
    # Its keyed channels and lens Action must survive reparenting at a rotated
    # origin, including frames other than the current one.
    native_data = bpy.data.cameras.new("ExistingLens")
    native = bpy.data.objects.new("ExistingCamera", native_data)
    scene.collection.objects.link(native)
    for frame, x, lens in ((0, 1.1, 32), (30, 2.3, 49)):
        native.location = (x, -3, 1.7)
        native.rotation_euler = (.8, .1, .3)
        native.keyframe_insert("location", frame=frame)
        native.keyframe_insert("rotation_euler", frame=frame)
        native.data.lens = lens
        native.data.keyframe_insert("lens", frame=frame)
    expected_native = {}
    for frame in (0, 7, 14, 21, 28, 30):
        scene.frame_set(frame)
        expected_native[frame] = native.matrix_world.copy()
    native_action, lens_action = native.animation_data.action, native.data.animation_data.action
    origin.matrix_world = Matrix.Translation((5, -2, 3)) @ Matrix.Rotation(.42, 4, "Z")
    scene.frame_set(14)
    for selected in bpy.context.selected_objects:
        selected.select_set(False)
    native.select_set(True)
    bpy.context.view_layer.objects.active = native
    scene.rrb_cinematic_settings.camera = native
    assert bpy.ops.rrb.use_cinematic_camera() == {"FINISHED"}
    assert native.parent == origin and native["rrb_scene_role"] == "CAMERA"
    assert native.animation_data.action == native_action and native.data.animation_data.action == lens_action
    assert "rrb_cinematic_fov" not in native and not native.data.animation_data.drivers
    for frame, expected in expected_native.items():
        scene.frame_set(frame)
        close([v for row in native.matrix_world for v in row], [v for row in expected for v in row])
    adopted_bundle = export_cinematic_animation(origin, sample_step=7)
    assert adopted_bundle["cameras"][0]["id"] == native["rrb_scene_object_id"], "Studio preview must default to Blender's active scene camera"
    exported_native = next(entry for entry in adopted_bundle["cameras"] if entry["id"] == native["rrb_scene_object_id"])
    for key in exported_native["keyframes"]:
        expected_local = origin.matrix_world.inverted() @ expected_native[key["frame"]]
        actual_local = Matrix(roblox_camera_to_blender_matrix(key["cframe"], 0.28))
        close([v for row in expected_local for v in row], [v for row in actual_local for v in row])
    # Helper-generated player staging templates have independent IDs and poses.
    assert bpy.ops.rrb.cinematic_tool(tool="PLAYER") == {"FINISHED"}
    assert len(role_objects(origin, "ACTOR")) == 2
    with_player = export_cinematic_animation(origin, sample_step=7)
    assert sum(entry["role"] == "PLAYER_PLACEHOLDER" for entry in with_player["actors"]) == 1
    assert with_player["actors"][-1]["role"] == "PLAYER_PLACEHOLDER"
    assert len(with_player["actors"][-1]["part_bindings"]) == 7
    # Choosing an existing NPC as player and then another player keeps that NPC.
    settings = scene.rrb_cinematic_settings
    generated_player = settings.player_rig
    npc = next(actor for actor in role_objects(origin,"ACTOR") if actor["rrb_actor_role"]=="ACTOR")
    settings.player_rig = npc
    assert bpy.ops.rrb.use_cinematic_player()=={"FINISHED"}
    settings.player_rig = generated_player
    assert bpy.ops.rrb.use_cinematic_player()=={"FINISHED"}
    assert npc["rrb_actor_role"]=="ACTOR" and len(role_objects(origin,"ACTOR"))==2
finally:
    blender_extension.unregister()

print("RRB_CINEMATIC_SMOKE_OK")
