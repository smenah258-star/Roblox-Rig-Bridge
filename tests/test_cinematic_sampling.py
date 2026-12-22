"""Dense input is evaluated at the authored rate even when output tracks are sparse."""
import json
import unittest
from copy import deepcopy

from blender_extension.cinematic_protocol import sample_frames
from blender_extension.cinematic_sampling import MAX_SCENE_SAMPLES, TrackWriter, sync_transitions
from blender_extension.protocol import MAX_KEYFRAMES


def key(frame, x=0.0, **fields):
    return dict(frame=frame, time=round(frame/60, 9), cframe=[x, 0., 0., 1., 0., 0., 0., 1., 0., 0., 0., 1.], **fields)


def write(items):
    keys = []
    writer = TrackWriter(keys)
    for item in items:
        writer.append(item)
    return keys


class SamplingTests(unittest.TestCase):
    def test_hold_endpoints_and_tiny_motion(self):
        values = [1., 1., 1., 1., 1.000000001, 1., 1., 1., 2., 2.]
        original = [key(i, x) for i, x in enumerate(values)]
        keys = write(deepcopy(original))
        self.assertEqual([k["frame"] for k in keys], [0, 3, 4, 5, 7, 8, 9])
        for item in json.loads(json.dumps(keys)):
            self.assertEqual(item, original[item["frame"]])
        self.assertEqual(write([key(0)]), [key(0)])

    def test_camera_scale_and_attachments(self):
        cameras = write([key(i, field_of_view=70 + (i == 4), cut=i in (5, 6),
                              player_actor_id="A" if i < 3 else "B") for i in range(11)])
        self.assertEqual([k["frame"] for k in cameras], [0, 2, 3, 4, 5, 6, 7, 10])
        sizes = write([key(i, scale=[1, 1 + (i == 4), 1]) for i in range(9)])
        self.assertEqual([k["frame"] for k in sizes], [0, 3, 4, 5, 8])
        props = []
        writer = TrackWriter(props)
        for i in range(10):
            writer.append(key(i), 3 <= i <= 6)
        self.assertEqual([k["frame"] for k in props], [0, 2, 3, 6, 7, 9])

    def test_joint_changes_preserve_values(self):
        poses = [dict(frame=i, time=i/60, poses=[
            dict(part_id="A", transform=key(i)["cframe"]),
            dict(part_id="B", transform=key(i, 1e-9 if i == 3 else 0.)["cframe"])]) for i in range(8)]
        self.assertEqual(write(deepcopy(poses)), [poses[i] for i in [0, 2, 3, 4, 7]])

    def test_sparse_grid_retains_both_sides_of_cut(self):
        frozen = write([key(i) for i in range(14)])
        moving = write([key(i, 3. if i == 10 else 0.) for i in range(14)])
        sync_transitions([frozen, moving], {3, 4}, 0, 60)
        frames = [0, 3, 4, 9, 10, 11, 13]
        self.assertEqual(frozen, [key(i) for i in frames])
        self.assertEqual(moving, [key(i, 3. if i == 10 else 0.) for i in frames])

    def test_long_hold_and_dense_limit_are_separate(self):
        frames = sample_frames(17, 17 + 36000, max_samples=MAX_SCENE_SAMPLES)
        self.assertEqual(len(frames), 36001)
        keys = write(key(i) for i in frames)
        self.assertEqual(keys, [key(17), key(36017)])
        with self.assertRaises(ValueError):
            sample_frames(0, MAX_SCENE_SAMPLES, max_samples=MAX_SCENE_SAMPLES)
        with self.assertRaisesRegex(ValueError, str(MAX_KEYFRAMES)):
            write(key(i, float(i)) for i in range(MAX_KEYFRAMES+1))
        # The final sample must replace the old end of the hold even at capacity.
        full = write(key(i, float(min(i, MAX_KEYFRAMES-2))) for i in range(MAX_KEYFRAMES+2))
        self.assertEqual((len(full), full[-1]["frame"]), (MAX_KEYFRAMES, MAX_KEYFRAMES+1))
