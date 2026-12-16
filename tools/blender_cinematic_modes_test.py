"""Real Blender regression: foreign R6 IK, camera selectors and keyed modes."""

import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Quaternion

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension.cinematic_scene import import_cinematic_scene, export_cinematic_animation, rebase_scene
from blender_extension.player_placeholder import player_placeholder_payload
from blender_extension.cinematic_retarget import metadata, parts_at_frame
from blender_extension.matrix_codec import roblox_to_blender_matrix
from blender_extension.rig_import import import_rig
from sample_payloads import valid_rig


def close(a, b, epsilon=5e-5):
    assert max(abs(float(x)-float(y)) for x, y in zip(a,b)) < epsilon, (a,b)


blender_extension.register()
bpy.context.scene.rrb_settings.language = "RU"
try:
    scene = bpy.context.scene
    payload = valid_scene()
    payload["actors"], payload["cameras"], payload["export_camera"] = [], [], False
    origin = import_cinematic_scene(payload, stud_scale=.28)
    scene.frame_end = 60
    foreign_data = bpy.data.armatures.new("ForeignR6IK")
    actor = bpy.data.objects.new("Пример_R6_IK", foreign_data)
    scene.collection.objects.link(actor)
    group = bpy.data.objects.new("Существующая_группа_рига", None)
    scene.collection.objects.link(group)
    group.rotation_euler.z = .23
    actor.parent = group
    actor.scale = (.28,)*3
    actor.select_set(True)
    bpy.context.view_layer.objects.active = actor
    bpy.ops.object.mode_set(mode="EDIT")
    preset = player_placeholder_payload()
    names = {
        "HumanoidRootPart":"hips", "Torso":"chest", "Head":"head",
        "Left Arm":"upper_arm.L", "Right Arm":"upper_arm.R",
        "Left Leg":"thigh.L", "Right Leg":"thigh.R",
    }
    by_id = {}
    for part in preset["parts"]:
        bone = foreign_data.edit_bones.new(names[part["name"]])
        position = Matrix(roblox_to_blender_matrix(part["cframe"], 1)).translation
        bone.head, bone.tail = position, position+__import__("mathutils").Vector((0,0,.4))
        by_id[part["id"]] = bone
    for motor in preset["motors"]:
        by_id[motor["part1_id"]].parent = by_id[motor["part0_id"]]
    control = foreign_data.edit_bones.new("CTRL_Arm")
    control.head, control.tail = foreign_data.edit_bones["upper_arm.L"].head, foreign_data.edit_bones["upper_arm.L"].tail
    control.use_deform = False
    leg_control = foreign_data.edit_bones.new("CTRL_Leg_IK")
    leg_control.head = foreign_data.edit_bones["thigh.L"].tail
    leg_control.tail = leg_control.head + __import__("mathutils").Vector((0,0,.4))
    leg_control.use_deform = False
    bpy.ops.object.mode_set(mode="OBJECT")
    constraint = actor.pose.bones["upper_arm.L"].constraints.new("COPY_ROTATION")
    constraint.target, constraint.subtarget = actor, "CTRL_Arm"
    constraint.owner_space = constraint.target_space = "POSE"
    leg_ik = actor.pose.bones["thigh.L"].constraints.new("IK")
    leg_ik.target, leg_ik.subtarget, leg_ik.chain_count = actor, "CTRL_Leg_IK", 1
    leg_ik.use_stretch = False
    bpy.context.view_layer.update()
    external_target = bpy.data.objects.new("Внешняя_цель_IK",None)
    scene.collection.objects.link(external_target)
    external_target.location = actor.matrix_world @ actor.pose.bones["thigh.L"].tail
    leg_ik.target, leg_ik.subtarget = external_target, ""
    skin = bpy.data.objects.new("Меш_без_родителя",bpy.data.meshes.new("Кожа"))
    scene.collection.objects.link(skin)
    skin.modifiers.new("Существующий_Armature","ARMATURE").object = actor
    controller = actor.pose.bones["CTRL_Arm"]
    controller.rotation_mode = "QUATERNION"
    for frame, factor in ((0,0),(60,1)):
        controller.rotation_quaternion = Quaternion((0,0,1),.5*factor)
        controller.keyframe_insert("rotation_quaternion",frame=frame)
        actor.pose.bones["hips"].location.x = .35*factor
        actor.pose.bones["hips"].keyframe_insert("location",frame=frame)
        actor.pose.bones["CTRL_Leg_IK"].location.x = .3*factor
        actor.pose.bones["CTRL_Leg_IK"].keyframe_insert("location",frame=frame)
        external_target.location.x += .08*factor
        external_target.keyframe_insert("location",frame=frame)
    action = actor.animation_data.action
    bone_names = list(foreign_data.bones.keys())
    scene.frame_set(0)
    settings = scene.rrb_cinematic_settings
    settings.player_rig = actor
    assert all(row.bone in actor.data.bones for row in settings.bones), [(r.part_name,r.bone) for r in settings.bones]
    assert bpy.ops.rrb.use_cinematic_player()=={"FINISHED"}
    assert actor.parent == group and group.parent == origin
    assert external_target.parent==origin and skin.parent==origin
    assert actor.animation_data.action == action and list(actor.data.bones.keys())==bone_names
    assert actor.pose.bones["upper_arm.L"].constraints[0] == constraint
    assert actor.pose.bones["thigh.L"].constraints[0] == leg_ik
    from blender_extension.cinematic_retarget import bind
    try:
        bind(origin, actor, json.loads(settings.template_json), {})
        raise AssertionError("Missing bone mapping accepted")
    except ValueError as error:
        assert "Укажите кости" in str(error)
    assert bpy.ops.rrb.cinematic_tool(tool="CAMERA")=={"FINISHED"}
    camera = settings.camera
    assert camera and camera.parent.parent == origin
    for frame, style in ((0,"FIRST_PERSON"),(30,"FREE"),(45,"FOLLOW")):
        scene.frame_set(frame)
        camera.rrb_cinematic_camera_style = style
        assert bpy.ops.rrb.key_camera_style()=={"FINISHED"}
    for frame, fov in ((0,70),(60,48)):
        camera["rrb_cinematic_fov"] = fov
        camera.keyframe_insert('["rrb_cinematic_fov"]',frame=frame)
        camera.location.x = .01*frame
        camera.keyframe_insert("location",frame=frame)
    scene.frame_set(0)
    data = export_cinematic_animation(origin)
    assert len(data["actors"])==1 and data["actors"][0]["role"]=="PLAYER_PLACEHOLDER"
    assert len(data["actors"][0]["animation"]["keyframes"][0]["poses"])==6
    leg_id = next(p["id"] for p in metadata(actor)["parts"] if p["name"]=="Left Leg")
    leg_keys = [next(p["transform"] for p in k["poses"] if p["part_id"]==leg_id)
                for k in data["actors"][0]["animation"]["keyframes"]]
    assert max(abs(a-b) for a,b in zip(leg_keys[0],leg_keys[-1])) > .01
    close(data["actors"][0]["animation"]["keyframes"][0]["poses"][0]["transform"],[0,0,0,1,0,0,0,1,0,0,0,1])
    keys = data["cameras"][0]["keyframes"]
    assert keys[0]["player_actor_id"] == data["actors"][0]["id"]
    assert "player_actor_id" not in keys[30] and keys[45]["player_actor_id"] == data["actors"][0]["id"]
    assert [k["frame"] for k in keys if k.get("cut")]==[30,45]
    sparse = export_cinematic_animation(origin, sample_step=7)
    assert [k["frame"] for k in sparse["cameras"][0]["keyframes"] if k.get("cut")]==[30,45]
    assert {29,30,44,45}.issubset({k["frame"] for k in sparse["cameras"][0]["keyframes"]})
    close([keys[0]["field_of_view"],keys[-1]["field_of_view"]],[70,48])
    for frame, style in ((0,"FIRST_PERSON"),(15,"FIRST_PERSON"),(30,"FREE"),(40,"FREE"),(45,"FOLLOW"),(60,"FOLLOW")):
        scene.frame_set(frame)
        assert camera.rrb_cinematic_camera_style==style
        graph = bpy.context.evaluated_depsgraph_get()
        world = camera.evaluated_get(graph).matrix_world
        close([world.to_3x3().determinant()],[1])
        if style == "FREE":
            close([v for row in world for v in row],[v for row in origin.matrix_world @ camera.matrix_basis for v in row])
        source_parts = parts_at_frame(actor,metadata(actor),.28)
        entry = data["actors"][0]
        # Reconstruct the target Motor6D result, including root motion.
        root_world = origin.matrix_world @ Matrix(roblox_to_blender_matrix(entry["root_motion"]["keyframes"][frame]["cframe"],.28))
        close([v for row in root_world for v in row],[v for row in source_parts[metadata(actor)["root_part_id"]] for v in row])
    origin.matrix_world = Matrix.Translation((8300,25,-4200)) @ Matrix.Rotation(.61,4,"Z") @ Matrix.Rotation(.23,4,"X")
    moved = export_cinematic_animation(origin)
    rebase_scene(origin)
    rebased = export_cinematic_animation(origin)
    for a,b in zip(data["cameras"][0]["keyframes"],moved["cameras"][0]["keyframes"]):
        # mathutils world matrices use floats: at 8300 Blender units and .28
        # stud scale, millimetre quantization becomes a few thousandths of a stud.
        close(a["cframe"][:3],b["cframe"][:3],.015)
        close(a["cframe"][3:],b["cframe"][3:])
    for a,b in zip(moved["cameras"][0]["keyframes"],rebased["cameras"][0]["keyframes"]):
        close(a["cframe"][:3],b["cframe"][:3],.015)
        close(a["cframe"][3:],b["cframe"][3:])
    assert actor.animation_data.action == action and actor.pose.bones["upper_arm.L"].constraints[0]==constraint
    (ROOT/"artifacts/cinematic_modes_roundtrip.json").write_text(json.dumps(rebased,ensure_ascii=False,indent=2),encoding="utf-8")
    # Switch the dropdown to a second foreign rig and a non-R6 target topology.
    replacement = actor.copy()
    replacement.data = actor.data.copy()
    replacement.name = "Другой_скелет"
    for key in ("rrb_cinematic_retarget","rrb_scene_id","rrb_scene_role","rrb_scene_object_id"):
        del replacement[key]
    scene.collection.objects.link(replacement)
    target = import_rig(valid_rig(),stud_scale=.28)
    settings = scene.rrb_cinematic_settings
    settings.player_rig = replacement
    settings.target_rig = target
    settings.target_kind = "TEMPLATE"
    assert settings.bones and any(not item.bone for item in settings.bones)
    # Unfamiliar custom part names require explicit mapping, never a silent guess.
    for item in settings.bones:
        item.bone = "hips" if item.part_id == "root" else "head"
    settings.root_bone, settings.head_bone = "hips", "head"
    assert bpy.ops.rrb.use_cinematic_player()=={"FINISHED"}
    custom = export_cinematic_animation(origin)
    assert len(custom["actors"])==1 and custom["actors"][0]["animation"]["rig_id"]==target["rrb_rig_id"]
    assert len(custom["actors"][0]["part_bindings"])==len(valid_rig()["parts"])
    assert actor.get("rrb_scene_role")=="INACTIVE_PLAYER"
    assert actor.animation_data.action==action and actor.pose.bones["upper_arm.L"].constraints[0]==constraint
    assert replacement.animation_data.action==action
    settings.player_rig = actor
    assert settings.target_kind=="R6" and all(item.bone for item in settings.bones)
    assert bpy.ops.rrb.use_cinematic_player()=={"FINISHED"}
    settings.player_rig = replacement
    assert settings.target_kind=="TEMPLATE" and settings.target_rig==target
    assert all(item.bone for item in settings.bones)
    assert bpy.ops.rrb.use_cinematic_player()=={"FINISHED"}
    assert len(export_cinematic_animation(origin)["actors"])==1
    print("RRB_CUSTOM_TARGET_OK: imported Motor6D template, player replacement, source controls retained")
    print("RRB_FOREIGN_IK_CAMERA_MODES_OK: rig selector, mapping, IK preserved, FP/free/follow keys, FOV, local rotated rebase")
finally:
    blender_extension.unregister()
