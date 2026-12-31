"""Exercise native Blender strips, markers, scoped audio export and reload."""
from pathlib import Path
import sys, json, tempfile, wave, zipfile
import bpy

root = Path(__file__).resolve().parents[1]
package = root
if "--rrb-zip" in sys.argv:
    package = Path(tempfile.mkdtemp(prefix="rrb-sound-test-"))
    with zipfile.ZipFile(sys.argv[sys.argv.index("--rrb-zip") + 1]) as z:
        z.extractall(package / "blender_extension")
sys.path[:0] = [str(package), str(root/"tests")]
import blender_extension
from blender_extension import addon, cinematic_sounds as audio, cinematic_events
from blender_extension.cinematic_scene import scene_origin, import_cinematic_scene, export_cinematic_animation
from cinematic_samples import valid_scene

bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start = lambda *args: None
blender_extension.register()
scene = bpy.context.scene
scene.rrb_settings.workflow = 'CINEMATIC'
payload = valid_scene()
payload.update(frame_start=10, frame_end=100, duration=3)
origin = import_cinematic_scene(payload, stud_scale=.28)
scene.frame_set(10)
assert "SOUND" in bpy.types.UILayout.bl_rna.functions["operator"].parameters["icon"].enum_items.keys()
path = root/"artifacts"/"sandbox"/"test_private_audio.wav"
path.parent.mkdir(parents=True, exist_ok=True)
with wave.open(str(path), 'wb') as file:
    file.setparams((1, 2, 24000, 0, 'NONE', ''))
    file.writeframes(b'\0\0' * 24000)
op = bpy.ops.rrb.timeline_sound
assert op(command='ADD', title="Step", asset="101", frame=18, local_file=str(path)) == {'FINISHED'}
assert op(command='ADD', title="Hit", asset="rbxassetid://202", channel='CAMERA',
          frame=17, offset=.25, length=16, volume=.68) == {'FINISHED'}
hit, step = audio.rows(scene, origin)
assert step["_strip"].type == "SOUND"
assert hit["end_frame"] == 33 and hit["channel"] == 'CAMERA'
assert audio.collect(scene, {"rrb_scene_id": "other"}) == []
lane = next(area for area in bpy.context.screen.areas if area.type == "DOPESHEET_EDITOR").spaces.active
lane.mode = "DOPESHEET"
lane.show_markers = False
unrelated = scene.timeline_markers.new("Keep", frame=10)
unrelated.select = True
assert op(command="JUMP", key=step["_key"]) == {"FINISHED"}
assert scene.sequence_editor.active_strip == step["_strip"] and step["_strip"].select
assert op(command="JUMP", key=hit["_key"]) == {"FINISHED"}
assert scene.frame_current == 17 and lane.show_markers and hit["_marker"].select and not unrelated.select
scene.timeline_markers.remove(unrelated)
hit["_marker"].frame += 2
strip = step["_strip"]
editor = scene.sequence_editor
if hasattr(strip, "left_handle"):
    strip.left_handle = 24
    strip.right_handle = 44
else:
    strip.frame_final_start = 24
    strip.frame_final_end = 44
first, second = audio.collect(scene, origin)
assert first["frame"] == 19 and first["end_frame"] == 35
assert (second["frame"],second["end_frame"],second["offset"]) == (24,44,.2), second
strip.mute = True
assert audio.collect(scene, origin) == [first]
strip.mute = False
editor.channels[strip.channel].mute = True
assert audio.collect(scene, origin) == [first]
editor.channels[strip.channel].mute = False
assert op(command='EDIT', key=hit["_key"], title="Punch", frame=30, offset=.33, length=8,
          volume=.65, channel="CAMERA", asset="303") == {'FINISHED'}
assert op(command='JUMP', key=step["_key"]) == {'FINISHED'} and scene.frame_current == 24
extra = audio._strips(editor).new_sound("User", str(path), 4, 50)
audio.activate(scene, "other")
assert strip.mute and not extra.mute
audio.activate(scene, origin["rrb_scene_id"])
assert not strip.mute
strip.mute = True
audio.activate(scene, "other")
audio.activate(scene, origin["rrb_scene_id"])
assert strip.mute
strip.mute = False
assert len(audio.collect(scene, origin)) == 2
audio.add(scene, origin, "User", "200", 50, existing=extra)
assert len(audio.collect(scene, origin)) == 3
audio.remove(scene, origin, audio.rows(scene, origin)[-1])
assert extra.name == "User" and not extra.get("rrb_audio_asset")
scene.frame_set(50)
assert op(command="EXAMPLE") == {"FINISHED"}
data = export_cinematic_animation(origin)
assert data["scene_version"] == 2 and len(data["sounds"]) == 3 and "events" not in data
assert data["sounds"][2]["asset_id"] == audio.EXAMPLE
assert data["sounds"][1]["asset_id"] == "rbxassetid://303"
assert "test_private_audio" not in json.dumps(data) and "sandbox" not in json.dumps(data)
print("Native sound trim, offsets, mute, local files, ID-only cues and privacy OK")
event = cinematic_events.marker_name(origin, "Hit", "S", 1)
scene.timeline_markers.new(event, frame=30)
data = export_cinematic_animation(origin)
assert data["scene_version"] == 3 and data["events"][0]["name"] == "Hit"
(root/"artifacts"/"cinematic_sounds_roundtrip.json").write_text(json.dumps(data),encoding="utf8")
saved = root / "artifacts" / "sandbox" / "test_audio.blend"
bpy.context.preferences.filepaths.file_preview_type = 'NONE'
bpy.ops.wm.save_as_mainfile(filepath=str(saved),check_existing=False)
bpy.ops.wm.open_mainfile(filepath=str(saved))
scene, origin = bpy.context.scene, scene_origin()
assert audio.collect(scene, origin) == data["sounds"]
assert op(command="DELETE",key=audio.rows(scene,origin)[0]["_key"]) == {'FINISHED'}
assert len(audio.collect(scene,origin)) == 2
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
payload.update(sounds=data["sounds"], events=data["events"], scene_version=3)
origin = import_cinematic_scene(payload, stud_scale=.28)
assert not scene.sequence_editor or not len(audio._strips(scene.sequence_editor))
assert audio.collect(scene, origin) == data["sounds"]
assert export_cinematic_animation(origin)["sounds"] == data["sounds"]
blender_extension.unregister()
print("RRB_SOUNDS_OK: events, save/reload, remove, reimport, ID-only restoration")
