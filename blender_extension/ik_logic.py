"""Blender-independent naming heuristics for automatic limb IK."""

from __future__ import annotations

import re


_CENTRAL_TOKENS = (
    "root",
    "torso",
    "chest",
    "spine",
    "hips",
    "hip",
    "pelvis",
)
_END_TOKENS = ("hand", "wrist", "foot", "ankle")
_R6_ENDINGS = ("arm", "leg")


def normalized_bone_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.casefold())


def is_central_bone(name: str) -> bool:
    normalized = normalized_bone_name(name)
    return any(token in normalized for token in _CENTRAL_TOKENS)


def is_limb_end(name: str) -> bool:
    normalized = normalized_bone_name(name)
    if normalized.startswith(("ik", "pole")):
        return False
    if any(token in normalized for token in _END_TOKENS):
        return True
    return normalized.endswith(_R6_ENDINGS) and (
        "left" in normalized or "right" in normalized
    )


def terminal_uses_parent_solver(name: str) -> bool:
    """Hands/feet mark the target joint; their parent is the IK solver bone."""
    normalized = normalized_bone_name(name)
    return any(token in normalized for token in _END_TOKENS)


def automatic_chain_length(end_name: str, parent_names: list[str]) -> int:
    """Return a conservative 1..3-bone IK chain length."""
    count = 1
    for parent_name in parent_names:
        if count >= 3 or is_central_bone(parent_name):
            break
        count += 1
    return count
