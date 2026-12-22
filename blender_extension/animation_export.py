"""Sample a Blender Action and produce Motor6D.Transform keyframes."""

from __future__ import annotations

from .ui_language import tr
from .cinematic_protocol import sample_frames
from .cinematic_sampling import MAX_SCENE_SAMPLES, TrackWriter
import math
from typing import Any, Callable
import uuid

import bpy
from mathutils import Matrix

from .matrix_codec import (
    blender_to_roblox_matrix,
    matrix_to_cframe,
    roblox_to_blender_matrix,
)
from .protocol import (
    MAX_RETARGET_BONES, PROTOCOL_VERSION,
    validate_animation_payload, validate_retarget_animation_payload,
)
from .rig_import import decode_metadata


LogFunction = Callable[[str, str, str | None], None]
TARGET_PART_PROPERTY = "rrb_target_part"
_CONTROL_PREFIXES = {"ik", "fk", "mch", "pole", "vis", "ctrl", "control"}


def _matrix(rows: list[list[float]]) -> Matrix:
    return Matrix(tuple(tuple(value for value in row) for row in rows))


def _cframe_blender(components: list[float], stud_scale: float) -> Matrix:
    return _matrix(roblox_to_blender_matrix(components, stud_scale))


def _rigid(matrix: Matrix) -> Matrix:
    result = matrix.to_quaternion().normalized().to_matrix().to_4x4()
    result.translation = matrix.to_translation()
    return result


def _components(matrix: Matrix, stud_scale: float) -> list[float]:
    rows = [list(row) for row in _rigid(matrix)]
    roblox_matrix = blender_to_roblox_matrix(rows, stud_scale)
    return [
        round(value, 9) if abs(value) >= 1e-12 else 0.0
        for value in matrix_to_cframe(roblox_matrix)
    ]


def _has_control_animation(armature):
    from .cinematic_retarget import rig_dependencies
    for control in rig_dependencies(armature, for_placement=True):
        if control.type not in {"ARMATURE", "EMPTY"}:
            continue
        animation = control.animation_data
        if animation and (animation.action or (animation.use_nla and any(
                not track.mute and any(not strip.mute for strip in track.strips)
                for track in animation.nla_tracks))):
            return True
    return False


def export_retarget_action(
    armature: bpy.types.Object,
    *,
    sample_step: int = 1,
    loop: bool = False,
    priority: str = "Core",
) -> dict[str, Any]:
    """Bake evaluated output bones in Armature space for a target picked in Studio."""
    if sample_step < 1:
        raise ValueError("Sample step must be at least 1 frame")
    scene = bpy.context.scene
    animation = armature.animation_data
    action = animation.action if animation else None
    start, end = (
        tuple(map(float, action.frame_range)) if action else (scene.frame_start, scene.frame_end)
    )
    frames = sample_frames(math.floor(start), math.ceil(end), sample_step, max_samples=MAX_SCENE_SAMPLES)
    bones = []
    for bone in armature.data.bones:
        target_part = str(bone.get(TARGET_PART_PROPERTY, "")).strip()
        prefix = bone.name.rsplit(":", 1)[-1].casefold()
        prefix = prefix.replace(".", "_").replace("-", "_").replace(" ", "_").split("_", 1)[0]
        if not target_part and not bone.use_deform and prefix in _CONTROL_PREFIXES:
            continue
        record = {"name": bone.name, "deform": bone.use_deform,
                  "rest": _components(bone.matrix_local, 1.0)}
        if target_part:
            record["target_part"] = target_part
        bones.append(record)
    if not 1 <= len(bones) <= MAX_RETARGET_BONES:
        raise ValueError(tr('Для экспорта требуется от 1 до {} выходных костей', MAX_RETARGET_BONES))

    fps = scene.render.fps / scene.render.fps_base
    previous = scene.frame_current, scene.frame_subframe
    keyframes = []
    writer = TrackWriter(keyframes)
    try:
        for frame in frames:
            scene.frame_set(frame)
            evaluated = armature.evaluated_get(bpy.context.evaluated_depsgraph_get())
            writer.append({
                "frame": frame, "time": round((frame - frames[0]) / fps, 9),
                "poses": [{"part_id": bone["name"], "transform": _components(
                    evaluated.pose.bones[bone["name"]].matrix, 1.0)} for bone in bones],
            })
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
    payload = {
        "protocol_version": PROTOCOL_VERSION, "kind": "retarget_animation",
        "correlation_id": str(uuid.uuid4()),
        "name": action.name if action else f"{armature.name}_Timeline",
        "fps": fps, "loop": bool(loop), "priority": priority,
        "bones": bones, "keyframes": keyframes,
    }
    validate_retarget_animation_payload(payload).require_valid()
    return payload


def export_active_action(
    armature_object: bpy.types.Object,
    *,
    sample_step: int = 1,
    loop: bool = False,
    priority: str = "Core",
    frame_range: tuple[int, int] | None = None,
    log: LogFunction | None = None,
    metadata: dict[str, Any] | None = None,
    cinematic_frames: list[int] | None = None,
) -> dict[str, Any]:
    if armature_object is None or armature_object.type != "ARMATURE":
        raise ValueError("Select an Armature imported by Roblox Rig Bridge")
    if metadata is None:
        metadata = decode_metadata(armature_object)
    animation_data = armature_object.animation_data
    action = animation_data.action if animation_data else None
    scene = bpy.context.scene
    controlled = action is None and frame_range is None
    if controlled:
        if not _has_control_animation(armature_object):
            raise ValueError("The selected Armature has no active Action")
        # Controls and NLA strips are evaluated in scene time, like the camera.
        frame_range = (scene.frame_start, scene.frame_end)
    if sample_step < 1:
        raise ValueError("Sample step must be at least 1 frame")

    correlation_id = str(uuid.uuid4())
    stud_scale = float(armature_object.get("rrb_stud_scale", 1.0))
    part_by_id = {part["id"]: part for part in metadata["parts"]}
    bone_name_by_part = metadata.get("bone_name_by_part", {})
    motors = metadata["motors"]
    root_id = metadata["root_part_id"]

    part_world = {
        part_id: _cframe_blender(part["cframe"], stud_scale)
        for part_id, part in part_by_id.items()
    }
    root_world_inverse = part_world[root_id].inverted_safe()
    part_rest = {
        part_id: root_world_inverse @ matrix
        for part_id, matrix in part_world.items()
    }
    joint_rest: dict[str, Matrix] = {root_id: Matrix.Identity(4)}
    for motor in motors:
        child_id = motor["part1_id"]
        joint_rest[child_id] = (
            part_rest[child_id]
            @ _cframe_blender(motor["c1"], stud_scale)
        )

    bone_correction: dict[str, Matrix] = {}
    for part_id, joint_matrix in joint_rest.items():
        bone_name = bone_name_by_part.get(part_id)
        pose_bone = armature_object.pose.bones.get(bone_name) if bone_name else None
        if pose_bone is None:
            raise ValueError(
                f"Required bone for Roblox part {part_by_id[part_id]['name']!r} "
                "was renamed or deleted"
            )
        bone_correction[part_id] = (
            pose_bone.bone.matrix_local.inverted_safe() @ joint_matrix
        )

    frame_start = frame_range[0] if frame_range else int(math.floor(float(action.frame_range[0])))
    frame_end = frame_range[1] if frame_range else int(math.ceil(float(action.frame_range[1])))
    frames = cinematic_frames if cinematic_frames is not None else sample_frames(
        frame_start, frame_end, int(sample_step), max_samples=MAX_SCENE_SAMPLES)

    fps = float(scene.render.fps) / float(scene.render.fps_base)
    previous_frame = scene.frame_current
    previous_subframe = scene.frame_subframe
    keyframes: list[dict[str, Any]] = []
    writer = TrackWriter(keyframes)
    # Bind offsets do not change when the dependency graph advances.
    joints = [(m["part0_id"], m["part1_id"], _cframe_blender(m["c0"], stud_scale).inverted_safe())
              for m in motors]
    parent_offsets = {parent: joint_rest[parent].inverted_safe() @ part_rest[parent]
                      for parent in {item[0] for item in joints}}

    def joint_pose(part_id: str) -> Matrix:
        bone_name = bone_name_by_part[part_id]
        pose_bone = armature_object.pose.bones[bone_name]
        return _rigid(pose_bone.matrix @ bone_correction[part_id])

    try:
        for frame in frames:
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            poses: list[dict[str, Any]] = []
            evaluated = {part_id: joint_pose(part_id) for part_id in joint_rest}
            for parent_id, child_id, c0_inverse in joints:
                parent_part_pose = evaluated[parent_id] @ parent_offsets[parent_id]
                transform = c0_inverse @ parent_part_pose.inverted_safe() @ evaluated[child_id]
                pose = {"part_id": child_id, "transform": _components(transform, stud_scale)}
                if cinematic_frames is None:
                    pose.update(easing_style="Linear", easing_direction="InOut")
                poses.append(pose)
            writer.append(
                {
                    "time": round((frame - frame_start) / fps, 9),
                    "frame": frame,
                    "poses": poses,
                }
            )
    finally:
        scene.frame_set(previous_frame, subframe=previous_subframe)

    payload: dict[str, Any] = {
        "protocol_version": PROTOCOL_VERSION,
        "kind": "animation",
        "correlation_id": correlation_id,
        "rig_id": metadata["rig_id"],
        "name": action.name if action else armature_object.name + ("_Timeline" if controlled else "_StaticPose"),
        "fps": fps,
        "loop": bool(loop),
        "priority": priority,
        "root_part_id": root_id,
        "keyframes": keyframes,
    }
    validate_animation_payload(payload).require_valid()
    if log:
        log(
            "INFO",
            (
                f"Prepared {len(keyframes)} keyframe(s) from Action "
                f"{payload['name']!r}"
            ),
            correlation_id,
        )
    return payload
