"""Native Blender coverage for player-free camera attachment and remapping."""
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Euler, Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from blender_extension import cinematic_camera as camera_tools, cinematic_ui as ui
from blender_extension.cinematic_scene import (
    actor_entry, actor_parts_at_frame, export_cinematic_animation, import_cinematic_scene,
    role_objects, scene_origin, set_actor_source,
)
from blender_extension.matrix_codec import ROBLOX_TO_BLENDER_BASIS
from blender_extension.player_placeholder import player_placeholder_payload
from cinematic_samples import valid_scene


def camera_world(camera):
    bpy.context.view_layer.update()
    return camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()


def assert_attached(origin, camera, actor_id, part_id, style):
    scale = origin["rrb_stud_scale"]
    part = actor_parts_at_frame(actor_entry(origin, actor_id), scale)[part_id]
    position, rotation = camera_tools.OFFSETS[style]
    view = Matrix.Translation(Vector(getattr(camera, position)) * scale)
    view = view @ Euler(getattr(camera, rotation), "XYZ").to_matrix().to_4x4()
    expected = part @ Matrix(ROBLOX_TO_BLENDER_BASIS) @ view
    actual = camera_world(camera)
    assert max(abs(a - b) for row_a, row_b in zip(actual, expected)
               for a, b in zip(row_a, row_b)) < 5e-4, (actual, expected)


blender_extension.register()
try:
    payload = valid_scene()
    payload.update(scene_id="npc-camera", frame_end=12, duration=.4)
    player, other = payload["actors"]
    player.update(id="herald", name="Herald", role="ACTOR", rig=player_placeholder_payload())
    player["rig"]["coordinate_space"] = "SCENE_LOCAL"
    import_cinematic_scene(payload, stud_scale=.5)
    origin = scene_origin()
    scene = bpy.context.scene
    settings = scene.rrb_cinematic_settings
    camera = role_objects(origin, "CAMERA")[0]
    settings.camera = camera
    scene.frame_set(0)
    assert not origin.get("rrb_player_actor_id")
    assert {item[0] for item in ui._camera_target_items(settings, bpy.context)} >= {"herald", other["id"]}
    settings.camera_target = "herald"
    settings.camera_view = "FIRST_PERSON"
    assert not settings.camera_error, settings.camera_error
    config = camera_tools.binding_config(camera)
    head_id = config["head_part"]
    assert config["actor_id"] == "herald"
    assert_attached(origin, camera, "herald", head_id, "FIRST_PERSON")

    scene.frame_set(5)
    settings.camera_view = "FOLLOW"
    arm_id = next(part["id"] for part in actor_entry(origin, "herald")["rig"]["parts"] if part["name"] == "Left Arm")
    settings.camera_follow_part = arm_id
    assert not settings.camera_error, settings.camera_error
    camera.rrb_cinematic_follow_offset = (.1, 1.1, 2.0)
    camera.rrb_cinematic_follow_rotation = (.1, .2, .3)
    assert_attached(origin, camera, "herald", arm_id, "FOLLOW")
    scene.frame_set(9)
    settings.camera_view = "FREE"
    assert not settings.camera_error, settings.camera_error
    free_pose = camera_world(camera)
    scene.frame_set(5)
    entry = actor_entry(origin, "herald")
    original = entry["original"]
    source = original.copy()
    source.data = original.data.copy()
    for key in list(source.keys()):
        if key.startswith("rrb_"):
            del source[key]
    source.name = "Independent NPC animation source"
    scene.collection.objects.link(source)
    source.parent = None
    source.location.x += 1.0
    mapping = {}
    for part_id, bone_name in entry["rig"]["bone_name_by_part"].items():
        bone = source.data.bones[bone_name]
        bone.name = f"output_{bone_name}"
        mapping[part_id] = bone.name
    bpy.context.view_layer.update()
    set_actor_source(origin, "herald", source, mapping)
    bpy.data.objects.remove(original, do_unlink=True)
    source.name = "Renamed custom rig"
    assert camera_tools.binding_config(camera)["follow_part"] == arm_id
    assert_attached(origin, camera, "herald", arm_id, "FOLLOW")
    scene.frame_set(9)
    assert camera_world(camera) == free_pose
    bundle = export_cinematic_animation(origin, sample_step=4)
    assert len(bundle["actors"]) == 2 and "player_start" not in bundle
    keys = bundle["cameras"][0]["keyframes"]
    cuts = {key["frame"] for key in keys if key.get("cut")}
    assert cuts == {5, 9}, cuts
    assert all("player_actor_id" not in key for key in keys)

    ui._save_ui(origin, bpy.context)
    with TemporaryDirectory() as directory:
        path = str(Path(directory) / "npc-camera.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
        ui.restore_ui(bpy.context)
        origin = scene_origin()
        settings = bpy.context.scene.rrb_cinematic_settings
        bpy.context.scene.frame_set(5)
        assert camera_tools.binding_config(settings.camera)["actor_id"] == "herald"
        assert_attached(origin, settings.camera, "herald", arm_id, "FOLLOW")
        after_reload = export_cinematic_animation(origin, sample_step=4)
        assert after_reload["cameras"][0]["keyframes"] == keys

    props_only = deepcopy(payload)
    props_only.update(scene_id="free-camera", actors=[])
    import_cinematic_scene(props_only, stud_scale=.5)
    origin = scene_origin()
    camera = role_objects(origin, "CAMERA")[0]
    prop = role_objects(origin, "PROP")[0]
    for frame, displacement in ((0, 0), (12, 3)):
        camera.location.x = displacement
        prop.location.y = displacement
        camera.keyframe_insert("location", frame=frame)
        prop.keyframe_insert("location", frame=frame)
    free_bundle = export_cinematic_animation(origin)
    assert not free_bundle["actors"]
    for track in ("cameras", "animated_props"):
        keys = free_bundle[track][0]["keyframes"]
        assert keys[0]["cframe"] != keys[-1]["cframe"]
        assert all("player_actor_id" not in key for key in keys)
    print("RRB_NPC_CAMERA_OK: multiple NPC targets, keyed cuts, custom source replacement, save/load, independent prop and free camera")
finally:
    blender_extension.unregister()
