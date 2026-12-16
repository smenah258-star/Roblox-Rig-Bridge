"""Exercise a mix of Studio weights and OBJ surfaces on one shared skeleton."""
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from sample_payloads import shared_skeleton
from blender_extension.rig_import import import_rig
from blender_extension.studio_obj_import import replace_proxies_from_studio_obj


def check_estimate(mesh):
    assert mesh["rrb_weight_source"] == "estimated" and "rrb_rigid_bone" not in mesh
    assert {"tip", "stem"} <= set(mesh.vertex_groups.keys()) <= {"tip", "stem", "flap"}
    for vertex in mesh.data.vertices:
        assert 1 <= len(vertex.groups) <= 4
        assert abs(sum(item.weight for item in vertex.groups) - 1) < 1e-6


def evaluated(obj):
    bpy.context.view_layer.update()
    copy = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return [v.co.copy() for v in copy.data.vertices]


payload = shared_skeleton()
payload["parts"][-1].pop("geometry")
rig = import_rig(payload)
meshes = {obj["rrb_part_id"]: obj for obj in rig.children}
body, detail = meshes["body"], meshes["detail"]
assert detail["rrb_geometry_source"] == "bounds"
original = body.data
with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "mixed.obj"
    data = ["o RRBID_detail"]
    for index in range(12):
        y = index / 4
        data.extend([f"v -0.1 {y} 0", f"v 0.1 {y} 0"])
        if index:
            i = index * 2
            data.extend([f"f {i-1} {i} {i+1}", f"f {i} {i+2} {i+1}"])
    data.extend(["o RRBID_body", "v 0 0 0", "v 1 0 0", "v 1 1 0", "f 25 26 27"])
    file.write_text("\n".join(data) + "\n")
    for _ in range(2):
        assert replace_proxies_from_studio_obj(rig, str(file)) == 1
        assert body.data == original and body["rrb_geometry_source"] == "studio_skin"
        assert body["rrb_weight_source"] == "studio"
        assert body.vertex_groups["tip"].weight(0) == .75
        assert body.vertex_groups["stem"].weight(0) == .25
        assert detail["rrb_geometry_source"] == "studio_obj"
        check_estimate(detail)
        assert len(detail.data.vertices) == 24

rest = evaluated(detail)
tip = rig.pose.bones["tip"]
tip.matrix_basis = Matrix.Rotation(.45, 4, "X")
posed = evaluated(detail)
delta = [(a - b).length for a, b in zip(rest, posed)]
assert max(delta) > .1 and min(delta) < .001, delta
tip.matrix_basis.identity()
assert max((a - b).length for a, b in zip(rest, evaluated(detail))) < .0001

# A successfully read surface can lack skin data even without using an OBJ.
payload = shared_skeleton()
del payload["parts"][-1]["geometry"]["skin"]
another = import_rig(payload)
check_estimate(next(o for o in another.children if o["rrb_part_id"] == "detail"))

# A welded section can have real joint influences plus a mesh-pivot influence.
payload = shared_skeleton()
payload["motors"].pop()
detail = payload["parts"][-1]
detail["rigid_parent_id"] = "body"
detail["geometry"]["skin"]["bones"][0] = "detail"
welded = import_rig(payload)
section = next(o for o in welded.children if o["rrb_part_id"] == "detail")
assert section.vertex_groups["body"].weight(0) == .25
assert section.vertex_groups["tip"].weight(0) == .75
print("RRB_SHARED_SKIN_OK: exact and estimated weights, repeat OBJ, local bend and reset")
