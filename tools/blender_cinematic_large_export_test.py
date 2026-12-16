"""Real Blender export beyond Studio's old 200000-character Source ceiling."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension.bridge_server import BridgeState
from blender_extension.cinematic_scene import import_cinematic_scene, export_cinematic_animation, role_objects


blender_extension.register()
try:
    scene = bpy.context.scene
    payload = valid_scene()
    payload["actors"][0]["role"] = "ANIMATED_PROP"
    payload["actors"][0]["name"] = "Объект со скелетом"
    origin = import_cinematic_scene(payload)
    origin.matrix_world = Matrix.Translation((8300, 25, -4200)) @ Matrix.Rotation(.7, 4, "Y")
    scene.render.fps = 60
    scene.render.fps_base = 1
    scene.frame_start, scene.frame_end = 17, 937
    camera = role_objects(origin, "CAMERA")[0]
    prop = role_objects(origin, "PROP")[0]
    actor = role_objects(origin, "ACTOR")[0]
    bone = next(b for b in actor.pose.bones if b.parent)
    bone.rotation_mode = "XYZ"
    for frame, factor in ((17, 0), (937, 1)):
        actor.location.x += factor * 3
        actor.keyframe_insert("location", frame=frame)
        bone.rotation_euler.z = factor * 1.1
        bone.keyframe_insert("rotation_euler", frame=frame)
        prop.rotation_euler.z = factor * 1.4
        prop.keyframe_insert("rotation_euler", frame=frame)
        camera.location.x += factor * 4
        camera.keyframe_insert("location", frame=frame)
        camera["rrb_cinematic_fov"] = 45 + factor * 35
        camera.keyframe_insert('["rrb_cinematic_fov"]', frame=frame)
    scene.frame_set(231, subframe=.25)
    exported = export_cinematic_animation(origin)
    assert scene.frame_current == 231 and scene.frame_subframe == .25
    encoded = json.dumps(exported, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert len(encoded) > 200_000
    assert "environment" not in exported
    keys = exported["cameras"][0]["keyframes"]
    assert keys[0]["time"] == 0 and keys[-1]["frame"] == 937
    assert abs(exported["duration"] - 920 / 60) < 1e-7
    assert abs(keys[0]["field_of_view"] - keys[-1]["field_of_view"]) > 10
    assert all(max(abs(v) for v in key["cframe"][:3]) < 100 for key in keys)
    state = BridgeState()
    state.publish_cinematic(exported)
    assert state.latest_cinematic() == exported
    # A failed publication must preserve the last successful export.
    broken = deepcopy(exported)
    broken["cameras"][0]["keyframes"][0]["field_of_view"] = 200
    try:
        state.publish_cinematic(broken)
        raise AssertionError("Invalid FOV accepted")
    except ValueError:
        pass
    assert state.latest_cinematic() == exported
    (ROOT / "artifacts/cinematic_large_roundtrip.json").write_bytes(encoded)
    # Export failure must also restore the user's current frame/subframe.
    prop.scale = (1, 1, 1)
    prop.keyframe_insert("scale", frame=17)
    prop.scale = (2, 1, 1)
    prop.keyframe_insert("scale", frame=937)
    scene.frame_set(17, subframe=0)
    try:
        export_cinematic_animation(origin)
        raise AssertionError("Animated non-uniform scale was accepted")
    except ValueError:
        pass
    assert scene.frame_current == 17 and scene.frame_subframe == 0
    print(f"RRB_LARGE_EXPORT_OK: {len(encoded)} bytes, 921 master frames, actors/testProp/root/camera/FOV, failure recovery")
finally:
    blender_extension.unregister()
