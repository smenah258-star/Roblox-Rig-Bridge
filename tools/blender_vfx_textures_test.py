"""Blender background test. Synthetic RGBA atlas, viewport GPU, save/reopen and fallbacks."""

import base64
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy
import gpu
from mathutils import Matrix, Vector

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "tests")]
import blender_extension
from blender_extension import addon, cinematic_scene as shot, cinematic_update
from blender_extension import cinematic_vfx_preview as pv, cinematic_vfx_textures as tex
from cinematic_samples import valid_scene

bpy.ops.wm.read_factory_settings(use_empty=True)
addon._start = lambda *_: None
blender_extension.register()
scene = bpy.context.scene
scene.rrb_settings.workflow = "CINEMATIC"
payload = valid_scene()


def transform(x, y, z):
    return [x, y, z, 1, 0, 0, 0, 1, 0, 0, 0, 1]


def effect(name, kind="ParticleEmitter", **extra):
    group = dict(id="G", name="Impact", include=True, delay=0, duration=12, count=1)
    return dict(kind=kind, id=name, name=name, enabled=False, local_transform=transform(0, 0, 0),
                group=group, **extra)


def picture(key, pixels):
    raw = bytes(v for row in range(2) for _ in range(8) for col in range(2)
                for _ in range(8) for v in pixels[row*2+col])
    return dict(id=key, width=16, height=16, rgba_base64=base64.b64encode(raw).decode())


colors = [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (255, 173, 0, 128)]
payload["vfx_textures"] = [picture("sheet", colors), picture("duplicate", colors)]
atlas = dict(columns=2, rows=2, fps=[10, 10], random_start=False, mode="OneShot")
info = dict(rotation=[0, 0], spin=[0, 0], speed=[0, 0], life=[.4, .4], glow=0, texture_ref="sheet",
            flipbook=atlas, acceleration=[0, 0, 0], size=[[0, 1, 0], [1, 1, 0]])
payload["effects"] = [
    effect("Fire", rate=0, preview=info),
    effect("Ray", "Beam", width0=.5, width1=.5,
           preview=dict(endpoint=dict(local_transform=transform(2, 0, 0)), texture_ref="sheet",
                        texture_mode="Wrap", texture_length=1, texture_speed=2, face_camera=True)),
    effect("Tail", "Trail", lifetime=.25, target_id="testProp",
           preview=dict(endpoint=dict(target_id="testProp", local_transform=transform(0, .4, 0)),
                        texture_ref="duplicate", texture_length=2, texture_mode="Stretch")),
    effect("Smoke", rate=0, preview=dict(texture_missing=True, speed=[0, 0])),
]
origin = shot.import_cinematic_scene(payload)
scene.frame_set(5)


def controls():
    return {o["rrb_scene_object_id"]: o for o in shot.role_objects(origin, "VFX")}


def draw_data(f, *names):
    scene.frame_set(f)
    return pv.evaluate(scene, [objects[n] for n in names], origin,
                       bpy.context.evaluated_depsgraph_get(), Vector((0, -1, 0)))


def images():
    return [i for i in bpy.data.images if i.get("rrb_vfx_digest")]


objects = controls()
fire = objects["Fire"]
assert bpy.ops.rrb.vfx_group(command="FIRE", target=fire.name) == {"FINISHED"}
assert len(images()) == 1 and images()[0].packed_file
assert fire["rrb_vfx_image"] == objects["Tail"]["rrb_vfx_image"] == objects["Ray"]["rrb_vfx_image"]
assert "rrb_vfx_image" not in objects["Smoke"]
prop = objects["Tail"].parent
prop.keyframe_insert("location", frame=5)
prop.location.x += 2.
prop.keyframe_insert("location", frame=10)
ray, tail = draw_data(8, "Ray", "Tail")[1]
assert ray.image == tail.image == images()[0]
assert abs(ray.coordinates()[-1]-ray.coordinates()[0]-2.) < .0001
assert abs(tail.coordinates()[-1]-2.) < .0001
assert abs(ray.phase-.4666667) < .0001
assert draw_data(4, "Fire") == draw_data(17, "Fire") == ([], [])
record = draw_data(14, "Fire")
assert record[0][0][5].uv == tex.cell(3, 2, 2, 16, 16)
assert draw_data(7, "Fire") != record == draw_data(14, "Fire")
for mode, expected in (("Loop", [0, 1, 2, 3, 0, 1, 2]), ("PingPong", [0, 1, 2, 3, 2, 1, 0])):
    assert [tex.frames(dict(atlas, mode=mode), .3, f/10, .2, 10)[0] for f in range(7)] == expected
custom = dict(atlas, columns=3, rows=2, mode="Loop", random_start=True)
assert tex.frames(custom, .5, .3, .9, 0)[0] == 5
random = dict(atlas, mode="Random", random_start=True)
a, b, mix = tex.frames(random, .2, .25, .2, 10)
assert mix == .5 and b == tex.frames(random, .6, .30, .2, 10)[0]
assert (a, b, mix) == tex.frames(random, .2, .25, .2, 10)

projection = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, -.01, 0, 0), (0, 0, 0, 1)))
right, up = Vector((1, 0, 0)), Vector((0, 0, 1))


def pixel(data, x=64, y=64):
    with off.bind():
        fb = gpu.state.active_framebuffer_get()
        fb.clear(color=(0, 0, 0, 1), depth=1.)
        pv.render(data, projection, right, up)
        buf = fb.read_color(x, y, 1, 1, 4, 0, "UBYTE")
        buf.dimensions = 4
        return tuple(buf)[:3]


if hasattr(gpu, "init"):
    gpu.init()
    off = gpu.types.GPUOffScreen(128, 128)
    try:
        for frame, color in ((5, colors[0][:3]), (8, colors[1][:3]), (11, colors[2][:3]),
                             (14, (128, 87, 0)), (8, colors[1][:3])):
            actual = pixel(draw_data(frame, "Fire"))
            assert all(abs(a-b) <= 1 for a, b in zip(actual, color)), (frame, actual, color)
        assert max(pixel(draw_data(5, "Smoke"))) > 60
        assert max(pixel(draw_data(5, "Ray"), 83, 60)) > 60
        assert max(pixel(draw_data(8, "Tail"), 84, 75)) > 60
        # More than one sampler batch, alternating textured and procedural overlays.
        copies = [images()[0].copy() for _ in range(10)]
        point = draw_data(5, "Fire")[0][0]
        layers = [(*point[:5], point[5]._replace(image=image)) for image in copies]
        green = draw_data(8, "Fire")[0][0]
        assert pixel((layers+[green], [])) == (0, 255, 0)
        mixed = point[5]._replace(blend=.5, next_uv=green[5].uv)
        rgb = pixel(([(*point[:5], mixed)], []))
        assert min(rgb[:2]) >= 126 and max(rgb[:2]) <= 129 and rgb[2] == 0
        for image in copies:
            bpy.data.images.remove(image)
        print("RRB_VFX_TEXTURE_GPU_OK")
    finally:
        off.free()

with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "atlas.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene, origin = bpy.context.scene, shot.scene_origin()
    objects = controls()
    assert len(images()) == 1 and images()[0].packed_file
    assert images()[0] == objects["Fire"]["rrb_vfx_image"]
    assert all(p.suffix == ".blend" for p in Path(folder).iterdir())
    if hasattr(gpu, "init"):
        off = gpu.types.GPUOffScreen(128, 128)
        try:
            assert pixel(draw_data(11, "Fire")) == (0, 0, 255)
        finally:
            off.free()

fresh = deepcopy(payload)
fresh["effects"][0]["preview"].update(rotation=[15, 15], spin=[90, 90], squash=[[0, 1, 0]])
cinematic_update.update_scene(origin, fresh, refresh=True)
assert len(images()) == 1
sprite = draw_data(8, "Fire")[0][0][5]
assert abs(math.degrees(sprite.angle)-24) < .00001
assert tex.axes(sprite, right, up, right.cross(up), 1)[0].z < 0
bad = deepcopy(fresh)
bad["vfx_textures"][0] = picture("sheet", list(reversed(colors)))
bad["effects"][1]["preview"]["endpoint"]["target_id"] = "missing"
try:
    cinematic_update.update_scene(origin, bad, refresh=True)
except ValueError:
    pass
else:
    raise AssertionError("Unresolved endpoint must roll back texture replacement")
assert len(images()) == 1 and objects["Fire"]["rrb_vfx_image"] == images()[0]

for reason in ("refused", "corrupt", "incompatible"):
    changed = deepcopy(fresh)
    if reason == "refused":
        changed.pop("vfx_textures")
    elif reason == "corrupt":
        changed["vfx_textures"][0]["rgba_base64"] = "broken"
    else:
        changed["effects"][0]["preview"]["flipbook"]["columns"] = 3
    cinematic_update.update_scene(origin, changed, refresh=True)
    assert not objects["Fire"].get("rrb_vfx_image") and draw_data(8, "Fire")[0]
    assert len(images()) == (0 if reason == "refused" else 1)
    cinematic_update.update_scene(origin, fresh, refresh=True)
    assert len(images()) == 1 and objects["Fire"].get("rrb_vfx_image")

out = shot.export_cinematic_animation(origin, sample_step=10)
assert not ({"vfx_textures", "textures"} & out.keys())
assert all("preview" not in t and t["group"]["frames"] == [5] for t in out["effects"])
blender_extension.unregister()
print("RRB_VFX_TEXTURES_OK")
