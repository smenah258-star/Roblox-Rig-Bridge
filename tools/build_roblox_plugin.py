"""Package the Studio entry Script and cinematic modules as an .rbxmx plugin."""

from __future__ import annotations

from pathlib import Path
import argparse


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = PROJECT_ROOT / "roblox_plugin" / "RobloxRigBridge.server.lua"
VERSION = "1.6.0"
OUTPUT_PATH = PROJECT_ROOT / "dist" / f"RobloxRigBridge-{VERSION}.rbxmx"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-plugin", action="store_true",
                        help="include explicit round-trip buttons for a disposable Studio place")
    args = parser.parse_args()
    source = SOURCE_PATH.read_text(encoding="utf-8")
    if args.test_plugin:
        source += """
require(script.StudioCinematicTest)({
    plugin = plugin, endpoint = ENDPOINT, request = request,
    inspectRig = inspectRig,
}, cinematic)
"""
    if "]]>" in source:
        raise RuntimeError("Plugin source contains a CDATA terminator")
    modules = []
    for name in ("MeshGeometry", "StudioOBJ", "StudioTerrain", "RigRetarget", "RigPreview", "PlaybackSettings", "PreviewControls", "CinematicScene", "CinematicRuntime", "CinematicValidation",
                 "CinematicTimeline", "CinematicOrigin", "CinematicPlayer",
                 "CinematicPreview", "CinematicUI", "CinematicSelection", "CinematicStorage", "CinematicImpact",
                 "CinematicPlayback", "CinematicService", "CinematicPlacement", "CinematicInstall", "CinematicClient", "CinematicServer", "CinematicTrigger"):
        module_source = (SOURCE_PATH.parent / f"{name}.lua").read_text(encoding="utf-8")
        if "]]>" in module_source:
            raise RuntimeError(f"{name} source contains a CDATA terminator")
        modules.append(f'<Item class="ModuleScript" referent="RBX_{name}"><Properties>'
                       f'<string name="Name">{name}</string>'
                       f'<ProtectedString name="Source"><![CDATA[{module_source}]]></ProtectedString>'
                       '</Properties></Item>')
    module_xml = "\n".join(modules)
    if args.test_plugin:
        for name, path in (("StudioCinematicTest", "studio_cinematic_test.lua"),
                           ("StudioPreviewTest", "studio_preview_test.lua")):
            test_source = (PROJECT_ROOT / "tests" / path).read_text(encoding="utf-8")
            module_xml += (f'<Item class="ModuleScript" referent="RBX_{name}"><Properties>'
                          f'<string name="Name">{name}</string>'
                          f'<ProtectedString name="Source"><![CDATA[{test_source}]]></ProtectedString>'
                          '</Properties></Item>')
    xml = f"""<roblox xmlns:xmime="http://www.w3.org/2005/05/xmlmime" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="http://www.roblox.com/roblox.xsd" version="4">
\t<External>null</External>
\t<External>nil</External>
\t<Item class="Script" referent="RBX_ROBLOX_RIG_BRIDGE">
\t\t<Properties>
\t\t\t<ProtectedString name="Source"><![CDATA[{source}]]></ProtectedString>
\t\t\t<bool name="Disabled">false</bool>
\t\t\t<Content name="LinkedSource"><null></null></Content>
\t\t\t<token name="RunContext">0</token>
\t\t\t<string name="ScriptGuid">{{F1C9D4E1-6497-45C0-B702-EE8028320310}}</string>
\t\t\t<BinaryString name="AttributesSerialize"></BinaryString>
\t\t\t<SecurityCapabilities name="Capabilities">0</SecurityCapabilities>
\t\t\t<bool name="DefinesCapabilities">false</bool>
\t\t\t<string name="Name">RobloxRigBridge</string>
\t\t\t<int64 name="SourceAssetId">-1</int64>
\t\t\t<SharedString name="Tags">yuZpQdnvvUBOTYh1jqZ2cA==</SharedString>
\t\t</Properties>
{module_xml}
\t</Item>
\t<SharedStrings>
\t\t<SharedString md5="yuZpQdnvvUBOTYh1jqZ2cA=="></SharedString>
\t</SharedStrings>
</roblox>
"""
    output = OUTPUT_PATH.with_name(f"RobloxRigBridge-CinematicTest-{VERSION}.rbxmx") if args.test_plugin else OUTPUT_PATH
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(xml, encoding="utf-8", newline="\n")
    print(f"OK: built {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
