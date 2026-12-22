"""Lossless online reduction of rig, camera and cutscene samples before JSON encoding."""
from __future__ import annotations

from .protocol import MAX_KEYFRAMES
from .ui_language import tr

# The sampling budget bounds work in Blender. Wire limits remain unchanged.
MAX_SCENE_SAMPLES = 36_001


def _check_count(count):
    if count > MAX_KEYFRAMES:
        raise ValueError(tr("Дорожка содержит больше {} ключей после удаления повторов. Уменьшите диапазон или увеличьте шаг экспорта.", MAX_KEYFRAMES))


def _shorten(vector):
    # JSON has a single number type. Never round fractional values or convert
    # integers outside the exactly representable range of a Luau double.
    for index, value in enumerate(vector):
        if isinstance(value, float) and value.is_integer() and abs(value) < 2**53:
            vector[index] = int(value)


class TrackWriter:
    """Own a track's freshly sampled keys. Keep both ends of every hold."""

    def __init__(self, keys):
        self.keys = keys
        self._last = None
        self._holding = False

    def append(self, key, follows_player=False):
        # Compare all fields except timestamps, including cut, camera binding,
        # complete pose list, scale and FOV. An attachment can change which
        # keys get rebased even when the evaluated world matrices are equal.
        values = key.copy()
        del values["frame"], values["time"]
        state = (follows_player, values)
        same = not key.get("cut") and state == self._last
        if same and self._holding:
            last = self.keys[-1]
            last["time"], last["frame"] = key["time"], key["frame"]
            return
        _check_count(len(self.keys) + 1)
        self._holding = same
        self._last = state
        if "cframe" in key:
            _shorten(key["cframe"])
        for pose in key.get("poses", ()):
            _shorten(pose["transform"])
        self.keys.append(key)


def sync_transitions(tracks, transitions, start, fps):
    """Keep a common grid for sparse exports containing hand-offs, cuts or scale keys.

    Every writer sampled the same input frames. A missing point can only be
    inside an exact hold, so restore it by reference, without evaluating Blender
    again. Player placement has already been applied on both sides of the hold.
    """
    if not transitions:
        return
    grid = set(transitions)
    for keys in tracks:
        grid.update(key["frame"] for key in keys)
        _check_count(len(grid))
    frames = sorted(grid)
    for keys in tracks:
        if len(keys) == len(frames):
            continue
        aligned = []
        index = 0
        for frame in frames:
            if keys[index]["frame"] == frame:
                aligned.append(keys[index])
                index += 1
            else:
                aligned.append(dict(keys[index - 1], frame=frame, time=round((frame - start) / fps, 9)))
        keys[:] = aligned
