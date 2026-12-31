# Changes in Roblox Rig Bridge 1.6.0

[Русский](CHANGES_1.6.0.ru.md) · [First shot](FIRST_SHOT.md) · [Installation](README.md#install-160)

> [!WARNING]
> This version may still contain many bugs. Smaller scenes with moderate workloads are generally less likely to encounter problems. Work on a copy and check the result in F5.

## New features

- [Lamps, Lighting, Atmosphere and VFX](LIGHTING.md). Create grouped impacts, time individual particle bursts, Beam and Trail tracks. Scrub an approximate Blender preview with available textures and flipbooks.
- [Terrain through Exact OBJ](TERRAIN.md). Pick the area around the shot and check ground and water separately. Optionally organize the OBJ, MTL and referenced textures into their own folder on import.
- [Sounds and events](TIMELINE.md). Edit audio markers in the Dope Sheet, use local files or monitor available sounds through Studio. Link a marker to a client BindableEvent. The Edit preview clock shows the cue, and F5 runs the effect.
- [Character controls](CONTROLS.md). Keep IK hands in place or have them follow the torso.
- [Scene updates](README.md#add-to-an-existing-blender-cutscene-from-studio). Bring missing objects into an open shot, refresh supported properties, select animated objects at the top of the sidebar and use Blender’s G, R, S and I shortcuts.

## Preview and playback

1. Starting F5 from a paused preview preserves the character’s face decal.
2. Stopping preview restores the visibility of the original objects.
3. Removing a preview copy mid-shot restores the original transparency.
4. Reloading the plugin recovers visibility from surviving preview records.
5. A natural finish releases the preview. Seeking to the last frame still holds the pose.
6. Preview restores the camera when playback ends.
7. Moving a reference model after export preserves the authored origin of an imported shot.
8. The plugin detects accidental movement of the whole cutscene model before preview or update.
9. Preview and in-game playback at the original position use the same reference frame.

## Saved scenes and scripts

10. Improved upgrades of cutscenes saved with earlier versions.
11. The installer recognizes the older generated CinematicTimeline module.
12. Updates protect edited modules and nested user content.
13. Actors named Bindings or Play no longer shadow playback objects.
14. With the name field empty, Rename opens the current name for editing.
15. Cancelling a rename or switching scenes discards the pending edit.
16. Duplicating a long name leaves room for the suffix and preserves UTF-8 characters.
17. Deleting a shot preserves user scripts and referenced source objects.

## Moving props and physics in F5

18. Clients receive a model’s custom WorldPivot, avoiding an incorrect vehicle height when the pivot is offset.
19. Viewer copies restore recorded offsets of unanchored wheels, chassis and other parts that moved before playback.
20. Luau regression tests cover model placement both with and without a PrimaryPart.
21. Same-name parts use stable visual identifiers to find their recorded offsets.

## Camera

22. An isolated pair of adjacent keys cuts between shots without a brief fly-through.
23. Rotation and FieldOfView can jump cleanly at a cut.
24. Sparse sampling preserves cut boundaries.
25. Standalone camera export honors Constant interpolation.

## Automatic controls

26. R6 hand controls align with the end of the limb.
27. Two selected IK controls can move together.
28. Rotating both controls together keeps the bend direction.
29. IK handles a rotated torso and out-of-reach targets more consistently.
30. Keys retain the bend direction and axial twist.
31. Update R6 controls upgrades automatic rigs generated with 1.5.0 while retaining existing animation.

## Geometry, OBJ and terrain

32. A tilted reference model no longer tilts the entire imported horizon.
33. Terrain, scenery and props share the Studio horizon.
34. The OBJ importer uses part IDs when available to disambiguate duplicate MTL names.
35. Ambiguous material references no longer inherit the previous face’s texture.
36. Attaching an OBJ can keep existing Blender materials.
37. A scene containing only Terrain can be imported.
38. Refreshing terrain replaces the existing mesh without duplicates.

## Scene updates

39. Object IDs survive a Studio restart.
40. Copied parts receive distinct IDs.
41. Sending the same objects again avoids extra copies.
42. Add missing can bring new effects into an existing shot.
43. Adding objects preserves animation keys, bindings and settings.
44. A failed update rolls back import changes.

## Audio

45. Edit-mode audio uses the Studio plugin window.
46. Small timing differences between Blender and Studio no longer retrigger audio.
47. Reimport keeps retimed sound markers.
48. Editing an existing cue preserves speed and looping.

## Lighting

49. A lamp selected directly and through its model transfers once.
50. A renamed Atmosphere still transfers its settings.
51. Lights mounted on an Attachment or Bone can move and rotate independently.
52. Ending or interrupting preview restores the original lighting.
53. Opening empty channels no longer prevents a world setting from updating.

## Effects and events

54. Play without UI preserves BillboardGui and SurfaceGui layers inside the current camera or attached to it through an Adornee below it. Sprite clouds remain visible in clean recordings.
55. Viewers present at launch receive early cues after their local scene is ready.
56. Updating or duplicating a cutscene preserves local event links.
57. A marker with a changed name or channel cannot trigger its former target by mistake.
58. Effects picked manually and found inside a parent transfer once.
59. The VFX folder count reflects the folder itself. The transfer report lists effects found in models separately.
60. Explorer edits refresh the counts.
61. Fixed a rounding error that delayed flipbook frame changes.
62. Seeking and resuming playback avoids duplicate particle bursts.
63. Late viewers skip bursts that happened before they joined.

## Interface and performance

64. Overlapping shots keep nameplates hidden while a running shot still needs them hidden.
65. Nameplate visibility returns to its prior state after the last shot ends.
66. Ending overlapping shots respects the active interface settings.
67. Top bar handling accounts for nested objects with the same name in TopBarApp.
68. Rig Bridge property labels and standard channel groups stay in English in the Russian Blender panel.
69. Navigating the viewport with the Roblox sidebar open reuses scene lookups.
70. Rotating the view at a fixed frame reuses particle positions while beams and trails follow the view.

### Development measurements

| Scenario | Before | After |
| --- | ---: | ---: |
| Sidebar in a scene with 2,012 objects | 29 ms | 0.8 ms |
| Sidebar and 800 particles | 51 ms | 6 ms |

These timings came from specific development tests. They do not predict frame rates on other hardware. Geometry, materials, active effects and viewport shading all affect performance.
