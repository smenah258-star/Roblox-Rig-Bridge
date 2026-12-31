"""Run in factory-startup Blender. Supply -- --luau <path> for the Luau-to-OBJ fixture."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import bpy
from mathutils import Vector

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "tests")]
import blender_extension
from blender_extension import addon, cinematic_scene as shot, cinematic_ui as ui
from blender_extension.cinematic_obj import replace_scene_geometry
from blender_extension.cinematic_archive import pack_geometry, open_geometry
from blender_extension.cinematic_update import update_scene
from cinematic_samples import valid_scene


def terrain_obj():
    exe = sys.argv[sys.argv.index("--luau") + 1] if "--luau" in sys.argv else shutil.which("luau")
    if not exe:
        raise RuntimeError("Pass -- --luau <path> to the Luau CLI or add luau to PATH")
    # Standard OBJ writer stub replacing only Studio's native dialog and file writer.
    return subprocess.check_output([exe, "tests/luau/studio_terrain.luau", "-a", "--obj"],
                                   cwd=root, text=True, timeout=30)


def layers():
    return {obj["rrb_terrain_kind"]: obj for obj in shot.role_objects(origin, "TERRAIN")}


def counts():
    return tuple(len(store) for store in (bpy.data.objects, bpy.data.meshes, bpy.data.materials))


bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start = lambda *args: None
blender_extension.register()
scene = bpy.context.scene
scene.rrb_settings.workflow = "CINEMATIC"
payload = valid_scene()
payload.update(actors=[], animated_props=[], cameras=[], export_camera=False, terrain_obj=True)
payload["environment"]["nodes"] = []
scene.rrb_settings.stud_scale = .25
addon._ensure_state().queue_scene(payload)
assert ui.process_queue() and bpy.ops.rrb.import_cinematic() == {"FINISHED"}
origin = shot.scene_origin()
assert origin.get("rrb_terrain_expected")
assert shot.cached_scene(scene)["terrain_obj"]
origin.location = (17, -28, 6)
origin.rotation_euler.z = .43
bpy.context.view_layer.update()
text = terrain_obj()
assert text.count("o RRBT") == 3
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "terrain.obj"
    path.write_text(text, encoding="ascii")
    assert replace_scene_geometry(path, origin) == 2
    bpy.context.view_layer.update()
    land, water = layers()["land"], layers()["water"]
    assert land.hide_select and water.hide_select and land.parent == water.parent == origin
    for tool in ("HIDE_ENV", "LOCK_ENV", "WIRE_ENV"):
        assert bpy.ops.rrb.cinematic_tool(tool=tool) == {"FINISHED"}
        assert all({"HIDE_ENV": o.hide_get(), "LOCK_ENV": not o.hide_select,
                    "WIRE_ENV": o.display_type == "WIRE"}[tool] for o in (land, water))
        assert bpy.ops.rrb.cinematic_tool(tool=tool) == {"FINISHED"}
    for obj, height in ((land, -2.), (water, 0.)):
        assert len(obj.data.vertices) == 17**2 and len(obj.data.polygons) == 512
        assert all(abs(v.co.z-height) < 1e-5 for v in obj.data.vertices)
        assert all(f.normal.z > .999 and f.use_smooth for f in obj.data.polygons)
        assert abs(max(v.co.x for v in obj.data.vertices) - 8.) < 1e-5
        expected = origin.matrix_world @ Vector((8, -8, height))
        assert min((obj.matrix_world @ v.co - expected).length for v in obj.data.vertices) < 1e-5
    assert len(land.data.materials) == 2 and {p.material_index for p in land.data.polygons} == {0, 1}
    assert abs(water.data.materials[0].diffuse_color[3] - 128/255) < 1e-5
    keep = land.data.materials[0]
    keep.diffuse_color = (.1,.2,.3,1.)
    start = counts()
    assert replace_scene_geometry(path, origin, geometry_only=True) == 2
    assert land.data.materials[0] == keep and counts() == start and layers()["water"] == water
    assert replace_scene_geometry(path, origin) == 2 and counts() == start
    assert abs(land.data.materials[0].diffuse_color[0] - 1) < 1e-5
    original = land.data
    for bad in [text.replace("84732CDA", "deadbeef"), text[:text.rfind("o RRBT")],
                text[:text.rfind("f ")], text + text]:
        path.write_text(bad, encoding="ascii")
        try:
            replace_scene_geometry(path, origin)
        except ValueError as exc:
            assert "Terrain" in str(exc), str(exc)
        else:
            raise AssertionError("Accepted corrupt or mismatched terrain")
        assert land.data == original and counts() == start
    path.write_text(text, encoding="ascii")
    bundle = path.with_suffix(".rrbscene")
    pack_geometry(path, bundle, payload)
    with open_geometry(bundle) as (obj, metadata):
        assert metadata["scene_id"] == payload["scene_id"]
        assert replace_scene_geometry(obj, origin) == 2
    payload["environment"] = valid_scene()["environment"]
    update_scene(origin, payload, refresh=True)
    assert layers() == {"land": land, "water": water}
    floor = next(o for o in shot.role_objects(origin, "ENVIRONMENT") if o.type == "MESH")
    other = "o RRBID_floor1\nv 0 0 0\nv 0 0 1\nv 1 0 0\nf -3 -2 -1\n"
    path.write_text(text + other, encoding="ascii")
    assert replace_scene_geometry(path, origin) == 3 and len(floor.data.vertices) == 3
    path.write_text(text[:text.rfind("o RRBT")].replace("000300", "000200") + other, encoding="ascii")
    assert replace_scene_geometry(path, origin) == 2 and layers() == {"land": land}
    path.write_text(other, encoding="ascii")
    assert replace_scene_geometry(path, origin) == 1 and layers() == {"land": land}
    assert shot.validate_blender_scene(origin).ok
    path.write_text(text + other, encoding="ascii")
    assert bpy.ops.rrb.attach_scene_obj(filepath=str(path)) == {"FINISHED"}
    saved = str(Path(folder) / "synthetic-lake.blend")
    bpy.ops.wm.save_as_mainfile(filepath=saved)
    bpy.ops.wm.open_mainfile(filepath=saved)
    origin = shot.scene_origin()
    assert len(layers()) == 2 and layers()["water"].parent == origin
    assert list(layers()["land"].data["rrb_terrain_slots"]) == ["grass", "rock"]
    assert replace_scene_geometry(path, origin, geometry_only=True) == 3
print("RRB_TERRAIN_BLENDER_OK: Luau, OBJ, scale, materials, water, scene updates, rollback and archive")
blender_extension.unregister()
