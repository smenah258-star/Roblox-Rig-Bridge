"""Sample a Blender camera for reusable Roblox client playback."""

from __future__ import annotations

import math
import re
from typing import Any, Callable
import uuid

import bpy
from mathutils import Matrix

from .matrix_codec import (
    blender_camera_to_roblox_matrix,
    matrix_to_cframe,
    roblox_to_blender_matrix,
)
from .cinematic_protocol import sample_frames
from .cinematic_sampling import MAX_SCENE_SAMPLES, TrackWriter
from .protocol import PROTOCOL_VERSION, validate_camera_animation_payload
from .rig_import import decode_metadata


LogFunction = Callable[[str, str, str | None], None]


def _matrix(rows: list[list[float]]) -> Matrix:
    return Matrix(tuple(tuple(value for value in row) for row in rows))


def _rigid(matrix: Matrix) -> Matrix:
    result = matrix.to_quaternion().normalized().to_matrix().to_4x4()
    result.translation = matrix.to_translation()
    return result


def _components(matrix: Matrix, stud_scale: float) -> list[float]:
    rows = [list(row) for row in _rigid(matrix)]
    roblox = blender_camera_to_roblox_matrix(rows, stud_scale)
    return [
        round(value, 9) if abs(value) >= 1e-12 else 0.0
        for value in matrix_to_cframe(roblox)
    ]


def _normalized_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _reference_part_id(
    metadata: dict[str, Any],
    mode: str,
) -> str:
    if mode == "TARGET":
        return str(metadata["root_part_id"])
    parts = metadata["parts"]
    candidates = [
        part["id"]
        for part in parts
        if _normalized_name(str(part.get("name", ""))) in {"head", "голова"}
    ]
    if not candidates:
        candidates = [
            part["id"]
            for part in parts
            if "head" in _normalized_name(str(part.get("name", "")))
        ]
    if not candidates:
        raise ValueError(
            "First-person mode needs a rig part named Head"
        )
    return str(candidates[0])


def _part_pose_builder(
    armature_object: bpy.types.Object,
    metadata: dict[str, Any],
    stud_scale: float,
) -> Callable[[str], Matrix]:
    parts = metadata["parts"]
    motors = metadata["motors"]
    root_id = metadata["root_part_id"]
    part_by_id = {part["id"]: part for part in parts}
    bone_name_by_part = metadata["bone_name_by_part"]

    part_world = {
        part_id: _matrix(
            roblox_to_blender_matrix(part["cframe"], stud_scale)
        )
        for part_id, part in part_by_id.items()
    }
    root_inverse = part_world[root_id].inverted_safe()
    part_rest = {
        part_id: root_inverse @ world
        for part_id, world in part_world.items()
    }
    joint_rest: dict[str, Matrix] = {root_id: Matrix.Identity(4)}
    for motor in motors:
        child_id = motor["part1_id"]
        c1 = _matrix(roblox_to_blender_matrix(motor["c1"], stud_scale))
        joint_rest[child_id] = part_rest[child_id] @ c1

    corrections: dict[str, Matrix] = {}
    for part_id, rest in joint_rest.items():
        bone_name = bone_name_by_part.get(part_id)
        pose_bone = (
            armature_object.pose.bones.get(bone_name) if bone_name else None
        )
        if pose_bone is None:
            raise ValueError(
                f"Rig bone for part {part_by_id[part_id]['name']!r} is missing"
            )
        corrections[part_id] = (
            pose_bone.bone.matrix_local.inverted_safe() @ rest
        )

    def part_world_pose(part_id: str) -> Matrix:
        bone_name = bone_name_by_part[part_id]
        joint_pose = (
            armature_object.pose.bones[bone_name].matrix
            @ corrections[part_id]
        )
        part_pose = (
            joint_pose
            @ joint_rest[part_id].inverted_safe()
            @ part_rest[part_id]
        )
        return armature_object.matrix_world @ _rigid(part_pose)

    return part_world_pose


def export_camera_animation(
    camera_object: bpy.types.Object,
    *,
    mode: str,
    armature_object: bpy.types.Object | None,
    stud_scale: float,
    sample_step: int = 1,
    loop: bool = False,
    log: LogFunction | None = None,
) -> dict[str, Any]:
    if camera_object is None or camera_object.type != "CAMERA":
        raise ValueError("The scene needs an active Camera")
    if mode not in {"WORLD", "TARGET", "FIRST_PERSON"}:
        raise ValueError("Unsupported camera mode")
    if sample_step < 1:
        raise ValueError("Camera sample step must be at least 1")
    if not math.isfinite(stud_scale) or stud_scale <= 0:
        raise ValueError("Stud scale must be greater than zero")

    metadata: dict[str, Any] | None = None
    reference_id: str | None = None
    reference_name: str | None = None
    part_world_pose: Callable[[str], Matrix] | None = None
    if mode != "WORLD":
        if armature_object is None or armature_object.type != "ARMATURE":
            raise ValueError(
                "Target and first-person camera modes need a reference Armature"
            )
        metadata = decode_metadata(armature_object)
        stud_scale = float(armature_object.get("rrb_stud_scale", stud_scale))
        reference_id = _reference_part_id(metadata, mode)
        part = next(
            item for item in metadata["parts"] if item["id"] == reference_id
        )
        reference_name = str(part["name"])
        if mode == "FIRST_PERSON":
            part_world_pose = _part_pose_builder(
                armature_object, metadata, stud_scale
            )

    scene = bpy.context.scene
    frame_start = int(scene.frame_start)
    frame_end = int(scene.frame_end)
    if frame_end < frame_start:
        raise ValueError("Scene frame range is invalid")
    frames = sample_frames(frame_start, frame_end, int(sample_step), max_samples=MAX_SCENE_SAMPLES)
    from .cinematic_camera import authored_cuts
    cuts = authored_cuts(camera_object, frame_start, frame_end)
    if cuts and sample_step > 1:
        frames = sorted(set(frames) | cuts | {frame - 1 for frame in cuts})
        if len(frames) > MAX_SCENE_SAMPLES:
            from .ui_language import tr
            raise ValueError(tr("На таймлайне больше {} отсчётов. Уменьшите диапазон или увеличьте шаг экспорта.", MAX_SCENE_SAMPLES))

    fps = float(scene.render.fps) / float(scene.render.fps_base)
    previous_frame = scene.frame_current
    previous_subframe = scene.frame_subframe
    keyframes: list[dict[str, Any]] = []
    writer = TrackWriter(keyframes)
    try:
        for frame in frames:
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            camera_world = camera_object.matrix_world.copy()
            if mode == "WORLD":
                exported = camera_world
            elif mode == "TARGET":
                assert armature_object is not None
                exported = (
                    armature_object.matrix_world.inverted_safe()
                    @ camera_world
                )
            else:
                assert part_world_pose is not None and reference_id is not None
                exported = (
                    part_world_pose(reference_id).inverted_safe()
                    @ camera_world
                )
            field_of_view = max(
                1.0,
                min(120.0, math.degrees(float(camera_object.data.angle_y))),
            )
            writer.append(
                {
                    "time": round((frame - frame_start) / fps, 9),
                    "frame": frame,
                    "cframe": _components(exported, stud_scale),
                    "field_of_view": round(field_of_view, 6),
                    **({"cut": True} if frame in cuts else {}),
                }
            )
    finally:
        scene.frame_set(previous_frame, subframe=previous_subframe)

    action = (
        camera_object.animation_data.action
        if camera_object.animation_data
        else None
    )
    correlation_id = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "protocol_version": PROTOCOL_VERSION,
        "kind": "camera_animation",
        "correlation_id": correlation_id,
        "name": action.name if action else f"{camera_object.name}_Camera",
        "fps": fps,
        "loop": bool(loop),
        "mode": mode,
        "reference_part_id": reference_id,
        "reference_part_name": reference_name,
        "reference_rig_id": metadata.get("rig_id") if metadata else None,
        "keyframes": keyframes,
    }
    validate_camera_animation_payload(payload).require_valid()
    if log:
        log(
            "INFO",
            f"Prepared {len(keyframes)} camera keyframe(s) in {mode} mode",
            correlation_id,
        )
    return payload
