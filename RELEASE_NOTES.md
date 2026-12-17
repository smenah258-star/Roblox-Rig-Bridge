# Roblox Rig Bridge 1.1.0

Animate Roblox characters and cameras in Blender and play the results in a Roblox game. This release includes a Studio plugin, a Blender extension and the Luau playback scripts generated on import.

## New in 1.1.0

- In Studio, click **Connection and activity → Select error to copy**, then press **Ctrl+C** or **Cmd+C**. The selection includes the entire message.
- Animate a rigid prop's size in Blender. Use **Moving props → Animate**, press **S** and choose **Key pose**, or edit **Scale** to key individual axes. Positive scale works during attachment and release. For angled parts that would shear, use uniform scale.
- Studio now connects to `http://localhost:32191` to avoid errors on builds that reject the numeric loopback address.

Update both components and reimport clips with size keys. Existing clips without size keys retain their original dimensions. This release covers ordinary props without a skeleton.

## Downloads

| File | Install |
| --- | --- |
| `RobloxRigBridge-1.1.0.rbxmx` | Copy to the local Studio Plugins Folder and restart Studio. |
| `roblox_rig_bridge-1.1.0.zip` | Use Install from Disk in Blender 4.2 or later. Keep the ZIP intact. |
| `SHA256SUMS` | Compare both downloaded files with these SHA-256 checksums. |

Download both installers from the release assets. The automatic source archives contain the entire repository.

## Start here

Open the Roblox sidebar in Blender. In Studio, open Rig Bridge and check the connection. Pick **Rig / Camera** for a single clip or **Cutscene** to stage actors, props and a camera together. English and Russian instructions are in `README.md` and `README.ru.md`.

A game server can launch an imported scene at its original position, relative to a player or at a selected marker. Choose who sees the action and whose camera follows the shot independently. The imported playback scripts run without Blender or an open plugin.

## Compatibility and limits

- Target the current desktop Roblox Studio. Blender 4.2.0 is the manifest minimum. Background checks used Blender 5.3.1.
- One player role per cutscene. Other actors use scene rigs. Geometry access depends on Studio permissions. Automatic floor clearance is approximate.
- The animation package limit is 30 MiB. Bridge protocol 1 and cinematic schema 2 now support an optional `scale` vector on prop keyframes.
- Offline tests use simulated Roblox clients. Check behavior in your own Studio test place before shipping a game.

The Blender extension uses GPL-3.0-or-later. The Studio plugin and generated game runtime use MIT.
