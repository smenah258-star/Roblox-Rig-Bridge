"""Exercise Blender's native audio decoder and ID marker scheduling offline."""
from pathlib import Path
import sys, json, wave, tempfile, zipfile
import bpy, aud

root = Path(__file__).resolve().parents[1]
package = root
if "--rrb-zip" in sys.argv:
    package = Path(tempfile.mkdtemp(prefix="rrb-audition-test-"))
    with zipfile.ZipFile(sys.argv[sys.argv.index("--rrb-zip") + 1]) as z:
        z.extractall(package / "blender_extension")
sys.path[:0] = [str(package), str(root/"tests")]
import blender_extension
from blender_extension import addon, cinematic_sounds as cues, cinematic_audio_preview as audio
from blender_extension.cinematic_scene import import_cinematic_scene, export_cinematic_animation
from cinematic_samples import valid_scene

bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start = lambda *args: None
blender_extension.register()
scene = bpy.context.scene
origin = import_cinematic_scene(valid_scene())
scene.frame_set(0)
folder=root/"artifacts"/"sandbox"
folder.mkdir(parents=True, exist_ok=True)
wm=bpy.context.window_manager
wm.rrb_effect_folder=str(folder)
with wave.open(str(folder/"512.wav"), 'wb') as out:
    out.setparams((1, 2, 24000, 0, 'NONE', ''))
    out.writeframes(b'\0\0' * 24000)
cues.add(scene, origin, "Effect", "512", 4, volume=.35, offset=.25, length=12)
cues.add(scene, origin, "Missing", "513", 5)
cues.add(scene, origin, "Trimmed", "512", 21, offset=1.1)
before = cues.collect(scene, origin)


class Recorder:
    def __init__(self):
        self.calls=[]
    def play(self, sound):
        handle=type("Handle", (), {"alive":True, "stop":lambda self:setattr(self,"alive",False)})()
        self.calls.append((len(sound.data())/sound.specs[0],handle))
        return handle


sink=Recorder()
preview=audio.Preview(scene,origin,sink,aud.Sound,folder)
assert len(preview.items)==2 and len(preview.remote)==1
from blender_extension.bridge_server import BridgeState
bridge=addon._ensure_state()
assert isinstance(bridge,BridgeState) and audio._state_provider() is bridge
assert preview.remote[0]["asset_id"]=="rbxassetid://513"
preview.update(3)
assert not sink.calls
preview.update(4)
assert len(sink.calls)==1
response=bridge.audition(origin["rrb_scene_id"],None)
assert response["playing"] and len(response["clip"]["sounds"])==1
assert response["clip"]["sounds"][0]["asset_id"].endswith("513")
assert bridge.audition("different",None)["playing"] is False
assert "clip" not in bridge.audition(origin["rrb_scene_id"],response["session"])
duration, handle=sink.calls[0]
assert abs(duration-.4)<1e-4 and abs(handle.volume-.35)<1e-5
preview.update(5)
preview.update(7)  # A dropped frame must not restart an effect.
assert len(sink.calls)==1
preview.update(11)
assert not handle.alive and abs(sink.calls[1][0]-5/30)<1e-4
preview.update(17)
preview.update(21)
assert len(sink.calls)==2 and not sink.calls[-1][1].alive
preview.update(4)
scene.use_audio=False
preview.update(5)
assert len(sink.calls)==3 and not sink.calls[-1][1].alive
assert not bridge.audition(origin["rrb_scene_id"],None)["playing"]
scene.use_audio=True
# Crossing the end of a short local file should loop until the marker ends.
loop=audio.Preview(scene,origin,Recorder(),aud.Sound,folder)
loop.items[0][0].update(speed=2.,looped=True,offset=.9)
loop.update(4)
assert len(loop.device.calls)==1
loop.update(16)
assert not loop.device.calls[0][1].alive
loop.stop()
scene.frame_set(4)
audio.start(scene)
assert audio._preview and len(audio._preview.active)==1
audio.stop()
assert not audio._preview
assert before==cues.collect(scene,origin)
wm.rrb_effect_key="ephemeral-test"
assert "rrb_effect_key" not in wm.keys()
bundle=export_cinematic_animation(origin)
assert before==bundle["sounds"] and "ephemeral-test" not in json.dumps(bundle) and "512.wav" not in json.dumps(bundle)
assert not scene.sequence_editor or not list(cues._strips(scene.sequence_editor))
audio._before_load()
assert wm.rrb_effect_key == ""
blender_extension.unregister()
assert not audio._key and not hasattr(wm,"rrb_effect_key")
assert all(callback not in handlers for handlers,callback in audio._handlers())
print("RRB_EFFECT_AUDIO_OK: offline ID match, Audaspace, seek, mute, loop, no duplicates, export isolation")
