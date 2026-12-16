from __future__ import annotations

from copy import deepcopy
import unittest

from blender_extension.protocol import (
    resolved_geometry,
    validate_animation_payload,
    validate_camera_animation_payload,
    validate_rig_payload,
)
from sample_payloads import shared_skeleton, skinned_rig, valid_animation, valid_camera_animation, valid_rig


class RigValidationTests(unittest.TestCase):
    def test_shared_skin_requires_a_real_host_and_matching_palette(self):
        payload = shared_skeleton()
        self.assertTrue(validate_rig_payload(payload).ok)
        for invalid in ("missing", "body", "tip", None, []):
            bad = deepcopy(payload)
            bad["parts"][-1]["skin_host_id"] = invalid
            self.assertFalse(validate_rig_payload(bad).ok, invalid)
        payload["parts"][-1]["geometry"]["skin"]["bones"][0] = "body"
        self.assertFalse(validate_rig_payload(payload).ok)

    def test_valid_rig_is_accepted(self) -> None:
        result = validate_rig_payload(valid_rig())
        self.assertTrue(result.ok, result.errors)

    def test_mesh_references_are_direct_and_keep_the_weld_host(self) -> None:
        payload = valid_rig()
        parts = payload["parts"]
        parts[0]["geometry"] = {"vertices": [[0, 0, 0], [0, 1, 0], [1, 0, 0]], "faces": [[0, 1, 2]]}
        parts[1]["geometry_ref"] = "root"
        parts.append({**parts[1], "id": "badge", "name": "Badge", "rigid_parent_id": "child"})
        result = validate_rig_payload(payload)
        self.assertTrue(result.ok, result.errors)
        expanded = resolved_geometry(parts)
        self.assertIs(expanded[-1]["geometry"], parts[0]["geometry"])
        self.assertEqual(expanded[-1]["rigid_parent_id"], "child")
        self.assertNotIn("geometry", parts[-1])
        for key, value in (("geometry_ref", "child"), ("geometry_ref", "missing"),
                           ("rigid_parent_id", "badge"), ("rigid_parent_id", "missing"),
                           ("geometry", parts[0]["geometry"])):
            invalid = deepcopy(payload)
            invalid["parts"][-1][key] = value
            self.assertFalse(validate_rig_payload(invalid).ok, key)

    def test_skinned_geometry_cannot_supply_a_rigid_copy(self) -> None:
        payload = skinned_rig()
        payload["parts"].append({**valid_rig()["parts"][0], "geometry_ref": "shell"})
        self.assertTrue(any("geometry_ref" in msg for msg in validate_rig_payload(payload).errors))

    def test_second_parent_is_rejected(self) -> None:
        payload = valid_rig()
        payload["motors"].append(
            {
                **deepcopy(payload["motors"][0]),
                "id": "second",
                "name": "SecondParent",
            }
        )
        result = validate_rig_payload(payload)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("already has parent" in error for error in result.errors),
            result.errors,
        )

    def test_cycle_is_rejected(self) -> None:
        payload = valid_rig()
        payload["motors"].append(
            {
                "id": "back",
                "name": "Back",
                "part0_id": "child",
                "part1_id": "root",
                "c0": deepcopy(payload["motors"][0]["c0"]),
                "c1": deepcopy(payload["motors"][0]["c1"]),
            }
        )
        result = validate_rig_payload(payload)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("cycle detected" in error for error in result.errors),
            result.errors,
        )

    def test_out_of_range_face_is_rejected(self) -> None:
        payload = valid_rig()
        payload["parts"][1]["geometry"] = {
            "vertices": [[0.0, 0.0, 0.0]],
            "faces": [[0, 1, 0]],
        }
        result = validate_rig_payload(payload)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("out of range" in error for error in result.errors),
            result.errors,
        )

    def test_embedded_texture_reference_is_accepted(self) -> None:
        payload = valid_rig()
        payload["textures"] = [
            {
                "id": "rbxassetid://123",
                "width": 1,
                "height": 1,
                "rgba_base64": "/wAA/w==",
            }
        ]
        payload["parts"][0]["texture_ref"] = "rbxassetid://123"
        payload["parts"][0]["material"] = "SmoothPlastic"
        payload["parts"][0]["reflectance"] = 0.25
        result = validate_rig_payload(payload)
        self.assertTrue(result.ok, result.errors)


class AnimationValidationTests(unittest.TestCase):
    def test_valid_animation_is_accepted(self) -> None:
        result = validate_animation_payload(valid_animation())
        self.assertTrue(result.ok, result.errors)

    def test_unsorted_keyframes_are_rejected(self) -> None:
        payload = valid_animation()
        second = deepcopy(payload["keyframes"][0])
        payload["keyframes"][0]["time"] = 1.0
        second["time"] = 0.5
        payload["keyframes"].append(second)
        result = validate_animation_payload(payload)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("must be sorted" in error for error in result.errors),
            result.errors,
        )


class CameraValidationTests(unittest.TestCase):
    def test_valid_camera_animation_is_accepted(self) -> None:
        result = validate_camera_animation_payload(valid_camera_animation())
        self.assertTrue(result.ok, result.errors)

    def test_invalid_camera_mode_is_rejected(self) -> None:
        payload = valid_camera_animation()
        payload["mode"] = "ORBIT_BUT_NOT_DEFINED"
        result = validate_camera_animation_payload(payload)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("mode" in error for error in result.errors),
            result.errors,
        )

    def test_invalid_camera_fov_is_rejected(self) -> None:
        payload = valid_camera_animation()
        payload["keyframes"][0]["field_of_view"] = 200.0
        result = validate_camera_animation_payload(payload)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("field_of_view" in error for error in result.errors),
            result.errors,
        )


if __name__ == "__main__":
    unittest.main()
