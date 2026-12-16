"""Changing an animation source must leave manual placement, IK and actions untouched."""

from math import radians
from pathlib import Path
import sys

import bpy
from mathutils import Euler, Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import blender_extension
from blender_extension.cinematic_scene import (
    actor_entry, import_cinematic_scene, set_actor_source,
)
from blender_extension.matrix_codec import roblox_to_blender_matrix
from blender_extension.player_placeholder import player_placeholder_payload
from cinematic_samples import valid_scene


def near(actual, expected, tolerance=2e-4):
    if isinstance(actual, Matrix):
        actual = tuple(value for row in actual for value in row)
        expected = tuple(value for row in expected for value in row)
    assert max(abs(a - b) for a, b in zip(actual, expected, strict=True)) < tolerance, (actual, expected)


def new_object(name, data=None):
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def rest_point(cframe, stud_scale=1.0):
    return Matrix(roblox_to_blender_matrix(cframe, stud_scale)).translation


def joint_points(target, stud_scale=1.0):
    points = {part["id"]: Matrix(roblox_to_blender_matrix(part["cframe"], stud_scale))
              for part in target["parts"]}
    offsets = {motor["part1_id"]: rest_point(motor["c1"], stud_scale) for motor in target["motors"]}
    return {part: matrix @ offsets.get(part, Vector((0, 0, 0))) for part, matrix in points.items()}


def make_custom(name, target, location):
    data = bpy.data.armatures.new(name)
    actor = new_object(name, data)
    actor.location = location
    actor.rotation_euler = Euler((.24, -.58, .73))
    actor.scale = (.8,) * 3
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = actor
    actor.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    joints = {}
    coordinate_basis = Matrix.Rotation(radians(-90), 3, "X")
    root_offset = Vector((.7, -1.4, .9))
    pivots = joint_points(target)
    for part in target["parts"]:
        joint = data.edit_bones.new("DEF-" + part["name"].replace(" ", "_"))
        joint.head = root_offset + coordinate_basis @ (2.3 * pivots[part["id"]])
        joint.tail = joint.head + Vector((.08, .22, .11))
        joints[part["id"]] = joint
    for motor in target["motors"]:
        joints[motor["part1_id"]].parent = joints[motor["part0_id"]]
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()
    return actor


def key_motion(obj):
    initial = obj.location.copy()
    for frame, offset in ((0, (0, 0, 0)), (12, (.18, -.36, .42))):
        obj.location = initial + Vector(offset)
        obj.keyframe_insert(data_path="location", frame=frame)
    return obj.animation_data.action


def action_channels(obj):
    animation = obj.animation_data
    action = animation.action
    curves = getattr(action, "fcurves", None)
    if curves is None:
        curves = [curve for layer in action.layers for strip in layer.strips
                  for bag in strip.channelbags if bag.slot_handle == animation.action_slot.handle
                  for curve in bag.fcurves]
    return tuple((curve.data_path, curve.array_index,
                  tuple(tuple(point.co) for point in curve.keyframe_points)) for curve in curves)


def world_skin_vertices(skin):
    evaluated = skin.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return [evaluated.matrix_world @ vertex.co for vertex in evaluated.data.vertices]


def manual_placement():
    scene = bpy.context.scene
    payload = valid_scene()
    payload["actors"] = []
    for identifier, position in (("First", (3, 1, -5)), ("Second", (-5, 2, 4))):
        rig = player_placeholder_payload()
        rig["name"] = identifier
        for part in rig["parts"]:
            if identifier == "Second":
                part["name"] = {"HumanoidRootPart": "Chassis", "Head": "Optic"}.get(part["name"], part["name"])
            for axis, offset in enumerate(position):
                part["cframe"][axis] += offset
        payload["actors"].append({"id": identifier, "name": identifier, "role": "ACTOR",
                                  "rig_type": "MOTOR6D", "rig": rig})
    stud_scale = .38
    origin = import_cinematic_scene(payload, stud_scale=stud_scale)
    origin.location = (-2.2, 4.3, .8)
    origin.rotation_euler.z = .39

    source = make_custom("Foreign actor", actor_entry(origin, "First")["target"], (8, -5, 3))
    other = make_custom("Independent actor", actor_entry(origin, "Second")["target"], (-5, 4, 2))
    entry = set_actor_source(origin, "First", source)
    set_actor_source(origin, "Second", other)
    original, target = entry["original"], entry["target"]
    control = new_object("Separate IK controller")
    control.location = (7.2, -3.9, 2.8)
    pole = new_object("Separate pole controller")
    pole.location = (7.8, -4.1, 3.7)
    constraint = source.pose.bones["DEF-Left_Arm"].constraints.new("IK")
    constraint.chain_count = 1
    constraint.target, constraint.pole_target = control, pole
    mesh = bpy.data.meshes.new("Original custom skin geometry")
    mesh.from_pydata([(0, 0, 0), (.1, 0, 0), (0, .1, 0)], [], [(0, 1, 2)])
    skin = new_object("Separate skinned mesh", mesh)
    skin.location = (8.2, -5.3, 3.1)
    skin.vertex_groups.new(name="DEF-Left_Arm").add([0, 1, 2], 1.0, "REPLACE")
    modifier = skin.modifiers.new("Existing deform binding", "ARMATURE")
    modifier.object = source
    attachment = new_object("Separate rigid arm attachment", mesh.copy())
    attachment.location = (7.4, -3.8, 2.6)
    attachment.rotation_euler = (.3, .1, -.6)
    attached_bone = source.pose.bones["DEF-Left_Arm"]
    child_of = attachment.constraints.new("CHILD_OF")
    child_of.target, child_of.subtarget = source, attached_bone.name
    bpy.context.view_layer.update()
    child_of.inverse_matrix = (source.matrix_world @ attached_bone.matrix).inverted()
    doubled = new_object("Bone-bound mesh parented to its rig", mesh.copy())
    doubled.parent = source
    doubled.location = (-.35, .18, .5)
    joint_link = doubled.constraints.new("CHILD_OF")
    joint_link.target, joint_link.subtarget = source, attached_bone.name
    head_link = source.pose.bones["DEF-Head"].constraints.new("CHILD_OF")
    head_link.target, head_link.owner_space, head_link.target_space = control, "WORLD", "WORLD"
    ground = new_object("Unrelated ground for a pose constraint", mesh.copy())
    ground.location.z = -100
    floor = source.pose.bones["DEF-Right_Arm"].constraints.new("FLOOR")
    floor.target = ground
    floor.floor_location = "FLOOR_Z"

    actions = {obj: key_motion(obj) for obj in (source, control)}
    channels = {obj: action_channels(obj) for obj in actions}
    moved = (source, skin, control, pole, attachment, doubled)
    scene.frame_set(12)
    animated_world = {obj: obj.matrix_world.copy() for obj in moved}
    animated_skin = world_skin_vertices(skin)
    scene.frame_set(0)
    initial_world = {obj: obj.matrix_world.copy() for obj in (*moved, ground, original, other)}
    set_actor_source(origin, "First", None)
    set_actor_source(origin, "First", source, entry["mapping"])
    second = actor_entry(origin, "Second")["target"]["parts"]
    shared = {b["id"]: entry["mapping"][a["id"]] for a, b in zip(target["parts"], second, strict=True)}
    set_actor_source(origin, "Second", source, shared)
    assert actor_entry(origin, "Second")["source"] == source
    bpy.context.view_layer.update()
    for obj, matrix in initial_world.items():
        near(obj.matrix_world, matrix)
    scene.frame_set(12)
    for obj, matrix in animated_world.items():
        near(obj.matrix_world, matrix)
    for actual, expected in zip(world_skin_vertices(skin), animated_skin, strict=True):
        near(actual, expected)
    for obj in actions:
        assert action_channels(obj) == channels[obj]
    assert bpy.types.Operator.bl_rna_get_subclass_py("RRB_OT_cinematic_actor_fit", None) is None
    assert all(not o.get("rrb_fit_source") for o in scene.objects)


blender_extension.register()
try:
    manual_placement()
    print("RRB_MANUAL_PLACEMENT_OK: IK, skin, shared sources, custom placement and Actions")
finally:
    blender_extension.unregister()
