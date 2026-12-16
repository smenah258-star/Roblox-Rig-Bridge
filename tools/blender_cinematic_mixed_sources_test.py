"""Native round-trip of two independently authored NPC armatures."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import blender_extension
from blender_extension import cinematic_camera as cameras, cinematic_props as props
from blender_extension import cinematic_retarget as retarget
from blender_extension.cinematic_scene import (
    actor_entry, actor_parts_at_frame, export_cinematic_animation, import_cinematic_scene,
    role_objects, scene_origin, set_actor_source, validate_blender_scene,
)
from blender_extension.matrix_codec import roblox_to_blender_matrix
from blender_extension.player_placeholder import player_placeholder_payload
from cinematic_samples import valid_scene
from sample_payloads import IDENTITY


def r15():
    rig = player_placeholder_payload()
    rig["name"], rig["parts"], rig["motors"] = "R15 Actor", [], []
    layout = [("HumanoidRootPart", None, (0, 3, 0)),
              ("LowerTorso", "HumanoidRootPart", (0, 3, 0)),
              ("UpperTorso", "LowerTorso", (0, 4, 0)),
              ("Head", "UpperTorso", (0, 5.2, 0))]
    for side, sign in (("Left", -1), ("Right", 1)):
        for limbs, parent, locations in (
            (("UpperArm", "LowerArm", "Hand"), "UpperTorso",
             ((1.3 * sign, 4.3, 0), (2.1 * sign, 4.1, 0), (2.9 * sign, 4, 0))),
            (("UpperLeg", "LowerLeg", "Foot"), "LowerTorso",
             ((.55 * sign, 2.5, 0), (.55 * sign, 1.3, 0), (.55 * sign, .3, -.15))),
        ):
            for limb, position in zip(limbs, locations):
                layout.append((side + limb, parent, position))
                parent = side + limb
    positions = {name: Vector(position) for name, _, position in layout}
    for index, (name, parent, position) in enumerate(layout):
        rig["parts"].append({"id": name, "name": name, "class_name": "Part", "size": [.7, .8, .65],
                             "cframe": [position[0] + 7, position[1], position[2], *IDENTITY[3:]]})
        if parent:
            pivot = positions[name] - positions[parent]
            rig["motors"].append({"id": f"joint-{index}", "name": name + "Joint", "part0_id": parent,
                                  "part1_id": name, "c0": [*pivot, *IDENTITY[3:]], "c1": deepcopy(IDENTITY)})
    rig["root_part_id"] = "HumanoidRootPart"
    return rig


def author_rig(name, target, driven_part, stage_x, amount):
    scene = bpy.context.scene
    armature = bpy.data.armatures.new(name)
    actor = bpy.data.objects.new(name, armature)
    scene.collection.objects.link(actor)
    actor.location.x = stage_x
    actor.scale = (.8, .8, .8)
    bpy.context.view_layer.objects.active = actor
    actor.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = {}
    for part in target["parts"]:
        name = "DEF-" + part["name"].replace(" ", "_")
        bone = armature.edit_bones.new(name)
        bone.head = Matrix(roblox_to_blender_matrix(part["cframe"], 1)).translation
        bone.tail = bone.head + Vector((0, .08, .38))
        bones[part["id"]] = bone
    for motor in target["motors"]:
        bones[motor["part1_id"]].parent = bones[motor["part0_id"]]
    drive_bone = next(bones[part["id"]].name for part in target["parts"] if part["name"] == driven_part)
    bpy.ops.object.mode_set(mode="OBJECT")
    control = bpy.data.objects.new(actor.name + "_ConstraintControl", None)
    scene.collection.objects.link(control)
    constraint = actor.pose.bones[drive_bone].constraints.new("COPY_ROTATION")
    constraint.target = control
    for frame, angle in ((0, 0), (7, amount)):
        control.rotation_euler.z = angle
        control.keyframe_insert("rotation_euler", frame=frame)
        actor.location.z = .1 * frame * amount
        actor.keyframe_insert("location", frame=frame)
    scene.frame_set(0)
    return actor, control


blender_extension.register()
bpy.context.scene.rrb_settings.language = "RU"
try:
    payload = valid_scene()
    r6 = player_placeholder_payload()
    r6["name"] = "R6 Actor"
    payload["actors"] = [
        {"id": "actor-r6", "name": "R6 Actor", "role": "ACTOR", "rig_type": "MOTOR6D", "rig": r6},
        {"id": "actor-r15", "name": "R15 Actor", "role": "ACTOR", "rig_type": "MOTOR6D", "rig": r15()},
    ]
    payload["frame_end"], payload["duration"] = 7, 7 / payload["fps"]
    origin = import_cinematic_scene(payload)
    first_id, second_id = "actor-r6", "actor-r15"
    first, second = actor_entry(origin, first_id), actor_entry(origin, second_id)
    assert (first["rig_type"], second["rig_type"]) == ("R6", "R15")
    camera = role_objects(origin, "CAMERA")[0]
    prop = role_objects(origin, "PROP")[0]
    cameras.set_style(origin, camera, "FIRST_PERSON", keyframe=True, entry=first)
    props.attach(origin, prop, second, "RightUpperArm", whole_scene=True)
    source_a, control_a = author_rig("CustomA", first["target"], "Head", -2, .65)
    source_b, control_b = author_rig("CustomB", second["target"], "RightUpperArm", 4, -.48)
    try:
        set_actor_source(origin, first_id, source_a, {})
        raise AssertionError("Incomplete mapping accepted")
    except ValueError as exc:
        assert "Укажите кости" in str(exc)
    for identifier, source in ((first_id, source_a), (second_id, source_b)):
        entry = set_actor_source(origin, identifier, source)
        assert entry["source"] == source and entry["custom"] and not entry["error"]
        assert source.parent is None and "rrb_cinematic_retarget" not in source
    assert cameras.target_entry(origin, camera)["source"] == source_a
    assert props.binding_actor_id(prop) == second_id
    assert props.animation_control(prop).get("rrb_prop_actor") == source_b
    assert (control_a.parent, control_b.parent) == (None, None)
    bpy.data.objects.remove(first["original"], do_unlink=True)
    source_a.name = "Renamed source"
    after = export_cinematic_animation(origin, sample_step=3)
    assert [actor["id"] for actor in after["actors"]] == [first_id, second_id]
    assert "player_start" not in after
    for entry, size in zip(after["actors"], (6, 15)):
        channel = entry["animation"]["keyframes"]
        assert entry["role"] == "ACTOR" and len(channel[0]["poses"]) == size
        assert channel[0]["poses"] != channel[-1]["poses"]
        roots = entry["root_motion"]["keyframes"]
        assert roots[0]["cframe"] != roots[-1]["cframe"]
    assert all("player_actor_id" not in key for key in after["cameras"][0]["keyframes"])
    assert after["cameras"][0]["keyframes"][0]["cframe"] != after["cameras"][0]["keyframes"][-1]["cframe"]
    assert after["animated_props"][0]["keyframes"][0]["cframe"] != after["animated_props"][0]["keyframes"][-1]["cframe"]
    assert len(actor_parts_at_frame(actor_entry(origin, first_id), 1.0)) == 7
    with tempfile.TemporaryDirectory(prefix="rrb-mixed-sources-") as folder:
        saved = str(Path(folder) / "mixed.blend")
        bpy.ops.wm.save_as_mainfile(filepath=saved)
        bpy.ops.wm.open_mainfile(filepath=saved, use_scripts=False)
        origin = scene_origin()
        assert actor_entry(origin, first_id)["source"].name == "Renamed source"
        assert actor_entry(origin, first_id)["original"] is None
        validate_blender_scene(origin).require_valid()
        loaded = export_cinematic_animation(origin, sample_step=3)
        for group in ("cameras", "animated_props"):
            assert loaded[group] == after[group]
        control = bpy.context.scene.objects["CustomA_ConstraintControl"]
        bpy.context.scene.frame_set(7)
        control.rotation_euler.z += .25
        control.keyframe_insert("rotation_euler", frame=7)
        edited = export_cinematic_animation(origin, sample_step=3)
        assert edited["actors"][0]["animation"]["keyframes"] != loaded["actors"][0]["animation"]["keyframes"]
        assert edited["actors"][1]["animation"]["keyframes"] == loaded["actors"][1]["animation"]["keyframes"]
        restored = set_actor_source(origin, first_id, None)
        assert restored["source"] == restored["original"] and not restored["custom"]
        assert bpy.context.scene.objects.get("Renamed source") is not None
        assert actor_entry(origin, second_id)["source"].name == "CustomB"
        validate_blender_scene(origin).require_valid()
    props_only = valid_scene()
    props_only["scene_id"], props_only["name"], props_only["actors"] = "free-camera-props", "Free Camera", []
    empty_actor_scene = import_cinematic_scene(props_only)
    independent = role_objects(empty_actor_scene, "PROP")[0]
    independent.keyframe_insert("location", frame=0)
    independent.location.x += 2
    independent.keyframe_insert("location", frame=30)
    free = export_cinematic_animation(empty_actor_scene, sample_step=5)
    assert not free["actors"] and "player_start" not in free
    assert all("player_actor_id" not in key for key in free["cameras"][0]["keyframes"])
    keys = free["animated_props"][0]["keyframes"]
    assert keys[0]["cframe"] != keys[-1]["cframe"]
    with (ROOT / "artifacts" / "cinematic_mixed_sources_roundtrip.json").open("w", encoding="utf-8") as file:
        json.dump(after, file, ensure_ascii=False)
    print("RRB_CINEMATIC_MIXED_SOURCES_OK: R6, R15, NPC camera and prop, disk persistence, removed reference, restore")
finally:
    blender_extension.unregister()
