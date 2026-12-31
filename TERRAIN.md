# Terrain in Blender with Exact OBJ

Use the ground as a reference for foot placement, frame a shot inside a cave or line up a boat with the water. Rig Bridge 1.6.0 adds **Terrain** and, where applicable, **Terrain · Water** to the **ENVIRONMENT** collection. Roblox continues to use the original map when the shot plays.

## First transfer

1. [Install both 1.6.0 files](README.md#install-160), restart both applications and choose **Cutscene** on both sides.
2. Open your cutscene in Studio. Enable **Environment → Terrain · OBJ**. Selecting `Workspace.Terrain` in Explorer and clicking **+ Add selection** also enables it.
3. Start with a radius of **128**. To frame a distant location, select a part near the action and click **Centre Terrain on selection**. This captures its position without adding the part to the cutscene.
4. Click **Exact OBJ**. The plugin sends the scene to Blender first if needed. Wait for the Studio dialog, then save the `.obj`. Click **Finish OBJ** once the file is written or the dialog is cancelled. During preparation you can use **Cancel Terrain export**.
5. In Blender click **Import scene** if needed, then **Attach OBJ / package** and choose the saved OBJ. Inspect the result with **Z → Material Preview**.

## Choosing the area

Click the radius to cycle through 32, 64, 128, 192 and 256 studs. Each value is the distance from the centre to each side of a cube aligned with the Studio world axes. A radius of 128 captures roughly 256 studs across. Use 32 or 64 for a close-up and reserve larger areas for wide shots. The centre snaps to the four-stud terrain grid. Changing the area preserves the shot's coordinate system.

The default centre is the cutscene origin, typically world zero for an empty shot. A selected Part, Model, Attachment or Camera can provide a fixed world position. Moving that object later leaves the saved position unchanged. Click **Reset centre** to return to the scene origin.

## Updating a shot

Repeat **Exact OBJ** and **Attach OBJ / package** for the same scene after editing the map. Enable **Keep Blender materials** in the file picker to keep your own material assignments. Terrain follows the environment visibility, wireframe and selection controls.

Regular scene transfers carry only a flag for Terrain. Disabling it affects future exports and leaves existing Blender terrain in place. Attaching another terrain area replaces the generated meshes. Importing dry ground removes the earlier water layer.

## Troubleshooting

- **Empty area.** Pick a part near ground level and try a radius of 64. A volume entirely underground or in the sky contains no surface.
- **The Terrain hint remains visible.** Check that the OBJ belongs to this cutscene and attach it using the Roblox panel. Leave `RRB_OBJ_Preview` in place until Studio finishes writing the file.
- **Memory or triangle limit.** Reduce the radius. The exporter reads tiles, shares vertices and splits geometry into [EditableMesh](https://create.roblox.com/docs/reference/engine/classes/EditableMesh) chunks of up to 18,000 triangles. A cutout over 300,000 triangles stops before saving.
- **Small differences in shape.** The plugin builds a surface from [Terrain voxel occupancy](https://create.roblox.com/docs/reference/engine/classes/Terrain#ReadVoxelChannels) and adjusts vertices with short raycasts. Thin ledges, small openings and shorelines may differ. Materials use Studio colours. Biome textures, grass blades, waves and water reflections are omitted. Check precise foot contact in Studio.

[Русская версия](TERRAIN.ru.md)
