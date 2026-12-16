from __future__ import annotations

import unittest

from blender_extension.ik_logic import (
    automatic_chain_length,
    is_limb_end,
    terminal_uses_parent_solver,
)


class IKLogicTests(unittest.TestCase):
    def test_r15_hands_and_feet_are_detected(self) -> None:
        self.assertTrue(is_limb_end("LeftHand"))
        self.assertTrue(is_limb_end("RightFoot"))
        self.assertTrue(is_limb_end("custom_left_wrist"))

    def test_r6_arm_and_leg_are_detected(self) -> None:
        self.assertTrue(is_limb_end("Left Arm"))
        self.assertTrue(is_limb_end("Right Leg"))

    def test_head_and_accessories_are_not_limbs(self) -> None:
        self.assertFalse(is_limb_end("Head"))
        self.assertFalse(is_limb_end("Accessory"))
        self.assertFalse(is_limb_end("IK_LeftHand"))

    def test_r15_chain_uses_three_bones(self) -> None:
        self.assertEqual(
            3,
            automatic_chain_length(
                "LeftHand", ["LeftLowerArm", "LeftUpperArm", "UpperTorso"]
            ),
        )

    def test_r6_chain_stops_before_torso(self) -> None:
        self.assertEqual(
            1,
            automatic_chain_length("Left Arm", ["Torso", "HumanoidRootPart"]),
        )

    def test_r15_terminal_uses_forearm_or_shin_as_solver(self) -> None:
        self.assertTrue(terminal_uses_parent_solver("LeftHand"))
        self.assertTrue(terminal_uses_parent_solver("RightFoot"))
        self.assertTrue(terminal_uses_parent_solver("custom_wrist"))
        self.assertFalse(terminal_uses_parent_solver("Left Arm"))


if __name__ == "__main__":
    unittest.main()
