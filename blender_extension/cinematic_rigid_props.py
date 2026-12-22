"""Bake skeletal props as rigid part motion without altering source bones."""
from .ui_language import tr
import math
import uuid

import bpy
from mathutils import Matrix

from .animation_export import _components
from .camera_export import _part_pose_builder
from .cinematic_protocol import sample_frames
from .matrix_codec import roblox_to_blender_matrix
from .protocol import ValidationResult


def validate_bones(actor, metadata, frame, result, *, rigid_prop=False, warnings=None):
    # Validate the actual export skeleton. Extra control/decorative bones may
    # use scale freely and are not Roblox animation channels.
    for name in set(metadata["bone_name_by_part"].values()):
        bone = actor.pose.bones.get(name)
        label = tr('{}/{} (кадр {})', actor.name, name, frame)
        if bone is None:
            result.errors.append(tr('{}: обязательная кость удалена или переименована', label))
            continue
        matrix = bone.matrix
        if any(not math.isfinite(v) for row in matrix for v in row):
            result.errors.append(tr('{}: преобразование содержит некорректные числа', label))
            continue
        rotation = matrix.to_3x3()
        if rotation.determinant() <= 1e-12:
            result.errors.append(tr('{}: нулевой или зеркальный масштаб кости; нужен положительный масштаб', label))
            continue
        delta = rotation.transposed() @ rotation - Matrix.Identity(3)
        if max(abs(v) for row in delta for v in row) <= 1e-4:
            continue
        if not rigid_prop:
            result.errors.append(tr('{}: масштаб или скос кости не поддерживается у персонажа; анимируйте положение и поворот', label))
        elif warnings is not None:
            warnings.setdefault((actor.name, name), tr('{}: передано движение части без масштаба / скоса. Размеры и форма в Roblox берутся из исходной модели Studio.', label))


def export_action(actor, metadata, *, sample_step, loop, priority, frame_range, warnings, cinematic_frames=None):
    """Sample part centers first, then reconstruct Motor6D.Transform.

    Dropping scale on the joint before applying C1 moves the part center.
    Instead, use the existing visual part frame calculation, make that frame
    rigid, and retain its position when solving the parent/child joint.
    """
    scene = bpy.context.scene
    start, end = frame_range
    scale = actor["rrb_stud_scale"]
    fps = scene.render.fps / scene.render.fps_base
    action = actor.animation_data.action if actor.animation_data else None
    result = {"protocol_version": 1, "kind": "animation", "correlation_id": str(uuid.uuid4()),
              "rig_id": metadata["rig_id"], "name": action.name if action else f"{actor.name}_StaticPose",
              "root_part_id": metadata["root_part_id"], "fps": fps, "loop": bool(loop),
              "priority": priority, "keyframes": []}
    joints = [(motor, Matrix(roblox_to_blender_matrix(motor["c0"], scale)).inverted(),
               Matrix(roblox_to_blender_matrix(motor["c1"], scale))) for motor in metadata["motors"]]
    from .cinematic_sampling import TrackWriter
    writer = TrackWriter(result["keyframes"]) if cinematic_frames is not None else result["keyframes"]
    frames = cinematic_frames if cinematic_frames is not None else sample_frames(start, end, sample_step)
    previous = scene.frame_current, scene.frame_subframe
    try:
        for frame in frames:
            scene.frame_set(frame)
            evaluated = actor.evaluated_get(bpy.context.evaluated_depsgraph_get())
            checks = ValidationResult()
            validate_bones(evaluated, metadata, frame, checks, rigid_prop=True, warnings=warnings)
            checks.require_valid()
            build = _part_pose_builder(evaluated, metadata, scale)
            parts = {part: build(part) for part in metadata["bone_name_by_part"]}
            poses = []
            for motor, c0_inverse, c1 in joints:
                transform = c0_inverse @ parts[motor["part0_id"]].inverted() @ parts[motor["part1_id"]] @ c1
                pose = {"part_id": motor["part1_id"], "transform": _components(transform, scale)}
                if cinematic_frames is None:
                    pose.update(easing_style="Linear", easing_direction="InOut")
                poses.append(pose)
            writer.append({"frame": frame, "time": round((frame-start)/fps, 9), "poses": poses})
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
    return result
