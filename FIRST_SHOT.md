# Your first timed effect · 1.6.0

[Русский](FIRST_SHOT.ru.md) · [Installation](README.md#install-160) · [All changes](CHANGES_1.6.0.md)

Make a flash on frame 31, add smoke two frames later and record the result without the interface. The first exercise needs no scripts.

> [!WARNING]
> Version 1.6.0 may still have many bugs. A short shot with a few objects is less likely to run into problems. Start with a disposable Studio place and a new Blender file. Back up both files before upgrading an existing project.

## 1. Install both components

1. Open [release 1.6.0](https://github.com/smenah258-star/Roblox-Rig-Bridge/releases/tag/v1.6.0). Under **Assets**, download `RobloxRigBridge-1.6.0.rbxmx` for Studio and `roblox_rig_bridge-1.6.0.zip` for Blender. The **Source code** downloads are for developers.
2. In Studio, open **Plugins → Plugins Folder**. Move the old copy of Rig Bridge out of this folder, copy in the new `.rbxmx`, restart Studio and open **Plugins → Rig Bridge**.
3. In Blender, open **Edit → Preferences**. In the extensions menu, choose **Install from Disk**, select the ZIP without extracting it and enable Roblox Rig Bridge. Restart Blender. Place your cursor over the 3D Viewport, press **N** and open the **Roblox** tab.
4. In Studio, choose **Rig / Camera → Check connection**. If prompted, allow the plugin to contact `http://localhost:32191`. If the connection fails, check that only one Blender session is hosting the bridge and click **Connect to Studio** in Blender.

**Already have a cutscene?** Open a copy of your place, stop Play mode, select the shot and click **Save for in-game playback** in Studio to refresh the player scripts. Use **Update scene** for a new version of the animation. Section 5 explains how to add objects to an existing Blender file.

## 2. Set up the impact point in Studio

1. Choose **Cutscene**, enter `ImpactDemo` and click **Create**.
2. Insert a **Part**. Move it above the ground and enable **Anchored** in Properties so it stays there when the game starts. Name it `Target`.
3. Select `Target` in Explorer. In Rig Bridge, choose **Moving prop → + Add selection**. A moving prop lets you animate the whole block. Use **Environment** for static scenery and **Actor** for a character rig.
4. Use the **+** beside the block in Explorer to add an **Attachment**. Move it just above the top face of the block. This is where the particles appear. Select the attachment and choose **VFX → + Create impact**. You should get a group of four disabled ParticleEmitters. The effect is purely visual.
5. Click **Send scene to Blender**. In Blender, choose **Cutscene → Import scene**. Find **VFX** in **Animated objects** at the top of the panel.

## 3. Time the flash in Blender

1. In Output Properties, set **30 fps**, start frame **1** and end frame **91**. Enter **31** as the current frame. That is one second after the start.
2. Under **VFX**, press **▶** beside **Impact · 4**. One marker appears. Scrub from frame 25 to 45. Look for flash, fire and sparks on frame 31, then smoke around frame 33.
3. Select the marker and press **G** over the marker strip to move the hit. Click to confirm. Use **Shift+D** for a second hit. To delay only the smoke, expand **Group members** and change its delay in frames.
4. For a single ParticleEmitter, set **EmitCount** and click **Burst** on the desired frame. For a continuous effect, key it on and off. You can also set a pulse duration for Beam and Trail layers.
5. Edit colors, textures and flipbooks in Studio. Blender uses accessible images and falls back to a procedural preview when an image is unavailable. Check the final look in Studio. [Textures, groups and keyframes](LIGHTING.md#vfx).

## 4. Return the shot and test the recording

1. Click **Send animation to Studio** in Blender. Select the same `ImpactDemo` in Studio and click **Import animation**. On later transfers, choose **Update scene**.
2. In **Preview**, seek to one second. Click **Select for in-game test (F5)**. If Studio asks for script creation permission, check the plugin name before allowing the import.
3. Press **F5**. In the cutscene panel, select **Start at scene origin**. Try **Play**, then **Play without UI**. If the shot has no camera track, point the camera at the block. Press **F1** to restore controls while the shot continues.
4. Save the Studio place and the Blender file when the result looks right.

### Use a scripted effect you already have

If the model has a `BindableEvent` named `Play` and a client script that listens to it, use **Timeline events**. This example works independently of the particle group above.

1. In Blender, click **Add event** on the desired frame, type `Play` and choose **Viewers**. Send the animation and update the same scene in Studio.
2. In Explorer, select the intended `BindableEvent` in Workspace or ReplicatedStorage. Open the event list under the preview and click **Link** beside `Play`. Check the target path. Disable independent autoplay in the model if you want a single launch.
3. When you seek to that time in Edit mode, **F5 · Play** appears beside the preview clock. This is a timing cue. In F5, the viewer's client calls `Play:Fire()` with no arguments. Your script chooses where the effect appears. Matching names alone do nothing.
4. If the handler needs coordinates or server logic, use the [Luau examples](TIMELINE.md). Moving the marker keeps the link. After changing its name or channel, link the target again.

## 5. Extend the shot

| Goal | Steps |
| --- | --- |
| Add a light while keeping your keys | In Studio, put a PointLight under the block's Attachment. Click **Add to or update in Blender**. Stop playback in Blender and click **Add missing**. **Update** also refreshes supported properties on existing objects. [What each option changes](README.md#add-to-an-existing-blender-cutscene-from-studio). |
| Light the hit | Choose the lamp in **Animated objects**. Set **Brightness** to 0, 6 and 0 on frames 30, 31 and 36. Press **I** over the field after each change. Check **Z → Rendered**. Use **G** and **R** to offset the lamp from the Attachment. [Lights and atmosphere](LIGHTING.md). |
| Add sound | Add a loaded Sound to **Sounds** in Studio. In Blender choose **Timeline sounds → Audio preview → Preview sound markers by ID**. Keep the Studio panel open with monitoring enabled. Blender cannot download audio from an ID alone. Studio or a matching local file provides the audio. [Audio options](TIMELINE.md#timeline-sounds). |
| Cut to another angle | Key position, rotation and FieldOfView on frames 50 and 51 with different framing. For an explicit cut, set **Constant** on the outgoing key. Send the animation again. [Camera and OBJ](README.md#how-to-cut-between-camera-angles). |
| Include terrain | In Studio, enable **Environment → Terrain · OBJ** with a radius of 128 to start. Click **Exact OBJ**, save the file and click **Finish OBJ**. In Blender use **Attach OBJ / package**. [Area, materials and water](TERRAIN.md). |

Seeing more effects than expected? Compare the **VFX** folder count with the transfer report. Props can supply effects automatically even when the folder is empty. For a slow scene, reduce the Terrain area, the active emitter count and the length of the test section. When [reporting a problem](https://github.com/smenah258-star/Roblox-Rig-Bridge/issues/new?template=bug_report.md), include the mode, frame, versions and steps. Remove local paths and private information from logs.
