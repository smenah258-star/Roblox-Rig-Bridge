# Changelog

## 1.0.0

Initial public release package.

- Transfer Motor6D rigs, supported skinned geometry and scene references between Studio and Blender over a local HTTP connection.
- Export rig animation, camera motion and multi-actor cutscenes with animated props, attachments, field of view and root motion.
- Preview imported results and use the server-side Luau playback API with original, player-relative or anchor-relative placement, automatic floor clearance or manual offsets.
- Preserve authored height at the original location by default. Exclude fully submerged tracks from floor fitting and keep nested prop parts aligned during editing and playback.
- Configure animation and camera recipients separately. Reuse the same shot with different runtime anchors.
- Default to English, support Russian and keep user-provided names intact.
- Retain encoded cinematic snapshots for repeated HTTP requests, avoid copying request-owned geometry twice and check the Blender keymap on registration and file load.
- Ship public source, neutral fixtures, bilingual setup instructions and verified Studio and Blender installers. The transport remains version 1 and the cinematic schema remains version 2.
