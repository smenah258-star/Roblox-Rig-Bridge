"""Scaled/sheared testProp bones bake rigid centers without moving the hinge."""
import copy
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension.cinematic_scene import import_cinematic_scene, role_objects, export_cinematic_animation
from blender_extension.animation_export import export_active_action, _components
from blender_extension.matrix_codec import roblox_to_blender_matrix
from blender_extension.rig_import import decode_metadata


def matrix(cf, scale):
    return Matrix(roblox_to_blender_matrix(cf, scale))


def close(a, b, eps=5e-4):
    assert max(abs(x-y) for x, y in zip(a, b)) < eps, (a, b)


def curves(obj):
    from blender_extension.cinematic_props import _curves
    return [(c.data_path, c.array_index, [(tuple(k.co), k.interpolation) for k in c.keyframe_points]) for c in _curves(obj)]


blender_extension.register()
bpy.context.scene.rrb_settings.language = "RU"
try:
    scene, cases = bpy.context.scene, []
    for kind in ("UNIFORM", "NONUNIFORM", "SHEAR"):
        payload = valid_scene()
        testProp = payload["actors"][0]
        testProp["id"], testProp["name"], testProp["role"] = "skeletal-testProp", "TestProp", "ANIMATED_PROP"
        testProp["rig"]["name"] = "TestProp"
        testProp["rig"]["parts"][1]["name"] = "JointB"
        payload["scene_id"] += "_scale_" + kind
        payload["actors"], payload["animated_props"], payload["cameras"], payload["export_camera"] = [testProp], [], [], False
        origin = import_cinematic_scene(payload, stud_scale=.28)
        scene.frame_start, scene.frame_end = 0, 30
        actor = role_objects(origin, "ACTOR")[0]
        rig = decode_metadata(actor)
        root_id, child_id = rig["root_part_id"], rig["motors"][0]["part1_id"]
        child = actor.pose.bones[rig["bone_name_by_part"][child_id]]
        child.rotation_mode = "XYZ"
        # Ordinary no-scale exports must retain the legacy skeletal result.
        child.rotation_euler.z = .3
        child.keyframe_insert("rotation_euler", frame=0)
        child.rotation_euler.z = .8
        child.keyframe_insert("rotation_euler", frame=30)
        legacy = export_active_action(actor, frame_range=(0, 30))
        before = export_cinematic_animation(origin)
        for a, b in zip(legacy["keyframes"], before["actors"][0]["animation"]["keyframes"]):
            close(a["poses"][0]["transform"], b["poses"][0]["transform"], 2e-5)
        # Scale directly or obtain real shear from a scaled Copy Transforms
        # target combined with the bone's local rotation.
        if kind == "SHEAR":
            control = bpy.data.objects.new("ScaledTestPropControl", None)
            actor.users_collection[0].objects.link(control)
            parent = bpy.data.objects.new("NonuniformControlParent", None)
            actor.users_collection[0].objects.link(parent)
            parent.parent = origin
            parent.scale = (1.5, .7, 1.2)
            control.parent = parent
            control.rotation_euler = (.23, .31, .1)
            constraint = child.constraints.new("COPY_TRANSFORMS")
            constraint.target = control
            constraint.owner_space, constraint.target_space = "WORLD", "WORLD"
            constraint.remove_target_shear = False
            scene.frame_set(0)
            basis = actor.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones[child.name].matrix.to_3x3()
            cols = [basis.col[i].normalized() for i in range(3)]
            assert max(abs(cols[i].dot(cols[j])) for i, j in ((0,1), (0,2), (1,2))) > .01
        else:
            for frame, scale in ((0, (1.0109277,)*3), (30, (1.8,)*3 if kind == "UNIFORM" else (1.8, .7, 1.2))):
                child.scale = scale
                child.keyframe_insert("scale", frame=frame)
        origin.location, origin.rotation_euler = (8300, -4200, 25), (.13, -.21, .64)
        bpy.context.view_layer.update()
        action, keys, warnings = actor.animation_data.action, curves(actor), []
        scene.frame_set(17, subframe=.25)
        exported = export_cinematic_animation(origin, log=lambda level, msg, _: warnings.append(msg) if level == "WARNING" else None)
        assert scene.frame_current == 17 and abs(scene.frame_subframe-.25) < 1e-6
        assert actor.animation_data.action == action and curves(actor) == keys
        assert len(warnings) == 1 and "JointB" in warnings[0] and "Studio" in warnings[0], warnings
        entry = exported["actors"][0]
        assert entry["role"] == "ANIMATED_PROP" and not exported["animated_props"]
        assert [p["size"] for p in entry["part_bindings"]] == [p["size"] for p in rig["parts"]]
        visuals = {obj["rrb_part_id"]: obj for obj in role_objects(origin, "ACTOR_VISUAL")}
        expected = []
        for root_key, key in zip(entry["root_motion"]["keyframes"], entry["animation"]["keyframes"]):
            scene.frame_set(key["frame"])
            graph = bpy.context.evaluated_depsgraph_get()
            inverse = origin.evaluated_get(graph).matrix_world.inverted()
            evaluated = actor.evaluated_get(graph)
            root = matrix(root_key["cframe"], .28)
            motor = rig["motors"][0]
            posed_child = root @ matrix(motor["c0"], .28) @ matrix(key["poses"][0]["transform"], .28) @ matrix(motor["c1"], .28).inverted()
            frames = {root_id: root, child_id: posed_child}
            # Independent proof: the center of the evaluated deformed mesh.
            # This catches dropping bone scale before applying a nonzero C1.
            for part_id, pose in frames.items():
                visual = visuals[part_id].evaluated_get(graph)
                center = sum((inverse @ visual.matrix_world @ v.co for v in visual.data.vertices), Vector()) / len(visual.data.vertices)
                close(pose.translation, center, .004)
                rest_root = matrix(rig["parts"][0]["cframe"], .28)
                part = next(p for p in rig["parts"] if p["id"] == part_id)
                rest = rest_root.inverted() @ matrix(part["cframe"], .28)
                bone = evaluated.pose.bones[rig["bone_name_by_part"][part_id]]
                raw = inverse @ evaluated.matrix_world @ bone.matrix @ bone.bone.matrix_local.inverted() @ rest
                close(pose.to_quaternion(), raw.to_quaternion().normalized(), .003)
            expected.append({"time": key["time"], "parts": {id: _components(cf, .28) for id, cf in frames.items()}})
        # Zero/reflected scales still fail cleanly and restore the playhead.
        if kind != "SHEAR":
            scene.frame_set(0)
            original_scale = child.scale.copy()
            child.scale = (0, 1, 1)
            child.keyframe_insert("scale", frame=0)
            scene.frame_set(17, subframe=.25)
            try:
                export_cinematic_animation(origin)
                raise AssertionError("Singular scale accepted")
            except ValueError as exc:
                assert "масштаб" in str(exc) and "JointB" in str(exc), str(exc)
            assert scene.frame_current == 17 and abs(scene.frame_subframe-.25) < 1e-6
            child.scale = original_scale
            child.keyframe_insert("scale", frame=0)
            child.scale = (-1, 1, 1)
            child.keyframe_insert("scale", frame=0)
            try:
                export_cinematic_animation(origin)
                raise AssertionError("Reflection accepted")
            except ValueError as exc:
                assert "зеркальный" in str(exc), str(exc)
            child.scale = original_scale
            child.keyframe_insert("scale", frame=0)
        # Character scaling is still guarded; classifying a testProp as a prop
        # does not disable deformation checks for the player's skeleton.
        actor["rrb_actor_role"] = "ACTOR"
        try:
            export_cinematic_animation(origin)
            raise AssertionError("Character scale guard was removed")
        except ValueError as exc:
            assert "персонажа" in str(exc), str(exc)
        actor["rrb_actor_role"] = "ANIMATED_PROP"
        cases.append({"bundle": exported, "expected": expected})
    (ROOT / "artifacts/cinematic_prop_scale_roundtrip.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    print("RRB_CINEMATIC_PROP_SCALE_OK: TestProp/JointB uniform/nonuniform/sheared bones, legacy unit pose, independent visual centers/C1, far rotated origin, source keys and dimensions retained, singular/reflection/character guards and error cleanup")
finally:
    blender_extension.unregister()
