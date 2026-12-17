"""Scale the prop control, scrub, attach, release, and export Blender axes as Roblox ratios."""
from pathlib import Path
import json
import sys
import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from blender_extension import cinematic_props as props
from blender_extension.cinematic_scene import (
    _prop_transform, actor_entry, export_cinematic_animation, import_cinematic_scene, role_objects,
)
from blender_extension.cinematic_protocol import validate_cinematic_animation
from cinematic_samples import valid_scene


def close(actual, expected):
    assert max(abs(x-y) for x,y in zip(actual, expected)) < 1e-4, (actual, expected)


def track(bundle):
    assert validate_cinematic_animation(bundle).ok
    return {k["frame"]: k for k in bundle["animated_props"][0]["keyframes"]}


blender_extension.register()
try:
    scene = bpy.context.scene
    data = valid_scene()
    data["cameras"], data["export_camera"] = [], False
    origin = import_cinematic_scene(data, stud_scale=.28)
    prop, = role_objects(origin, "PROP")
    settings = scene.rrb_cinematic_settings
    settings.attachment_prop = prop
    scene.frame_set(0)
    prop.rotation_euler.z = .37
    props.key_position(prop)
    scene.frame_set(7)
    settings.prop_scale = (2, .5, 3)
    assert not settings.prop_error, settings.prop_error
    close(settings.prop_scale, (2, .5, 3))
    scene.frame_set(20)
    prop.scale = (1, 1, 1)
    props.key_position(prop)
    scene.frame_set(7)
    bundle = export_cinematic_animation(origin, sample_step=11)
    assert scene.frame_current == 7
    keys = track(bundle)
    close(keys[7]["scale"], (2, 3, .5))
    assert "scale" not in keys[0] and "scale" not in keys[20]
    close(keys[7]["cframe"], keys[0]["cframe"])
    folder = ROOT / "artifacts"
    folder.mkdir(exist_ok=True)
    (folder / "cinematic_size_roundtrip.json").write_text(json.dumps(bundle), encoding="utf8")

    # The grip inherits the current size. Editing a held control must not
    # overwrite the keys in the previous free segment.
    actor = actor_entry(origin, "actorB")
    part = actor["rig"]["motors"][0]["part1_id"]
    props.attach(origin, prop, actor, actor["rig"]["bone_name_by_part"][part])
    scene.frame_set(13)
    settings.prop_scale = (1.5, 1.5, 1.5)
    assert not settings.prop_error, settings.prop_error
    scene.frame_set(15)
    props.release(prop)
    scene.frame_set(19)
    settings.prop_scale = (.75, .75, .75)
    keys = track(export_cinematic_animation(origin, sample_step=10))
    for frame, expected in ((7, (2, 3, .5)), (13, (1.5,)*3), (15, (1.5,)*3), (19, (.75,)*3)):
        close(keys[frame]["scale"], expected)
    for matrix in (Matrix.Diagonal((0, 1, 1, 1)), Matrix.Diagonal((-1, 1, 1, 1)), Matrix.Shear("XY", 4, (.4, .1))):
        try:
            _prop_transform(matrix, "PropTest", 17)
        except ValueError as exc:
            assert "PropTest" in str(exc) and "17" in str(exc)
        else:
            raise AssertionError("Unrepresentable transform accepted")
    print("RRB_PROP_SIZE_OK: XYZ, scale keys, sparse frames, attachment, release, shear guards")
finally:
    blender_extension.unregister()
