"""Synthetic Blender integration test for scrubbing, group cues and GPU drawing."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "tests")]
import blender_extension
from blender_extension import addon, cinematic_scene as shot, cinematic_vfx as fx, cinematic_update
from blender_extension import cinematic_vfx_groups as groups, cinematic_vfx_preview as pv
from cinematic_samples import valid_scene

bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start = lambda *_: None
blender_extension.register()
scene = bpy.context.scene
scene.rrb_settings.workflow = "CINEMATIC"
payload = valid_scene()


def transform(x, y, z):
    return [x, y, z, 1, 0, 0, 0, 1, 0, 0, 0, 1]


def effect(name, kind="ParticleEmitter", delay=0, **extra):
    group = dict(id="G", name="Impact", include=True, delay=delay, duration=3, count=25)
    return dict(kind=kind, id=name, name=name, enabled=False, source_path="Workspace.Impact."+name,
                local_transform=transform(0, 0, 0), group=group, **extra)


def controls(origin):
    return {o["rrb_scene_object_id"]: o for o in shot.role_objects(origin, "VFX")}


payload["effects"] = [
    effect("Fire", rate=0, preview={"speed": [1, 4], "life": [.5, .5],
           "color": [[0, 1, .45, .12], [1, 1, .13, .04]], "size": [[0, .75, 0], [1, .1, 0]]}),
    effect("Smoke", delay=2, rate=0, preview={"life": [.5, .5], "speed": [2, 3]}),
    effect("Ray", "Beam", width0=.15, width1=.03,
           preview={"endpoint": {"local_transform": transform(2, 1, 0)}, "curve": [.8, 1]}),
    effect("Streak", "Trail", lifetime=.25, target_id="testProp",
           preview={"endpoint": {"target_id": "testProp", "local_transform": transform(0, .5, 0)}})]
origin = shot.import_cinematic_scene(payload)
ctrl = controls(origin)
fire, smoke, ray, trail = [ctrl[name] for name in ("Fire", "Smoke", "Ray", "Streak")]
assert scene.rrb_show_vfx and len(shot.role_objects(origin, "VFX_END")) == 2
assert trail["rrb_vfx_endpoint"].parent == trail.parent
prop = trail.parent
scene.frame_set(0)
prop.keyframe_insert("location", frame=0)
prop.location.x += 3
prop.keyframe_insert("location", frame=15)


def data(frame):
    scene.frame_set(frame)
    return pv.evaluate(scene, ctrl.values(), origin, bpy.context.evaluated_depsgraph_get(), Vector((0, -1, 0)))


def cue(obj, frame, command="FIRE"):
    scene.frame_set(frame)
    assert bpy.ops.rrb.vfx_group(command=command, target=obj.name) == {"FINISHED"}


cue(fire, 5)
cue(ray, 5)
assert len(groups.markers(scene, fire)) == 1
assert data(4) == ([], [])
assert len(data(5)[0]) == 25
sample = data(7)
assert len(sample[0]) == 50 and len(sample[1]) == 2
beam, streak = sample[1]
assert (beam[-1][0]+beam[-1][1]).x == 4.
assert abs(streak[0][0].x - streak[-1][0].x) > .05
assert len(data(8)[1]) == 1  # Beam stopped, tail still fading.
assert data(27) == ([], [])
assert data(7) == sample
smoke["rrb_vfx_include"] = False
assert len(data(7)[0]) == 25
smoke["rrb_vfx_include"] = True

# Rotate the view at a fixed frame. Beam geometry must follow the eye while
# the expensive world-space particles are reused. Editing a cue must take effect
# even when Blender has not evaluated another frame.
def viewport(direction=(0, -1, 0)):
    return pv._viewport_data(scene, ctrl.values(), origin, bpy.context.evaluated_depsgraph_get(), Vector(direction))


assert pv._preview_sources(scene)[0] == origin
cached = viewport()
orbit = viewport((0, 0, 1))
assert cached == sample and orbit[0] is cached[0] and orbit[1][0] != cached[1][0]
smoke["rrb_vfx_include"] = False
assert len(viewport()[0]) == 25
smoke["rrb_vfx_include"] = True
assert len(viewport()[0]) == 50
marker = groups.markers(scene, fire)[5]
marker.frame = 10
assert viewport() == ([], [])
marker.frame = 5
assert viewport() == sample
fire.location.x += 1
bpy.context.view_layer.update()
assert viewport()[0] != sample[0]
fire.location.x -= 1
bpy.context.view_layer.update()
assert viewport() == sample
scene.frame_set(4)
assert viewport() == ([], [])
scene.frame_set(7)
assert viewport() == sample

# Exercise the same shader on supported headless Blender builds.
import gpu
if hasattr(gpu, "init"):
    gpu.init()
    off = gpu.types.GPUOffScreen(512, 256)
    try:
        with off.bind():
            fb = gpu.state.active_framebuffer_get()
            fb.clear(color=(.02, .02, .03, 1), depth=1.)
            projection = Matrix(((.5, 0, 0, 0), (0, 0, 1, 0), (0, -.01, 0, 0), (0, 0, 0, 1)))
            pv.render(sample, projection, Vector((1, 0, 0)), Vector((0, 0, 1)))
            buf = fb.read_color(0, 0, 512, 256, 4, 0, "UBYTE")
            buf.dimensions = 512*256*4
            assert sum(x > 32 for x in bytes(buf)[::4]) > 100
            area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
            region = next(r for r in area.regions if r.type == "WINDOW")
            with bpy.context.temp_override(area=area, region=region):
                pv._draw()
                assert not pv._error
    finally:
        off.free()
    print("RRB_VFX_GPU_OK")

groups.markers(scene, fire)[5].frame = 9
assert data(7) == ([], []) and len(data(11)[0]) == 50
assert bpy.ops.rrb.animate_cinematic_object(object_name=smoke.name) == {"FINISHED"}
smoke["rrb_vfx_count"] = 13
assert bpy.ops.rrb.cinematic_vfx(command="BURST") == {"FINISHED"}
assert len(data(11)[0]) == 38  # A local override replaces the group count on that frame.
cue(fire, 19)
assert len(data(21)[0]) == 88
# A constrained source must leave its unlocked particles where they were born.
constraint = fire.constraints.new("COPY_LOCATION")
constraint.target = prop
location_at_birth = data(9)[0][0][0]
scene.frame_set(11, subframe=.5)
assert bpy.ops.rrb.vfx_motion() == {"FINISHED"}
assert (scene.frame_current, scene.frame_subframe) == (11, .5)
assert set(pv._history[pv._cache_key(scene)]) == {fire.as_pointer()}
assert (pv.Motion(scene, bpy.context.evaluated_depsgraph_get()).matrix(fire, 9).translation
        - location_at_birth).length < 1e-5
assert len(data(11)[0]) == 38 and len(data(11)[1]) == 2
fire.constraints.remove(constraint)
fresh = deepcopy(payload)
fresh["effects"][2]["preview"]["endpoint"]["local_transform"] = transform(3, 1, 0)
cinematic_update.update_scene(origin, fresh, refresh=True)
assert not pv._history and len(shot.role_objects(origin, "VFX_END")) == 2
assert (data(11)[1][0][-1][0] + data(11)[1][0][-1][1]).x == 6.
assert set(groups.markers(scene, smoke)) == {9, 19}
scene.rrb_show_vfx = False  # viewport visibility must never suppress export
out = shot.export_cinematic_animation(origin, sample_step=10)
tracks = {t["id"]: t for t in out["effects"]}
assert tracks["Smoke"]["bursts"] == [{"frame": 11, "count": 13}, {"frame": 21, "count": 25, "grouped": True}]
assert all(t["group"]["frames"] == [9, 19] for t in tracks.values())
beam_keys = {k["frame"]: k for k in tracks["Ray"]["keyframes"]}
assert beam_keys[9]["enabled"] and not beam_keys[9]["base_enabled"] and not beam_keys[12]["enabled"]
(root / "artifacts").mkdir(exist_ok=True)
(root / "artifacts/cinematic_vfx_groups_roundtrip.json").write_text(json.dumps(out), encoding="utf-8")

# Simulate Studio returning a stored take. Keep one editable group marker per hit.
copy = deepcopy(payload)
copy["scene_id"] = "fx-copy"
for item in copy["effects"]:
    item.update(tracks[item["id"]])
second = shot.import_cinematic_scene(copy)
more = controls(second)
assert pv._preview_sources(scene)[0] == second
with shot.panel_snapshot():
    assert shot.scene_origin(scene) == second
    assert set(shot.role_objects(second, "VFX")) == set(more.values())
    assert set(shot.role_objects(origin, "VFX")) == set(ctrl.values())
assert set(groups.markers(scene, more["Smoke"])) == {9, 19}
assert set(fx.bursts(scene, more["Smoke"])) == {11}
assert not fx.bursts(scene, more["Fire"])
cue(more["Fire"], 9, "DELETE")
cue(more["Ray"], 19, "DELETE")
restored = {t["id"]: t for t in shot.export_cinematic_animation(second)["effects"]}
assert "bursts" not in restored["Fire"] and len(restored["Smoke"]["bursts"]) == 1
assert not any(k["enabled"] for k in restored["Ray"]["keyframes"])
assert set(groups.markers(scene, fire)) == {9, 19}
assert bpy.ops.rrb.animate_cinematic_object(object_name=more["Fire"].name) == {"FINISHED"}
more["Ray"].select_set(True)
assert bpy.ops.rrb.vfx_group(command="ASSIGN", group_name="Flash") == {"FINISHED"}
assert set(groups.members(scene, more["Fire"])) == {more["Fire"], more["Ray"]}
cue(more["Ray"], 3)
assert set(groups.markers(scene, more["Fire"])) == {3} and not groups.markers(scene, more["Smoke"])
assert bpy.ops.rrb.vfx_group(command="ASSIGN", group_name="Hit") == {"FINISHED"}
assert groups.markers(scene, more["Ray"])[3].name.startswith("Hit [VG:")
cue(more["Ray"], 3, "DELETE")
origin, ctrl, fire = second, more, more["Fire"]
fire["rrb_vfx_rate"] = 60.
for frame, command in ((2, "ON"), (5, "OFF")):
    scene.frame_set(frame)
    assert bpy.ops.rrb.cinematic_vfx(command=command) == {"FINISHED"}
assert len(data(1)[0]) == 0 and len(data(4)[0]) == 6 and len(data(7)[0]) == 6
assert not data(28)[0] and len(data(4)[0]) == 6
cue(fire, 14)
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "vfx.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    origin = shot.scene_origin(scene)
    ctrl = controls(origin)
    assert ctrl["Ray"]["rrb_vfx_endpoint"].get("rrb_scene_role") == "VFX_END"
    assert groups.markers(scene, ctrl["Fire"])[14].name.startswith("Hit [VG:")
    assert data(14)[1] and data(29) == ([], []) and data(14)[1]
blender_extension.unregister()
assert not hasattr(bpy.types.Scene, "rrb_show_vfx")
print("RRB_VFX_GROUPS_SCRUB_OK")
