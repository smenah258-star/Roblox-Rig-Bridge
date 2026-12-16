"""Verify weighted deformation, corner data, and a native and retargeted animation."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from sample_payloads import skinned_rig
from cinematic_samples import valid_scene
import blender_extension
from blender_extension.animation_export import export_active_action
from blender_extension.cinematic_scene import (
    actor_entry, actor_parts_at_frame, export_cinematic_animation,
    import_cinematic_scene, set_actor_source,
)
from blender_extension import cinematic_camera, cinematic_props
from blender_extension.cinematic_protocol import validate_cinematic_animation
from blender_extension.rig_import import import_rig


def close(a, b, eps=2e-5):
    return (Vector(a) - Vector(b)).length < eps


def key_translation(rig, name, frame, translation):
    bone = rig.pose.bones[name]
    bone.location = bone.bone.matrix_local.to_quaternion().inverted() @ Vector(translation)
    bone.keyframe_insert("location", frame=frame)


blender_extension.register()
try:
    payload = skinned_rig()
    rig = import_rig(payload)
    mesh, = rig.children
    assert len(mesh.data.vertices) == 4 and len(mesh.data.polygons) == 2
    assert len(rig.data.bones) == 4 and mesh.modifiers[0].object == rig
    assert mesh.vertex_groups["stem"].weight(0) == .25 and mesh.vertex_groups["tip"].weight(0) == .75
    assert not rig.data.bones["stem"].use_connect and not rig.data.bones["tip"].use_connect
    data = mesh.data
    assert close(data.uv_layers[0].data[0].uv, (.1, .8)) and close(data.uv_layers[0].data[3].uv, (.8, .1))
    assert data.has_custom_normals
    assert close(data.corner_normals[0].vector, (0, -1, 0), 1e-4) and close(data.corner_normals[3].vector, (0, 0, 1), 1e-4)
    color = data.color_attributes["Roblox Color"].data[0].color_srgb
    assert close(color, (.4, .8, .2, .75), 2e-4), list(color)
    for name, translation in (("stem", (0, 0, .4)), ("tip", (.8, 0, 0))):
        key_translation(rig, name, 1, (0, 0, 0))
        key_translation(rig, name, 3, translation)
    bpy.context.scene.frame_set(3)
    deformed = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert close(deformed.data.vertices[0].co, (.6, 0, .4)), list(deformed.data.vertices[0].co)
    assert close(deformed.data.vertices[3].co, mesh.data.vertices[3].co)
    last = export_active_action(rig)["keyframes"][-1]
    offsets = {p["part_id"]: p["transform"][:3] for p in last["poses"]}
    assert close(offsets["stem"], (0, .4, 0)) and close(offsets["tip"], (.8, 0, 0))
    assert bpy.context.scene.frame_current == 3

    scene_payload = valid_scene()
    payload["coordinate_space"] = "SCENE_LOCAL"
    scene_payload["actors"] = [{"id":"skin", "name":"TestRig", "role":"ACTOR", "rig_type":"SKINNED", "rig":payload}]
    scene_payload.update(frame_start=1, frame_end=3, duration=2/scene_payload["fps"])
    origin = import_cinematic_scene(scene_payload)
    original = actor_entry(origin, "skin")["original"]
    assert len([obj for obj in original.children if obj.type == "MESH"]) == 1
    key_translation(original, "stem", 1, (0, 0, 0))
    key_translation(original, "stem", 3, (0, 0, .4))
    result = export_cinematic_animation(origin)
    assert result["actors"][0]["rig_type"] == "SKINNED"

    # Use a source Armature with real Bones only. It has no mesh-pivot bone.
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    rig.data.edit_bones.remove(rig.data.edit_bones["Surface"])
    bpy.ops.object.mode_set(mode="OBJECT")
    entry = set_actor_source(origin, "skin", rig)
    assert not entry["error"] and set(entry["mapping"]) == {"stem", "tip", "flap"}
    bpy.context.scene.frame_set(1)
    assert entry["source"] == rig
    bpy.context.scene.frame_set(3)
    positions = actor_parts_at_frame(entry, 1)
    assert close(positions["stem"].translation - positions["shell"].translation, (0, 0, .9))
    camera = next(obj for obj in bpy.context.scene.objects if obj.get("rrb_scene_role") == "CAMERA")
    cinematic_camera.configure(origin, camera, rig, entry=entry, head_part="tip", follow_part="shell")
    result = export_cinematic_animation(origin)
    validate_cinematic_animation(result).require_valid()
    poses = result["actors"][0]["animation"]["keyframes"][-1]["poses"]
    assert close(next(p["transform"][:3] for p in poses if p["part_id"] == "tip"), (.8, 0, 0))

    # The first FK bone can rotate independently of the mesh pivot. A prop
    # attached by bone name and a camera following the mesh must see different frames.
    bpy.context.scene.frame_set(1)
    stem = rig.pose.bones["stem"]
    stem.rotation_mode = "XYZ"
    stem.keyframe_insert("rotation_euler", frame=1)
    prop = next(obj for obj in origin.children_recursive if obj.get("rrb_scene_role") == "PROP")
    before = actor_parts_at_frame(entry, 1)["stem"].inverted() @ prop.matrix_world.copy()
    cinematic_props.attach(origin, prop, entry, "stem", whole_scene=True)
    assert prop[cinematic_props.PART_ID] == "stem"
    head, follow = cinematic_camera.camera_parts(entry["rig"], rig, head_bone="stem", root_bone="stem")
    assert head[0] == follow[0] == "stem"
    stem.rotation_euler.y = .65
    stem.keyframe_insert("rotation_euler", frame=3)
    bpy.context.scene.frame_set(3)
    positions = actor_parts_at_frame(entry, 1)
    helpers = {obj.get("rrb_camera_helper_key"): obj for obj in bpy.context.scene.objects}
    for actual, expected in ((helpers["Part_shell"].matrix_world, positions["shell"]),
                             (helpers["Part_tip"].matrix_world, positions["tip"]),
                             (prop.matrix_world, positions["stem"] @ before)):
        assert all(close(a, b, 1e-4) for a, b in zip(actual, expected)), (actual, expected)
    validate_cinematic_animation(export_cinematic_animation(origin)).require_valid()
finally:
    blender_extension.unregister()
print("RRB_SKIN_BLENDER_OK: one weighted mesh, exact loop normals/UV/colors, root translation, cinematic and external Armature")
