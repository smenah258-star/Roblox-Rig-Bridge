from copy import deepcopy
import math
import random
import unittest

from blender_extension.cinematic_protocol import (
    local_cframe, placed_cframe, sample_frames, apply_player_start,
    validate_scene_payload, validate_cinematic_animation,
)
from blender_extension.matrix_codec import (
    almost_equal, blender_to_roblox_matrix, blender_camera_to_roblox_matrix,
    cframe_to_matrix, identity, matmul, rigid_inverse,
    roblox_to_blender_matrix, roblox_camera_to_blender_matrix,
)
from blender_extension.protocol import validate_payload
from cinematic_samples import valid_scene, valid_cinematic_animation


class PlayerPlacementTests(unittest.TestCase):
    def bundle(self):
        payload = valid_cinematic_animation()
        actor = payload["actors"][0]
        actor["role"] = "PLAYER_PLACEHOLDER"
        initial = [13, 4, -9, 0, 0, 1, 0, 1, 0, -1, 0, 0]
        motion = [2, .5, -1, 0, 0, -1, 0, 1, 0, 1, 0, 0]
        actor["root_motion"]["keyframes"][0]["cframe"] = initial
        actor["root_motion"]["keyframes"][-1]["cframe"] = placed_cframe(initial, motion)
        payload["player_start"] = {"actor_id": actor["id"], "cframe": [-7, 3, 11, -1, 0, 0, 0, 1, 0, 0, 0, -1]}
        eye = payload["cameras"][0]["keyframes"][0]
        eye["player_actor_id"] = actor["id"]
        eye["cframe"] = placed_cframe(initial, [0, 1.5, -.55, 1, 0, 0, 0, 1, 0, 0, 0, 1])
        return payload, initial, motion

    def test_start_is_applied_once_and_root_motion_is_preserved(self):
        payload, initial, motion = self.bundle()
        source = deepcopy(payload)
        apply_player_start(payload)
        actor, target = payload["actors"][0], payload["player_start"]["cframe"]
        self.assertEqual(target, actor["root_motion"]["keyframes"][0]["cframe"])
        self.assertTrue(almost_equal(cframe_to_matrix(motion), cframe_to_matrix(
            local_cframe(target, actor["root_motion"]["keyframes"][-1]["cframe"]))))
        self.assertEqual(source["actors"][0]["animation"], actor["animation"])
        self.assertTrue(validate_cinematic_animation(payload).ok)
        aligned = deepcopy(payload)
        apply_player_start(payload)
        self.assertEqual(aligned, payload)

    def test_attached_camera_moves_with_player_free_camera_npc_and_prop_stay(self):
        payload, initial, _ = self.bundle()
        source = deepcopy(payload)
        apply_player_start(payload)
        target = payload["player_start"]["cframe"]
        self.assertTrue(almost_equal(cframe_to_matrix(payload["cameras"][0]["keyframes"][0]["cframe"]),
            cframe_to_matrix(placed_cframe(target, local_cframe(initial, source["cameras"][0]["keyframes"][0]["cframe"])))))
        self.assertEqual(source["cameras"][0]["keyframes"][-1], payload["cameras"][0]["keyframes"][-1])
        self.assertEqual(source["actors"][1], payload["actors"][1])
        self.assertEqual(source["animated_props"], payload["animated_props"])

    def test_initial_manual_rig_placement_cancels_including_rotation(self):
        payload, _, _ = self.bundle()
        moved = deepcopy(payload)
        placement = [90, -32, 14, 0, 1, 0, -1, 0, 0, 0, 0, 1]
        for key in moved["actors"][0]["root_motion"]["keyframes"]:
            key["cframe"] = placed_cframe(placement, key["cframe"])
        eye = moved["cameras"][0]["keyframes"][0]
        eye["cframe"] = placed_cframe(placement, eye["cframe"])
        apply_player_start(payload)
        apply_player_start(moved)
        tracks = [(payload["actors"][0]["root_motion"], moved["actors"][0]["root_motion"]),
                  (payload["cameras"][0], moved["cameras"][0])]
        for first, second in tracks:
            for key, moved_key in zip(first["keyframes"], second["keyframes"]):
                self.assertTrue(almost_equal(cframe_to_matrix(key["cframe"]), cframe_to_matrix(moved_key["cframe"])))
                moved_key["cframe"] = key["cframe"].copy()
        self.assertEqual(payload, moved)

    def test_no_external_start_retains_authored_placement(self):
        payload, _, _ = self.bundle()
        payload.pop("player_start")
        original = deepcopy(payload)
        apply_player_start(payload)
        self.assertEqual(original, payload)

    def test_bound_rigid_and_skeletal_props_share_placement_once(self):
        payload, initial, _ = self.bundle()
        skeletal = payload["actors"][1]
        skeletal["role"] = "ANIMATED_PROP"
        prop = payload["animated_props"][0]
        source = deepcopy(payload)
        options = {"following_actors": {skeletal["id"]}, "following_props": {prop["id"]}}
        apply_player_start(payload, **options)
        target = payload["player_start"]["cframe"]
        for original, moved in ((source["actors"][1]["root_motion"], skeletal["root_motion"]),
                                (source["animated_props"][0], prop)):
            for a, b in zip(original["keyframes"], moved["keyframes"]):
                self.assertTrue(almost_equal(cframe_to_matrix(b["cframe"]),
                    cframe_to_matrix(placed_cframe(target, local_cframe(initial, a["cframe"])))))
        self.assertEqual(source["actors"][1]["animation"], skeletal["animation"])
        aligned = deepcopy(payload)
        apply_player_start(payload, **options)
        self.assertEqual(aligned, payload)
        self.assertTrue(validate_cinematic_animation(payload).ok)

    def test_player_start_moves_only_the_samples_held_by_the_player(self):
        payload, initial, _ = self.bundle()
        prop = payload["animated_props"][0]
        skeletal = payload["actors"][1]
        skeletal["role"] = "ANIMATED_PROP"
        source = deepcopy(payload)
        rigid_keys = prop["keyframes"]
        skeletal_keys = skeletal["root_motion"]["keyframes"]
        apply_player_start(
            payload,
            following_props={prop["id"]: {rigid_keys[0]["frame"]}},
            following_actors={skeletal["id"]: {skeletal_keys[-1]["frame"]}},
        )
        target = payload["player_start"]["cframe"]
        original_rigid = source["animated_props"][0]["keyframes"]
        original_skeletal = source["actors"][1]["root_motion"]["keyframes"]
        self.assertEqual(rigid_keys[0]["cframe"], placed_cframe(target, local_cframe(initial, original_rigid[0]["cframe"])))
        self.assertEqual(rigid_keys[-1], original_rigid[-1])
        self.assertEqual(skeletal_keys[0], original_skeletal[0])
        self.assertEqual(skeletal_keys[-1]["cframe"], placed_cframe(target, local_cframe(initial, original_skeletal[-1]["cframe"])))


class CinematicValidationTests(unittest.TestCase):
    def test_camera_player_binding_is_validated_and_camera_only(self):
        payload = valid_cinematic_animation()
        key = payload["cameras"][0]["keyframes"][0]
        key["player_actor_id"] = payload["actors"][0]["id"]
        self.assertTrue(validate_cinematic_animation(payload).ok)
        key["player_actor_id"] = "missing"
        self.assertFalse(validate_cinematic_animation(payload).ok)
        key.pop("player_actor_id")
        payload["animated_props"][0]["keyframes"][0]["player_actor_id"] = payload["actors"][0]["id"]
        self.assertFalse(validate_cinematic_animation(payload).ok)

    def test_player_start_is_optional_local_transform_for_one_player(self):
        payload = valid_cinematic_animation()
        actor = payload["actors"][0]
        actor["role"] = "PLAYER_PLACEHOLDER"
        payload["player_start"] = {"actor_id": actor["id"], "cframe": actor["root_motion"]["keyframes"][0]["cframe"].copy()}
        self.assertTrue(validate_cinematic_animation(payload).ok)
        payload["player_start"]["actor_id"] = "missing"
        self.assertFalse(validate_cinematic_animation(payload).ok)
        payload["player_start"]["actor_id"] = actor["id"]
        payload["player_start"]["cframe"][4] = 8
        self.assertFalse(validate_cinematic_animation(payload).ok)
        payload.pop("player_start")
        self.assertTrue(validate_cinematic_animation(payload).ok)
        other = deepcopy(actor)
        other["id"], other["animation"]["rig_id"] = "other-player", "other-rig"
        payload["actors"].append(other)
        self.assertFalse(validate_cinematic_animation(payload).ok)

    def test_camera_cuts_are_optional_boolean_and_camera_only(self):
        payload = valid_cinematic_animation()
        payload["cameras"][0]["keyframes"][-1]["cut"] = True
        self.assertTrue(validate_cinematic_animation(payload).ok)
        payload["cameras"][0]["keyframes"][-1]["cut"] = "yes"
        self.assertFalse(validate_cinematic_animation(payload).ok)
        payload["cameras"][0]["keyframes"][-1].pop("cut")
        payload["animated_props"][0]["keyframes"][-1]["cut"] = True
        self.assertFalse(validate_cinematic_animation(payload).ok)

    def test_generic_player_preview_binding_requires_rigid_rest_and_joints(self):
        payload = valid_cinematic_animation()
        rig = valid_scene()["actors"][0]["rig"]
        actor = payload["actors"][0]
        actor["part_bindings"] = [{"id": p["id"], "name": p["name"], "size": p["size"],
            "rest_transform": p["cframe"], **next(({"parent_id": m["part0_id"], "joint_c0": m["c0"], "joint_c1": m["c1"]}
                for m in rig["motors"] if m["part1_id"]==p["id"]),{})} for p in rig["parts"]]
        self.assertTrue(validate_cinematic_animation(payload).ok)
        child = actor["part_bindings"][1]
        root_binding = actor["part_bindings"][0]
        root_rest = root_binding.pop("rest_transform")
        self.assertFalse(validate_cinematic_animation(payload).ok)
        root_binding["rest_transform"] = root_rest
        child.pop("joint_c1")
        self.assertFalse(validate_cinematic_animation(payload).ok)
        child["joint_c1"] = rig["motors"][0]["c1"]
        child["size"][0] = 0
        self.assertFalse(validate_cinematic_animation(payload).ok)

    def test_scene_and_bundle_use_dispatch_without_breaking_v1(self):
        for payload in (valid_scene(), valid_cinematic_animation()):
            result = validate_payload(payload)
            self.assertTrue(result.ok, result.errors)

    def reject_scene(self, change, text):
        payload = valid_scene()
        change(payload)
        result = validate_scene_payload(payload)
        self.assertFalse(result.ok)
        self.assertTrue(any(text in error for error in result.errors), result.errors)

    def test_no_controller_or_motors_needed_for_environment(self):
        payload = valid_scene()
        payload["actors"] = []
        self.assertTrue(validate_scene_payload(payload).ok)

    def test_missing_origin(self):
        self.reject_scene(lambda p: p.pop("origin"), "Virtual scene frame")

    def test_rotated_absolute_origin_is_rejected(self):
        self.reject_scene(lambda p: p["origin"]["cframe"].__setitem__(0, 8300), "identity")

    def test_studio_axes_are_optional_and_rotation_only(self):
        axes = [1, 0, 0, 0, 0, -1, 0, 1, 0]
        self.assertTrue(validate_scene_payload(dict(valid_scene(), studio_rotation=axes)).ok)
        for bad in (None, "rotated", [0, 0, 0, *axes], [0] * 9, [-1, *axes[1:]],
                    [2, *axes[1:]], [float("nan"), *axes[1:]], [1, 1, *axes[2:]]):
            self.reject_scene(lambda p: p.update(studio_rotation=bad), "studio_rotation")

    def test_duplicate_actor_ids(self):
        self.reject_scene(lambda p: p["actors"][1].__setitem__("id", "player"), "duplicate identifier")

    def test_duplicate_rig_ids(self):
        self.reject_scene(lambda p: p["actors"][1]["rig"].__setitem__("rig_id", "test-rig"), "duplicate rig")

    def test_unsupported_static_actor(self):
        self.reject_scene(lambda p: p["actors"][0]["rig"].__setitem__("motors", []), "Motor6D")

    def test_static_scripts_and_controllers_rejected(self):
        self.reject_scene(lambda p: p["environment"]["nodes"][0].__setitem__("class_name", "ModuleScript"), "visual geometry")
        self.reject_scene(lambda p: p["environment"]["nodes"][0].__setitem__("animation_controller", {}), "cannot contain")

    def test_environment_actor_overlap(self):
        self.reject_scene(lambda p: p["environment"]["nodes"][0].__setitem__("id", "root"), "duplicate")

    def test_hierarchy_cycles_and_missing_parent(self):
        self.reject_scene(lambda p: p["environment"]["nodes"][0].__setitem__("parent_id", "floor"), "cycle")
        self.reject_scene(lambda p: p["environment"]["nodes"][0].__setitem__("parent_id", "missing"), "missing parent")

    def test_mirrored_file_mesh_in_actor_and_environment(self):
        scene = valid_scene()
        for node in (scene["actors"][0]["rig"]["parts"][0], scene["environment"]["nodes"][0]):
            node["visual"] = {"kind": "special_mesh", "mesh_type": "FileMesh", "scale": [-1, 2, 1]}
        result = validate_scene_payload(scene)
        self.assertTrue(result.ok, result.errors)
        scene["environment"]["nodes"][0]["visual"]["scale"][1] = 0
        self.assertFalse(validate_scene_payload(scene).ok)

    def test_negative_scale_and_nonrigid_rotation(self):
        self.reject_scene(lambda p: p["environment"]["nodes"][0].__setitem__("visual", {"kind": "special_mesh", "mesh_type": "Brick", "scale": [-1, 1, 1]}), "greater than zero")
        self.reject_scene(lambda p: p["environment"]["nodes"][0]["local_transform"].__setitem__(3, 2), "rigid")
        self.reject_scene(lambda p: p["actors"][0]["rig"]["parts"][0].__setitem__("visual", {"kind": "special_mesh", "mesh_type": "Brick", "scale": [-1, 1, 1]}), "greater than zero")

    def test_groups_cannot_masquerade_as_geometry(self):
        self.reject_scene(lambda p: p["environment"]["nodes"][1].__setitem__("size", [1, 1, 1]), "part geometry fields")

    def test_camera_required_only_when_enabled(self):
        self.reject_scene(lambda p: p.__setitem__("cameras", []), "add a camera")
        payload = valid_scene()
        payload["cameras"], payload["export_camera"] = [], False
        self.assertTrue(validate_scene_payload(payload).ok)

    def test_version_and_absolute_rig_space(self):
        self.reject_scene(lambda p: p.__setitem__("scene_version", 99), "unsupported metadata")
        self.reject_scene(lambda p: p["actors"][0]["rig"].pop("coordinate_space"), "scene-local")

    def test_bad_payloads_report_errors(self):
        for value in (None, [], {}, "scene"):
            self.assertFalse(validate_scene_payload(value).ok)
            self.assertFalse(validate_cinematic_animation(value).ok)
        for field, value in (("role", []), ("rig_type", {})):
            payload = valid_scene()
            payload["actors"][0][field] = value
            self.assertFalse(validate_scene_payload(payload).ok)
        payload = valid_scene()
        payload["environment"]["nodes"][0]["class_name"] = []
        self.assertFalse(validate_scene_payload(payload).ok)

    def test_rigid_prop_scale_is_optional_and_positive(self):
        payload = valid_cinematic_animation()
        key = payload["animated_props"][0]["keyframes"][0]
        key["scale"] = [1, .5, 2]
        self.assertTrue(validate_cinematic_animation(payload).ok)
        for value in (0, [1, 1], [1, 0, 1], [-1, 2, 3], [1, 2, float("inf")], [1, True, 3], [1, 2, 1e39]):
            key["scale"] = value
            self.assertFalse(validate_cinematic_animation(payload).ok)
        for item in ("actors", "cameras"):
            payload = valid_cinematic_animation()
            track = payload[item][0]
            track.get("root_motion", track)["keyframes"][0]["scale"] = [2, 2, 2]
            self.assertFalse(validate_cinematic_animation(payload).ok)

    def test_common_clock_cannot_drift(self):
        payload = valid_cinematic_animation()
        payload["actors"][1]["animation"]["fps"] = 24
        self.assertFalse(validate_cinematic_animation(payload).ok)
        payload = valid_cinematic_animation()
        payload["cameras"][0]["keyframes"][0]["time"] = 0.2
        self.assertFalse(validate_cinematic_animation(payload).ok)
        payload = valid_cinematic_animation()
        payload["animated_props"][0]["keyframes"].pop()
        self.assertTrue(validate_cinematic_animation(payload).ok)
        payload["actors"][0]["animation"]["keyframes"][0]["time"] = 0.1
        self.assertFalse(validate_cinematic_animation(payload).ok)

    def test_environment_never_enters_animation_payload(self):
        payload = valid_cinematic_animation()
        payload["environment"] = {"nodes": []}
        self.assertFalse(validate_cinematic_animation(payload).ok)

    def test_empty_animation_rejected_but_prop_and_camera_only_allowed(self):
        payload = valid_cinematic_animation()
        payload["actors"], payload["animated_props"], payload["export_camera"] = [], [], False
        self.assertTrue(validate_cinematic_animation(payload).ok)
        payload["cameras"] = []
        self.assertIn("Nothing to export", str(validate_cinematic_animation(payload).errors))
        payload["animated_props"] = valid_cinematic_animation()["animated_props"]
        self.assertTrue(validate_cinematic_animation(payload).ok)

    def test_timeline_endpoint_and_no_event_payload(self):
        self.assertEqual([7, 11, 15, 17], sample_frames(7, 17, 4))
        self.assertEqual([0], sample_frames(0, 0))
        for values in ((1, 0, 1), (0, 10, 0), (0, 10001, 1), (0.5, 3, 1)):
            with self.assertRaises(ValueError):
                sample_frames(*values)
        self.assertNotIn("events", valid_scene())
        self.assertNotIn("events", valid_cinematic_animation())

    def test_shorter_tracks_and_automatic_duration_are_accepted(self):
        payload = valid_cinematic_animation()
        payload["duration"] = 999
        payload["actors"][0]["animation"]["keyframes"].pop()
        payload["actors"][1]["root_motion"]["keyframes"].pop()
        payload["animated_props"][0]["keyframes"].pop()
        self.assertTrue(validate_cinematic_animation(payload).ok)
        payload["cameras"][0]["keyframes"][1]["frame"] = 60
        payload["cameras"][0]["keyframes"][1]["time"] = 2
        self.assertTrue(validate_cinematic_animation(payload).ok)

    def test_player_placeholder_has_standard_r6_rest_and_joint_names(self):
        from blender_extension.player_placeholder import player_placeholder_payload
        from blender_extension.protocol import validate_rig_payload
        from blender_extension.matrix_codec import cframe_to_matrix
        rig = player_placeholder_payload()
        self.assertTrue(validate_rig_payload(rig).ok)
        self.assertEqual(7, len(rig["parts"]))
        self.assertEqual(6, len(rig["motors"]))
        self.assertEqual("PLAYER_PLACEHOLDER", rig["name"])
        parts = {part["id"]: part for part in rig["parts"]}
        for motor in rig["motors"]:
            first = matmul(cframe_to_matrix(parts[motor["part0_id"]]["cframe"]), cframe_to_matrix(motor["c0"]))
            second = matmul(cframe_to_matrix(parts[motor["part1_id"]]["cframe"]), cframe_to_matrix(motor["c1"]))
            self.assertTrue(almost_equal(first, second))


class CinematicTransformTests(unittest.TestCase):
    def test_large_tilted_origin_relocation_camera_and_geometry(self):
        rng = random.Random(817)
        for _ in range(60):
            angle = rng.uniform(-math.pi, math.pi)
            c, s = math.cos(angle), math.sin(angle)
            origin = [8300, 25, -4200, c, -s, 0, s, c, 0, 0, 0, 1]
            anchor = [-2700, 123, 9910, 0, 0, 1, 0, 1, 0, -1, 0, 0]
            local = [rng.uniform(-10, 10), 2, -8, c, 0, s, 0, 1, 0, -s, 0, c]
            world = placed_cframe(origin, local)
            recovered = local_cframe(origin, world)
            for a, b in zip(local, recovered):
                self.assertAlmostEqual(a, b, places=8)
            scale = 0.28
            for forward, backward in (
                (roblox_to_blender_matrix, blender_to_roblox_matrix),
                (roblox_camera_to_blender_matrix, blender_camera_to_roblox_matrix)):
                exported = backward(forward(recovered, scale), scale)
                expected = matmul(cframe_to_matrix(anchor), cframe_to_matrix(local))
                relocated = matmul(cframe_to_matrix(anchor), exported)
                self.assertTrue(almost_equal(expected, relocated, epsilon=1e-8))

    def test_motor6d_transform_cancels_scene_and_runtime_origins(self):
        from sample_payloads import valid_rig
        rig = valid_rig()
        c0, c1 = (cframe_to_matrix(rig["motors"][0][key]) for key in ("c0", "c1"))
        transform = cframe_to_matrix([0.2, 0, -0.3, 0, -1, 0, 1, 0, 0, 0, 0, 1])
        for anchor in ([8300,25,-4200,0,0,1,0,1,0,-1,0,0], [-5,12,9,1,0,0,0,0,-1,0,1,0]):
            parent = cframe_to_matrix(anchor)
            child = matmul(matmul(matmul(parent, c0), transform), rigid_inverse(c1))
            recovered = matmul(matmul(matmul(rigid_inverse(c0), rigid_inverse(parent)), child), c1)
            self.assertTrue(almost_equal(transform, recovered))


if __name__ == "__main__":
    unittest.main()
