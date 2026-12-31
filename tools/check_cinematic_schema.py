"""Check the published schema against fixtures and the actual Blender bundle.

Development-only dependency: pip install --target tools/.runtime/schema jsonschema
The Blender/Studio plugins do not depend on this package.
"""

from pathlib import Path
from copy import deepcopy
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools/.runtime/schema"), str(ROOT / "tests")]

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from cinematic_samples import valid_scene, valid_cinematic_animation
from sample_payloads import shared_skeleton


def main():
    schema = json.loads((ROOT / "protocol/schema-cinematic-v2.json").read_text(encoding="utf-8"))
    legacy = json.loads((ROOT / "protocol/schema-v1.json").read_text(encoding="utf-8"))
    for document in (schema, legacy):
        Draft202012Validator.check_schema(document)
    registry = Registry().with_resources([
        (schema["$id"], Resource.from_contents(schema)),
        (legacy["$id"], Resource.from_contents(legacy)),
        ("https://roblox-rig-bridge.local/schema/schema-v1.json", Resource.from_contents(legacy)),
    ])
    validator = Draft202012Validator(schema, registry=registry)
    v3 = json.loads((ROOT / "protocol/schema-cinematic-v3.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(v3)
    events = Draft202012Validator(v3, registry=registry)
    sample = json.loads((ROOT / "artifacts/cinematic_events_roundtrip.json").read_text(encoding="utf-8"))
    events.validate(sample)
    scene_with_events = valid_scene()
    scene_with_events.update({k: sample[k] for k in ("scene_version","events","fps","duration","frame_start","frame_end")})
    events.validate(scene_with_events)
    terrain = valid_scene()
    terrain.update(actors=[], animated_props=[], cameras=[], export_camera=False, terrain_obj=True)
    terrain["environment"]["nodes"] = []
    validator.validate(terrain)
    events.validate(dict(scene_with_events, terrain_obj=True))
    axes = [1, 0, 0, 0, 0, -1, 0, 1, 0]
    validator.validate(dict(terrain, studio_rotation=axes))
    events.validate(dict(scene_with_events, studio_rotation=axes))
    assert not validator.is_valid(dict(terrain, studio_rotation=[0, 0, 0, *axes]))
    assert not validator.is_valid(dict(terrain, terrain_obj=1))
    textured = valid_scene()
    textured["vfx_textures"] = [dict(id="fx1", width=2, height=2, rgba_base64="AAAAAAAAAAAAAAAAAAAAAA==")]
    textured["effects"] = [dict(id="blast", kind="ParticleEmitter", name="Blast", rate=0, enabled=False,
                                local_transform=[0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1],
                                preview=dict(texture_ref="fx1", spin=[-30, 30], squash=[[0, 0, 0]],
                                    flipbook=dict(columns=2, rows=2, mode="OneShot", fps=[0, 0])))]
    validator.validate(textured)
    events.validate(dict(textured, scene_version=3, events=[dict(sample["events"][0], frame=textured["frame_start"])]))
    textured["effects"][0]["preview"]["flipbook"]["rows"] = 0
    assert not validator.is_valid(textured)
    vfx = ROOT / "artifacts/cinematic_vfx_roundtrip.json"
    if vfx.is_file():
        isolated = json.loads(vfx.read_text(encoding="utf-8"))
        validator.validate(isolated)
        bad = deepcopy(isolated)
        next(item for item in bad["effects"] if item["kind"] == "ParticleEmitter")["bursts"][0]["count"] = 0
        assert not validator.is_valid(bad)
    grouped = ROOT / "artifacts/cinematic_vfx_groups_roundtrip.json"
    if grouped.is_file():
        take = json.loads(grouped.read_text(encoding="utf-8"))
        validator.validate(take)
        take["effects"][0]["group"]["duration"] = 0
        assert not validator.is_valid(take)
    lights = ROOT / "artifacts/cinematic_lights_roundtrip.json"
    if lights.is_file():
        shot = json.loads(lights.read_text(encoding="utf-8"))
        validator.validate(shot)
        isolated = dict(shot, actors=[], animated_props=[], cameras=[], export_camera=False)
        isolated.pop("player_start", None)
        validator.validate(isolated)
        events.validate(dict(isolated, scene_version=3, events=[dict(sample["events"][0], frame=shot["frame_start"])]))
        bad = deepcopy(isolated)
        bad["lights"][0]["keyframes"][0]["range"] = -1
        assert not validator.is_valid(bad)
    assert not validator.is_valid(sample)
    assert not events.is_valid({**sample, "events": []})
    character = valid_scene()
    character["actors"][1].update(rig_type="SKINNED", rig=shared_skeleton())
    character["actors"][1]["rig"]["coordinate_space"] = "SCENE_LOCAL"
    validator.validate(character)
    character["actors"][1]["rig"]["parts"][-1]["skinned"] = False
    assert not validator.is_valid(character), "A shared skin must mark the mesh as skinned"
    scene = valid_scene()
    floor = scene["environment"]["nodes"][0]
    floor["geometry"] = {"vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "faces": [[0, 1, 2]]}
    copy = {k: v for k, v in floor.items() if k != "geometry"}
    copy.update(id="floor-copy", geometry_ref=floor["id"],
                decals=[{"face": "Top", "texture_ref": "stone", "tile": [4, 2, 1, -1]}])
    scene["environment"]["nodes"].append(copy)
    validator.validate(scene)
    copy["geometry"] = floor["geometry"]
    assert not validator.is_valid(scene), "An instance cannot have both a mesh and a reference"
    del copy["geometry"]
    copy["decals"][0]["tile"][0] = 0
    assert not validator.is_valid(scene), "A tile width must be positive"
    actual = json.loads((ROOT / "artifacts/cinematic_roundtrip.json").read_text(encoding="utf-8"))
    modes = json.loads((ROOT / "artifacts/cinematic_modes_roundtrip.json").read_text(encoding="utf-8"))
    large = json.loads((ROOT / "artifacts/cinematic_large_roundtrip.json").read_text(encoding="utf-8"))
    scenes = json.loads((ROOT / "artifacts/cinematic_scenes_roundtrip.json").read_text(encoding="utf-8"))
    alignment = json.loads((ROOT / "artifacts/cinematic_alignment_roundtrip.json").read_text(encoding="utf-8"))
    camera = json.loads((ROOT / "artifacts/cinematic_camera_roundtrip.json").read_text(encoding="utf-8"))
    for payload in (valid_scene(), valid_cinematic_animation(), actual, modes, large, scenes, alignment, camera):
        validator.validate(payload)
    mixed_fixture = ROOT / "artifacts/cinematic_mixed_sources_roundtrip.json"
    if mixed_fixture.exists():
        validator.validate(json.loads(mixed_fixture.read_text(encoding="utf-8")))
    placement = json.loads((ROOT / "artifacts/player_placement_roundtrip.json").read_text(encoding="utf-8"))
    for case in placement:
        for payload in case.values():
            validator.validate(payload)
    authoring = json.loads((ROOT / "artifacts/cinematic_authoring_roundtrip.json").read_text(encoding="utf-8"))
    authoring += json.loads((ROOT / "artifacts/cinematic_handoff_roundtrip.json").read_text(encoding="utf-8"))
    for case in authoring:
        for payload in case.values():
            validator.validate(payload)
    prop_scale = json.loads((ROOT / "artifacts/cinematic_prop_scale_roundtrip.json").read_text(encoding="utf-8"))
    for case in prop_scale:
        validator.validate(case["bundle"])
    sizes = json.loads((ROOT / "artifacts/cinematic_size_roundtrip.json").read_text(encoding="utf-8"))
    validator.validate(sizes)
    for group in ("animated_props", "cameras", "actors"):
        bad = deepcopy(sizes if group == "animated_props" else modes)
        item = bad[group][0]
        track = item["root_motion"] if group == "actors" else item
        track["keyframes"][0]["scale"] = [2, 0, 1] if group == "animated_props" else [1, 1, 1]
        assert not validator.is_valid(bad), f"Invalid size accepted for {group}"
    bad = deepcopy(modes)
    bad["animated_props"][0]["keyframes"][0]["cut"] = True
    assert not validator.is_valid(bad), "Camera cut accepted on a prop track"
    bad = deepcopy(modes)
    bad["actors"][0]["part_bindings"][0].pop("rest_transform")
    assert not validator.is_valid(bad), "Incomplete generic preview skeleton accepted"
    bad = deepcopy(modes)
    bad["actors"], bad["animated_props"], bad["cameras"], bad["export_camera"] = [], [], [], False
    assert not validator.is_valid(bad), "Empty animation accepted"
    print("RRB_CINEMATIC_SCHEMA_OK: scene, bundle and actual Blender output")


if __name__ == "__main__":
    main()
