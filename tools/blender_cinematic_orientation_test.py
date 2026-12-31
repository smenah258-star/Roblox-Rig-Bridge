"""Synthetic shot with the tilted platform as Studio's chosen reference model."""
from copy import deepcopy
import math
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "tests")]
import blender_extension
from blender_extension import addon, cinematic_scene as shot, cinematic_ui as ui
from blender_extension import cinematic_update as update, cinematic_navigation as navigation
from blender_extension.cinematic_terrain import _signature
from blender_extension.cinematic_obj import replace_scene_geometry
from blender_extension.matrix_codec import matrix_to_cframe, cframe_to_matrix
from cinematic_samples import valid_scene, IDENTITY


def close(actual, expected, tol=5e-5):
    assert max(abs(a-b) for a, b in zip(actual, expected)) < tol, (actual, expected)


def same(a, b):
    for i in range(4):
        close(a[i], b[i])


def local(frame):
    return matrix_to_cframe(inverse @ frame)


def member(role, key=None):
    return next(o for o in shot.role_objects(origin, role) if not key or o["rrb_scene_object_id"] == key)


def check_horizon():
    bpy.context.view_layer.update()
    shifted = Matrix.Translation(origin.location)
    same(member("ENVIRONMENT", "floor").matrix_world, shifted)
    same(member("ENVIRONMENT", "room").matrix_world, shifted @ shot._matrix([0, 0, 0, *axes], scale))
    same(member("PROP").matrix_world, shifted @ Matrix.Translation((-60*scale, 0, 0)))
    same(member("CAMERA").matrix_world, shifted @ shot._matrix(camera_start, scale, camera=True))
    same(member("LIGHT").matrix_world, shifted @ shot._matrix(lamp_start, scale, camera=True))
    for o in (member("TERRAIN"), member("ENVIRONMENT", "floor")):
        points = [o.matrix_world @ v.co - origin.location for v in o.data.vertices]
        assert max(abs(p.z) for p in points) < 1e-5, points
        close(sorted(p.x for p in points), [-2*scale, -2*scale, 2*scale])


def assert_tracks(reference, actual):
    assert actual["origin"]["cframe"] == IDENTITY and "studio_rotation" not in actual
    for role in ("actors", "animated_props", "cameras", "lights"):
        for expected, result in zip(reference[role], actual[role], strict=True):
            if role == "actors":
                expected, result = expected["root_motion"], result["root_motion"]
            for i in (0, -1):
                close(expected["keyframes"][i]["cframe"], result["keyframes"][i]["cframe"], 2e-4)


bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start = lambda *args: None
blender_extension.register()
scene = bpy.context.scene
scene.rrb_settings.workflow = "CINEMATIC"
scale = .28
# R is the rotation of the ramp in Studio, including heading and bank.
R = Matrix.Rotation(.48, 4, 'Y') @ Matrix.Rotation(math.radians(12), 4, 'Z')
inverse = R.inverted()
axes = matrix_to_cframe(R)[3:]
packet = valid_scene()
packet["terrain_obj"] = True
packet["environment"]["nodes"][0]["local_transform"] = local(Matrix.Identity(4))
prop = packet["animated_props"][0]
prop["local_transform"] = local(Matrix.Translation((-60, 0, 0)))
prop["nodes"][0]["local_transform"] = prop["local_transform"][:]
camera_start = packet["cameras"][0]["local_transform"]
packet["cameras"][0]["local_transform"] = local(Matrix(cframe_to_matrix(camera_start)))
for actor in packet["actors"]:
    for part in actor["rig"]["parts"]:
        part["cframe"] = local(Matrix(cframe_to_matrix(part["cframe"])))
lamp_start = [3, 8, 5, *IDENTITY[3:]]
packet["lights"] = [dict(id="lamp", name="Lamp", kind="PointLight", color=[1., .6, .5], brightness=2.,
                         range=10., enabled=True, shadows=False, local_transform=local(Matrix(cframe_to_matrix(lamp_start))))]
corrected = dict(packet, studio_rotation=axes)
tag = "RRBT" + _signature(packet["scene_id"]) + "000100010000168965AFFGrassZT1"
tri = "".join("v %.8f %.8f %.8f\n" % tuple(inverse @ Vector(v))
              for v in ((-2, 0, 2), (2, 0, 2), (-2, 0, -2))) + "f -3 -2 -1\n"
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "tilted.obj"
    path.write_text("o RRBID_floor1\n" + tri + "o " + tag + "\n" + tri, encoding="ascii")
    # Reproduce the old import and correct the whole hierarchy after OBJ attachment.
    origin = shot.import_cinematic_scene(packet, stud_scale=scale)
    assert replace_scene_geometry(path, origin) == 2
    bpy.context.view_layer.update()
    assert abs(member("PROP").matrix_world.translation.z) > 1.
    assert "rrb_studio_rotation" not in origin
    car, camera = member("PROP"), member("CAMERA")
    terrain = member("TERRAIN").data
    for obj in (car, camera):
        obj.keyframe_insert("location", frame=0)
        obj.location.z += 2.
        obj.keyframe_insert("location", frame=30)
    scene.frame_set(0)
    actions = (car.animation_data.action, camera.animation_data.action)
    origin.location = (3, 4, 5)
    bpy.context.view_layer.update()
    before = shot.export_cinematic_animation(origin)
    # A different cutscene and a late update failure must both leave our axes intact.
    bad = deepcopy(corrected)
    bad["lights"].append(dict(bad["lights"][0], id="bad", target_id="missing"))
    for item in (bad, dict(corrected, scene_id="other")):
        try:
            update.update_scene(origin, item, refresh=True)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid update succeeded")
        assert "rrb_studio_rotation" not in origin
        same(origin.matrix_basis, Matrix.Translation((3, 4, 5)))
    # Add missing preserves existing transforms. Update restores the Studio axes.
    for refresh in (False, True):
        addon._ensure_state().queue_scene(dict(corrected, _rrb_update_only=True))
        assert ui.process_queue() and bpy.ops.rrb.update_cinematic(refresh=refresh) == {"FINISHED"}
        if not refresh:
            same(origin.matrix_basis, Matrix.Translation((3, 4, 5)))
    check_horizon()
    close(origin.location, (3, 4, 5))
    same(origin.matrix_basis, Matrix.Translation((3, 4, 5)) @ shot.studio_basis(axes))
    assert (car.animation_data.action, camera.animation_data.action) == actions
    assert member("TERRAIN").data == terrain
    source = shot.cached_scene(scene)
    assert source["environment"] == packet["environment"] and source["studio_rotation"] == axes
    assert_tracks(before, shot.export_cinematic_animation(origin))
    shot.rebase_scene(origin)
    check_horizon()
    update.update_scene(origin, corrected, refresh=True)
    check_horizon()
    assert replace_scene_geometry(path, origin) == 2
    check_horizon()
    saved = str(Path(directory) / "repaired.blend")
    bpy.ops.wm.save_as_mainfile(filepath=saved)
    bpy.ops.wm.open_mainfile(filepath=saved)
    origin = shot.scene_origin()
    check_horizon()
    assert_tracks(before, shot.export_cinematic_animation(origin))

    # A fresh import uses the Studio axes from the start.
    fresh = dict(corrected, scene_id="new", name="New")
    origin = shot.import_cinematic_scene(fresh, stud_scale=scale)
    path.write_text(path.read_text().replace(_signature(packet["scene_id"]), _signature("new")), encoding="ascii")
    assert replace_scene_geometry(path, origin) == 2
    check_horizon()
    assert bpy.ops.rrb.cinematic_tool(tool="CAMERA") == {"FINISHED"}
    bpy.context.view_layer.update()
    new_camera = bpy.context.scene.camera
    same(new_camera.matrix_world, shot._matrix([0, 5, 12, *IDENTITY[3:]], scale, camera=True))
    look = navigation.LookSession(origin, new_camera)
    look.rotate(.6, 0.)
    bpy.context.view_layer.update()
    close(new_camera.matrix_world.to_quaternion() @ Vector((0, 1, 0)), (0, 0, 1))
    # Normal refresh migrates an old default origin, but respects manual rotation.
    origin = shot.import_cinematic_scene(dict(packet, scene_id="legacy", name="Legacy"), stud_scale=scale)
    incoming = dict(corrected, scene_id="legacy", name="Legacy")
    origin.rotation_euler.x = .57
    custom = origin.matrix_basis.copy()
    update.update_scene(origin, incoming, refresh=True)
    same(origin.matrix_basis, custom)
    origin.rotation_euler.x = 0
    update.update_scene(origin, incoming, refresh=True)
    same(origin.matrix_basis, shot.studio_basis(axes))
    update.update_scene(origin, incoming, refresh=True)
    same(origin.matrix_basis, shot.studio_basis(axes))

print("RRB_ORIENTATION_OK: tilted pivot, Terrain + OBJ, automatic refresh, keys, lighting, local export, reload and camera yaw")
blender_extension.unregister()
