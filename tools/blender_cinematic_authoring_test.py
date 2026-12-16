"""Real depsgraph tests for atomic modes, mouse look and animated attachments."""
import copy
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension import cinematic_camera as cameras, cinematic_props as props, cinematic_retarget as retarget
from blender_extension.cinematic_navigation import LookSession, register_shortcut
from blender_extension.cinematic_scene import import_cinematic_scene, add_camera, role_objects, export_cinematic_animation, validate_blender_scene
from blender_extension.rig_import import import_rig, decode_metadata
from blender_extension.player_placeholder import player_placeholder_payload
from blender_extension.matrix_codec import roblox_to_blender_matrix


def world(obj):
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()


def close(a, b, eps=8e-4):
    if isinstance(a, Matrix):
        a, b = [v for row in a for v in row], [v for row in b for v in row]
    assert max(abs(x-y) for x, y in zip(a, b)) < eps, (a, b)


def quaternion_angle(a, b):
    return LookSession._angular_delta(a, b).length


blender_extension.register()
try:
    scene, bundles = bpy.context.scene, []
    for foreign in (False, True):
        payload = valid_scene()
        payload["scene_id"] += "_foreign" if foreign else "_native"
        payload["actors"], payload["cameras"], payload["export_camera"] = [], [], False
        origin = import_cinematic_scene(payload, stud_scale=.28)
        scene.frame_start, scene.frame_end = 0, 48
        actor = import_rig(player_placeholder_payload(), stud_scale=.28, move_to_origin=True)
        original = decode_metadata(actor)
        names = original["bone_name_by_part"]
        head_id = next(p["id"] for p in original["parts"] if p["name"] == "Head")
        hand_id = next(p["id"] for p in original["parts"] if p["name"] == "Right Arm")
        head, hand = actor.pose.bones[names[head_id]], actor.pose.bones[names[hand_id]]
        controls = None
        if foreign:
            # A rotation controller in another Armature fully replaces Head
            # rotation. Mouse look must find it, rather than editing dead data.
            data = bpy.data.armatures.new("ExternalLookControl")
            controls = bpy.data.objects.new("ExternalLookControl", data)
            scene.collection.objects.link(controls)
            bpy.context.view_layer.objects.active = controls
            bpy.ops.object.mode_set(mode="EDIT")
            bone = data.edit_bones.new("Look")
            bone.head, bone.tail = (0, 0, 0), (0, 0, .2)
            bpy.ops.object.mode_set(mode="OBJECT")
            constraint = head.constraints.new("COPY_ROTATION")
            constraint.target, constraint.subtarget = controls, "Look"
            constraint.owner_space, constraint.target_space = "WORLD", "LOCAL"
            del actor["rrb_metadata_zlib_b64"]
        settings = scene.rrb_cinematic_settings
        settings.player_start = None
        settings.player_rig = actor
        assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
        rig = retarget.metadata(actor)
        mapped_head = next(p["id"] for p in rig["parts"] if p["name"] == "Head")
        mapped_hand = next(p["id"] for p in rig["parts"] if p["name"] == "Right Arm")
        camera = add_camera(origin, "AtomicCamera")
        settings.camera = camera
        assert bpy.ops.rrb.use_cinematic_camera() == {"FINISHED"}
        origin.location, origin.rotation_euler = (8300, -4200, 25), (.13, -.21, .64)
        bpy.context.view_layer.update()
        # Dropdown changes are fully keyed without the second button. A first
        # change away from frame 0 must preserve the earlier FREE section.
        scene.frame_set(0)
        first_free = world(camera)
        for frame, style in ((8, "FIRST_PERSON"), (16, "FREE"), (23, "FOLLOW"), (31, "FIRST_PERSON")):
            scene.frame_set(frame)
            before = world(camera)
            settings.camera_view = style
            assert not settings.camera_error, settings.camera_error
            assert camera.rrb_cinematic_camera_style == style
            if style == "FREE":
                close(world(camera), before, .003)
            scene.frame_set(frame)
            assert camera.rrb_cinematic_camera_style == style
        scene.frame_set(0)
        assert camera.rrb_cinematic_camera_style == "FREE"
        close(world(camera), first_free, .003)
        # Replace a key on the same frame, then scrub in arbitrary order.
        scene.frame_set(23)
        settings.camera_view = "FIRST_PERSON"
        settings.camera_view = "FOLLOW"
        for frame, style in ((47, "FIRST_PERSON"), (1, "FREE"), (8, "FIRST_PERSON"),
                             (22, "FREE"), (23, "FOLLOW"), (31, "FIRST_PERSON"), (16, "FREE")):
            scene.frame_set(frame)
            assert camera.rrb_cinematic_camera_style == style
        assert all(k.interpolation == "CONSTANT" for c in cameras.style_curves(camera) for k in c.keyframe_points)
        scene.frame_set(9)
        root_basis, before_camera = actor.matrix_basis.copy(), camera.matrix_basis.copy()
        head_before = actor.pose.bones[settings.head_bone].matrix_basis.copy()
        orientation = world(camera).to_quaternion()
        session = LookSession(origin, camera, actor, settings.head_bone)
        if foreign:
            assert session.owner.id_data == controls and session.owner.name == "Look"
        else:
            assert session.owner == head
        session.rotate(math.radians(1), 0)
        angle = quaternion_angle(orientation, world(camera).to_quaternion())
        assert abs(angle-math.radians(1)) < 7e-4, angle
        close(actor.matrix_basis, root_basis)
        close(camera.matrix_basis, before_camera)
        session.move((1, 0, 0), 20)
        close(actor.matrix_basis, root_basis)
        session.cancel()
        close(actor.pose.bones[settings.head_bone].matrix_basis, head_before)
        assert quaternion_angle(orientation, world(camera).to_quaternion()) < 2e-4
        session = LookSession(origin, camera, actor, settings.head_bone)
        session.rotate(.12, -.08)
        desired = world(camera).copy()
        session.confirm()
        scene.frame_set(0)
        scene.frame_set(9)
        close(world(camera), desired, .003)
        close(actor.matrix_basis, root_basis)
        # FREE/FOLLOW look rotates only the camera; Esc restores offsets too.
        for frame in (18, 25):
            scene.frame_set(frame)
            before, skeleton = world(camera), actor.pose.bones[settings.head_bone].matrix_basis.copy()
            session = LookSession(origin, camera, actor, settings.head_bone)
            session.rotate(.1, .05)
            assert quaternion_angle(before.to_quaternion(), world(camera).to_quaternion()) > .08
            session.move((0, 0, -1), .06)
            close(actor.pose.bones[settings.head_bone].matrix_basis, skeleton)
            session.cancel()
            close(world(camera), before, .003)
            session = LookSession(origin, camera, actor, settings.head_bone)
            session.rotate(.05, -.03)
            session.confirm()
            edited = world(camera)
            scene.frame_set(frame+1)
            scene.frame_set(frame)
            close(world(camera), edited, .003)
        # Attach a rigid prop at 10, release at 29, reattach at 37. None of
        # these operations may move the item at the switching instant.
        prop = role_objects(origin, "PROP")[0]
        scene.frame_set(0)
        original_free = world(prop)
        assert not prop.animation_data
        # A skeletal animated prop keeps its independent bone Action while
        # its root follows the player's hand.
        prop_payload = player_placeholder_payload()
        prop_payload["rig_id"] = "skeletal-prop-" + str(foreign)
        skeletal = import_rig(prop_payload, stud_scale=.28, move_to_origin=True)
        from blender_extension.cinematic_ui import _attach_actor
        _attach_actor(origin, skeletal, "ANIMATED_PROP")
        skeletal.matrix_world = original_free
        moving_bone = next(b for b in skeletal.pose.bones if b.parent)
        moving_bone.rotation_mode = "XYZ"
        for frame, angle in ((0, 0), (48, .2)):
            moving_bone.rotation_euler.x = angle
            moving_bone.keyframe_insert("rotation_euler", frame=frame)
        skeletal_action = skeletal.animation_data.action
        props.attach(origin, skeletal, actor, hand.name, whole_scene=True)
        assert skeletal not in retarget.rig_dependencies(actor)
        scene.frame_set(10)
        before = world(prop)
        props.attach(origin, prop, actor, hand.name)
        close(world(prop), before, .003)
        assert prop.parent == origin and prop not in retarget.rig_dependencies(actor)
        for frame, angle in ((0, 0), (48, .7)):
            hand.rotation_mode = "XYZ"
            hand.rotation_euler.y = angle
            hand.keyframe_insert("rotation_euler", frame=frame)
        scene.frame_set(28)
        held = world(prop)
        scene.frame_set(29)
        release_world = world(prop)
        props.release(prop)
        close(world(prop), release_world, .003)
        assert bpy.ops.rrb.animate_cinematic_object(object_name=prop.name) == {"FINISHED"}
        assert bpy.context.object == props.animation_control(prop)
        scene.frame_set(35)
        close(world(prop), release_world, .003)
        scene.frame_set(37)
        before = world(prop)
        props.attach(origin, prop, actor, hand.name)
        close(world(prop), before, .003)
        for frame, attached in ((38, True), (0, False), (28, True), (29, False), (10, True), (36, False), (37, True)):
            scene.frame_set(frame)
            assert (round(prop.rrb_prop_attached) == 1) == attached
        scene.frame_set(0)
        close(world(prop), original_free, .003)
        assert all(c.data_path in {props.STATE, props.SEGMENT} for c in props._curves(prop)), "Native prop movement was overwritten"
        # When attached, rigid target FK is the anchor (not a scaled control
        # bone tail). The exported prop follows that same frame in Roblox.
        scene.frame_set(28)
        close(world(prop), held, .003)
        binding = prop.constraints[props.CONSTRAINT].target
        graph = bpy.context.evaluated_depsgraph_get()
        if foreign:
            expected = retarget.parts_at_frame(actor, rig, .28)[mapped_hand]
        else:
            from blender_extension.camera_export import _part_pose_builder
            expected = _part_pose_builder(actor.evaluated_get(graph), rig, .28)(mapped_hand)
        close(world(binding.parent), expected, .003)
        assert validate_blender_scene(origin).ok, validate_blender_scene(origin).errors
        scene.frame_set(21, subframe=.5)
        exported = export_cinematic_animation(origin, sample_step=7)
        assert skeletal.animation_data.action == skeletal_action
        skeletal_entry = next(a for a in exported["actors"] if a["id"] == skeletal["rrb_scene_object_id"])
        assert skeletal_entry["role"] == "ANIMATED_PROP"
        assert scene.frame_current == 21 and abs(scene.frame_subframe-.5) < 1e-6
        frames = {k["frame"] for k in exported["animated_props"][0]["keyframes"]}
        assert {9, 10, 28, 29, 36, 37, 7, 8, 15, 16, 22, 23, 30, 31} <= frames
        assert frames == {k["frame"] for k in exported["actors"][0]["animation"]["keyframes"]}
        # External player start translates a player-bound prop only once,
        # including its released trajectory; a testProp unrelated to the rig stays.
        start = bpy.data.objects.new("ExternalStart", None)
        scene.collection.objects.link(start)
        start.parent = origin
        start.matrix_basis = Matrix.Translation((2, -1, .4)) @ Matrix.Rotation(.42, 4, "Z")
        settings.player_start = start
        shifted = export_cinematic_animation(origin, sample_step=7)
        from blender_extension.cinematic_protocol import local_cframe, placed_cframe
        initial = exported["actors"][0]["root_motion"]["keyframes"][0]["cframe"]
        target = shifted["player_start"]["cframe"]
        for a, b in zip(exported["animated_props"][0]["keyframes"], shifted["animated_props"][0]["keyframes"]):
            close(b["cframe"], placed_cframe(target, local_cframe(initial, a["cframe"])))
        shifted_skeletal = next(a for a in shifted["actors"] if a["id"] == skeletal_entry["id"])
        assert shifted_skeletal["animation"]["keyframes"] == skeletal_entry["animation"]["keyframes"]
        for a, b in zip(skeletal_entry["root_motion"]["keyframes"], shifted_skeletal["root_motion"]["keyframes"]):
            close(b["cframe"], placed_cframe(target, local_cframe(initial, a["cframe"])))
        # Errors are detected before changing the current binding or its keys.
        helpers = {o for o in scene.objects if o.get("rrb_binding_owner") == prop["rrb_scene_object_id"]}
        old_world = world(prop)
        try:
            props.attach(origin, prop, actor, "RemovedBone")
            raise AssertionError("Deleted bone accepted")
        except ValueError:
            pass
        close(world(prop), old_world)
        assert helpers == {o for o in scene.objects if o.get("rrb_binding_owner") == prop["rrb_scene_object_id"]}
        bundles.append({"raw": exported, "placed": shifted})
        # Persist driver/Action pointers and constant attachment keys in .blend.
        with tempfile.TemporaryDirectory(prefix="rrb-authoring-") as directory:
            path = str(Path(directory) / "authoring.blend")
            prop_name, camera_name = prop.name, camera.name
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
            scene = bpy.context.scene
            prop, camera = scene.objects[prop_name], scene.objects[camera_name]
            for frame, state in ((0, False), (28, True), (29, False), (40, True)):
                scene.frame_set(frame)
                assert (round(prop.rrb_prop_attached) == 1) == state
                props.validate(prop)
            assert all(c.driver.is_valid for c in prop.animation_data.drivers)
        # Whole-scene attachment followed by a later release must not turn
        # into a FREE track before the release frame (backwards extrapolation).
        extra = bpy.data.objects.new("PermanentProp", None)
        scene.collection.objects.link(extra)
        extra.parent = origin = next(o for o in scene.objects if o.get("rrb_scene_role") == "ORIGIN" and o.get("rrb_scene_id") == payload["scene_id"])
        extra["rrb_scene_role"], extra["rrb_scene_id"], extra["rrb_scene_object_id"] = "PROP", payload["scene_id"], "permanent-"+str(foreign)
        actor = props.binding_actor(prop)
        scene.frame_set(0)
        props.attach(origin, extra, actor, prop.rrb_prop_bone, whole_scene=True)
        scene.frame_set(20)
        props.release(extra)
        scene.frame_set(0)
        assert extra.rrb_prop_attached > .5
        scene.frame_set(20)
        assert round(extra.rrb_prop_attached) == 2
        before = world(extra)
        props.remove_binding(extra)
        close(world(extra), before, .003)
        assert props.binding_actor(extra) is None and not extra.constraints
        props.attach(origin, extra, actor, prop.rrb_prop_bone, whole_scene=True)
        assert round(extra.rrb_prop_attached) == 1
    register_shortcut(bpy.context)
    register_shortcut(bpy.context)
    config = bpy.context.window_manager.keyconfigs.addon
    if config:
        items = [k for m in config.keymaps for k in m.keymap_items if k.idname == "rrb.cinematic_look"]
        assert len(items) == 1 and items[0].type == "ACCENT_GRAVE" and items[0].shift
    (ROOT / "artifacts/cinematic_authoring_roundtrip.json").write_text(json.dumps(bundles, ensure_ascii=False), encoding="utf-8")
    print("RRB_CINEMATIC_AUTHORING_OK: atomic dropdown keys, initial FREE preserved, native/foreign mouse look and cancel, pick/release/reattach, permanent binding, sparse timeline, far rotated start, save/reload and cleanup")
finally:
    blender_extension.unregister()
    assert not hasattr(bpy.types.Object, "rrb_prop_attached")
    config = bpy.context.window_manager.keyconfigs.addon
    assert not config or not any(k.idname == "rrb.cinematic_look" for m in config.keymaps for k in m.keymap_items)
