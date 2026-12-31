"""Validate and package the Blender extension without external dependencies."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import zipfile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = PROJECT_ROOT / "blender_extension"
DIST_DIR = PROJECT_ROOT / "dist"
VERSION = "1.6.0"
ARCHIVE_PATH = DIST_DIR / f"roblox_rig_bridge-{VERSION}.zip"
REQUIRED_FILES = {
    "__init__.py",
    "addon.py",
    "animation_export.py",
    "blender_manifest.toml",
    "bridge_server.py",
    "builtin_assets.py",
    "camera_export.py",
    "cinematic_protocol.py",
    "cinematic_events.py",
    "cinematic_sounds.py",
    "cinematic_lights.py",
    "cinematic_vfx.py",
    "cinematic_vfx_groups.py",
    "cinematic_vfx_preview.py",
    "cinematic_vfx_textures.py",
    "cinematic_audio_preview.py",
    "sound_library.py",
    "cinematic_sampling.py",
    "cinematic_obj.py",
    "cinematic_terrain.py",
    "cinematic_archive.py",
    "cinematic_scene.py",
    "cinematic_update.py",
    "cinematic_lifecycle.py",
    "cinematic_ui.py",
    "cinematic_camera.py",
    "cinematic_binding.py",
    "cinematic_props.py",
    "control_rig.py",
    "control_rig_r15.py",
    "cinematic_rigid_props.py",
    "cinematic_navigation.py",
    "cinematic_retarget.py",
    "release_info.py",
    "registration.py",
    "localization.py",
    "ui_language.py",
    "geometry.py",
    "matrix_codec.py",
    "protocol.py",
    "player_placeholder.py",
    "rig_import.py",
    "skin_weights.py",
    "studio_obj_import.py",
}


def source_files() -> list[Path]:
    return sorted(
        path
        for path in SOURCE_DIR.iterdir()
        if path.is_file() and path.name in REQUIRED_FILES
    )


def validate() -> list[Path]:
    found = {path.name for path in source_files()}
    missing = sorted(REQUIRED_FILES - found)
    if missing:
        raise RuntimeError("Missing extension files: " + ", ".join(missing))

    manifest = (SOURCE_DIR / "blender_manifest.toml").read_text(
        encoding="utf-8"
    )
    required_manifest_fragments = (
        'schema_version = "1.0.0"',
        'id = "roblox_rig_bridge"',
        f'version = "{VERSION}"',
        'type = "add-on"',
        'blender_version_min = "4.2.0"',
        "[permissions]",
        'network = "',
    )
    for fragment in required_manifest_fragments:
        if fragment not in manifest:
            raise RuntimeError(f"Manifest is missing {fragment!r}")

    for path in source_files():
        if path.suffix == ".py":
            source = path.read_text(encoding="utf-8")
            compile(source, str(path), "exec")
    addon_source = (SOURCE_DIR / "addon.py").read_text(encoding="utf-8")
    if "icon=" in addon_source:
        raise RuntimeError(
            "addon.py must not use version-sensitive Blender icon enums"
        )
    return source_files()


def build(files: list[Path]) -> Path:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        ARCHIVE_PATH, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        archive.writestr(zipfile.ZipInfo("LICENSE"), (PROJECT_ROOT / "LICENSE").read_bytes(),
                         compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        for path in files:
            archive.writestr(zipfile.ZipInfo(path.name), path.read_bytes(),
                             compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return ARCHIVE_PATH


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="validate sources without creating a ZIP archive",
    )
    args = parser.parse_args()
    try:
        files = validate()
        if args.check_only:
            print(f"OK: validated {len(files)} extension files")
        else:
            archive = build(files)
            print(f"OK: built {archive}")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
