"""Compile Studio sources and test Lua validation against Blender's real output."""

from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def literal(value):
    if isinstance(value, dict):
        return "{" + ",".join("[" + json.dumps(key, ensure_ascii=False) + "]=" + literal(item)
                              for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "{" + ",".join(literal(item) for item in value) + "}"
    if value is None:
        return "nil"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--luau-dir", type=Path, default=None)
    parser.add_argument("--playback-only", action="store_true", help="Run the placement, playback and settings tests")
    args = parser.parse_args()
    def executable(name):
        if args.luau_dir:
            return str(args.luau_dir / (name + (".exe" if os.name == "nt" else "")))
        found = shutil.which(name)
        if not found:
            parser.error(f"Install {name} on PATH or use --luau-dir")
        return found
    (ROOT / "artifacts").mkdir(exist_ok=True)
    sources = sorted((ROOT / "roblox_plugin").glob("*.lua"))
    sources.append(ROOT / "tests/studio_cinematic_test.lua")
    sources.append(ROOT / "tests/studio_preview_test.lua")
    sources.append(ROOT / "tests/fixtures/server_callback.lua")
    subprocess.run([executable("luau-compile"), "--null",
                    *map(str, sources)], cwd=ROOT, check=True)
    # Each Studio script has its own environment and script-relative requires.
    modules = [
        f'["{path.stem}"] = function(env)\nsetfenv(1, env)\n{path.read_text(encoding="utf-8")}\nend,'
        for path in sources if path.parent.name == "roblox_plugin"
    ]
    (ROOT / "artifacts/studio_modules.luau").write_text(
        "return {\n" + "\n".join(modules) + "\n}\n", encoding="utf-8")
    payload = json.loads((ROOT / "artifacts/cinematic_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_roundtrip.luau").write_text("return " + literal(payload), encoding="utf-8")
    events = json.loads((ROOT / "artifacts/cinematic_events_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_events_roundtrip.luau").write_text("return " + literal(events), encoding="utf-8")
    modes = json.loads((ROOT / "artifacts/cinematic_modes_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_modes_roundtrip.luau").write_text("return " + literal(modes), encoding="utf-8")
    large_json = (ROOT / "artifacts/cinematic_large_roundtrip.json").read_text(encoding="utf-8")
    (ROOT / "artifacts/cinematic_large_roundtrip.luau").write_text(
        "return " + literal(json.loads(large_json)), encoding="utf-8")
    (ROOT / "artifacts/cinematic_large_json.luau").write_text(
        "return " + json.dumps(large_json, ensure_ascii=False), encoding="utf-8")
    # Execute the actual Studio authoring module with an injected Instance/CFrame
    # test host. Only Roblox's script-relative require paths need adaptation.
    authoring = (ROOT / "roblox_plugin/CinematicScene.lua").read_text(encoding="utf-8")
    for module in ("CinematicOrigin", "CinematicSelection", "CinematicValidation", "CinematicImpact"):
        authoring = authoring.replace(f"require(script.Parent.{module})", f'require("../roblox_plugin/{module}")')
    authoring = authoring.replace("require(script.Parent.CinematicStorage)", "env.Storage")
    authoring = authoring.replace("require(script.Parent.CinematicInstall)", "env.Install")
    authoring = authoring.replace("require(data)", "env.require(data)")
    (ROOT / "artifacts/cinematic_scene_factory.luau").write_text(
        "return function(env)\nlocal game, workspace, Instance, CFrame, typeof, Vector3, Enum, task = env.game, env.workspace, env.Instance, env.CFrame, type, env.Vector3, env.Enum, env.task\n"
        + "local NumberRange,Vector2,NumberSequence,NumberSequenceKeypoint = env.NumberRange,env.Vector2,env.NumberSequence,env.NumberSequenceKeypoint\n"
        + "local Color3,ColorSequence,ColorSequenceKeypoint = env.Color3,env.ColorSequence,env.ColorSequenceKeypoint\n"
        + "return (function()\n" + authoring + "\nend)()\nend\n", encoding="utf-8")
    core = (ROOT / "roblox_plugin/RobloxRigBridge.server.lua").read_text(encoding="utf-8").split("-- Optional child modules", 1)[0]
    runtime = core.split("local CAMERA_RUNTIME_SOURCE = [=[", 1)[1].split("]=]", 1)[0]
    serializer = core[core.index("local function cameraModuleSource("):core.index("local function createCameraModules(")]
    (ROOT / "artifacts/standalone_camera_factory.luau").write_text(
        "return function(env, clock)\nlocal game,workspace,CFrame,Enum,script,os = "
        "env.game,env.workspace,env.CFrame,env.Enum,env.script,{clock=clock}\n"
        + serializer + "\nreturn cameraModuleSource, (function()\n" + runtime + "\nend)()\nend\n", encoding="utf-8")
    (ROOT / "artifacts/skinned_rig_factory.luau").write_text(
        "return function(env)\nlocal game,workspace,Instance,CFrame,Vector3,typeof,Enum,script,require,plugin,Content,Vector2 = "
        "env.game,env.workspace,env.Instance,env.CFrame,env.Vector3,env.typeof,env.Enum,env.script,env.require,env.plugin,env.Content,env.Vector2\n"
        + core + "\nreturn {inspect=inspectRig,serialize=serializeRig,sequence=createKeyframeSequence,"
        "batch=newVisualBatch,prepare=prepareGeometry}\nend\n", encoding="utf-8")
    storage = (ROOT / "roblox_plugin/CinematicStorage.lua").read_text(encoding="utf-8")
    (ROOT / "artifacts/cinematic_storage_factory.luau").write_text(
        "return function(Instance)\n" + storage + "\nend\n", encoding="utf-8")
    install = (ROOT / "roblox_plugin/CinematicInstall.lua").read_text(encoding="utf-8")
    (ROOT / "artifacts/cinematic_install_factory.luau").write_text(
        "return function(game,Instance,Enum)\n" + install + "\nend\n", encoding="utf-8")
    # Use the actual released module when available. The Luau CLI has no EncodingService.
    old_installer = ROOT / "dist/RobloxRigBridge-1.5.0.rbxmx"
    old_timeline = ""
    if old_installer.is_file():
        old_timeline = next(p.findtext("ProtectedString[@name='Source']") for p in
                            ET.parse(old_installer).iter("Properties")
                            if p.findtext("string[@name='Name']") == "CinematicTimeline")
    (ROOT / "artifacts/previous_timeline.luau").write_text(
        "return " + literal({"source": old_timeline, "hash": hashlib.sha256(old_timeline.encode()).hexdigest()}),
        encoding="utf-8")
    example = (ROOT / "tests/fixtures/server_callback.lua").read_text(encoding="utf-8")
    (ROOT / "artifacts/cinematic_callback_factory.luau").write_text(
        "return function(env)\nlocal game,require,warn=env.game,env.require,env.warn or print\n"
        + example + "\nend\n", encoding="utf-8")
    scenes = json.loads((ROOT / "artifacts/cinematic_scenes_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_scenes_roundtrip.luau").write_text("return " + literal(scenes), encoding="utf-8")
    alignment = json.loads((ROOT / "artifacts/cinematic_alignment_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_alignment_roundtrip.luau").write_text("return " + literal(alignment), encoding="utf-8")
    camera = json.loads((ROOT / "artifacts/cinematic_camera_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_camera_roundtrip.luau").write_text("return " + literal(camera), encoding="utf-8")
    placement = json.loads((ROOT / "artifacts/player_placement_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/player_placement_roundtrip.luau").write_text("return " + literal(placement), encoding="utf-8")
    authoring_bundle = json.loads((ROOT / "artifacts/cinematic_authoring_roundtrip.json").read_text(encoding="utf-8"))
    authoring_bundle += json.loads((ROOT / "artifacts/cinematic_handoff_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_authoring_roundtrip.luau").write_text("return " + literal(authoring_bundle), encoding="utf-8")
    prop_scale = json.loads((ROOT / "artifacts/cinematic_prop_scale_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_prop_scale_roundtrip.luau").write_text("return " + literal(prop_scale), encoding="utf-8")
    sizes = json.loads((ROOT / "artifacts/cinematic_size_roundtrip.json").read_text(encoding="utf-8"))
    (ROOT / "artifacts/cinematic_size_roundtrip.luau").write_text("return " + literal(sizes), encoding="utf-8")
    for name in ("CinematicRuntime", "CinematicPlayback", "CinematicService", "CinematicPlacement", "CinematicClient", "CinematicPreview"):
        source = (ROOT / "roblox_plugin" / (name + ".lua")).read_text(encoding="utf-8")
        (ROOT / "artifacts" / (name.lower() + "_factory.luau")).write_text(
            "return function(env)\nlocal game,workspace,Instance,CFrame,typeof,Enum,script,require,warn,NumberSequence,Vector3 = "
            "env.game,env.workspace,env.Instance,env.CFrame,env.typeof,env.Enum,env.script,env.require,env.warn or print,env.NumberSequence,env.Vector3\n"
            + ("local Color3=env.Color3\n" if name == "CinematicRuntime" else "")
            + ("local os=env.os or os\n" if name == "CinematicService" else "")
            + ("local RaycastParams=env.RaycastParams\n" if name == "CinematicPlacement" else "")
            + ("local Color3, UDim2, UDim, Vector2 = env.Color3, env.UDim2, env.UDim, env.Vector2\n" if name == "CinematicClient" else "")
            + source + "\n" + ("return {}" if name == "CinematicClient" else "") + "\nend\n", encoding="utf-8")
    tests = ["rig_preview.luau", "rig_retarget.luau", "cinematic_validation.luau", "cinematic_timeline.luau", "cinematic_storage.luau", "cinematic_scene.luau", "cinematic_playback.luau", "cinematic_alignment.luau", "cinematic_camera.luau", "cinematic_player_placement.luau", "cinematic_authoring.luau", "cinematic_prop_scale.luau"]
    tests.append("cinematic_size.luau")
    tests.append("cinematic_trigger.luau")
    tests.append("cinematic_multiplayer.luau")
    audio_fixture = ROOT / "artifacts/cinematic_sounds_roundtrip.json"
    if audio_fixture.exists():
        sounds = json.loads(audio_fixture.read_text(encoding="utf-8"))
        audio_fixture.with_suffix(".luau").write_text("return " + literal(sounds), encoding="utf-8")
        tests.append("cinematic_sounds.luau")
    vfx = ROOT / "artifacts/cinematic_vfx_roundtrip.json"
    if vfx.is_file():
        vfx.with_suffix(".luau").write_text(
            "return " + literal(json.loads(vfx.read_text(encoding="utf-8"))), encoding="utf-8")
        tests.append("cinematic_vfx.luau")
    grouped = ROOT / "artifacts/cinematic_vfx_groups_roundtrip.json"
    if grouped.is_file():
        grouped.with_suffix(".luau").write_text(
            "return " + literal(json.loads(grouped.read_text(encoding="utf-8"))), encoding="utf-8")
        tests.append("cinematic_vfx_groups.luau")
    lighting = ROOT / "artifacts/cinematic_lights_roundtrip.json"
    if lighting.is_file():
        lighting.with_suffix(".luau").write_text(
            "return " + literal(json.loads(lighting.read_text(encoding="utf-8"))), encoding="utf-8")
        tests.append("cinematic_lights.luau")
    mixed_fixture = ROOT / "artifacts/cinematic_mixed_sources_roundtrip.json"
    if mixed_fixture.exists():
        mixed = json.loads(mixed_fixture.read_text(encoding="utf-8"))
        mixed_fixture.with_suffix(".luau").write_text("return " + literal(mixed), encoding="utf-8")
        tests.append("cinematic_mixed_sources.luau")
    tests.append("skinned_rig.luau")
    tests.append("shared_skin_playback.luau")
    tests.append("studio_obj.luau")
    tests.append("studio_terrain.luau")
    tests.append("studio_panel.luau")
    if args.playback_only:
        tests = [name for name in tests if name in {
            "cinematic_vfx_groups.luau",
            "cinematic_timeline.luau", "cinematic_player_placement.luau", "cinematic_playback.luau",
            "cinematic_scene.luau", "cinematic_trigger.luau", "rig_preview.luau", "studio_panel.luau",
            "cinematic_vfx.luau", "cinematic_lights.luau", "cinematic_multiplayer.luau", "cinematic_sounds.luau", "cinematic_size.luau", "shared_skin_playback.luau",
        }]
    for filename in tests:
        subprocess.run([executable("luau"), str(ROOT / "tests/luau" / filename)],
                       cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
