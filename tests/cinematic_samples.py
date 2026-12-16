from copy import deepcopy

from sample_payloads import valid_rig, valid_animation, IDENTITY


def visual_node(identifier="floor", name="Floor", parent=None, transform=None):
    return {"id": identifier, "name": name, "class_name": "Part",
            "roblox_path": "Workspace.Room." + name, "parent_id": parent,
            "size": [12.0, 1.0, 16.0], "local_transform": transform or deepcopy(IDENTITY),
            "color": [0.4, 0.5, 0.6], "material": "Concrete"}


def valid_scene():
    rig = valid_rig()
    rig["coordinate_space"] = "SCENE_LOCAL"
    second = deepcopy(rig)
    second["rig_id"] = "actorB-rig"
    second["name"] = "ActorB"
    second["root_part_id"] = "actorB-root"
    for part in second["parts"]:
        part["id"] = "actorB-" + part["id"]
        part["cframe"][0] += 5.0
    for motor in second["motors"]:
        motor["id"] = "actorB-" + motor["id"]
        motor["part0_id"] = "actorB-" + motor["part0_id"]
        motor["part1_id"] = "actorB-" + motor["part1_id"]
    prop_transform = deepcopy(IDENTITY)
    prop_transform[:3] = [2, 0, -4]
    room = {"id": "room", "name": "Room", "class_name": "Model", "roblox_path": "Workspace.Room",
            "local_transform": deepcopy(IDENTITY)}
    return {"protocol_version": 1, "scene_version": 2, "kind": "cinematic_scene",
            "coordinate_space": "SCENE_LOCAL", "correlation_id": "scene-test",
            "scene_id": "cinematic-test", "name": "CinematicScene", "fps": 30.0,
            "frame_start": 0, "frame_end": 30, "duration": 1.0,
            "origin": {"id": "origin", "name": "SceneOrigin", "cframe": deepcopy(IDENTITY)},
            "actors": [
                {"id": "player", "name": "PLAYER_PLACEHOLDER", "role": "PLAYER_PLACEHOLDER", "rig_type": "MOTOR6D", "rig": rig},
                {"id": "actorB", "name": "ActorB", "role": "ACTOR", "rig_type": "MOTOR6D", "rig": second}],
            "environment": {"nodes": [visual_node(parent="room"), room], "textures": []},
            "animated_props": [{"id": "testProp", "name": "TestProp", "local_transform": prop_transform,
                "nodes": [visual_node("testProp-mesh", "TestPropMesh", transform=prop_transform)], "textures": []}],
            "cameras": [{"id": "camera", "name": "Camera", "local_transform": [3, 4, 8, *IDENTITY[3:]], "field_of_view": 70.0}],
            "export_camera": True}


def valid_cinematic_animation():
    scene = valid_scene()
    payload = {key: deepcopy(scene[key]) for key in ("protocol_version", "scene_version",
        "coordinate_space", "correlation_id", "scene_id", "name", "fps", "frame_start",
        "frame_end", "duration", "origin", "export_camera")}
    payload["kind"] = "cinematic_animation"
    payload["actors"] = []
    for actor in scene["actors"]:
        animation = valid_animation()
        animation["rig_id"] = actor["rig"]["rig_id"]
        animation["root_part_id"] = actor["rig"]["root_part_id"]
        pose = animation["keyframes"][0]["poses"][0]
        pose["part_id"] = actor["rig"]["motors"][0]["part1_id"]
        animation["keyframes"] = [{"frame": f, "time": f/30, "poses": [deepcopy(pose)]} for f in (0, 30)]
        payload["actors"].append({"id": actor["id"], "name": actor["name"], "role": actor["role"],
            "animation": animation, "root_motion": {"root_part_id": animation["root_part_id"],
                "root_part_name": "Root", "keyframes": [
                    {"frame": f, "time": f/30, "cframe": deepcopy(IDENTITY)} for f in (0, 30)]}})
    for group in ("animated_props", "cameras"):
        payload[group] = [{"id": entry["id"], "name": entry["name"], "keyframes": [
            {"frame": f, "time": f/30, "cframe": deepcopy(entry["local_transform"]),
             **({"field_of_view": entry["field_of_view"]} if group == "cameras" else {})}
            for f in (0, 30)]} for entry in scene[group]]
    return payload
