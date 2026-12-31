# Contributing

Start with a minimal scene in a disposable Studio place and a new Blender file. Use synthetic rigs, generic identifiers and generated geometry for regression cases. Keep personal projects, exported game data, third-party binaries and logs out of commits.

## Report or propose a change

1. Search existing issues and use the bug or feature template. For security-sensitive reports follow [SECURITY.md](SECURITY.md).
2. Describe the workflow, smallest reproduction, expected result and observed result. Include Studio and Blender versions, operating system, bridge versions, UI language and mode.
3. For a patch, explain the behavior change and add a focused regression. Keep the existing protocol compatible or document why the schema must change. Localize system strings in English and Russian. Insert user names after translation.
4. List the checks you ran and any manual testing still needed. Keep generated release files for release changes only. Contributions follow the license of the affected component.

## Build and checks

Use Python 3.10+ at the repository root. The installers build with the standard library. The schema check additionally uses `jsonschema` with `referencing`. The full suite uses a background Blender executable and the standalone `luau` and `luau-compile` commands. The release checks used Luau 0.740.

```sh
python -m unittest discover -s tests
python tools/build_blender_extension.py
python tools/build_roblox_plugin.py
python tools/verify_cinematic_release.py
```

For release builds, update `dist/SHA256SUMS` with `python tools/verify_cinematic_release.py --write-sums` after reviewing source changes. The verifier compares every installed file and script against the checkout. Different zlib versions may produce different ZIP bytes.

Run integration checks in order. Close other listeners on the default port and use a disposable Blender profile. The Blender suite runs one process at a time with factory startup and writes synthetic outputs to ignored `artifacts/`. The last two checks read those outputs.

```sh
python -m pip install "jsonschema>=4.18"
python tools/check_blender_cinematic.py
python tools/check_cinematic_schema.py
python tools/luau_contract_test.py
```

When Blender is outside PATH, add the option `--blender` followed by the path to your executable. Use `--luau-dir` to point the Luau runner at a directory containing both executables. In Windows shells, `py -3` can substitute for `python`.

The Blender suite includes the Terrain integration test when `luau` is on PATH or you specify `--luau <executable>`. It generates a synthetic lake with the Luau sampler and imports its OBJ in Blender. Check Studio's native file writer separately using the [manual Terrain test](tests/MANUAL_1.6.0.ru.md).

`blender_extension/ik_logic.py` and `ik_setup.py` support development regressions and stay out of the extension installer. The optional `--test-plugin` builder flag adds Studio integration controls for a disposable place. Do not distribute that diagnostic build.

## Studio checklist

- Install only the release plugin in a test profile. Verify the first language, toggle RU/EN, reopen the panel and restart. Check captions, errors and a user name containing both alphabets.
- Round-trip a rig and a cutscene with two actors, a prop and camera FOV keys. Verify timing, joint motion and source restoration in preview. Inspect the generated scripts and save a copy.
- Close Blender, disable the plugin and run a Studio server with two clients. Trigger each placement from server code. Reuse a second rotated marker, check the original and player headings and compare automatic and manual placement.
- Show animation to everyone and camera only to the subject. Next restrict the audience to one player and turn the camera off. Test a selected group and an NPC-only scene. Confirm the other view stays unchanged where expected.
- Interrupt a run, replace the character and start again. Check camera, object visibility and game-controlled state after cleanup. Test streaming with the place's actual settings.
