"""Real marker operations, timeline isolation, .blend persistence and transport."""
from pathlib import Path
import json
import sys
import tempfile

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension.cinematic_scene import import_cinematic_scene, export_cinematic_animation, scene_origin
from blender_extension.cinematic_events import collect, rows
from blender_extension.bridge_server import BridgeState


blender_extension.register()
try:
    scene = bpy.context.scene
    source = valid_scene()
    origin = import_cinematic_scene(source, stud_scale=1.0)
    scene.frame_start, scene.frame_end = 17, 97
    scene.render.fps, scene.render.fps_base = 30, 1.001
    scene.timeline_markers.new("Shot note", frame=18)
    plain = export_cinematic_animation(origin, sample_step=8)
    assert plain["scene_version"] == 2 and "events" not in plain

    def op(**kwargs):
        assert bpy.ops.rrb.timeline_event(**kwargs) == {"FINISHED"}

    for name, frame, channel in [("Grab", 17, "S"), ("Grab", 27, "S"), ("Искры", 27, "V"),
                                  ("Flash", 97, "C"), ("Temp", 31, "S")]:
        op(event_name=name, frame=frame, channel=channel)
    temp = rows(scene, origin)[3][0]
    op(command="DELETE", marker=temp.name)
    second = rows(scene, origin)[1][0]
    op(command="EDIT", marker=second.name, frame=26, channel="S", event_name="Hit")
    second.frame = 27
    op(command="JUMP", marker=second.name)
    assert scene.frame_current == 27
    assert not collect(scene, {"rrb_scene_id": "unrelated"})
    before = collect(scene, origin)
    assert [(e["name"], e["frame"]) for e in before] == [("Grab",17), ("Hit",27), ("Искры",27), ("Flash",97)]
    second.frame = 98
    try:
        collect(scene, origin)
        raise AssertionError("Out-of-range marker accepted")
    except ValueError as exc:
        assert "98" in str(exc)
    second.frame = 27
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "events.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
    scene, origin = bpy.context.scene, scene_origin()
    payload = export_cinematic_animation(origin, sample_step=8)
    assert payload["scene_version"] == 3 and payload["events"] == before
    assert [e["channel"] for e in before] == ["SERVER","SERVER","VISUAL","CAMERA"]
    assert abs(payload["fps"] - 30/scene.render.fps_base) < 1e-8
    assert abs(payload["duration"] - 80/payload["fps"]) < 1e-8
    assert not any(k["frame"]==27 for k in payload["actors"][0]["root_motion"]["keyframes"])
    state = BridgeState()
    state.publish_cinematic(payload)
    assert json.loads(state.cinematic_bytes(payload["scene_id"])) == payload
    (ROOT/"artifacts").mkdir(exist_ok=True)
    (ROOT/"artifacts/cinematic_events_roundtrip.json").write_bytes(state.cinematic_bytes())
    # A duplicate in Studio gets a distinct ID and restores its own events.
    source.update({key: payload[key] for key in ("events", "scene_version", "fps", "duration", "frame_start", "frame_end")})
    source.update(scene_id="studio-copy", name="Studio copy")
    second_origin = import_cinematic_scene(source, stud_scale=1.0)
    assert collect(scene, second_origin) == before
    rows(scene, second_origin)[0][0].frame += 1
    assert collect(scene, origin) == before
    print("RRB_EVENTS_OK: Blender markers, scoped names, drag/edit/delete, saved file, sparse FPS Base, packet")
finally:
    blender_extension.unregister()
