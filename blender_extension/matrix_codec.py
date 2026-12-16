"""Pure-Python CFrame and coordinate conversion helpers."""

from __future__ import annotations

import math
from typing import Iterable, Sequence


Matrix4 = list[list[float]]


ROBLOX_TO_BLENDER_BASIS: Matrix4 = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, -1.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]

BLENDER_TO_ROBLOX_BASIS: Matrix4 = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, -1.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]


def identity() -> Matrix4:
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def matmul(left: Sequence[Sequence[float]], right: Sequence[Sequence[float]]) -> Matrix4:
    return [
        [
            sum(float(left[row][k]) * float(right[k][column]) for k in range(4))
            for column in range(4)
        ]
        for row in range(4)
    ]


def cframe_to_matrix(components: Sequence[float]) -> Matrix4:
    if len(components) != 12:
        raise ValueError("CFrame must contain 12 components")
    values = [float(value) for value in components]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("CFrame contains a non-finite number")
    x, y, z = values[:3]
    r = values[3:]
    return [
        [r[0], r[1], r[2], x],
        [r[3], r[4], r[5], y],
        [r[6], r[7], r[8], z],
        [0.0, 0.0, 0.0, 1.0],
    ]


def matrix_to_cframe(matrix: Sequence[Sequence[float]]) -> list[float]:
    return [
        float(matrix[0][3]),
        float(matrix[1][3]),
        float(matrix[2][3]),
        float(matrix[0][0]),
        float(matrix[0][1]),
        float(matrix[0][2]),
        float(matrix[1][0]),
        float(matrix[1][1]),
        float(matrix[1][2]),
        float(matrix[2][0]),
        float(matrix[2][1]),
        float(matrix[2][2]),
    ]


def rigid_inverse(matrix: Sequence[Sequence[float]]) -> Matrix4:
    # CFrames and Blender bone matrices used by the bridge contain no shear.
    rotation_t = [
        [float(matrix[column][row]) for column in range(3)] for row in range(3)
    ]
    translation = [float(matrix[row][3]) for row in range(3)]
    result = identity()
    for row in range(3):
        for column in range(3):
            result[row][column] = rotation_t[row][column]
        result[row][3] = -sum(
            rotation_t[row][column] * translation[column] for column in range(3)
        )
    return result


def roblox_to_blender_matrix(
    matrix_or_components: Sequence[float] | Sequence[Sequence[float]],
    stud_scale: float = 1.0,
) -> Matrix4:
    if (
        len(matrix_or_components) == 12
        and not isinstance(matrix_or_components[0], (list, tuple))
    ):
        source = cframe_to_matrix(matrix_or_components)  # type: ignore[arg-type]
    else:
        source = [
            [float(value) for value in row]
            for row in matrix_or_components  # type: ignore[assignment]
        ]
    converted = matmul(
        matmul(ROBLOX_TO_BLENDER_BASIS, source),
        BLENDER_TO_ROBLOX_BASIS,
    )
    for row in range(3):
        converted[row][3] *= float(stud_scale)
    return converted


def blender_to_roblox_matrix(
    matrix: Sequence[Sequence[float]], stud_scale: float = 1.0
) -> Matrix4:
    if stud_scale <= 0:
        raise ValueError("stud_scale must be greater than zero")
    unscaled = [[float(value) for value in row] for row in matrix]
    for row in range(3):
        unscaled[row][3] /= float(stud_scale)
    return matmul(
        matmul(BLENDER_TO_ROBLOX_BASIS, unscaled),
        ROBLOX_TO_BLENDER_BASIS,
    )


def blender_camera_to_roblox_matrix(
    matrix: Sequence[Sequence[float]], stud_scale: float = 1.0
) -> Matrix4:
    """Convert a native Blender camera without rotating its local camera axes.

    Blender and Roblox cameras both look down local -Z with local +Y as up.
    Only the world/output basis changes; conjugating the matrix would rotate
    the camera's already-compatible local basis a second time.
    """
    if stud_scale <= 0:
        raise ValueError("stud_scale must be greater than zero")
    unscaled = [[float(value) for value in row] for row in matrix]
    for row in range(3):
        unscaled[row][3] /= float(stud_scale)
    return matmul(BLENDER_TO_ROBLOX_BASIS, unscaled)


def roblox_camera_to_blender_matrix(
    matrix_or_components: Sequence[float] | Sequence[Sequence[float]],
    stud_scale: float = 1.0,
) -> Matrix4:
    """Inverse of :func:`blender_camera_to_roblox_matrix`."""
    if (
        len(matrix_or_components) == 12
        and not isinstance(matrix_or_components[0], (list, tuple))
    ):
        source = cframe_to_matrix(matrix_or_components)  # type: ignore[arg-type]
    else:
        source = [
            [float(value) for value in row]
            for row in matrix_or_components  # type: ignore[assignment]
        ]
    converted = matmul(ROBLOX_TO_BLENDER_BASIS, source)
    for row in range(3):
        converted[row][3] *= float(stud_scale)
    return converted


def transform_point(
    matrix: Sequence[Sequence[float]], point: Iterable[float]
) -> list[float]:
    x, y, z = (float(value) for value in point)
    vector = (x, y, z, 1.0)
    return [
        sum(float(matrix[row][column]) * vector[column] for column in range(4))
        for row in range(3)
    ]


def almost_equal(
    left: Sequence[Sequence[float]],
    right: Sequence[Sequence[float]],
    epsilon: float = 1e-7,
) -> bool:
    return all(
        abs(float(left[row][column]) - float(right[row][column])) <= epsilon
        for row in range(4)
        for column in range(4)
    )
