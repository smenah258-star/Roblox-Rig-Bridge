"""Exercise the actual mapping dialog state, player alias and camera after reload."""
from pathlib import Path
import sys
import tempfile

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import blender_extension as bridge
from blender_extension import addon, cinematic_camera as camera, cinematic_scene as scene, cinematic_ui as ui
from blender_extension.cinematic_protocol import validate_cinematic_animation
from blender_extension.player_placeholder import player_placeholder_payload
from blender_extension.rig_import import import_rig
from cinematic_samples import valid_scene
from sample_payloads import IDENTITY


def target_rig():
    rig = player_placeholder_payload()
    head = next(part for part in rig["parts"] if part["name"] == "Head")
    for index, x in enumerate((-.2, .2), 1):
        identifier = f"accessory-{index}"
        rig["parts"].append({**head, "id": identifier, "name": str(index),
                            "cframe": [x, 4.5, -.5, *IDENTITY[3:]]})
        rig["motors"].append({"id": f"motor-{index}", "name": "Joint",
                              "part0_id": head["id"], "part1_id": identifier,
                              "c0": [x, 0, -.5, *IDENTITY[3:]], "c1": IDENTITY.copy()})
    return rig


def assert_skipped(bundle):
    validate_cinematic_animation(bundle).require_valid()
    assert [(a["id"], a["role"]) for a in bundle["actors"]] == [
        ("standIn", "PLAYER_PLACEHOLDER"), ("npc", "ACTOR")]
    track = bundle["actors"][1]
    assert len(track["part_bindings"]) == 7
    for key in track["animation"]["keyframes"]:
        assert len(key["poses"]) == 6
        assert not skipped.intersection(p["part_id"] for p in key["poses"])
    samples = bundle["cameras"][0]["keyframes"]
    assert all(key.get("player_actor_id") == "standIn" for key in samples)
    assert samples[0]["cframe"] != samples[-1]["cframe"]
    assert abs(samples[0]["field_of_view"] - 51) < .001 and abs(samples[-1]["field_of_view"] - 68) < .001
    return samples


addon.DEFAULT_PORT = 0
bridge.register()
try:
    payload = valid_scene()
    payload["actors"] = [
        {"id": identifier, "name": name, "role": "ACTOR", "rig_type": "MOTOR6D", "rig": rig}
        for identifier, name, rig in (("standIn", "StandIn", player_placeholder_payload()), ("npc", "NPC", target_rig()))
    ]
    payload["frame_end"], payload["duration"] = 6, .2
    origin = scene.import_cinematic_scene(payload)
    current = bpy.context.scene
    settings = current.rrb_cinematic_settings
    player, source = import_rig(player_placeholder_payload()), import_rig(player_placeholder_payload())
    settings.player_rig = player
    ui._use_player(bpy.context, origin)
    standIn = scene.set_actor_source(origin, "standIn", player)
    assert scene.player_stand_in(scene.actor_entries(origin)) == (player["rrb_scene_object_id"], "standIn")
    settings.actor_edit_id, settings.actor_source = "npc", source
    ui._fill_actor_mapping(settings, bpy.context)
    skipped = {"accessory-1", "accessory-2"}
    assert {item.part_id for item in settings.actor_bones if not item.bone} == skipped
    for item in settings.actor_bones:
        item.ignore = item.part_id in skipped
    assert bpy.ops.rrb.cinematic_actor_source(actor_id="npc") == {"FINISHED"}
    npc = scene.actor_entry(origin, "npc")
    assert npc["ignored"] == skipped and len(npc["target"]["parts"]) == 9
    for invalid in ([], ["unknown"], [npc["target"]["root_part_id"]]):
        try:
            scene.set_actor_source(origin, "npc", source, ignored=invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("Accepted missing mapping or invalid skip list")
        assert scene.actor_entry(origin, "npc")["ignored"] == skipped
    cam = scene.role_objects(origin, "CAMERA")[0]
    current.frame_set(0)
    camera.set_style(origin, cam, "FIRST_PERSON", keyframe=True, entry=standIn)
    for frame, angle in ((0, 51), (6, 68)):
        current.frame_set(frame)
        cam.rrb_cinematic_first_person_offset[0] = frame * .15
        cam.keyframe_insert("rrb_cinematic_first_person_offset")
        camera.set_fov(cam, angle, current)
        camera.key_fov(cam)
    samples = assert_skipped(scene.export_cinematic_animation(origin))
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "test.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        origin = scene.scene_origin()
        npc = scene.actor_entry(origin, "npc")
        assert npc["ignored"] == skipped
        settings = bpy.context.scene.rrb_cinematic_settings
        settings.actor_edit_id, settings.actor_source = "npc", npc["source"]
        ui._fill_actor_mapping(settings, bpy.context)
        assert {row.part_id for row in settings.actor_bones if row.ignore} == skipped
        cam = scene.role_objects(origin, "CAMERA")[0]
        constraint = cam.constraints[camera.PREFIX + "FIRST_PERSONTransform"]
        constraint.driver_remove("influence")
        constraint.influence = 0
        constraint.target.driver_remove("location", 0)
        after = assert_skipped(scene.export_cinematic_animation(origin))
        for saved, actual in zip(samples, after):
            assert max(abs(a-b) for a, b in zip(saved["cframe"], actual["cframe"])) < .0001
        # An ignored internal joint stays in the pose hierarchy, without a keyed pose.
        head = next(p["id"] for p in npc["target"]["parts"] if p["name"] == "Head")
        scene.set_actor_source(origin, "npc", None, ignored=[head])
        track = scene.export_cinematic_animation(origin)["actors"][1]
        assert len(track["part_bindings"]) == 9
        assert all(b["parent_id"] == head for b in track["part_bindings"] if b["id"] in skipped)
        for key in track["animation"]["keyframes"]:
            keyed = {pose["part_id"] for pose in key["poses"]}
            assert head not in keyed and skipped.issubset(keyed)
        # Unrelated actors can still use the same animation without being deduplicated.
        scene.set_actor_source(origin, "npc", scene.actor_entry(origin, "standIn")["source"], ignored=skipped)
        assert not scene.player_stand_in(scene.actor_entries(origin))
    print("RRB_SKIPPED_BONES_OK: persistent mapping, structural parents, player, FOV and camera repair")
finally:
    bridge.unregister()
