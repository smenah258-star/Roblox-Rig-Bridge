"""Native/foreign player placement: own skin is a reference, external anchor is explicit."""
from pathlib import Path
import json
import sys

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension import cinematic_retarget as retarget, cinematic_camera as modes
from blender_extension.cinematic_scene import import_cinematic_scene, export_cinematic_animation, add_camera
from blender_extension.cinematic_lifecycle import is_actor_member
from blender_extension.player_placeholder import player_placeholder_payload
from blender_extension.rig_import import import_rig
from blender_extension.matrix_codec import roblox_to_blender_matrix
from blender_extension.cinematic_protocol import local_cframe


def matrix(frame):
    return Matrix(roblox_to_blender_matrix(frame, 1))


def close(first, second):
    assert max(abs(first[i][j] - second[i][j]) for i in range(4) for j in range(4)) < 1e-4


blender_extension.register()
cases = []
try:
    for foreign in (False, True):
        scene = bpy.context.scene
        source = valid_scene()
        source.update(scene_id="foreign-placement" if foreign else "native-placement", actors=[], cameras=[], export_camera=False)
        origin = import_cinematic_scene(source, stud_scale=1)
        origin.matrix_world = Matrix.Translation((8300, -4200, 25)) @ Matrix.Rotation(.7, 4, "Z")
        actor = import_rig(player_placeholder_payload())
        actor.name = "PlayerWithIK" if foreign else "ImportedPlayer"
        if foreign:
            del actor["rrb_metadata_zlib_b64"]
        # Import at zero, then manually place in the scene before connecting it.
        actor.matrix_world = origin.matrix_world @ Matrix.Translation((13, -8, 4)) @ Matrix.Rotation(.3, 4, "Z")
        scene.rrb_cinematic_settings.player_rig = actor
        assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
        rig = retarget.metadata(actor)
        root = actor.pose.bones[rig["bone_name_by_part"][rig["root_part_id"]]]
        root.rotation_mode = "XYZ"
        for frame, factor in ((7, 0), (37, 1)):
            root.location = (factor * 1.4, factor * .2, factor * .1)
            root.rotation_euler.z = factor * .5
            root.keyframe_insert("location", frame=frame)
            root.keyframe_insert("rotation_euler", frame=frame)
        camera = add_camera(origin)
        modes.configure(origin, camera, actor)
        for frame, style in ((7, "FIRST_PERSON"), (17, "FREE"), (27, "FOLLOW")):
            scene.frame_set(frame)
            camera.rrb_cinematic_camera_style = style
            modes.key_style(origin, camera, actor)
        scene.frame_start, scene.frame_end, scene.render.fps = 7, 37, 30
        scene.frame_set(23, subframe=.25)
        settings = scene.rrb_cinematic_settings
        settings.player_start = None
        original = export_cinematic_animation(origin)
        player_id = actor["rrb_scene_object_id"]
        raw_actor = next(item for item in original["actors"] if item["id"] == player_id)
        first = raw_actor["root_motion"]["keyframes"][0]["cframe"]

        # Arbitrary mesh origin / nonuniform skin scale aren't an HRP anchor.
        skin = bpy.data.objects.new("SkinWithOffsetPivot", bpy.data.meshes.new("Skin"))
        scene.collection.objects.link(skin)
        skin.matrix_world = origin.matrix_world @ Matrix.Translation((37, -14, 8))
        skin.scale = (.6, 1.4, .9)
        skin.modifiers.new("PlayerSkin", "ARMATURE").object = actor
        assert is_actor_member(actor, skin)
        settings.player_start = skin
        own = export_cinematic_animation(origin)
        own_actor = next(item for item in own["actors"] if item["id"] == player_id)
        assert own["player_start"]["cframe"] == first
        assert own_actor["root_motion"] == raw_actor["root_motion"]
        assert own_actor["animation"]["keyframes"] == raw_actor["animation"]["keyframes"]
        assert own["cameras"] == original["cameras"]
        assert scene.frame_current == 23 and abs(scene.frame_subframe - .25) < 1e-5
        # Native bone-parented visual parts are also in the rig, without modifiers.
        visual = next((obj for obj in actor.children_recursive if obj.type == "MESH"), None)
        if visual is None:
            visual = bpy.data.objects.new("BoneParentedPlayerReference", bpy.data.meshes.new("BonePart"))
            scene.collection.objects.link(visual)
            visual.parent, visual.parent_type, visual.parent_bone = actor, "BONE", root.name
        assert is_actor_member(actor, visual)
        settings.player_start = visual
        assert export_cinematic_animation(origin)["player_start"]["cframe"] == first

        marker = bpy.data.objects.new("ExternalPlayerStart", None)
        scene.collection.objects.link(marker)
        marker.parent = origin
        marker.matrix_basis = Matrix.Translation((-7, 3, 11)) @ Matrix.Rotation(-.8, 4, "Z")
        assert not is_actor_member(actor, marker)
        settings.player_start = marker
        anchored = export_cinematic_animation(origin)
        anchored_actor = next(item for item in anchored["actors"] if item["id"] == player_id)
        target = anchored["player_start"]["cframe"]
        assert anchored_actor["root_motion"]["keyframes"][0]["cframe"] == target
        delta = matrix(target) @ matrix(first).inverted()
        for raw, key in zip(raw_actor["root_motion"]["keyframes"], anchored_actor["root_motion"]["keyframes"]):
            close(matrix(key["cframe"]), delta @ matrix(raw["cframe"]))
        assert anchored_actor["animation"]["keyframes"] == raw_actor["animation"]["keyframes"]
        for raw_cam, aligned_cam in zip(original["cameras"], anchored["cameras"]):
            for raw, key in zip(raw_cam["keyframes"], aligned_cam["keyframes"]):
                close(matrix(key["cframe"]), delta @ matrix(raw["cframe"]) if raw.get("player_actor_id") else matrix(raw["cframe"]))
                assert key["field_of_view"] == raw["field_of_view"] and key.get("cut") == raw.get("cut")
        assert anchored["animated_props"] == original["animated_props"]
        assert actor.animation_data.action is not None and root.location.length > .1
        close(matrix(local_cframe(target, anchored_actor["root_motion"]["keyframes"][-1]["cframe"])),
              matrix(local_cframe(first, raw_actor["root_motion"]["keyframes"][-1]["cframe"])))
        cases.append({"raw": original, "own_part": own, "anchored": anchored})
    (ROOT / "artifacts/player_placement_roundtrip.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    print("RRB_PLAYER_PLACEMENT_OK: native/foreign rigs, manual placement, own skin / bone part, external rotated start, preserved root motion / poses, FP/FREE/FOLLOW, FOV and far origin")
finally:
    blender_extension.unregister()
