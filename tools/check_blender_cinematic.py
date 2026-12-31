"""Run the real Blender regression suite sequentially (one shared bridge port)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
TESTS = (
    "blender_smoke_test.py",
    "blender_geometry_test.py",
    "blender_surface_test.py",
    "blender_r6_test.py",
    "blender_r15_test.py",
    "blender_sounds_test.py",
    "blender_effect_preview_test.py",
    "blender_lights_test.py",
    "blender_vfx_test.py",
    "blender_vfx_preview_test.py",
    "blender_vfx_textures_test.py",
    "blender_cinematic_update_test.py",
    "blender_skinned_rig_test.py",
    "blender_shared_skin_test.py",
    "blender_cinematic_smoke_test.py",
    "blender_cinematic_events_test.py",
    "blender_cinematic_modes_test.py",
    "blender_cinematic_alignment_test.py",
    "blender_cinematic_orientation_test.py",
    "blender_cinematic_camera_test.py",
    "blender_cinematic_large_export_test.py",
    "blender_cinematic_ownership_test.py",
    "blender_cinematic_recovery_test.py",
    "blender_cinematic_scenes_test.py",
    "blender_reload_test.py",
    "blender_startup_test.py",
    "blender_player_placement_test.py",
    "blender_cinematic_authoring_test.py",
    "blender_cinematic_handoff_test.py",
    "blender_cinematic_prop_scale_test.py",
    "blender_cinematic_mixed_sources_test.py",
    "blender_cinematic_skipped_bones_test.py",
    "blender_cinematic_actor_fit_test.py",
    "blender_cinematic_npc_camera_test.py",
    "blender_cinematic_prop_participants_test.py",
    "blender_cinematic_prop_motion_test.py",
    "blender_cinematic_size_test.py",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default=shutil.which("blender"))
    parser.add_argument("--luau", default=shutil.which("luau"), help="Luau CLI for the Terrain OBJ integration test")
    args = parser.parse_args()
    if not args.blender or not Path(args.blender).is_file():
        parser.error("Provide the Blender executable with --blender <path>")
    output = ROOT / "artifacts" / "blender_checks"
    output.mkdir(parents=True, exist_ok=True)
    results = []
    tests = list(TESTS)
    if args.luau:
        tests.insert(3, "blender_terrain_test.py")
    else:
        print("Terrain integration skipped. Use --luau <path> to enable it.", flush=True)
    for filename in tests:
        print(f"Checking {filename}", flush=True)
        started = time.monotonic()
        process = subprocess.run(
            [str(args.blender), "--background", "--factory-startup", "--python-exit-code", "1",
             "--python-expr", "import sys; sys.stdout.reconfigure(encoding='utf-8'); sys.stderr.reconfigure(encoding='utf-8')",
             "--python", str(ROOT / "tools" / filename),
             *(["--", "--luau", str(Path(args.luau).resolve())] if filename == "blender_terrain_test.py" else [])],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace",
        )
        (output / (Path(filename).stem + ".log")).write_text(process.stdout, encoding="utf-8")
        markers = [line for line in process.stdout.splitlines() if "RRB_" in line and "_OK" in line]
        results.append({"test": filename, "exit_code": process.returncode,
                        "seconds": round(time.monotonic() - started, 2), "markers": markers})
        (output / "summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        if process.returncode:
            print(process.stdout, flush=True)
            raise SystemExit(process.returncode)
        if not markers:
            print(process.stdout, flush=True)
            raise SystemExit(f"No success marker: {filename}")
        print("\n".join(markers), flush=True)
    print(f"RRB_BLENDER_SUITE_OK: {len(results)} background tests; logs: {output}", flush=True)


if __name__ == "__main__":
    main()
