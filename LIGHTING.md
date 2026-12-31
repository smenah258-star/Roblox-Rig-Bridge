# Lighting, sounds and VFX from Studio · 1.6.0

[Русский](LIGHTING.ru.md) · [Audio ID preview](TIMELINE.md#hear-an-id-marker-in-blender) · [Main guide](README.md)

[Install both 1.6.0 files](README.md#install-160), restart Studio and Blender and connect the bridge. Try the workflow on copies of your place and Blender file first.

## Choose sources in Studio

Open a cutscene. Select the source in Explorer, choose a category and click **+ Add selection**. The original stays in place.

| Category | Explorer selection | Result in Blender |
| --- | --- | --- |
| Lighting | PointLight, SpotLight, SurfaceLight or an object containing lamps | Lamps with their Studio transforms and settings |
| Lighting | Lighting service | Global settings and a separate track for each existing Atmosphere |
| Lighting | One Atmosphere under Lighting | Only the selected atmosphere |
| Sounds | Sound or folder containing sounds | Markers with asset ID, volume, offset, speed and looping |
| VFX | ParticleEmitter, Beam, Trail or a folder containing them | Playback controls in the **VFX** group |

Lamps and effects on actors, moving props and scenery travel with their owners. You can also send individual effects without geometry. Each cutscene supports up to 128 lamps, 32 world settings tracks, 256 sound cues and 256 effects.

## Bring the selection into Blender

1. In Studio, click **Send scene to Blender** for a first transfer. For an existing shot, choose **Add to or update in Blender**. [Update guide](README.md#add-to-an-existing-blender-cutscene-from-studio).
2. Open **Roblox → Cutscene** in Blender. Click **Import scene** for a new shot. For the same shot already open in Blender, click **Add lights, sounds and VFX**. This adds missing sources while keeping existing keys, rigs and marker timing.
3. In Studio, **Folders** shows the current contents of Lights, Sounds and VFX. **World** counts Lighting and Atmosphere. Lamps and effects inside actors, props and scenery transfer automatically. The transfer report lists how many came from each source.
4. In Blender, pick a lamp under **Animated objects → Lamps**. Hover over its name to see the source path. Create lights in Studio, preview them in Blender with **Z → Rendered** and check the result in Studio.
5. In **Timeline sounds**, move each marker to its starting frame. New cues start at the first frame. Existing cues keep their timing.

## VFX

**Why do I see effects in Blender when the VFX folder is empty?** A car can contain four ParticleEmitters. In that case the transfer report shows **VFX 4 (0 from folder, 4 from objects)**. Click **Show entries** in Studio for the paths of the first six automatically detected effects. An effect you also add to VFX counts toward the folder total and transfers once.

### One impact on the hit frame

1. Open a cutscene in a test place. Select an **Attachment** at the impact point or one part. Click **VFX → + Create impact**. The plugin uses the selected attachment or creates one at the center of the part. It adds four disabled ParticleEmitters to your cutscene. This is a visual effect only. It does no damage and applies no force.
2. Send the scene to Blender and import it. Go to **Animated objects → VFX**, move to the hit frame and click **▶** beside **Impact · 4**. A single marker fires the flash, fire and sparks. Smoke follows two frames later at 30 fps.
3. Scrub in either direction. Select the marker and press **G** over the marker strip to move the whole burst. Press **Shift+D** and move the copy for another hit. At a cue, click **×** beside **Trigger** to remove it.
4. Click the group name and expand **Group members**. Toggle layers, set particle counts **×** or beam and trail duration in frames, and adjust each layer’s delay **+** in frames. These values apply to every group cue. To override one hit, select an emitter and add an individual burst at its actual emission frame. For a hit at frame 30 with a smoke delay of +2, place the smoke burst on 32. It replaces just that burst.

**Custom groups.** Effects sharing a part or attachment are grouped automatically. Beams and trails use Attachment0. To combine different mounts, select a folder or model in Studio and click **VFX → + Add selection**. In Blender, select several VFX objects in the Outliner and click **Assign group**. Enter a new name or pick an existing one. Select all members to rename a group and keep its markers. Each layer keeps its individual keys. Beams and trails resume their keyed state after each pulse.

**Studio settings.** Edit each emitter’s texture, color, size, speed and lifetime in Studio. Optional numeric attributes initialize the particle count (`EmitCount`), layer delay (`EmitDelay`) and beam or trail duration (`EmitDuration`). Times are in seconds and convert to frames on import. Returning takes keep their Blender group settings.

### What the Blender viewport shows

Preview starts enabled. Toggle **VFX** beside **Animated objects** to hide it without changing export. Blender previews motion, tint, fade, rotation, light emission, curved beams and trails. The viewport uses a shared budget of 1,600 particles and bounded history. The overlay is excluded from F12 renders. Random distributions, lighting and blending may differ from Roblox. Check the final appearance in Studio.

**Textures.** Sending a scene automatically tries to read ParticleEmitter, Beam and Trail images. Accessible textures with alpha are shared and packed into the saved Blender file. You don't need to sign into Roblox from Blender or manage PNG files. Select a source and expand **VFX preview** to check its image status.

When Roblox [denies image access](https://create.roblox.com/docs/reference/engine/classes/EditableImage), a texture is too large or the packet is full, the procedural preview remains available. The bridge accepts up to 32 effect textures per send, up to 1024 × 1024 each, within the remaining transfer budget. Game playback keeps using the original Studio effects. After changing a texture, send the scene again and choose **Update** in Blender.

**[Flipbooks](https://create.roblox.com/docs/reference/engine/classes/ParticleEmitter#FlipbookLayout).** Set up a 2×2, 4×4, 8×8 or Custom grid in Studio. The image width must be divisible by the column count and its height by the row count. Scrubbing selects a cell for each particle's age. OneShot plays over its lifetime, Loop repeats, PingPong reverses at the ends, and Random crossfades between random cells. Frame rate ranges and random starts are supported. [Beams](https://create.roblox.com/docs/effects/beams) and [trails](https://create.roblox.com/docs/reference/engine/enums/TextureMode) use the texture mode and length. Beams also support scrolling.

Keyframed prop movement works immediately. For trails and particles on bones, IK or constrained objects, pause playback, select an effect and click **Refresh VFX motion**. The plugin samples the shot and restores your playhead. Refresh after changing constrained motion or reopening the file. Samples stay in memory and create no animation keys.

**Updating an earlier 1.6.0 test file.** Install both updated plugins and restart both apps. Choose **Add to or update in Blender** in Studio and **Update** in Blender. Existing sources receive preview settings and second endpoints. **Add lights, sounds and VFX** only adds missing sources.

### Individual controls

Try a flash on a car. Put a **ParticleEmitter** inside an **Attachment** on a car part in Studio. Set its appearance and turn **Enabled** off. If the car is already a moving prop, send the scene. For an individual source, select it and choose **VFX → + Add selection**.

1. In Blender, choose the emitter under **Animated objects → VFX**. On long lists, search by name, type or part of the Studio path. A small ring marks the source, or Attachment0 for a beam or trail.
2. Go to the impact frame, set **EmitCount** and click **Burst**. An integer Studio attribute named `EmitCount` from 1 through 1000 sets the initial count. The default is 10. Bursts work even when **Enabled** is off.
3. The new marker is selected. Hover over the marker strip in the Timeline or Dope Sheet and press **G** to move it. Use **Shift+D** to copy it to another frame. At the burst frame, **Replace** updates the count and **×** deletes the burst. Keep the bracketed identifier in the marker name. The **Marker** menu also offers a burst command for the selected emitter.
4. For continuous effects, click **Turn on** at the start and **Turn off** at the end. Both insert keys. Hover over a numeric field and press **I** to animate it. The channels button beside the name prepares groups in the Dope Sheet and Graph Editor.
5. Click **Send animation to Studio** and import it in the same cutscene. In Studio, start playback a few frames before the impact. Seeking in Studio clears particle and trail history.

| Studio object | Blender controls |
| --- | --- |
| [ParticleEmitter](https://create.roblox.com/docs/reference/engine/classes/ParticleEmitter) | Enabled, particles per second and one-shot bursts |
| [Beam](https://create.roblox.com/docs/reference/engine/classes/Beam) | Enabled and width at each end |
| [Trail](https://create.roblox.com/docs/reference/engine/classes/Trail) | Enabled and trail lifetime |

Set both **Attachment0** and **Attachment1** on a Beam or Trail in Studio. Effects follow their owners. Animate the actor or prop to move them. Keep the original objects in the place so playback can copy them. Each emitter supports up to 1024 bursts with one burst per frame.

## Light on an Attachment or Bone

Newly imported lights use the mount as their local zero. Select the light under **Lamps**. Press **G** to move it, **R** to rotate and **I** in the viewport to key the transform. **Key light and transform** also records the light settings. **Alt+G** and **Alt+R** reset the local offset and rotation. Key the reset if the frame already has transform keys.

The lamp follows its parent. Moving a headlight leaves the car, the original mount and any smoke sharing that mount in place. Rotating a PointLight has no visible effect. Existing Blender files keep their original coordinates and animation.

## Animate a spotlight

Select an enabled SpotLight and click **Light channels**. The Dope Sheet and Graph Editor show **Brightness**, **Color**, **Angle** and other groups without adding any keys. Property labels stay in English with either interface language. In old files, use the channels button to update the built-in groups. Custom group names are preserved.

For a flash, set brightness to 0 and press **I** with the pointer over the field. Five frames later set brightness to 6 and press **I** again. Ten frames later return to 0 and add the third key. Adjust the brightness curve in the Graph Editor. The lamp's transform remains unkeyed. Use **Key light and transform** to record all properties together with the pose.

For a flashlight, choose the rig under **Target** and use **Bone** to select `RightHand` for R15 or `Right Arm` for R6. You can also select a prop control or the cutscene camera. **Snap to target** moves the lamp to its target. **Keep position** preserves its current pose. **Detach light** removes the binding. Changing the parent affects the entire track.

## Atmosphere and audio

- Select Lighting in the Outliner and click **Light channels**. For an individual Atmosphere, click **Atmosphere channels**. Adjust available values such as clock time, ambient colour, density or haze and click **Key atmosphere** at each desired frame. The bridge matches Atmosphere objects by ID, skips missing or ambiguous targets and leaves Sky and post-processing effects alone. It creates no missing Atmosphere objects.
- **An ID alone does not give Blender an audio file.** The bridge imports a marker and its settings. Blender needs a local file to play the sound. Studio can preview a linked Sound when the file is unavailable. Enable **Preview sound markers by ID**. [Audio setup](TIMELINE.md#hear-an-id-marker-in-blender).

## Check the result

Click **Send animation to Studio**, then **Import animation** or **Update scene** in Studio. Check lamp movement, atmospheric changes and audio. Press **Stop** and check the original lighting and visibility. For F5, refresh the game scripts with **Save for in-game playback** and click **Select for in-game test (F5)**. Keep your animated `.blend` for future edits.

If a model containing the shot geometry moved away from its saved position, inspect the model in Explorer. Choose **Restore position** for an accidental whole-model move or **Use this position** for an intentional move. If the reference moved independently or some sources are external, check the pivot and object positions manually. The plugin leaves those sources in place.
