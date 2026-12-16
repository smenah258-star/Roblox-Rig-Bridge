"""NPC hand-offs, free motion, and durable attachments after changing sources."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from blender_extension import cinematic_props as props
from blender_extension.cinematic_protocol import local_cframe, placed_cframe
from blender_extension.cinematic_scene import (
    actor_entry, export_cinematic_animation, import_cinematic_scene,
    role_objects, set_actor_source,
)
from cinematic_samples import valid_scene


def world(obj):
    bpy.context.view_layer.update()
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()


def close(first, second):
    assert max(abs(a - b) for left, right in zip(first, second)
               for a, b in zip(left, right)) < 0.003, (first, second)


def control_keys(control):
    return tuple((curve.data_path, curve.array_index, tuple(tuple(key.co) for key in curve.keyframe_points))
                 for curve in props._curves(control))


def grip(scene, prop, frame):
    scene.frame_set(frame)
    control = props.animation_control(prop)
    props.validate(prop)
    return control


blender_extension.register()
bpy.context.scene.rrb_settings.language = "RU"
try:
    data = valid_scene()
    data["scene_id"] = "npc-prop-handoffs"
    first, second = data["actors"]
    first["id"], first["name"], first["role"] = "npc-a", "Actor A", "ACTOR"
    second["id"], second["name"] = "npc-b", "Actor B"
    origin = import_cinematic_scene(data, stud_scale=0.5)
    scene = bpy.context.scene
    prop = role_objects(origin, "PROP")[0]
    scene.rrb_cinematic_settings.attachment_prop = prop
    actor_a = actor_entry(origin, "npc-a")
    actor_b = actor_entry(origin, "npc-b")
    part_a = actor_a["rig"]["motors"][0]["part1_id"]
    part_b = actor_b["rig"]["motors"][0]["part1_id"]

    scene.frame_set(0)
    props.key_position(prop)
    scene.frame_set(7)
    props.set_offset(origin, prop, position=(1.4, -0.3, 0.2))
    free_start = world(prop)
    assert props.binding_actor_id(prop) is None

    scene.frame_set(8)
    before = world(prop)
    prop.rrb_prop_target = "npc-a"
    prop.rrb_prop_bone = actor_a["rig"]["bone_name_by_part"][part_a]
    assert bpy.ops.rrb.prop_attachment(action="ATTACH") == {"FINISHED"}
    close(world(prop), before)
    scene.frame_set(15)
    control_a = grip(scene, prop, 15)
    first_curve_keys = control_keys(control_a)
    assert props.binding_actor_id(prop) == "npc-a"
    first_grip_pose = world(prop)

    scene.frame_set(16)
    before = world(prop)
    prop.rrb_prop_target = "npc-b"
    prop.rrb_prop_bone = actor_b["rig"]["bone_name_by_part"][part_b]
    assert bpy.ops.rrb.prop_attachment(action="ATTACH") == {"FINISHED"}
    close(world(prop), before)
    control_b = grip(scene, prop, 22)
    assert props.binding_actor_id(prop) == "npc-b"
    props.set_offset(origin, prop, rotation=(.25, .1, -.2), position=(.4, -.1, -.2))
    second_curve_keys = control_keys(control_b)
    grip(scene, prop, 15)
    close(world(prop), first_grip_pose)

    scene.frame_set(24)
    before = world(prop)
    props.release(prop)
    close(world(prop), before)
    props.set_offset(origin, prop, position=(4, 2, 1))
    released_pose = world(prop)
    assert props.binding_actor_id(prop) is None

    for entry, part, control in ((actor_a, part_a, control_a), (actor_b, part_b, control_b)):
        original = entry["original"]
        replacement = bpy.data.objects.new(entry["name"] + " Custom", original.data.copy())
        scene.collection.objects.link(replacement)
        replacement.matrix_world = Matrix.Translation((.5, .4, .3)) @ world(original)
        mapping = dict(entry["rig"]["bone_name_by_part"])
        replacement.data.bones[mapping[part]].name = "DEF_prop_grip"
        mapping[part] = "DEF_prop_grip"
        updated = set_actor_source(origin, entry["id"], replacement, mapping)
        assert updated["source"] == replacement and updated["foreign"]
        assert control[props.ACTOR_ID] == entry["id"] and control[props.PART_ID] == part
        assert control["rrb_prop_actor"] == replacement and control["rrb_prop_bone"] == "DEF_prop_grip"
        if entry["id"] == "npc-b":
            assert prop.rrb_prop_bone == "DEF_prop_grip"
        bpy.data.objects.remove(original, do_unlink=True)

    assert first_curve_keys == control_keys(control_a)
    assert second_curve_keys == control_keys(control_b)
    assert grip(scene, prop, 15) == control_a and props.binding_actor_id(prop) == "npc-a"
    close(world(prop), world(control_a))
    assert grip(scene, prop, 22) == control_b and props.binding_actor_id(prop) == "npc-b"
    close(world(prop), world(control_b))
    scene.frame_set(7)
    close(world(prop), free_start)
    scene.frame_set(24)
    close(world(prop), released_pose)

    with tempfile.TemporaryDirectory(prefix="rrb-npc-prop-") as directory:
        path = str(Path(directory) / "npc-prop.blend")
        origin_name, prop_name = origin.name, prop.name
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
        scene = bpy.context.scene
        origin, prop = scene.objects[origin_name], scene.objects[prop_name]
        assert all(actor_entry(origin, identifier)["original"] is None for identifier in ("npc-a", "npc-b"))
        for frame, identifier in ((0, None), (8, "npc-a"), (16, "npc-b"), (24, None)):
            grip(scene, prop, frame)
            assert props.binding_actor_id(prop) == identifier
        payload = export_cinematic_animation(origin, sample_step=11)
        assert "player_start" not in payload
        assert {actor["id"] for actor in payload["actors"]} == {"npc-a", "npc-b"}
        frames = {key["frame"] for key in payload["animated_props"][0]["keyframes"]}
        assert {7, 8, 15, 16, 23, 24} <= frames

    data = valid_scene()
    data["scene_id"] = "mixed-player-npc-hand-offs"
    origin = import_cinematic_scene(data, stud_scale=0.5)
    scene = bpy.context.scene
    prop = role_objects(origin, "PROP")[0]
    for pick_frame, drop_frame, actor_id in ((4, 8, "player"), (13, 19, "actorB")):
        scene.frame_set(pick_frame)
        entry = actor_entry(origin, actor_id)
        part = entry["rig"]["motors"][0]["part1_id"]
        props.attach(origin, prop, entry, entry["rig"]["bone_name_by_part"][part])
        scene.frame_set(drop_frame)
        props.release(prop)
    for frame, actor_id in ((0, None), (4, "player"), (8, "player"), (13, "actorB"), (19, "actorB")):
        scene.frame_set(frame)
        assert props.placement_actor_id(prop) == actor_id
    raw = export_cinematic_animation(origin)
    marker = bpy.data.objects.new("ExternalPlayerStart", None)
    scene.collection.objects.link(marker)
    marker.parent = origin
    marker.matrix_basis = Matrix.Translation((.5, 1.2, .9)) @ Matrix.Rotation(.3, 4, "Z")
    origin["rrb_player_start_object"] = marker.name
    placed = export_cinematic_animation(origin)
    initial = next(actor for actor in raw["actors"] if actor["id"] == "player")["root_motion"]["keyframes"][0]["cframe"]
    destination = placed["player_start"]["cframe"]
    for before, after in zip(raw["animated_props"][0]["keyframes"], placed["animated_props"][0]["keyframes"]):
        expected = before["cframe"]
        if 4 <= before["frame"] < 13:
            expected = placed_cframe(destination, local_cframe(initial, expected))
        assert max(abs(a - b) for a, b in zip(expected, after["cframe"])) < 1e-5

    # Three objects, including a skeletal item, can occupy the same bone at once.
    data = valid_scene()
    data["scene_id"] = "same-bone-multiple-props"
    data["actors"][0]["role"] = "ACTOR"
    data["actors"][1]["role"] = "ANIMATED_PROP"
    second_prop = deepcopy(data["animated_props"][0])
    second_prop["id"], second_prop["name"] = "second-grip", "Another prop"
    second_prop["local_transform"][0] += 3
    second_prop["nodes"][0]["id"] = "second-grip-mesh"
    second_prop["nodes"][0]["local_transform"][0] += 3
    data["animated_props"].append(second_prop)
    origin = import_cinematic_scene(data, stud_scale=.6)
    holder = actor_entry(origin, "player")
    part = holder["rig"]["motors"][0]["part1_id"]
    bone_name = holder["rig"]["bone_name_by_part"][part]
    items = [*role_objects(origin, "PROP"), actor_entry(origin, "actorB")["original"]]
    scene.frame_set(3)
    initial = {item: world(item) for item in items}
    controls = []
    for item in items:
        props.attach(origin, item, holder, bone_name)
        close(world(item), initial[item])
        controls.append(props.animation_control(item))
    assert len(set(controls)) == len(items)
    assert len({control["rrb_binding_owner"] for control in controls}) == len(items)
    assert all(control[props.PART_ID] == part for control in controls)
    scene.frame_set(10)
    props.set_offset(origin, items[0], position=(.5, -.5, .35))
    scene.frame_set(15)
    props.release(items[0])
    holder["source"].pose.bones[bone_name].rotation_mode = "XYZ"
    holder["source"].pose.bones[bone_name].rotation_euler.z = .4
    holder["source"].pose.bones[bone_name].keyframe_insert("rotation_euler", frame=18)
    scene.frame_set(18)
    assert props.binding_actor_id(items[0]) is None
    for item, control in zip(items[1:], controls[1:], strict=True):
        assert grip(scene, item, 18) == control and props.binding_actor_id(item) == "player"
        close(world(item), world(control))
    duplicated = items[1].copy()
    scene.collection.objects.link(duplicated)
    before = set(scene.objects)
    try:
        props.remove_binding(duplicated)
    except ValueError as exc:
        assert "отдельный ID" in str(exc)
    else:
        raise AssertionError("A copied ID removed the original prop controllers")
    assert set(scene.objects) == before and grip(scene, items[2], 18) == controls[2]
    bpy.data.objects.remove(duplicated, do_unlink=True)
    combined = export_cinematic_animation(origin, sample_step=8)
    assert {track["id"] for track in combined["animated_props"]} == {"testProp", "second-grip"}
    assert any(track["role"] == "ANIMATED_PROP" for track in combined["actors"])
    assert {2, 3, 14, 15} <= {key["frame"] for key in next(track for track in combined["animated_props"] if track["id"] == "testProp")["keyframes"]}

    print("RRB_NPC_PROP_PARTICIPANTS_OK: hand-offs, durable IDs, simultaneous attachments and independent release")
finally:
    blender_extension.unregister()
