"""Rigid nested Studio props follow a single animated handle in Blender."""
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from cinematic_samples import valid_scene, visual_node
from blender_extension import addon
from blender_extension.cinematic_scene import (
    import_cinematic_scene, repair_prop_parents, role_objects,
)
from blender_extension.matrix_codec import matrix_to_cframe, roblox_to_blender_matrix


def close(a, b):
    assert max(abs(x - y) for row, other in zip(a, b) for x, y in zip(row, other)) < 0.00005, (a, b)


scene = bpy.context.scene
payload = valid_scene()
payload["cameras"], payload["export_camera"] = [], False
group = payload["animated_props"][0]
start = Matrix.Translation((7, 3, 2)) @ Matrix.Rotation(.75, 4, "Z")
tip = start @ Matrix.Translation((2, 1, -2)) @ Matrix.Rotation(.9, 4, "X")
group["local_transform"] = matrix_to_cframe(start)
group["nodes"] = [
    visual_node("tip", "Tip", "outer", matrix_to_cframe(tip)),
    visual_node("outer", "Outer", "inner", matrix_to_cframe(start)),
    visual_node("inner", "Inner", None, matrix_to_cframe(start)),
]
scale = .3
origin = import_cinematic_scene(payload, stud_scale=scale)
prop, = role_objects(origin, "PROP")
parts = {obj["rrb_part_id"]: obj for obj in role_objects(origin, "PROP_VISUAL")}
base = Matrix(roblox_to_blender_matrix(group["local_transform"], scale))
local = {node["id"]: base.inverted() @ Matrix(roblox_to_blender_matrix(node["local_transform"], scale))
         for node in group["nodes"]}


def check_pose():
    graph = bpy.context.evaluated_depsgraph_get()
    frame = prop.evaluated_get(graph).matrix_world
    for name, obj in parts.items():
        assert obj.parent == prop
        close(obj.evaluated_get(graph).matrix_world, frame @ local[name])


bpy.ops.object.select_all(action="DESELECT")
prop.select_set(True)
bpy.context.view_layer.objects.active = prop
check_pose()
# Exercise the viewport transform used by the S shortcut on the full hierarchy.
for ratio in (1.5, .5, 2.0):
    assert bpy.ops.transform.resize(value=(ratio,)*3) == {"FINISHED"}
    check_pose()
prop.scale = (1, 1, 1)
check_pose()
for step in range(10):
    assert bpy.ops.transform.translate(value=(.3, -.4, .12)) == {"FINISHED"}
    prop.rotation_euler.z += .17
    check_pose()
    if step in (0, 9):
        prop.keyframe_insert("location", frame=step)
        prop.keyframe_insert("rotation_euler", frame=step)

# Recreate the old parent chain with non-identity local transforms.
outer, tip_obj = parts["outer"], parts["tip"]
outer.parent = parts["inner"]
outer.matrix_basis = Matrix.Translation((.4, .1, .2)) @ Matrix.Rotation(.3, 4, "Y")
local["outer"] = local["inner"] @ outer.matrix_basis
tip_obj.parent = outer
tip_obj.matrix_parent_inverse = Matrix.Translation((.1, -.4, .7))
local["tip"] = local["outer"] @ tip_obj.matrix_parent_inverse @ tip_obj.matrix_basis
keyed = tip_obj.copy()
scene.collection.objects.link(keyed)
keyed.keyframe_insert("location", frame=1)
# Load an older file through the add-on's real one-time load hook.
names = {key: obj.name for key, obj in parts.items()}
prop_name, keyed_name = prop.name, keyed.name
with tempfile.TemporaryDirectory(prefix="rrb-prop-") as directory:
    path = str(Path(directory) / "prop.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    # The test exercises loading and transforms without opening the user's bridge port.
    start = addon._start
    addon._start = lambda _port: None
    addon.register()
    try:
        addon._REPAIR_MESH_PARENTS = False
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        assert addon._REPAIR_MESH_PARENTS
        addon._process_import_queue()
        scene = bpy.context.scene
        prop = scene.objects[prop_name]
        parts = {key: scene.objects[name] for key, name in names.items()}
        assert scene.objects[keyed_name].parent == parts["outer"]
        assert not addon._REPAIR_MESH_PARENTS
        assert repair_prop_parents() == 0
        for frame in (0, 3, 9, 1, 5, 0):
            scene.frame_set(frame)
            check_pose()
    finally:
        addon.unregister()
        addon._start = start
print("RRB_PROP_MOTION_OK: shared pivot, translated and rotated children, legacy fix, backward scrub")
