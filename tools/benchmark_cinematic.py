"""Background Blender only. Compare identical disposable scenes across two checkouts.

blender -b --factory-startup --python tools/benchmark_cinematic.py -- ROOT OUTPUT [large|hold|long]
"""
import gc
import json
from pathlib import Path
import statistics
import sys
import time
import tracemalloc

import bpy
from mathutils import Matrix

root, target, case = sys.argv[sys.argv.index("--") + 1:]
root, target = Path(root).resolve(), Path(target).resolve()
target.parent.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(root), str(root / "tests")]
import blender_extension
from blender_extension.bridge_server import BridgeState
from blender_extension.cinematic_scene import import_cinematic_scene, export_cinematic_animation, role_objects
from cinematic_samples import valid_scene


def run():
    scene = bpy.context.scene
    payload = valid_scene()
    payload["actors"][0]["role"] = "ANIMATED_PROP"
    payload["actors"][0]["name"] = "Объект со скелетом"
    origin = import_cinematic_scene(payload)
    origin.matrix_world = Matrix.Translation((8300, 25, -4200)) @ Matrix.Rotation(.7, 4, "Y")
    scene.render.fps = 60
    scene.render.fps_base = 1
    scene.frame_start = 17
    scene.frame_end = {"large": 937, "hold": 3617, "long": 10817}[case]
    camera = role_objects(origin, "CAMERA")[0]
    prop = role_objects(origin, "PROP")[0]
    actor = role_objects(origin, "ACTOR")[0]
    bone = next(b for b in actor.pose.bones if b.parent)
    bone.rotation_mode = "XYZ"
    for frame, factor in ((17, 0), (937 if case == "large" else 137, 1)):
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
    if case != "large":
        from blender_extension import cinematic_events
        for i, frame in enumerate((17, 140, scene.frame_end-1, scene.frame_end),1):
            scene.timeline_markers.new(cinematic_events.marker_name(origin, "Cue", "S", i), frame=frame)
    scene.frame_set(231, subframe=.25)
    results = []
    loops = 1 if case == 'long' else 3
    for index in range(loops + 1):
        gc.collect()
        state = BridgeState()
        measure_memory = index == loops
        if measure_memory:
            tracemalloc.start()
        start = time.perf_counter()
        data = export_cinematic_animation(origin)
        sampled = time.perf_counter()
        state.publish_cinematic(data)
        end = time.perf_counter()
        if measure_memory:
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
        else:
            results.append(((sampled - start)*1000, (end - sampled)*1000))
        assert scene.frame_current == 231 and scene.frame_subframe == .25
        encoded = state.cinematic_bytes()
        size = len(encoded)
        if index == 0:
            target.with_suffix(".json").write_bytes(encoded)
        del data, state, encoded
    row = dict(case=case, size=size, export_ms=statistics.median(x[0] for x in results),
               publish_ms=statistics.median(x[1] for x in results), python_peak=peak,
               runs=loops, blender=bpy.app.version_string)
    print("PERF", row)
    target.with_suffix(".metrics.json").write_text(json.dumps(row), encoding="utf8")


assert bpy.app.background
blender_extension.register()
try:
    run()
finally:
    blender_extension.unregister()
