"""Real Blender regressions: prop-only import, deleted hierarchy and OBJ/MTL."""
from copy import deepcopy
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension import cinematic_ui as ui, cinematic_obj as obj_tools
from blender_extension.cinematic_scene import (
    scene_origin, scene_collection, role_objects, cached_scene, add_camera,
    import_cinematic_scene, export_cinematic_animation, member_records, remember_member_names, validate_blender_scene,
)
from blender_extension.studio_obj_import import studio_object_token
from blender_extension.bridge_server import BridgeState
from blender_extension.matrix_codec import roblox_to_blender_matrix, transform_point, cframe_to_matrix


def snapshot():
    return {name: set(getattr(bpy.data, name))
            for name in ("objects", "meshes", "materials", "images")}


blender_extension.register()
bpy.context.scene.rrb_settings.language = "RU"
try:
    scene = bpy.context.scene
    payload = valid_scene()
    payload["actors"], payload["cameras"], payload["export_camera"] = [], [], False
    payload["environment"]["nodes"] = []
    ui._pending = deepcopy(payload)
    # A second export replaces the pending package even before the user imports.
    state = BridgeState()
    saved_provider = ui._state_provider
    ui._state_provider = lambda: state
    empty = deepcopy(payload)
    empty["animated_props"] = []
    ui._pending = empty
    before = snapshot()
    try:
        bpy.ops.rrb.import_cinematic()
    except RuntimeError as exc:
        assert "пустую сцену" in str(exc)
    else:
        raise AssertionError("Empty incoming package reported success")
    assert before == snapshot()
    state.queue_scene(payload)
    assert ui.process_queue() and ui._pending == payload
    ui._state_provider = saved_provider
    assert bpy.ops.rrb.import_cinematic() == {"FINISHED"}
    origin = scene_origin()
    assert not role_objects(origin, "ACTOR")
    assert len(role_objects(origin, "PROP_VISUAL")) == 1
    assert cached_scene(scene) == payload and ui._pending is None

    # Delete objects, leaving category collections, as users do in the Outliner.
    # Reimport must not attach new cameras/rigs to those empty old collections.
    stale_camera_collection = scene_collection(origin, "CAMERAS")
    for obj in list(scene.objects):
        if obj.get("rrb_scene_id") == payload["scene_id"]:
            bpy.data.objects.remove(obj, do_unlink=True)
    assert bpy.ops.rrb.import_cinematic.poll()
    assert bpy.ops.rrb.import_cinematic() == {"FINISHED"}
    origin = scene_origin()
    camera = add_camera(origin)
    assert camera.users_collection[0] != stale_camera_collection
    assert not stale_camera_collection.objects

    # Delete the whole collection tree (objects can remain as orphan datablocks).
    root = scene_collection(origin, "SCENE")
    children = list(root.children_recursive)
    for collection in reversed(children):
        bpy.data.collections.remove(collection)
    bpy.data.collections.remove(root)
    assert not any(obj.get("rrb_scene_id") == payload["scene_id"] for obj in scene.objects)
    assert bpy.ops.rrb.import_cinematic() == {"FINISHED"}
    origin = scene_origin()
    assert add_camera(origin).name in scene.objects
    prop = role_objects(origin, "PROP")[0]
    mesh = role_objects(origin, "PROP_VISUAL")[0]
    for frame, x in ((0, 2), (30, 4)):
        prop.location.x = x
        prop.keyframe_insert("location", frame=frame)
    scene.frame_set(15)
    action, parent, matrix = prop.animation_data.action, mesh.parent, mesh.matrix_world.copy()
    original = export_cinematic_animation(origin)
    assert len(original["animated_props"]) == 1 and not original["actors"]
    assert original["animated_props"][0]["keyframes"][0]["cframe"][0] != original["animated_props"][0]["keyframes"][-1]["cframe"][0]

    out = ROOT / "artifacts"
    out.mkdir(exist_ok=True)
    (out / "recovery.mtl").write_text("newmtl TestPropRed\nKd 1 0 0\nnewmtl TestPropBlue\nKd 0 0 1\n")
    token = studio_object_token(mesh["rrb_part_id"])
    lines = ["mtllib recovery.mtl"]
    cf = cframe_to_matrix(payload["animated_props"][0]["nodes"][0]["local_transform"])
    for index, material in enumerate(("TestPropRed", "TestPropBlue")):
        lines += [f"o {token}_{index}", f"g {token}_material_{index}", f"usemtl {material}"]
        for v in ((index, 0, 0), (index+1, 0, 0), (index, 1, 0)):
            lines.append("v " + " ".join(map(str, transform_point(cf, v))))
        lines += ["vt 0 0", "vt 1 0", "vt 0 1"]
        start = index*3+1
        lines.append(f"f {start}/{start} {start+1}/{start+1} {start+2}/{start+2}")
    path = out / "recovery.obj"
    path.write_text("\n".join(lines))
    assert obj_tools.replace_scene_geometry(str(path), origin) == 1
    assert len(mesh.data.polygons) == 2 and len(mesh.data.vertices) == 6
    assert len(mesh.data.materials) == 2 and mesh.data.uv_layers
    assert prop.animation_data.action == action and mesh.parent == parent and mesh.matrix_world == matrix
    assert max(abs(v) for vertex in mesh.data.vertices for v in vertex.co) < 3
    assert export_cinematic_animation(origin)["animated_props"] == original["animated_props"]

    # A wrong OBJ must not leave imported objects, meshes or just MTL materials.
    bad = out / "unrelated.obj"
    bad.write_text(path.read_text().replace(token, "UnrelatedPart"))
    before = snapshot()
    old_mesh = mesh.data
    try:
        obj_tools.replace_scene_geometry(str(bad), origin)
    except ValueError as exc:
        assert "не содержит частей" in str(exc)
    else:
        raise AssertionError("Unrelated OBJ was accepted")
    assert snapshot() == before and mesh.data == old_mesh

    # Failed commit restores actor vertex groups and weights, too.
    actor_payload = valid_scene()
    actor_payload["scene_id"] = "recovery-actor"
    actor_origin = import_cinematic_scene(actor_payload)
    actor_mesh = next(obj for obj in role_objects(actor_origin, "ACTOR_VISUAL") if obj["rrb_part_id"] == "root")
    weights = [[(g.group, g.weight) for g in v.groups] for v in actor_mesh.data.vertices]
    names = [g.name for g in actor_mesh.vertex_groups]
    old_actor_mesh, before = actor_mesh.data, snapshot()
    failure = out / "recovery_failure.obj"
    failure.write_text(path.read_text().replace(token, studio_object_token("root")))
    saved = obj_tools._reset_rigid_weights
    def fail(proxy, bone):
        saved(proxy, bone)
        raise RuntimeError("injected commit failure")
    obj_tools._reset_rigid_weights = fail
    try:
        obj_tools.replace_scene_geometry(str(failure), actor_origin)
    except RuntimeError as exc:
        assert "injected commit failure" in str(exc)
    else:
        raise AssertionError("Commit failure not raised")
    finally:
        obj_tools._reset_rigid_weights = saved
    assert snapshot() == before and actor_mesh.data == old_actor_mesh
    assert names == [g.name for g in actor_mesh.vertex_groups]
    assert weights == [[(g.group, g.weight) for g in v.groups] for v in actor_mesh.data.vertices]

    # Existing animation never gets silently overwritten by another import.
    before = snapshot()
    try:
        import_cinematic_scene(payload)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate scene import overwrote authoring")
    assert snapshot() == before
    assert prop.animation_data.action == action
    other_prop, = role_objects(actor_origin, "PROP")
    identifier = other_prop["rrb_scene_object_id"]
    other_prop.name = "Renamed prop"
    remember_member_names(actor_origin)
    try:
        bpy.ops.rrb.cinematic_member(action="FORGET", role="PROP", member_id=identifier)
    except RuntimeError as exc:
        assert "отсутствующего объекта" in str(exc)
    else:
        raise AssertionError("A live record was removed")
    bpy.data.objects.remove(other_prop, do_unlink=True)
    record = next(row for row in member_records(actor_origin) if row["role"] == "PROP")
    assert (record["id"], record["name"], record["object"]) == (identifier, "Renamed prop", None)
    assert not validate_blender_scene(actor_origin).ok
    assert bpy.ops.rrb.cinematic_member(action="FORGET", role="PROP", member_id=identifier) == {"FINISHED"}
    assert validate_blender_scene(actor_origin).ok
    assert not any(row["role"] == "PROP" for row in member_records(actor_origin))
    assert role_objects(origin, "PROP") == [prop] and prop.animation_data.action == action
    print("RRB_CINEMATIC_RECOVERY_OK: cached reimport, orphan collections, OBJ/MTL, animation preservation, rollback and isolated records")
finally:
    blender_extension.unregister()
