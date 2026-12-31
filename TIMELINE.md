# Rig Bridge 1.6.0 · Timeline events, sounds and cutscenes

[Русский](TIMELINE.ru.md) · [Setup](README.md) · [Timeline sounds](#timeline-sounds) · [R6 and R15 controls](CONTROLS.md)

## Play a local effect from a marker

If a client script already listens to a `BindableEvent` called `Play` in your effect model, you can link it directly.

1. Add a **Play** marker on the **Viewers** channel in Blender and transfer the animation to Studio. If an existing result already contains the marker, update the plugin and click **Save for in-game playback** once in Edit mode.
2. In Explorer, select the model with a single direct `BindableEvent` child called `Play`, or select the `BindableEvent` itself. The target must be in `Workspace` or `ReplicatedStorage`.
3. Open **Timeline events** under the preview and click **Link** beside **Play**. Check the target shown under the marker. Disable any independent autoplay on the effect if you want it to start only on cue.
4. Test in **F5**. Each animation viewer's client calls `Play:Fire()` with no arguments at the marker. Clicking the time in Edit mode seeks to the marker and displays **F5 · Play** beside the preview clock. This shows timing only. Gameplay scripts run in Play mode. Use the **Camera** channel to limit the cue to viewers of the shot camera.

Each marker stores one explicit link. Matching names alone do nothing. Moving a marker and updating the scene keeps the link. Reconnect after changing its name or channel. **Unlink** removes only the reference. Make sure the client has loaded the effect and any existing scripted handler will not run it twice. For server actions, use the example below.

## Open a gate when a character touches a lever

1. Update both components. Name the Studio scene `Gate`, send it to Blender, import it and animate a lever pull.
2. At the contact frame, open **Timeline events → Add event**. Enter `GateOpen` and select **Server**. Optionally add a `Flash` event on the **Camera** channel at the same frame.
3. Drag the marker in Blender's timeline. Keep the `[RB:…]` suffix that identifies the scene and marker. Use the pencil to edit a name, frame or channel, the frame button to jump, or the X to remove. To repeat a name, add another event. Copying the marker directly duplicates its ID and blocks export. Ordinary notes and camera markers are ignored.
4. Choose **Send animation to Studio**. Select the matching cutscene and choose **Import animation**, then **Update scene** on subsequent transfers. Expand the event list under Preview. Each entry seeks to its frame. Edit preview, scrubbing, pause and looping never execute game code.
5. Put the following function in a Script under `ServerScriptService`. Call `local shot = startGate(player, room)` after the server approves an interaction. Provide a room model with `CutsceneAnchor` and an anchored BasePart named `Gate`. This example changes the real door until your game resets it.

```luau
local Bridge = require(game:GetService("ReplicatedStorage")
    :WaitForChild("RobloxRigBridge"):WaitForChild("CinematicService"))

local function startGate(player, room)
    return Bridge.Trigger(player, "Gate", {
        Mode = "Anchor",
        Anchor = room.CutsceneAnchor,
        Audience = "All",
        Camera = player,
        Events = {
            GateOpen = function(context, event)
                local gate = room:FindFirstChild("Gate")
                if gate and gate:IsA("BasePart") then
                    gate.CanCollide = false
                    gate.Transparency = 1
                end
                print(context.Token, event.frame, event.time)
            end,
        },
    })
end
```

Alternatively add `Events` to the table returned by **Set up in-game trigger**. Per-call options override defaults. Passing an `Events` table replaces the configured table for that run. Existing trigger modules are preserved, so add the field yourself when upgrading. Only your game supplies functions. Markers carry data.

## Subscribe on a client

Create a LocalScript under `StarterPlayerScripts`. Subscribe before playback using a scene name or ID plus an exact event name. A subscription persists across playbacks until disconnected. It does not replay previous cues.

```luau
local Bridge = require(game:GetService("ReplicatedStorage")
    :WaitForChild("RobloxRigBridge"):WaitForChild("CinematicService"))

local disconnect = Bridge.OnClientEvent("Gate", "Flash", function(context, event)
    print(context.SceneName, event.channel, event.id, event.time)
end)
script.Destroying:Connect(disconnect)
```

| Channel | Dispatch |
|---|---|
| Server · `SERVER` | Once per marker per active playback through the server's `Events` table, regardless of viewer count. |
| Viewers · `VISUAL` | Locally for animation recipients in `Audience`. |
| Camera · `CAMERA` | On the client with the active shot camera. Disabled by `Camera = false`. |

Events contain `id`, `name`, `channel`, `frame` and computed `time` in seconds. Context provides `SceneId`, `SceneName`, `Token`, `StartTime`, `Duration`, `Anchor`, `Result` and an optional `Player`. The server also has `Actors`, `Props` and `Character` when an avatar is bound. Use the token to isolate per-run state. The `RRB_SceneId` attribute on the scene model survives renaming.

## Timing and authority

- Time in seconds is `(frame − start frame) / (FPS / FPS Base)`. Frame 137 with frame 17 as the start at 60 FPS is 2 seconds. Export step does not quantize markers. The server checks the elapsed interval on Heartbeat. Skipped frames dispatch in order by frame, then creation ID, at the next update. Exact wall-clock simultaneity across devices is not guaranteed.
- The last pose holds until the authored end. The last frame's events run before normal completion. Each replay has a fresh token. `shot.Stop()` cancels remaining events. Replacement, a bound character change or losing the last viewer can interrupt the run. Game changes and handlers already started are the game's responsibility.
- Call `shot.AddViewer(otherPlayer, true)` on the server to admit a viewer mid-scene with camera permission. Omit the second argument for animation only. Returns false for a current viewer or a finished run. `Audience = "All"` selects connected players at launch. Authorize late joiners explicitly. Viewers added mid-scene skip local events that occurred before admission. Viewers present at launch receive early events once as soon as their local copy is ready. Server actions never restart.
- A new run with the same owner replaces that owner's old run. For independent shows without a player role, use `nil` as the first argument, explicit `Audience` and `Original` or `Anchor`. `Player` placement needs a connected player as reference. Stop a particular instance using its handle.
- Keep callbacks short. Handler errors are logged with the scene, marker and frame. Later events still run. Check game conditions again at the point of damage or rewards. Clients cannot submit a marker name to run a server action. Client requests pass through `Authorize`. Event names are replicated metadata, so keep secrets in server scripts.
- Moving a cue from frame 85 to 120 preserves the binding. Renaming a cue requires matching the new case-sensitive handler name. Unbound or deleted events do nothing. Repeated names have distinct IDs. A scene can have 4,096 events. Names allow 32 UTF-8 bytes.
- Use Cinematic Mode with `CinematicService.Trigger`, `Play` or `PlayAtPlayer`. Standalone `PlayAnimation` clips and low-level pose sampling do not dispatch scene events.

## Timeline sounds

> **An ID alone does not give Blender an audio file.** The bridge imports a marker and its settings. Blender needs a local file to play the sound. Studio can preview a linked Sound when the file is unavailable.

Try a footstep first. Open the imported shot in **Cutscene**, go to the frame where the foot touches the ground and expand **Timeline sounds**. Pick a frame before the end of the shot. **Audio preview → Example · Jump** adds a built-in Roblox cue for a quick test. If the corresponding file is unavailable locally, check it in Studio.

1. Click **+** next to **Timeline sounds** or use **Marker → Add Roblox sound** in the Dope Sheet, then enter a short name and a **SoundId** your experience can play. Set the volume.
2. Choose **Viewers** for everyone watching the animation or **Camera** for players seeing that shot through its camera. For a chase, use Viewers for the impact and Camera for the captured player's heartbeat. These are local, non-spatial sounds.
3. For an ID marker, click the frame number in the panel. Hover over the marker lane at the bottom of the Dope Sheet or Timeline and press **G**. Select a single sound marker and choose **Marker → Edit sound** to edit the cue. Keep the `[RS:…]` suffix. The source offset is in seconds. Length is in frames, with 0 meaning until the end of the sound or shot. To hear your own audio in Blender, choose the matching local file or select a top-level sound strip in the Video Sequencer and click **Link selected sound strip**. Move and trim linked strips in the Sequencer.
4. Click **Send animation to Studio**. In Studio choose **Import animation** or **Update scene**. Preview the result, refresh **Set up in-game trigger** and save the place. For a timing check, move the cue 30 frames later at 30 FPS and update the same scene. The sound should start one second later.

### Hear an ID marker in Blender

For a Sound already loaded in Studio, open the same shot in both programs. In Studio Edit mode, select the Sound or folder and click **Sounds → + Add selection**. Keep the panel open with **Blender audio · on**. In Blender, open **Timeline sounds → Audio preview** and enable **Preview sound markers by ID** and play the timeline. Studio plays linked markers that have no local file. Existing markers with matching IDs work without reimporting. For new cues, click **Add to or update in Blender** and then **Add lights, sounds and VFX** in the open cutscene.

If Studio shows **offline**, check the connection and both plugin versions. For **check IDs**, verify the selected Sounds and their availability in this place. Stop any Studio preview before playing the Blender timeline. Scrubbing a stopped timeline does not trigger playback.

**Playback through Blender's audio device**

Turn on **Preview sound markers by ID**. Choose a **Sound folder** containing your effects. For ID `123`, place `123.ogg` or `123.wav` in that folder and play the timeline from before the marker. Check the folder again after restarting Blender. The Sequencer plays linked strips directly.

For a sound effect you uploaded, you can also click **↓** beside its marker. Allow Blender online access, enter an [Open Cloud key with Asset Delivery access](https://devforum.roblox.com/t/creator-action-required-new-asset-delivery-api-endpoints-for-community-tools/3574403) under **API key for this request** and confirm ownership. Restart playback once the file is ready. The field is cleared after the request. The key itself expires according to your Roblox settings. Keep it private.

Files up to 20 MiB are saved in the selected folder or in `RobloxRigBridge/effects` under Blender's user data directory. Opening a project and playing the timeline never fetch files. Game playback permission alone may be insufficient for download. If Roblox denies access, use your own local source or check the sound in Studio.

Studio preview plays both channels. In game, the audience settings determine who hears each channel. `CinematicService` plays the sounds automatically. When using `PlaybackAdapter.Play` directly on a client, set `Sounds = false` in its options to handle audio yourself. Sampling poses alone does not play sounds. Gameplay effects still belong in server event handlers.

**What travels with a scene?** The bridge sends up to 256 cues with their names, asset IDs, timing, audience and fixed volume. Local audio and file paths stay on your computer. Muted or unlinked strips are skipped. Bake playback speed changes and effects into your source audio. Reimporting into a fresh Blender project restores markers with IDs. Keep your source project and files for waveforms.

## Manage existing scenes

- Open the scene list. **Imported** marks a playable result. **Select for in-game test (F5)** selects the scene for the test panel. Start Play with F5, then press **Play** in the panel. This runs configured trigger handlers. Test per-call callbacks through your own Script.
- For a clean shot, choose **Play without UI** in the F5 panel. The panel, game HUD, cursor, nameplates and available Roblox controls disappear for you when the shot starts. The shot preserves `BillboardGui` and `SurfaceGui` layers inside the current camera or with an `Adornee` inside it, so camera-local effects such as sprite clouds stay visible. Press **F1** to bring the controls back while the scene keeps playing. They also return when playback ends. Studio toolbars and protected system menus can still appear. For an existing place, click **Save for in-game playback** once in Edit mode after installing the updated plugin.
- **Update scene** stages new tracks and data, keeping the ID, result folder, `Play` RemoteEvent, preferences and game trigger module. Generated child modules and KeyframeSequences are replaced. Resolve those children again after updates. Failed import leaves the previous result usable. Transport stays at v1. Event-free scenes use v2 and event-bearing data uses v3. Re-export old truncated holds from the source project.
- Click **Rename** with the name field empty. Type over the selected name, then press **Enter** or **Save name**. **Cancel** leaves the name unchanged. You can also enter a new name before clicking **Rename**. Update calls that use the old name or use the stable scene ID. The result folder keeps its original name so existing paths still work.
- **Duplicate** creates an independent ID, copies events and audience, camera and offset attributes, and references the same originals. It gets a fresh default trigger without copying game code. Sending a copy to Blender restores the timing and markers. Existing local markers take precedence. A Studio scene transfer does not reconstruct original Blender Actions or control rigs. Keep the source .blend.
- **Delete** asks for confirmation. The bridge removes scene-owned results and references, preserving shared runtime, source objects and game scripts. Containers with nested originals stay in Explorer without scene registration. An edited trigger module is kept. Move or rename it if it occupies a name you want to reuse.

## Third-party IK/FK controls

For example, `Armature.008` drives `_Rig.001` using Child Of and Copy Location. Use `_Rig.001` as the R6 Dummy source and map HumanoidRootPart, Torso, Head, both arms and both legs. Extra hands and controls need no matching R6 joints. The bridge bakes evaluated poses. IK solvers, arbitrary bone stretch and mesh modifiers do not transfer. [Change an actor’s source step by step](CONTROLS.md#use-a-different-rig).
