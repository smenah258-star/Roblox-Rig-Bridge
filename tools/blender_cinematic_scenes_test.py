"""Real Blender: named scene switching, independent IK Actions, start points, one-file OBJ."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension import cinematic_ui as ui
from blender_extension.cinematic_scene import scene_origin, export_cinematic_animation, role_objects, add_camera, cinematic_origins
from blender_extension.cinematic_archive import pack_geometry
from blender_extension.player_placeholder import player_placeholder_payload
from blender_extension.rig_import import import_rig
from blender_extension.studio_obj_import import studio_object_token


blender_extension.register()
bpy.context.scene.rrb_settings.language = "RU"
try:
    scene = bpy.context.scene
    settings = scene.rrb_cinematic_settings
    first = valid_scene()
    first.update(scene_id="intro", name="Тестовая сцена А", actors=[], cameras=[], export_camera=False)
    ui._pending = first
    assert bpy.ops.rrb.import_cinematic() == {"FINISHED"}
    origin = scene_origin()
    rig = import_rig(player_placeholder_payload())
    del rig["rrb_metadata_zlib_b64"]
    rig.name = "Персонаж IK"
    target = bpy.data.objects.new("Цель IK", None)
    scene.collection.objects.link(target)
    target.location = rig.matrix_world @ rig.pose.bones["Left Leg"].tail
    constraint = rig.pose.bones["Left Leg"].constraints.new("IK")
    constraint.target, constraint.chain_count, constraint.use_stretch = target, 1, False
    head = rig.pose.bones["Head"]
    head.rotation_mode = "XYZ"
    for frame, angle in ((0, 0), (45, .45)):
        head.rotation_euler.y = angle
        head.keyframe_insert("rotation_euler", frame=frame)
        rig.pose.bones["HumanoidRootPart"].location.x = angle
        rig.pose.bones["HumanoidRootPart"].keyframe_insert("location", frame=frame)
    settings.player_rig = rig
    assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
    camera = add_camera(origin, "Камера вступления")
    settings.camera = camera
    scene.frame_end, scene.render.fps = 45, 30
    scene.frame_set(0)
    base = export_cinematic_animation(origin)
    assert base["player_start"]["cframe"] == base["actors"][0]["root_motion"]["keyframes"][0]["cframe"]
    marker = bpy.data.objects.new("Начальная точка игрока", None)
    scene.collection.objects.link(marker)
    marker.parent = origin
    marker.matrix_basis = Matrix.Translation((4, -3, 1)) @ Matrix.Rotation(.7, 4, "Z")
    settings.player_start = marker
    origin.matrix_world = Matrix.Translation((8300, -4200, 25)) @ Matrix.Rotation(.6, 4, "Z")
    start = export_cinematic_animation(origin)["player_start"]
    assert max(abs(value) for value in start["cframe"][:3]) < 5, start
    assert start["cframe"] != base["player_start"]["cframe"]
    ui._save_ui(origin, bpy.context)
    original_action = rig.animation_data.action
    first_export = export_cinematic_animation(origin)

    second = deepcopy(first)
    second.update(scene_id="testProp-scene", name="Движение объекта", fps=24, frame_end=72, duration=3)
    ui._pending = second
    assert bpy.ops.rrb.import_cinematic() == {"FINISHED"}
    other_origin = scene_origin()
    assert settings.player_rig is None and settings.camera is None and settings.player_start is None
    assert scene.frame_end == 72 and scene.render.fps == 24
    assert rig.hide_get() and target.hide_get()
    settings.player_rig = rig
    assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
    copy = settings.player_rig
    assert copy != rig and copy.data != rig.data and copy.animation_data.action != original_action
    assert copy["rrb_scene_id"] == "testProp-scene" and rig["rrb_scene_id"] == "intro"
    assert copy.pose.bones["Left Leg"].constraints[0].target != target
    assert copy.pose.bones["Left Leg"].constraints[0].target.parent == other_origin
    assert copy.pose.bones["Left Leg"].constraints[0].target.name in scene.objects
    skins = [obj for obj in scene.objects if obj.type == "MESH" and any(
        mod.type == "ARMATURE" and mod.object == copy for mod in obj.modifiers)]
    assert skins and all(obj.get("rrb_attachment_scene") == "testProp-scene" for obj in skins)
    assert all(mod.object != rig for obj in copy.children for mod in obj.modifiers if mod.type == "ARMATURE")
    settings.camera = add_camera(other_origin, "Камера объекта")
    scene.frame_end, scene.render.fps = 96, 48
    copy.pose.bones["Head"].rotation_euler.y = -.5
    copy.pose.bones["Head"].keyframe_insert("rotation_euler", frame=96)
    assert bpy.ops.rrb.rename_cinematic(scene_name="Движение объекта") == {"FINISHED"}
    assert export_cinematic_animation(other_origin)["name"] == "Движение объекта"
    marker.name = "Переименованная точка"
    settings.cinematic = "intro"
    assert scene_origin() == origin and settings.player_rig == rig and settings.camera == camera
    assert settings.player_start == marker and scene.camera == camera
    assert scene.frame_end == 45 and scene.render.fps == 30
    assert not rig.hide_get() and not target.hide_get() and copy.hide_get()
    assert rig.animation_data.action == original_action
    restored = export_cinematic_animation(origin)
    assert restored["actors"][0]["animation"]["keyframes"] == first_export["actors"][0]["animation"]["keyframes"]
    assert restored["player_start"] == first_export["player_start"]
    settings.cinematic = "testProp-scene"
    assert scene.frame_end == 96 and scene.render.fps == 48 and settings.player_start is None
    assert settings.player_rig == copy and settings.camera != camera

    # Attach and repack the same geometry through the actual file operators.
    settings.cinematic = "intro"
    mesh = next(obj for obj in role_objects(origin, "ENVIRONMENT") if obj.type == "MESH")
    with tempfile.TemporaryDirectory(prefix="rrb-scenes-test-") as directory:
        directory = Path(directory)
        texture = bpy.data.images.new("Материал пола", width=2, height=2)
        texture.filepath_raw = str(directory / "floor.png")
        texture.file_format = "PNG"
        texture.pixels = [.3, .6, .9, 1] * 4
        texture.save()
        bpy.data.images.remove(texture)
        (directory / "floor.mtl").write_text("newmtl FloorMaterial\nmap_Kd floor.png\n")
        obj = directory / "floor.obj"
        obj.write_text("mtllib floor.mtl\no " + studio_object_token(mesh["rrb_part_id"]) + "1\nv 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\nusemtl FloorMaterial\nf 1/1 2/2 3/3\n")
        assert bpy.ops.rrb.attach_scene_obj(filepath=str(obj)) == {"FINISHED"}
        package = directory / "Тестовая сцена А.rrbscene"
        assert bpy.ops.rrb.pack_scene_obj(filepath=str(package)) == {"FINISHED"}
        assert bpy.ops.rrb.attach_scene_obj(filepath=str(package)) == {"FINISHED"}
        packed = [image for image in bpy.data.images if Path(image.filepath).name == "floor.png"]
        assert packed and all(image.packed_file for image in packed), [
            (image.name, image.source, image.has_data, bool(image.packed_file), image.filepath) for image in bpy.data.images]
        assert len(rig.pose.bones) == 7 and rig.animation_data.action == original_action
        assert len(cinematic_origins()) == 2
    # Persist evidence consumed by the real Lua validation/runtime tests.
    (ROOT / "artifacts/cinematic_scenes_roundtrip.json").write_text(json.dumps(export_cinematic_animation(origin), ensure_ascii=False), encoding="utf-8")
    print("RRB_NAMED_SCENES_OK: selectors, independent IK rig/Actions, per-scene FPS/ranges/camera, rotated far origin, player start, single-file geometry")
finally:
    blender_extension.unregister()
