"""Run with --background --factory-startup. Uses only synthetic scene data."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile

import bpy

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "tests")]
import blender_extension
from blender_extension import addon, cinematic_scene as shot, cinematic_vfx as fx, cinematic_update
from cinematic_samples import valid_scene

assert set(fx.LABELS.values()) == {"Enabled", "Rate", "Width0", "Width1", "Lifetime"}

bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start = lambda *_: None
blender_extension.register()
scene = bpy.context.scene
scene.rrb_settings.workflow = "CINEMATIC"
payload = valid_scene()
payload.update(frame_start=10, frame_end=40, duration=1)
transform = [3, 1, -4, 1, 0, 0, 0, 1, 0, 0, 0, 1]


def effect(kind, name, **values):
    return dict(kind=kind, id=name, name=name, enabled=False,
                source_path="Workspace.Car.Exhaust." + name, local_transform=transform, **values)


def by_id(group):
    return {entry["id"]: entry for entry in group}


def operators(obj, frame, command):
    scene.frame_set(frame)
    assert bpy.ops.rrb.animate_cinematic_object(object_name=obj.name) == {"FINISHED"}
    assert bpy.context.active_object == obj
    assert bpy.ops.rrb.cinematic_vfx(command=command) == {"FINISHED"}


def key(obj, field, frame, value):
    scene.frame_set(frame)
    obj["rrb_vfx_" + field] = value
    obj.keyframe_insert(data_path=fx._path(field), frame=frame)


def lamp(kind, uid, **kw):
    return dict(id=uid, name=uid, kind=kind, color=[1., .5, .1], range=12., brightness=3.,
                enabled=True, shadows=False, local_transform=transform, **kw)


payload["effects"] = [
    effect("ParticleEmitter", "Dust", rate=7., target_id="testProp", emit_count=25),
    effect("Beam", "Laser", width0=1., width1=2.),
    effect("Trail", "Streak", lifetime=.5, target_id="actorB", part_id="actorB-root")]
payload["lights"] = [
    lamp("SpotLight", "Headlight", mount="Attachment", angle=57., target_id="testProp"),
    lamp("PointLight", "Torch", mount="Bone", target_id="actorB", part_id="actorB-root"),
    lamp("SurfaceLight", "Screen", mount="Attachment", on_attachment=True, angle=60., width=1., height=1.)]
origin = shot.import_cinematic_scene(payload, stud_scale=.25)
scene.frame_set(10)
props = shot.role_objects(origin, "PROP")
effects = {item["rrb_scene_object_id"]: item for item in shot.role_objects(origin, "VFX")}
dust, laser, streak = [effects[name] for name in ("Dust", "Laser", "Streak")]
assert dust.parent == props[0] and streak.parent.get("rrb_binding_owner") == "Streak"
assert dust.get("rrb_vfx_source") == payload["effects"][0]["source_path"]
assert dust["rrb_vfx_count"] == 25
dust["rrb_vfx_count"] = 10
lights = shot.role_objects(origin, "LIGHT")
assert len(lights) == 3 and lights[-1].data.type == "SPOT"
for obj in lights:
    assert not any(obj.lock_location) and not any(obj.lock_rotation) and not obj.hide_select
    assert obj.location.length < 1e-5 and obj.rotation_euler.to_matrix().is_identity
    obj.keyframe_insert("location", frame=10)
    obj.keyframe_insert("rotation_euler", frame=10)
    obj.location.x += .5
    obj.rotation_euler.z += .8
    obj.keyframe_insert("location", frame=14)
    obj.keyframe_insert("rotation_euler", frame=14)
scene.frame_set(10)
props[0].keyframe_insert("location", frame=10)
props[0].location.x += .75
props[0].keyframe_insert("location", frame=14)
operators(dust, 10, "CHANNELS")
operators(dust, 12, "ON")
operators(dust, 13, "OFF")
operators(dust, 10, "BURST")
dust["rrb_vfx_count"] = 19
operators(dust, 18, "BURST")
marker = fx.bursts(scene, dust)[18][0]
marker.frame = 17
dust["rrb_vfx_count"] = 22
operators(dust, 17, "BURST")
assert len(fx.bursts(scene, dust)) == 2
operators(dust, 19, "BURST")
operators(dust, 19, "DELETE")
assert len(fx.bursts(scene, dust)) == 2
operators(laser, 10, "ON")
operators(streak, 12, "ON")
key(laser, "width0", 10, 1.)
key(laser, "width0", 20, 3.)
key(streak, "lifetime", 10, .5)
key(streak, "lifetime", 20, 1.5)
scene.frame_set(18, subframe=.5)
out = shot.export_cinematic_animation(origin, sample_step=10)
assert (scene.frame_current, scene.frame_subframe) == (18, .5)
lamps = by_id(out["lights"])
for uid, target in (("Headlight", 8.), ("Torch", 5.), ("Screen", 5.)):
    keyed = {k["frame"]: k["cframe"] for k in lamps[uid]["keyframes"]}
    assert abs(keyed[10][0] - 3) < 1e-4 and abs(keyed[14][0] - target) < 1e-4, (uid, keyed)
    assert abs(keyed[14][3] - keyed[10][3]) > .2
assert lamps["Screen"]["on_attachment"] and "on_attachment" not in lamps["Headlight"]
tracks = by_id(out["effects"])
smoke = tracks["Dust"]
states = {key["frame"]: key["enabled"] for key in smoke["keyframes"]}
assert not states[11] and states[12] and not states[13]
assert smoke["bursts"] == [{"frame": 10, "count": 10}, {"frame": 17, "count": 22}]
assert tracks["Laser"]["keyframes"][-1]["width0"] == 3
assert tracks["Streak"]["keyframes"][-1]["lifetime"] == 1.5
assert not any("local_transform" in item or "source_path" in item for item in tracks.values())
duplicate = scene.timeline_markers.new(marker.name, frame=17)
try:
    shot.export_cinematic_animation(origin)
    raise AssertionError("duplicate burst was silently accepted")
except ValueError:
    pass
scene.timeline_markers.remove(duplicate)
old_action = dust.animation_data.action
incoming = deepcopy(payload)
incoming["effects"].append(effect("ParticleEmitter", "Smoke", rate=0))
assert cinematic_update.update_scene(origin, incoming)["added"] == 1
assert cinematic_update.update_scene(origin, incoming, refresh=True)["added"] == 0
assert dust.animation_data.action == old_action and len(fx.bursts(scene, dust)) == 2
assert len(shot.role_objects(origin, "VFX")) == 4
# Replay a stored Studio take alone in a second namespace.
other = deepcopy(payload)
other.update(scene_id="vfx-alone", actors=[], animated_props=[], cameras=[], export_camera=False)
other["environment"]["nodes"] = []
other.pop("lights")
for item in other["effects"]:
    item.pop("target_id", None)
    item.pop("part_id", None)
    item.update(tracks[item["id"]])
new_origin = shot.import_cinematic_scene(other)
replay = shot.export_cinematic_animation(new_origin, sample_step=10)
assert by_id(replay["effects"])["Dust"]["bursts"] == smoke["bursts"]
assert len(scene.timeline_markers) == 4
assert not replay["actors"] and not replay["cameras"] and not replay["animated_props"]
assert all(by_id(replay["effects"])[uid]["keyframes"][-1][name] == value
           for uid, name, value in (("Laser", "width0", 3.), ("Streak", "lifetime", 1.5)))
with tempfile.TemporaryDirectory() as folder:
    filepath = str(Path(folder) / "synthetic-fx.blend")
    bpy.ops.wm.save_as_mainfile(filepath=filepath, check_existing=False)
    bpy.ops.wm.open_mainfile(filepath=filepath)
    restored = shot.export_cinematic_animation(sample_step=10)
    assert restored["effects"] == replay["effects"]
(root / "artifacts").mkdir(exist_ok=True)
(root / "artifacts/cinematic_vfx_roundtrip.json").write_text(json.dumps(replay), encoding="utf-8")
print("RRB_BLENDER_VFX_OK: sockets, moving prop, native keys, burst markers, sparse step, merge, restore")
blender_extension.unregister()
