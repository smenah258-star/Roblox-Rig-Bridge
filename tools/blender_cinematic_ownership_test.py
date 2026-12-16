"""Regression: Motor6D testProp + loose floor + external IK player survive reimport."""
from copy import deepcopy
from pathlib import Path
import json
import math
import sys
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension import cinematic_ui as ui, cinematic_camera, cinematic_retarget as retarget
from blender_extension.cinematic_scene import (import_cinematic_scene, export_cinematic_animation,
    scene_collection, scene_origin, role_objects, adopt_camera, validate_blender_scene)
from blender_extension.cinematic_obj import replace_scene_geometry
from blender_extension.player_placeholder import player_placeholder_payload
from blender_extension.rig_import import import_rig, decode_metadata
from blender_extension.studio_obj_import import studio_object_token
from blender_extension.matrix_codec import cframe_to_matrix, transform_point


def close(a, b):
    assert max(abs(x-y) for ar,br in zip(a,b) for x,y in zip(ar,br)) < 5e-5, (a,b)


def equivalent(a,b):
    if isinstance(a,dict):
        assert a.keys()==b.keys()
        for key in a: equivalent(a[key],b[key])
    elif isinstance(a,list):
        assert len(a)==len(b)
        for x,y in zip(a,b): equivalent(x,y)
    elif isinstance(a,(int,float)):
        assert abs(a-b)<.001,(a,b)
    else:
        assert a==b,(a,b)


def remove_collection_tree(root, remove_objects=False):
    if remove_objects:
        for obj in list(root.all_objects):
            bpy.data.objects.remove(obj, do_unlink=True)
    for collection in reversed(list(root.children_recursive)):
        bpy.data.collections.remove(collection)
    bpy.data.collections.remove(root)


blender_extension.register()
bpy.context.scene.rrb_settings.language = "RU"
try:
    scene = bpy.context.scene
    payload = valid_scene()
    testProp = payload["actors"][0]
    testProp["id"], testProp["name"], testProp["role"] = "testProp-rig", "TestProp", "ANIMATED_PROP"
    testProp["rig"]["name"] = "TestProp"
    payload["actors"], payload["animated_props"], payload["cameras"] = [testProp], [], []
    payload["export_camera"] = False
    origin = import_cinematic_scene(payload)
    rig = role_objects(origin, "ACTOR")[0]
    assert len(rig.data.bones) >= 2
    assert rig.name in scene_collection(origin, "ANIMATED_PROPS").all_objects
    assert not scene_collection(origin, "ACTORS").all_objects
    floor = next(obj for obj in role_objects(origin, "ENVIRONMENT") if obj.type == "MESH")
    bpy.context.view_layer.update()
    bounds = [floor.matrix_world @ Vector(v) for v in floor.bound_box]
    dimensions = [max(v[axis] for v in bounds)-min(v[axis] for v in bounds) for axis in range(3)]
    assert dimensions == [12,16,1], dimensions # independent Y-up -> Z-up floor assertion
    assert bpy.ops.rrb.animate_cinematic_object(object_name=rig.name) == {"FINISHED"}
    assert bpy.context.object == rig and rig.mode == "POSE"
    assert len(bpy.context.selected_pose_bones) == 1
    bpy.ops.object.mode_set(mode="OBJECT")

    # Exact OBJ replacement keeps the actual Motor6D bone topology and weights.
    bone_names = list(rig.data.bones.keys())
    child = next(b for b in rig.pose.bones if b.parent)
    child.rotation_mode = "XYZ"
    for frame, angle in ((0,0),(30,.8)):
        child.rotation_euler.z = angle
        child.keyframe_insert("rotation_euler",frame=frame)
    action = rig.animation_data.action
    lines, index = [], 1
    for part in testProp["rig"]["parts"]:
        lines.append("g " + studio_object_token(part["id"])+"1")
        for vertex in ((0,0,0),(1,0,0),(0,1,0)):
            lines.append("v " + " ".join(map(str,transform_point(cframe_to_matrix(part["cframe"]),vertex))))
        lines.append(f"f {index} {index+1} {index+2}")
        index += 3
    path = ROOT / "artifacts/testProp_bones.obj"
    path.write_text("\n".join(lines))
    before = export_cinematic_animation(origin)
    assert bpy.ops.rrb.animate_cinematic_object(object_name=rig.name)=={"FINISHED"}
    assert replace_scene_geometry(str(path), origin) == len(testProp["rig"]["parts"])
    assert rig.mode == "POSE"
    bpy.ops.object.mode_set(mode="OBJECT")
    assert list(rig.data.bones.keys()) == bone_names and rig.animation_data.action == action
    after_obj = export_cinematic_animation(origin)["actors"][0]
    assert after_obj["animation"]["keyframes"] == before["actors"][0]["animation"]["keyframes"]
    assert after_obj["root_motion"] == before["actors"][0]["root_motion"]
    # A normal named Workspace OBJ used to match by display names even though
    # its coordinate system was unrelated to scene-local rest transforms.
    ordinary = path.with_name("ordinary_workspace_testProp.obj")
    text = path.read_text()
    for part in testProp["rig"]["parts"]:
        text = text.replace(studio_object_token(part["id"]), part["name"])
    ordinary.write_text(text)
    original_meshes = [obj.data for obj in role_objects(origin,"ACTOR_VISUAL")]
    try:
        replace_scene_geometry(str(ordinary),origin)
    except ValueError as exc:
        assert "идентификаторами" in str(exc)
    else:
        raise AssertionError("World-space OBJ was matched by unsafe names")
    assert original_meshes == [obj.data for obj in role_objects(origin,"ACTOR_VISUAL")]
    for mesh in role_objects(origin,"ACTOR_VISUAL"):
        assert mesh.modifiers[0].object == rig and len(mesh.vertex_groups) == 1

    # A real separate Armature with pose Action + external IK target + skin.
    actor = import_rig(player_placeholder_payload())
    rig_data = decode_metadata(actor)
    mapping = rig_data["bone_name_by_part"]
    del actor["rrb_metadata_zlib_b64"]
    actor.name = "Тестовый_скелет_IK"
    group = bpy.data.objects.new("Группа_игрока",None)
    scene.collection.objects.link(group)
    actor.parent = group
    target = bpy.data.objects.new("Внешняя_цель_IK",None)
    scene.collection.objects.link(target)
    leg = actor.pose.bones["Left Leg"]
    target.location = actor.matrix_world @ leg.tail
    ik = leg.constraints.new("IK")
    ik.target, ik.chain_count, ik.use_stretch = target, 1, False
    head = actor.pose.bones["Head"]
    head.rotation_mode = "XYZ"
    for frame, angle in ((0,0),(60,.35)):
        head.rotation_euler.y = angle
        head.keyframe_insert("rotation_euler",frame=frame)
        target.location.x = .2*angle
        target.keyframe_insert("location",frame=frame)
    target_rig = retarget.template()
    retarget.bind(origin, actor, target_rig, retarget.guess_bones(target_rig, actor))
    scene.rrb_cinematic_settings.player_rig = actor
    actor_action, target_action = actor.animation_data.action, target.animation_data.action
    actor_bones = list(actor.data.bones.keys())
    skin = next(obj for obj in scene.objects if obj.type=="MESH" and any(
        mod.type=="ARMATURE" and mod.object==actor for mod in obj.modifiers))
    camera = bpy.data.objects.new("Моя_камера",bpy.data.cameras.new("Линза"))
    scene.collection.objects.link(camera)
    adopt_camera(origin,camera)
    cinematic_camera.configure(origin,camera,actor,"Head","HumanoidRootPart")
    camera.rrb_cinematic_camera_style = "FIRST_PERSON"
    scene.rrb_cinematic_settings.camera = camera
    scene.frame_start, scene.frame_end = 0,60
    origin.matrix_world=Matrix.Translation((123,-98,7)) @ Matrix.Rotation(.23,4,"Z") @ Matrix.Rotation(.1,4,"X")
    scene.frame_set(23)
    before = export_cinematic_animation(origin)
    before_player = next(a for a in before["actors"] if a["role"]=="PLAYER_PLACEHOLDER")

    # Delete only the imported collection tree; external rig + camera stay.
    remove_collection_tree(scene_collection(origin,"SCENE"))
    assert actor.name in scene.objects and camera.name in scene.objects
    assert actor.get("rrb_scene_id") == payload["scene_id"]
    parent_before, inverse_before = group.parent, group.matrix_parent_inverse.copy()
    def fail(*args):
        raise RuntimeError("injected failure after reconnect")
    try:
        import_cinematic_scene(payload,log=fail)
    except RuntimeError as exc:
        assert "injected failure" in str(exc)
    else:
        raise AssertionError("Expected rollback failure")
    assert group.parent==parent_before
    close(group.matrix_parent_inverse,inverse_before)
    assert actor.animation_data.action==actor_action

    # Import directly while the special rig is in Pose Mode; mode switch is automatic.
    bpy.context.view_layer.objects.active=actor
    actor.select_set(True)
    bpy.ops.object.mode_set(mode="POSE")
    ui._pending=deepcopy(payload)
    assert bpy.ops.rrb.import_cinematic()=={"FINISHED"}
    origin=scene_origin()
    # Imported geometry is an Armature child so it follows Object Mode moves.
    assert group.parent==origin and target.parent==origin and actor.parent==group and skin.parent==actor
    assert list(actor.data.bones.keys())==actor_bones
    assert actor.animation_data.action==actor_action and target.animation_data.action==target_action
    assert leg.constraints[0]==ik and ik.target==target
    assert scene.frame_end==60 and scene.rrb_cinematic_settings.player_rig==actor
    assert validate_blender_scene(origin).ok, validate_blender_scene(origin).errors
    after=export_cinematic_animation(origin)
    after_player=next(a for a in after["actors"] if a["role"]=="PLAYER_PLACEHOLDER")
    equivalent(after_player["animation"]["keyframes"],before_player["animation"]["keyframes"])
    equivalent(after_player["root_motion"],before_player["root_motion"])
    equivalent(after["cameras"],before["cameras"])

    # Delete actual imported objects as well (origin pointer is removed) and repeat.
    remove_collection_tree(scene_collection(origin,"SCENE"),remove_objects=True)
    assert actor.name in scene.objects and camera.name in scene.objects
    origin=import_cinematic_scene(payload)
    assert group.parent==origin and target.parent==origin
    assert actor.animation_data.action==actor_action and list(actor.data.bones.keys())==actor_bones
    assert validate_blender_scene(origin).ok, validate_blender_scene(origin).errors
    print("RRB_OWNERSHIP_OK: Motor6D testProp bones/OBJ/poses, horizontal floor, foreign IK + camera retained, deletion/reimport, Pose Mode, rollback, timeline")
finally:
    blender_extension.unregister()
