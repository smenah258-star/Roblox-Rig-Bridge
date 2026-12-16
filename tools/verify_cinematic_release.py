"""Check both release installers against the checkout and generate SHA-256 sums."""

from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from build_blender_extension import ARCHIVE_PATH, REQUIRED_FILES, VERSION as EXTENSION_VERSION
from build_roblox_plugin import OUTPUT_PATH, VERSION

ROOT = Path(__file__).resolve().parents[1]
SUMS = ROOT / "dist" / "SHA256SUMS"


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def verify():
    check(VERSION == EXTENSION_VERSION, "Product versions differ")
    with zipfile.ZipFile(ARCHIVE_PATH) as archive:
        check(archive.testzip() is None, "ZIP CRC failure")
        check(sorted(archive.namelist()) == sorted(REQUIRED_FILES | {"LICENSE"}),
              "Unexpected, missing or duplicate ZIP member")
        for name in archive.namelist():
            source = ROOT / "LICENSE" if name == "LICENSE" else ROOT / "blender_extension" / name
            check(archive.read(name) == source.read_bytes(), f"ZIP mismatch in {name}")
        manifest = archive.read("blender_manifest.toml").decode("utf-8")
        check(f'\nversion = "{VERSION}"' in manifest, "Unexpected manifest version")
        check(f'ADDON_VERSION = "{VERSION}"'.encode() in archive.read("release_info.py"),
              "Unexpected running extension version")

    xml = ET.parse(OUTPUT_PATH)
    scripts = xml.findall(".//Item")
    expected = {p.name: p for p in (ROOT / "roblox_plugin").glob("*.lua")}
    check(len(scripts) == len(expected), "Unexpected Studio instance count")
    check(len(xml.findall("./Item")) == 1, "Expected a single plugin root")
    main = xml.find("./Item")
    check(main.get("class") == "Script", "Expected Studio entry Script")
    check(len(main.findall("./Item[@class='ModuleScript']")) == len(scripts) - 1,
          "All children must be ModuleScripts")
    for item in scripts:
        name = item.findtext("./Properties/string[@name='Name']")
        filename = name + (".server.lua" if item is main else ".lua")
        path = expected.pop(filename, None)
        check(path is not None, f"Unexpected Studio script {filename}")
        source = item.findtext("./Properties/ProtectedString[@name='Source']")
        check(source == path.read_text(encoding="utf-8"), f"Studio mismatch in {name}")
        check(len(source.encode("utf-8")) < 200_000, f"Studio source limit exceeded by {name}")
        if item is main:
            check(f"-- Roblox Rig Bridge {VERSION}\n" in source, "Unexpected Studio version")
            check((ROOT / "roblox_plugin/LICENSE").read_text(encoding="utf-8") in source,
                  "Studio license notice missing")
    check(not expected, f"Missing Studio modules {list(expected)}")
    print(f"Verified {len(REQUIRED_FILES)} Blender files, LICENSE and {len(scripts)} Studio scripts.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-sums", action="store_true", help="Update checksums after a release build")
    args = parser.parse_args()
    verify()
    checksums = "".join(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
                        for path in (OUTPUT_PATH, ARCHIVE_PATH))
    if args.write_sums:
        SUMS.write_text(checksums, encoding="ascii", newline="\n")
    if SUMS.exists():
        check(SUMS.read_text(encoding="ascii") == checksums, "Installer checksums differ")
    print(checksums, end="")


if __name__ == "__main__":
    main()
