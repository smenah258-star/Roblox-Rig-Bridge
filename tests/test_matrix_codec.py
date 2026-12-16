from __future__ import annotations

import math
import unittest

from blender_extension.matrix_codec import (
    almost_equal,
    blender_camera_to_roblox_matrix,
    blender_to_roblox_matrix,
    cframe_to_matrix,
    matmul,
    matrix_to_cframe,
    rigid_inverse,
    roblox_camera_to_blender_matrix,
    roblox_to_blender_matrix,
    ROBLOX_TO_BLENDER_BASIS,
)


class MatrixCodecTests(unittest.TestCase):
    def test_identity_round_trip(self) -> None:
        identity = [
            0,
            0,
            0,
            1,
            0,
            0,
            0,
            1,
            0,
            0,
            0,
            1,
        ]
        blender = roblox_to_blender_matrix(identity, stud_scale=0.25)
        roblox = blender_to_roblox_matrix(blender, stud_scale=0.25)
        self.assertTrue(almost_equal(cframe_to_matrix(identity), roblox))

    def test_rotated_translation_round_trip(self) -> None:
        angle = math.radians(37.0)
        components = [
            3.5,
            -2.25,
            9.0,
            math.cos(angle),
            0.0,
            math.sin(angle),
            0.0,
            1.0,
            0.0,
            -math.sin(angle),
            0.0,
            math.cos(angle),
        ]
        blender = roblox_to_blender_matrix(components, stud_scale=0.28)
        roblox = blender_to_roblox_matrix(blender, stud_scale=0.28)
        round_trip = matrix_to_cframe(roblox)
        for expected, actual in zip(components, round_trip):
            self.assertAlmostEqual(expected, actual, places=8)

    def test_change_of_basis_preserves_composition(self) -> None:
        left = cframe_to_matrix(
            [1, 2, 3, 1, 0, 0, 0, 0, -1, 0, 1, 0]
        )
        right = cframe_to_matrix(
            [-4, 5, 6, 0, -1, 0, 1, 0, 0, 0, 0, 1]
        )
        composed_then_converted = roblox_to_blender_matrix(
            matmul(left, right), stud_scale=0.5
        )
        converted_then_composed = matmul(
            roblox_to_blender_matrix(left, stud_scale=0.5),
            roblox_to_blender_matrix(right, stud_scale=0.5),
        )
        self.assertTrue(
            almost_equal(composed_then_converted, converted_then_composed)
        )

    def test_native_blender_camera_axes_are_not_double_rotated(self) -> None:
        roblox_camera = blender_camera_to_roblox_matrix(
            ROBLOX_TO_BLENDER_BASIS
        )
        self.assertTrue(
            almost_equal(
                roblox_camera,
                cframe_to_matrix(
                    [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]
                ),
            )
        )

    def test_camera_round_trip_preserves_look_direction(self) -> None:
        angle = math.radians(33.0)
        roblox_camera = cframe_to_matrix(
            [
                7,
                4,
                -12,
                math.cos(angle),
                0,
                math.sin(angle),
                0,
                1,
                0,
                -math.sin(angle),
                0,
                math.cos(angle),
            ]
        )
        blender_camera = roblox_camera_to_blender_matrix(
            roblox_camera, stud_scale=0.5
        )
        recovered = blender_camera_to_roblox_matrix(
            blender_camera, stud_scale=0.5
        )
        self.assertTrue(almost_equal(roblox_camera, recovered))

    def test_motor6d_transform_is_recovered_in_blender_basis(self) -> None:
        part0 = cframe_to_matrix(
            [10, 2, -4, 1, 0, 0, 0, 1, 0, 0, 0, 1]
        )
        c0 = cframe_to_matrix(
            [0, 1, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]
        )
        angle = math.radians(28.0)
        transform = cframe_to_matrix(
            [
                0.2,
                0.0,
                -0.1,
                math.cos(angle),
                -math.sin(angle),
                0,
                math.sin(angle),
                math.cos(angle),
                0,
                0,
                0,
                1,
            ]
        )
        c1 = cframe_to_matrix(
            [0, -1, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]
        )
        part1 = matmul(
            matmul(matmul(part0, c0), transform), rigid_inverse(c1)
        )
        joint_pose = matmul(part1, c1)

        scale = 0.28
        part0_bl = roblox_to_blender_matrix(part0, scale)
        c0_bl = roblox_to_blender_matrix(c0, scale)
        joint_bl = roblox_to_blender_matrix(joint_pose, scale)
        recovered_bl = matmul(
            matmul(rigid_inverse(c0_bl), rigid_inverse(part0_bl)), joint_bl
        )
        expected_bl = roblox_to_blender_matrix(transform, scale)
        self.assertTrue(almost_equal(expected_bl, recovered_bl, epsilon=1e-8))


if __name__ == "__main__":
    unittest.main()
