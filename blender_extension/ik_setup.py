"""Create stable non-deforming IK controls for imported Motor6D limbs."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable

import bpy
from mathutils import Matrix, Vector

from .ik_logic import (
    automatic_chain_length,
    is_central_bone,
    is_limb_end,
    terminal_uses_parent_solver,
)


LogFunction = Callable[[str, str, str | None], None]
_IK_CONSTRAINT_NAME = "Roblox Rig Bridge IK"
_ROTATION_CONSTRAINT_NAME = "Roblox Rig Bridge IK Rotation"
_CONTROL_PROPERTY = "rrb_ik_control"


@dataclass
class _LimbPlan:
    label_name: str
    terminal_name: str
    solver_name: str
    chain_names: list[str]
    target_name: str
    pole_name: str | None
    target_head: Vector
    target_tail: Vector
    target_roll_axis: Vector
    copy_terminal_rotation: bool
    pole_head: Vector | None
    pole_tail: Vector | None


def _unique_name(base: str, existing: set[str]) -> str:
    candidate = base[:63]
    suffix = 1
    while candidate.casefold() in existing:
        suffix_text = f"_{suffix:02d}"
        candidate = base[: 63 - len(suffix_text)] + suffix_text
        suffix += 1
    existing.add(candidate.casefold())
    return candidate


def _remove_previous_setup(armature_object: bpy.types.Object) -> None:
    if armature_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for pose_bone in armature_object.pose.bones:
        for constraint in list(pose_bone.constraints):
            if constraint.name in {
                _IK_CONSTRAINT_NAME,
                _ROTATION_CONSTRAINT_NAME,
            }:
                pose_bone.constraints.remove(constraint)

    control_names = {
        bone.name
        for bone in armature_object.data.bones
        if (
            bool(bone.get(_CONTROL_PROPERTY))
            or (
                not bone.use_deform
                and bone.name.startswith(("IK_", "POLE_"))
            )
        )
    }
    if not control_names:
        return
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        for name in control_names:
            edit_bone = armature_object.data.edit_bones.get(name)
            if edit_bone is not None:
                armature_object.data.edit_bones.remove(edit_bone)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")


def _chain_bones(
    solver: bpy.types.Bone,
    chain_override: int,
) -> list[bpy.types.Bone]:
    if chain_override > 0:
        limit = chain_override
    else:
        parent_names: list[str] = []
        parent = solver.parent
        while parent is not None and len(parent_names) < 8:
            parent_names.append(parent.name)
            parent = parent.parent
        limit = automatic_chain_length(solver.name, parent_names)

    result = [solver]
    current = solver.parent
    while current is not None and len(result) < limit:
        if is_central_bone(current.name):
            break
        result.append(current)
        current = current.parent
    return result


def _pole_position(
    label_name: str,
    chain: list[bpy.types.Bone],
    target_position: Vector,
) -> tuple[Vector, float]:
    root = chain[-1].head_local.copy()
    if len(chain) == 2:
        bend = chain[0].head_local.copy()
    else:
        bend = chain[min(1, len(chain) - 1)].head_local.copy()
    line = target_position - root
    projected = root.copy()
    if line.length_squared > 1e-12:
        projected += line * ((bend - root).dot(line) / line.length_squared)
    direction = bend - projected
    if direction.length_squared < 1e-10:
        # Roblox limbs are commonly perfectly straight in their rest pose, so
        # there is no geometric bend plane to recover. Use a predictable
        # anatomical plane: knees forward, elbows behind the character.
        lowered = label_name.casefold()
        semantic = (
            Vector((0.0, 1.0, 0.0))
            if any(token in lowered for token in ("foot", "leg", "ankle"))
            else Vector((0.0, -1.0, 0.0))
        )
        if line.length_squared > 1e-12:
            line_direction = line.normalized()
            semantic -= line_direction * semantic.dot(line_direction)
        direction = semantic
    if direction.length_squared < 1e-10:
        direction = Vector((0.0, 0.0, 1.0))
    total_length = sum(max(0.001, bone.length) for bone in chain)
    return (
        bend + direction.normalized() * max(0.5, total_length * 0.8),
        total_length,
    )


def _limb_plan(
    terminal: bpy.types.Bone,
    existing_names: set[str],
    chain_override: int,
    use_poles: bool,
) -> _LimbPlan:
    use_parent = (
        terminal_uses_parent_solver(terminal.name)
        and terminal.parent is not None
        and not is_central_bone(terminal.parent.name)
    )
    solver = terminal.parent if use_parent else terminal
    assert solver is not None
    chain = _chain_bones(solver, chain_override)
    target_position = (
        terminal.head_local.copy() if use_parent else terminal.tail_local.copy()
    )
    total_length = sum(max(0.001, bone.length) for bone in chain)
    control_length = max(0.15, total_length * 0.16)
    terminal_orientation = terminal.matrix_local.to_3x3()
    target_direction = terminal_orientation @ Vector((0.0, 1.0, 0.0))
    if target_direction.length_squared < 1e-12:
        target_direction = Vector((0.0, 0.0, 1.0))
    target_tail = (
        target_position + target_direction.normalized() * control_length
    )
    target_roll_axis = terminal_orientation @ Vector((0.0, 0.0, 1.0))

    safe_name = terminal.name.replace(" ", "_")
    target_name = _unique_name(f"IK_{safe_name}", existing_names)
    pole_name: str | None = None
    pole_head: Vector | None = None
    pole_tail: Vector | None = None
    if use_poles and len(chain) >= 2:
        pole_head, measured_length = _pole_position(
            terminal.name,
            chain,
            target_position,
        )
        pole_tail = pole_head + Vector(
            (0.0, 0.0, max(0.15, measured_length * 0.14))
        )
        pole_name = _unique_name(f"POLE_{safe_name}", existing_names)

    return _LimbPlan(
        label_name=terminal.name,
        terminal_name=terminal.name,
        solver_name=solver.name,
        chain_names=[bone.name for bone in chain],
        target_name=target_name,
        pole_name=pole_name,
        target_head=target_position,
        target_tail=target_tail,
        target_roll_axis=target_roll_axis,
        copy_terminal_rotation=use_parent,
        pole_head=pole_head,
        pole_tail=pole_tail,
    )


def _matrix_error(current: Matrix, expected: Matrix) -> float:
    position_error = (
        current.to_translation() - expected.to_translation()
    ).length_squared
    rotation_error = current.to_quaternion().rotation_difference(
        expected.to_quaternion()
    ).angle
    return position_error + rotation_error * rotation_error


def _fit_pole_angle(
    armature_object: bpy.types.Object,
    constraint: bpy.types.KinematicConstraint,
    chain_names: list[str],
    rest_matrices: dict[str, Matrix],
) -> float:
    """Numerically preserve the rest pose using Blender's actual IK solver."""

    def score(angle: float) -> float:
        constraint.pole_angle = angle
        bpy.context.view_layer.update()
        return sum(
            _matrix_error(
                armature_object.pose.bones[name].matrix,
                rest_matrices[name],
            )
            for name in chain_names
        )

    coarse_step = math.tau / 24.0
    best_angle = -math.pi
    best_score = math.inf
    for index in range(24):
        angle = -math.pi + index * coarse_step
        candidate_score = score(angle)
        if candidate_score < best_score:
            best_score = candidate_score
            best_angle = angle

    fine_step = coarse_step / 12.0
    for offset in range(-12, 13):
        angle = best_angle + offset * fine_step
        candidate_score = score(angle)
        if candidate_score < best_score:
            best_score = candidate_score
            best_angle = angle
    constraint.pole_angle = best_angle
    bpy.context.view_layer.update()
    return best_angle


def setup_automatic_ik(
    armature_object: bpy.types.Object,
    end_bone_names: set[str] | None = None,
    *,
    chain_override: int = 0,
    use_poles: bool = True,
    rebuild: bool = True,
    log: LogFunction | None = None,
) -> int:
    if armature_object is None or armature_object.type != "ARMATURE":
        raise ValueError("Select an Armature imported by Roblox Rig Bridge")
    if chain_override < 0 or chain_override > 8:
        raise ValueError("IK chain override must be from 0 to 8")

    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    armature_object.select_set(True)
    bpy.context.view_layer.objects.active = armature_object
    if armature_object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    if rebuild:
        _remove_previous_setup(armature_object)

    existing_names = {
        bone.name.casefold() for bone in armature_object.data.bones
    }
    terminals: list[bpy.types.Bone] = []
    for bone in armature_object.data.bones:
        explicitly_selected = bool(
            end_bone_names and bone.name in end_bone_names
        )
        automatically_detected = not end_bone_names and (
            not bone.children and is_limb_end(bone.name)
        )
        if (
            bone.parent is not None
            and (explicitly_selected or automatically_detected)
            and not bool(bone.get(_CONTROL_PROPERTY))
        ):
            terminals.append(bone)
    if not terminals:
        raise ValueError(
            "No limb ends were found; for a custom rig, select hand/foot "
            "end bones in Pose Mode and run this command again"
        )

    plans = [
        _limb_plan(
            terminal,
            existing_names,
            chain_override,
            use_poles,
        )
        for terminal in terminals
    ]

    bpy.ops.object.mode_set(mode="EDIT")
    try:
        for plan in plans:
            target = armature_object.data.edit_bones.new(plan.target_name)
            target.head = plan.target_head
            target.tail = plan.target_tail
            target.use_deform = False
            target.use_connect = False
            target[_CONTROL_PROPERTY] = True
            if plan.target_roll_axis.length_squared >= 1e-12:
                target.align_roll(plan.target_roll_axis)

            if (
                plan.pole_name is not None
                and plan.pole_head is not None
                and plan.pole_tail is not None
            ):
                pole = armature_object.data.edit_bones.new(plan.pole_name)
                pole.head = plan.pole_head
                pole.tail = plan.pole_tail
                pole.use_deform = False
                pole.use_connect = False
                pole[_CONTROL_PROPERTY] = True
    finally:
        bpy.ops.object.mode_set(mode="POSE")

    rest_matrices = {
        name: armature_object.pose.bones[name].matrix.copy()
        for plan in plans
        for name in plan.chain_names
    }
    for plan in plans:
        solver_bone = armature_object.pose.bones[plan.solver_name]
        target_bone = armature_object.pose.bones[plan.target_name]
        target_bone.rotation_mode = "QUATERNION"
        target_bone.lock_scale = (True, True, True)
        if plan.pole_name is not None:
            pole_bone = armature_object.pose.bones[plan.pole_name]
            pole_bone.lock_rotation = (True, True, True)
            pole_bone.lock_scale = (True, True, True)
        for name in plan.chain_names:
            armature_object.pose.bones[name].ik_stretch = 0.0
        constraint = solver_bone.constraints.new("IK")
        constraint.name = _IK_CONSTRAINT_NAME
        constraint.target = armature_object
        constraint.subtarget = plan.target_name
        constraint.chain_count = len(plan.chain_names)
        constraint.use_tail = True
        constraint.use_stretch = False
        constraint.iterations = 64
        if plan.pole_name is not None:
            constraint.pole_target = armature_object
            constraint.pole_subtarget = plan.pole_name
            _fit_pole_angle(
                armature_object,
                constraint,
                plan.chain_names,
                rest_matrices,
            )
        if plan.copy_terminal_rotation:
            terminal_bone = armature_object.pose.bones[plan.terminal_name]
            rotation = terminal_bone.constraints.new("COPY_ROTATION")
            rotation.name = _ROTATION_CONSTRAINT_NAME
            rotation.target = armature_object
            rotation.subtarget = plan.target_name
            rotation.target_space = "WORLD"
            rotation.owner_space = "WORLD"
            rotation.mix_mode = "REPLACE"

    armature_object["rrb_ik_generated"] = True
    armature_object["rrb_ik_version"] = 2
    if log:
        log(
            "INFO",
            (
                f"Built stable IK for {len(plans)} limb(s); "
                f"poles={'on' if use_poles else 'off'}"
            ),
            None,
        )
    return len(plans)
