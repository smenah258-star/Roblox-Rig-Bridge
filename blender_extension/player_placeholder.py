"""Standard R6 staging template; runtime chooses the actual character binding."""

import uuid

from .matrix_codec import identity, matrix_to_cframe


def player_placeholder_payload():
    def guid():
        return str(uuid.uuid4())

    def cf(position, rotation=None):
        result = identity()
        if rotation:
            for i in range(3):
                result[i][:3] = rotation[i]
        for i in range(3):
            result[i][3] = position[i]
        return matrix_to_cframe(result)

    ids = {name: guid() for name in ("HumanoidRootPart", "Torso", "Head", "Left Arm", "Right Arm", "Left Leg", "Right Leg")}
    specs = [
        ("HumanoidRootPart", [2,2,1], [0,3,0]), ("Torso", [2,2,1], [0,3,0]),
        ("Head", [2,1,1], [0,4.5,0]), ("Left Arm", [1,2,1], [-1.5,3,0]),
        ("Right Arm", [1,2,1], [1.5,3,0]), ("Left Leg", [1,2,1], [-0.5,1,0]),
        ("Right Leg", [1,2,1], [0.5,1,0]),
    ]
    root_basis = [[-1,0,0],[0,0,1],[0,1,0]]
    left_basis = [[0,0,-1],[0,1,0],[1,0,0]]
    right_basis = [[0,0,1],[0,1,0],[-1,0,0]]
    joints = [
        ("RootJoint","HumanoidRootPart","Torso",[0,0,0],[0,0,0],root_basis),
        ("Neck","Torso","Head",[0,1,0],[0,-0.5,0],root_basis),
        ("Left Shoulder","Torso","Left Arm",[-1,0.5,0],[0.5,0.5,0],left_basis),
        ("Right Shoulder","Torso","Right Arm",[1,0.5,0],[-0.5,0.5,0],right_basis),
        ("Left Hip","Torso","Left Leg",[-1,-1,0],[-0.5,1,0],left_basis),
        ("Right Hip","Torso","Right Leg",[1,-1,0],[0.5,1,0],right_basis),
    ]
    return {
        "protocol_version": 1, "kind": "rig", "coordinate_space": "SCENE_LOCAL",
        "correlation_id": guid(), "rig_id": guid(), "name": "PLAYER_PLACEHOLDER",
        "root_part_id": ids["HumanoidRootPart"],
        "parts": [{"id": ids[name], "name": name, "class_name": "Part", "size": size,
                   "cframe": cf(position), "transparency": float(name == "HumanoidRootPart"),
                   "color": [0.5,0.6,0.8]} for name, size, position in specs],
        "motors": [{"id": guid(), "name": name, "part0_id": ids[a], "part1_id": ids[b],
                    "c0": cf(c0, basis), "c1": cf(c1, basis)}
                   for name, a, b, c0, c1, basis in joints],
    }
