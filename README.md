# Roblox Rig Bridge 1.6.0 · Lighting & VFX

[Русский](README.ru.md) · [Download 1.6.0](https://github.com/smenah258-star/Roblox-Rig-Bridge/releases/tag/v1.6.0) · [Changes in 1.6.0](CHANGES_1.6.0.md) · [Report a bug](https://github.com/smenah258-star/Roblox-Rig-Bridge/issues/new?template=bug_report.md)

> [!WARNING]
> Version 1.6.0 adds many features and may still contain many bugs. Smaller, less demanding cutscenes are generally less likely to run into problems. Back up your place and Blender file before updating. Test a short section in F5 first.

**New here?** [Install both components](#install-160) and [make a shot with a flash and smoke](FIRST_SHOT.md). For a single character, start with the [R6 and R15 controls](CONTROLS.md).

| I want to… | Guide |
| --- | --- |
| Time an impact and adjust layers, textures and flipbooks | [Grouped and individual VFX](LIGHTING.md#vfx) |
| Animate a lamp, attach it to a hand or change the atmosphere | [Lighting and world settings](LIGHTING.md) |
| Bring in the ground and water around the shot | [Terrain with Exact OBJ](TERRAIN.md) |
| Trigger an existing effect with Play or hear an audio ID | [Events](TIMELINE.md) · [Sounds](TIMELINE.md#timeline-sounds) |
| Cut between cameras, add an object mid-project and record without UI | [Step-by-step example](FIRST_SHOT.md) |

To hide dotted lines in Blender, turn off **Relationship lines in 3D view** under **Show / hide scenery**. Parenting stays intact.

**Roblox Rig Bridge** is a free, open-source bridge between Roblox Studio and Blender for character animation and realistic cutscenes. For example, you can have one character hand a key to another, follow the hand with the camera and show the exchange from the recipient’s point of view.

> **Blender is the animation editor.** Pose characters, set keyframes and refine motion curves there. Rig Bridge handles scene setup, transfer, preview and game playback. It has no standalone animation editor of its own.

The Studio plugin and Blender extension communicate locally over HTTP on the same computer. After import, Luau scripts saved in your place play the scene in game. Players need neither tool.

[Install](#install-160) · [First transfer](#first-transfer) · [Game integration](#integrate-in-a-game) · [Troubleshooting](#limits-and-troubleshooting)

## Timeline events and scene management

Place a **Server**, **Viewers** or **Camera** marker in Blender. To retime an action, move the marker, choose **Send animation to Studio** in Blender, then choose **Update scene** on the same cutscene in Studio. A script can handle the event by name. To play a local effect, select its BindableEvent in Explorer and click **Link** on the marker in **Timeline events**. The link follows timing changes. The last pose holds until the end of the authored range. You can also rename, duplicate or delete a scene and select it for a game test. [Guide, Luau examples and third-party IK/FK rigs](TIMELINE.md).

## Features

### Roblox Studio

- **Rigs and geometry**
  - Send R6, R15 and custom Motor6D rigs to Blender. Transfer bones and skin weights for supported skinned meshes when Studio can read them.
  - Use **Exact OBJ** for missing geometry. OBJ carries no skin weights.
  - Transfer available SurfaceAppearance maps, decals and classic clothing on blocky R6 characters. Keep the MTL and image files next to the OBJ so Blender can pack the textures.
- **Scene setup and preview**
  - Organize actors, moving props and static scenery in named cutscenes. A single rig or camera can also travel separately.
  - Import a rig animation as a `KeyframeSequence` or preview a whole cutscene. Scrub, pause, loop, change speed and check the camera.

### Blender

- **Characters**
  - Generate [IK and FK controls](CONTROLS.md) on a fresh standard R6 or R15. Keep IK hands in place or have them follow the torso on either rig. [Connect a custom rig](CONTROLS.md#use-a-different-rig) if you already have one.
  - Animate several rigs and their root motion on one timeline. Map a compatible Blender armature to a Roblox rig and skip optional bones.
  - Assign one player role to use a live avatar in game. NPC, prop and camera shots work without a player rig.
- **Props and handoffs**
  - Attach a prop to a rig bone for the whole shot or from a chosen frame. Adjust the grip, switch hands or characters, then release it.
  - Key position, rotation and size on one controller for a rigid prop. Nested parts follow the same pivot. Animate jointed props through their bones.
- **Camera and timing**
  - Switch between **Free**, **Follow** and **First person** on specific frames. Follow a selected body part or use mouse look through the camera.
  - Edit pose, offsets and field of view in Blender’s camera channels. Set the frame range, frame rate and export sample step.
- **Cutscene lights**
  - Choose **Lighting** or **Sounds** in Studio. Animate imported lights, time of day and Atmosphere settings in Blender. Add missing sources to an existing animation while keeping its keys. [Transfer guide and spotlight example](LIGHTING.md).
- **Timeline sounds**
  - Add a Roblox audio ID at a frame or link an existing Blender sound strip. Play it for animation viewers or only for the camera audience. [Sound setup and limits](TIMELINE.md#timeline-sounds).
  - An ID creates a marker. Blender needs a local file for playback. Studio can preview linked sounds when no file is available.

### In your game

- **Triggers and placement**
  - Start and stop playback from server Luau. Trigger a cutscene at its original location, relative to a player or at a marker such as a Part.
  - Reuse the same shot in different rooms. Keep actors, props and camera paths together with automatic floor fitting or manual offsets.
- **Multiplayer**
  - Choose the animation audience and camera viewers independently. Target everyone, a single player or a group, or leave all cameras alone.
  - Let everyone see the key change hands while only the recipient gets the first-person view. Clients sample the animation locally from a shared server start time.

## Install 1.6.0

| Component | Target | Installer |
| --- | --- | --- |
| Roblox Studio | Current desktop Studio with local plugin support. No numbered minimum build has been established. | [RobloxRigBridge-1.6.0.rbxmx](https://github.com/smenah258-star/Roblox-Rig-Bridge/releases/download/v1.6.0/RobloxRigBridge-1.6.0.rbxmx) |
| Blender | 4.2.0 or newer as declared in the manifest. Background regression tests ran on 5.3.1. | [roblox_rig_bridge-1.6.0.zip](https://github.com/smenah258-star/Roblox-Rig-Bridge/releases/download/v1.6.0/roblox_rig_bridge-1.6.0.zip) |

1. In Blender, open **Edit → Preferences**, open the extensions or add-ons menu and select **Install from Disk**. Choose the extension ZIP as downloaded. Enable **Roblox Rig Bridge**. In the 3D Viewport, press **N** and open **Roblox**.
2. In Studio, open the local **Plugins Folder** from the Plugins tab. Copy the `.rbxmx` there, keeping only one local copy, then restart Studio. Open **Plugins → Rig Bridge**. Start in a disposable place.
3. With both programs open, select **Rig / Camera → Check connection**. Allow Studio to contact `http://localhost:32191` if prompted. Allow local HTTP and script creation when needed for import. The extension starts a local listener automatically. If disconnected, choose **Connect to Studio** in Blender. Only one listener can own the port.
4. Both panels start in English. Use **EN / RU** separately in each program. Save Blender preferences if automatic saving is disabled. Host menus and operating system dialogs follow their own language settings.

[SHA-256 checksums](https://github.com/smenah258-star/Roblox-Rig-Bridge/releases/download/v1.6.0/SHA256SUMS) cover both installers. The repository source archive is a separate download.

**Upgrading from 1.5.0 or earlier.** Work on a copy first. Replace both components, restart both apps and select the saved cutscene in Studio. Stop Play mode and click **Save for in-game playback** to refresh the player. Check the original placement, the first pose and one cut. For new tracks and camera cuts, send the animation again and choose **Update scene**. Existing automatic R6 rigs can [upgrade their controls](CONTROLS.md).

If Studio shows an error, go to **Connection and activity → Select error to copy**. Press **Ctrl+C** on Windows or **Cmd+C** on macOS to copy the entire message, including all lines.

## First transfer

### Single Rig Mode

Use **Rig / Camera** in Studio and **Rig and camera** in Blender for a single character or a standalone camera.

1. Select a rig in Studio and choose **Send rig to Blender**. Accept the pending rig in Blender. The bridge handles Motor6D hierarchies and supported skinned meshes. Follow the geometry warnings when Studio cannot read an asset.
   - For missing geometry, keep the rig selected and click **Exact OBJ** in the Studio transfer panel. Save the file, wait for Studio to finish and click **Finish OBJ**. Select the imported armature in Blender and choose **Attach OBJ from Studio**. If the rig has moved since transfer, the OBJ uses the original transfer pose.
2. Animate the armature, set the frame range and sample step, then choose **Send animation to Studio**. With the target selected in Studio, click **Import animation**. Check the resulting `KeyframeSequence` in preview. Save the place to retain the result.
3. For a separate active camera, choose its space and **Send camera to Studio**, then **Import camera** in Studio. The generated example LocalScript starts disabled. In target mode supply a reference to your own rig before enabling it.

Select the imported output armature when a separate armature or Empty drives its bones. If the output has no active Action, the bridge samples its animated controls or NLA over the scene range. The standalone camera uses the same scene range. A rig with its own active Action uses that Action's range.

### Cinematic Mode

Use **Cutscene** on both sides for actors, moving props, camera movement and field of view on one timeline.

In Blender, choose a rig, prop, camera, lamp or world setting from **Animated objects**. Use the search field for long lists. Static scenery stays out of this list. **Timeline sounds** and **Send animation to Studio** sit directly below it. To map bones, open **Rigs and bones**.

1. In Studio choose **Create** and use a unique name such as `Intro`. Choose **Actor**, **Moving prop** or **Environment**, select objects in Workspace and click **Add selection**. Select an object to animate as a moving prop. Environment is static staging geometry.
2. Choose **Send scene to Blender**. In Blender, click **Import scene**. Keep the scene origin fixed. Animate the rig bones, prop controllers and camera. Set the scene FPS and frame range. Enable camera export if needed.
3. To cast a live player, assign **Player rig** and click **Use player rig**. Verify the target skeleton and map or skip optional bones. Use compatible joint names and hierarchy. Leave the player role unassigned for scenes with only NPCs, props or cameras.
4. Choose **Send animation to Studio**. Return to the same cutscene and select **Import animation** or **Update scene**. Preview the shot, inspect **Set up in-game trigger**, then save the place. Keep the scene model, source bindings, generated scripts and imported result together.

Blender automatically preserves the Studio horizon on import, even when the reference model sits on a slope. For a fresh import, send the scene from Studio again and attach the OBJ if needed.

### How to cut between camera angles

Key the outgoing shot on frame 118 and the incoming shot on 119. An isolated pair of adjacent keys for camera position, rotation or field of view makes a hard cut at frame 119 even at high playback FPS. For an explicit cut, use **Constant** interpolation on the outgoing Blender key. Continuous sequences of baked keys retain smooth playback. After updating both plugins, send your animation again.

### How to bring in Terrain

Open **Cutscene → Environment**, enable **Terrain · OBJ** and click **Exact OBJ**. After saving, click **Finish OBJ**. Import the scene in Blender and choose **Attach OBJ / package**. [Choose an area, inspect water and refresh terrain](TERRAIN.md).

### How to organize an exact OBJ

Studio creates an OBJ, its MTL and image files. In Blender's file picker, enable **Move OBJ and textures into a folder**. After a successful import, the bridge moves the files beside `Example.obj` that belong to that export into `Example_RRB`. Images referenced by neighboring MTL files keep a copy in the original folder. Existing folders are left intact. Moving files is off by default and Blender Undo cannot reverse it.

If different parts show the same image, try **Keep Blender materials** when attaching the OBJ to a fresh Studio import. This keeps each part's current material. Check the result in **Z → Material Preview**.

### Add to an existing Blender cutscene from Studio

In 1.6.0 you can bring in a forgotten prop or actor midway through animation. For the first transfer, use **Send scene to Blender** as usual.

1. Open the same cutscene in Studio. For a new object, choose its category and click **+ Add selection**. For a linked object, edit it in Studio.
2. Under **Transfer**, click **Add to or update in Blender**.
3. Open the matching cutscene in Blender, stop playback and choose an action under **Roblox → Cutscene**.

| Action | Effect |
| --- | --- |
| **Add missing** | Bring in missing actors, props, parts, scenery, lights, atmosphere settings and sound cues. |
| **Update** | Add missing items and also refresh free rig and prop positions, static part geometry and materials, unbound lights and unkeyed atmosphere settings. |
| **Add lights, sounds and VFX** | Bring in missing lamps, world settings, sound markers and effects. Use **Add missing** for effects on new actors or props. |

Existing keys, cameras, events, attachments and timeline settings stay in place. Updates keep objects absent from the packet, skeletons, control rigs and exact OBJ meshes. Studio records a persistent `RRB_VisualId` attribute on visual nodes. Ambiguous same-name parts from older files are skipped with a warning. Save a separate copy before updating if you want to keep earlier static edits.

### Pass a prop between characters

1. On the pickup frame, select the key in the 3D Viewport. Its controls appear at the top of the cutscene panel. Place the key in the first character’s hand.
2. In **Target**, choose that character. Pick the hand under **Bone / Body Part**, leave **Entire Scene** off and click **Attach / change**. The attachment keeps the key’s current pose. If the controls are hidden, click the prop in **Animated objects**. Adjust the grip with **G** and **R**, then press **I** in the viewport.
3. On the handoff frame, bring both hands together. Choose the second character and their hand bone, then click **Attach / change** again. The earlier grip stays on the timeline.
4. Click **Release** on the frame when the key should move independently. Animate the rest of its path in Blender.

### Animate prop size

1. Click your prop in **Animated objects**. On the first frame, press **I** in the viewport. If a keying set is active, make sure it includes scale.
2. On another frame, press **S**, type **2**, confirm, then press **I**. The prop doubles in size. Use **S → X → 2** to scale one axis or **N → Item** for precise values.
3. Send and reimport the animation. Scrub the Studio preview. The parts move and resize about the prop pivot, including when the prop is held or released.

Size keys work on ordinary moving parts, mesh parts and models without a skeleton. Animate their controller. Keep scale positive. If a rotated part would shear, use the same scale on all three axes. Skeletal props keep their existing joint animation behavior.

## Integrate in a game

Put this function in a server Script in `ServerScriptService`. Replace `Intro` with the exact imported name or scene ID. Call `playIntro(player)` from an event that **your server has verified**. Here everyone sees the same action and only the participant's camera changes.

```luau
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Bridge = require(ReplicatedStorage:WaitForChild("RobloxRigBridge")
    :WaitForChild("CinematicService"))

local function playIntro(player)
    return Bridge.Trigger(player, "Intro", {
        Mode = "Player",
        Audience = "All",
        Camera = player,
        OffsetMode = "Auto",
        OnStopped = function(reason)
            print("Intro", reason)
        end,
    })
end
```

The function returns a handle. Store it to interrupt just that run with `shot.Stop()`. A new run for the same subject replaces their existing shot. Your server owns movement restrictions, collision, rewards and other gameplay state. Restore temporary changes in `OnStopped`, including interruptions. Check that the character still belongs to the same player before applying effects.

### Placement

Choose **one** call per event. In the following alternatives, `player` and `friend` are connected Players and `anchorPart` is a marker selected by the server.

```luau
Bridge.Trigger(player, "Intro", {Mode = "Original", Camera = false})
Bridge.Trigger(player, "Intro", {Mode = "Player", Audience = {player, friend}, Camera = player})
Bridge.Trigger(player, "Intro", {
    Mode = "Anchor",
    Anchor = anchorPart,
    OffsetMode = "Manual",
    Offset = CFrame.new(0, 1, 0) * CFrame.fromOrientation(0, math.rad(90), 0),
})
```

| `Mode` | What the initial transform means |
| --- | --- |
| `Original` | Use the saved scene origin and orientation. Keep the source scene available. |
| `Player` | Sample the spawned character's HumanoidRootPart. Align the first player pose, or the scene origin if no player role exists. |
| `Anchor` | Align the scene origin to a BasePart, Attachment, Model or CFrame. Pass a different marker on each call to reuse the scene. Moving the marker later does not move an active shot. |

Actors, props and camera paths move together. Nested parts of a rigid prop follow one Blender control. Animate the prop Empty to move the entire object.

- **Default** keeps the authored height in edit preview and at the original location. Player and anchor placement use automatic floor fitting.
- **Auto** enables floor fitting at every location. If an actor or prop goes completely below the floor at any sampled pose, its path is excluded from the calculation so it can emerge through the floor. The camera alone cannot lift visible actors or props. Check uneven floors and large meshes in Studio.
- **Manual** applies only the local position and rotation you enter. Reset both to zero for exact placement in any mode. The equivalent API options are `OffsetMode = "Manual", Offset = CFrame.identity`.

Previously saved **Auto** settings remain in effect. Switch to **Default** and save to restore authored height at the original location.

### Multiplayer and standalone animations

- `Audience` controls visual playback. `Camera` selects viewers independently for shots with an exported camera. Pass `"All"`, `"Player"` for the subject, a Player instance or a list of Players or user IDs. `Camera = false` leaves all cameras alone.
- Select recipients in the Studio panel and choose **Save for in-game playback**, or set them in server code. Per-call options take priority over saved panel settings and trigger defaults. The generated configuration is under `ServerScriptService/RobloxRigBridgeTriggers/<scene>`. Reimport preserves that ModuleScript. Put custom game logic outside the generated playback modules.
- The server selects viewers and sends a shared start time. Clients sample tracks locally, mask source visuals for their own view and restore them after playback. Private viewing controls presentation. Imported data in ReplicatedStorage can be read by clients.
- A player role is optional. For an NPC-only shot provide an audience. For a standalone imported `KeyframeSequence` provide the rig Model. These are separate examples using existing `marker`, `sequence` and `rig` references.

```luau
local shot = Bridge.Trigger(nil, "Showcase", {
    Mode = "Anchor", Anchor = marker, Audience = "All", Camera = false,
})
local clip = Bridge.PlayAnimation(nil, sequence, {Rig = rig, Audience = "All", Loop = false})
```

Client requests via `Bridge.Request(sceneName)` are denied by default. Enable only with server-side authorization in the scene configuration. Direct server calls use `Bridge.Trigger`.

## Limits and troubleshooting

- Use a single machine and a trusted local session. A failed connection usually means the extension is disabled, Studio denied the request or another Blender instance has the port. Transfers held in memory are temporary. Save your Blender file and import the result into Studio before closing.
- Studio asset permissions can limit mesh, texture and skin data. **Exact OBJ** is a geometry fallback. Keep associated materials and textures together. OBJ contains no skin weights. Estimated deformation can differ from Studio. Use **Z → Material Preview** to inspect available maps. [Performance measurements from 1.3.0](PERFORMANCE.ru.md) are available in Russian.
- One player role per shot. Use compatible NPC rigs for other actors. Environment animation, animated character scaling and lens shift are unsupported. Roblox camera export expects perspective projection.
- A cinematic animation packet is limited to 30 MiB. Shorten the range or increase the sample step, then check fast movement and cuts. Input HTTP bodies are limited to 32 MiB. Split very large selections.
- Verify final placement, avatar proportions, streaming, client visibility and camera restoration in Play mode with two clients. Offline simulations cannot reproduce all Studio behavior.

## Build and test

From the repository root, use Python 3.10 or newer with the standard library. On Windows `py -3` may replace `python`. No installed Blender or Studio is required to build.

```sh
python tools/build_blender_extension.py
python tools/build_roblox_plugin.py
python tools/verify_cinematic_release.py
```

The [test guide](CONTRIBUTING.md) covers Python, background Blender, schema validation, Luau and manual Studio checks. The [protocol](protocol/) uses bridge v1, cinematic v2 for scenes without events and v3 with events.

## License

The Blender extension and project files outside `roblox_plugin/` use [GPL-3.0-or-later](LICENSE) unless otherwise noted. Studio code, including the playback code generated for games, uses the [MIT License](roblox_plugin/LICENSE). Retain its notice when redistributing that code. Blender, Roblox Studio and their assets are separate products. The tools contain no bundled third-party application or game project.
