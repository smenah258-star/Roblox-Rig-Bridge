from __future__ import annotations

from copy import deepcopy


IDENTITY = [
    0.0,
    0.0,
    0.0,
    1.0,
    0.0,
    0.0,
    0.0,
    1.0,
    0.0,
    0.0,
    0.0,
    1.0,
]


def skinned_rig():
    geometry = {
        "vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
        "faces": [[0, 1, 2], [0, 3, 1]],
        "uvs": [[[.1, .2], [1, 0], [0, 1]], [[.8, .9], [1, 0], [0, 1]]],
        "normals": {"values": [[0, 0, 1], [0, 1, 0]], "corners": [[0, 0, 0], [1, 1, 1]]},
        "colors": {"values": [[.4, .8, .2, .75]], "corners": [[0, 0, 0], [0, -1, 0]]},
        "skin": {"bones": ["stem", "tip", "flap"],
                 "weights": [[[0, .25], [1, .75]], [[0, 1]], [[2, 1]], []]},
        "smooth": True,
    }
    base = {"id": "shell", "name": "Surface", "class_name": "MeshPart", "size": [1, 1, 1],
            "cframe": IDENTITY[:], "geometry": geometry, "skinned": True}
    parts, joints = [base], []
    for name, parent, y, x in (("stem", "shell", .5, 0), ("tip", "stem", 2, 0), ("flap", "shell", 1, .5)):
        parent_frame = next(p["cframe"] for p in parts if p["id"] == parent)
        parts.append({"id": name, "name": name, "class_name": "Bone", "size": [1, 1, 1],
                      "cframe": [x, y, 0, *IDENTITY[3:]]})
        joints.append({"id": "bone:" + name, "name": name, "part0_id": parent, "part1_id": name,
                       "c0": [x - parent_frame[0], y - parent_frame[1], 0, *IDENTITY[3:]], "c1": IDENTITY[:]})
    return {"protocol_version": 1, "kind": "rig", "correlation_id": "skin-test", "rig_id": "sampleRig",
            "name": "TestRig", "root_part_id": "shell", "parts": parts, "motors": joints}


def shared_skeleton():
    """Several surfaces using the same Bone hierarchy on an ordinary Part."""
    rig = skinned_rig()
    root = rig["parts"][0]
    geometry = root.pop("geometry")
    root.pop("skinned")
    root.update(name="Pivot", class_name="Part")
    for key in ("body", "detail"):
        rig["parts"].append(dict(id=key, name=key, class_name="MeshPart",
                                 size=[1, 2, 1], cframe=IDENTITY[:], skinned=True,
                                 skin_host_id=root["id"], geometry=deepcopy(geometry)))
        rig["motors"].append(dict(id="link:" + key, name="Link", part0_id=root["id"],
                                  part1_id=key, c0=IDENTITY[:], c1=IDENTITY[:]))
    return rig


def valid_rig() -> dict:
    return {
        "protocol_version": 1,
        "kind": "rig",
        "correlation_id": "test-correlation",
        "rig_id": "test-rig",
        "name": "TestRig",
        "root_part_id": "root",
        "parts": [
            {
                "id": "root",
                "name": "Root",
                "class_name": "Part",
                "size": [2.0, 2.0, 2.0],
                "cframe": deepcopy(IDENTITY),
            },
            {
                "id": "child",
                "name": "Child",
                "class_name": "Part",
                "size": [1.0, 2.0, 1.0],
                "cframe": [
                    0.0,
                    2.0,
                    0.0,
                    1.0,
                    0.0,
                    0.0,
                    0.0,
                    1.0,
                    0.0,
                    0.0,
                    0.0,
                    1.0,
                ],
            },
        ],
        "motors": [
            {
                "id": "motor",
                "name": "RootToChild",
                "part0_id": "root",
                "part1_id": "child",
                "c0": [
                    0.0,
                    1.0,
                    0.0,
                    1.0,
                    0.0,
                    0.0,
                    0.0,
                    1.0,
                    0.0,
                    0.0,
                    0.0,
                    1.0,
                ],
                "c1": [
                    0.0,
                    -1.0,
                    0.0,
                    1.0,
                    0.0,
                    0.0,
                    0.0,
                    1.0,
                    0.0,
                    0.0,
                    0.0,
                    1.0,
                ],
            }
        ],
    }


def valid_animation() -> dict:
    return {
        "protocol_version": 1,
        "kind": "animation",
        "correlation_id": "animation-correlation",
        "rig_id": "test-rig",
        "name": "Wave",
        "fps": 30.0,
        "loop": False,
        "priority": "Action",
        "root_part_id": "root",
        "keyframes": [
            {
                "time": 0.0,
                "poses": [
                    {
                        "part_id": "child",
                        "transform": deepcopy(IDENTITY),
                        "easing_style": "Linear",
                        "easing_direction": "InOut",
                    }
                ],
            }
        ],
    }


def valid_camera_animation() -> dict:
    return {
        "protocol_version": 1,
        "kind": "camera_animation",
        "correlation_id": "camera-correlation",
        "name": "IntroShot",
        "fps": 30.0,
        "loop": False,
        "mode": "TARGET",
        "reference_part_id": "root",
        "reference_part_name": "Root",
        "reference_rig_id": "test-rig",
        "keyframes": [
            {
                "time": 0.0,
                "cframe": deepcopy(IDENTITY),
                "field_of_view": 70.0,
            }
        ],
    }
