"""Real depsgraph regression: camera-only look and editable prop hand-offs."""
import json
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from blender_extension.cinematic_ui import follow_prop_control
from cinematic_samples import valid_scene
from blender_extension import cinematic_camera as cameras, cinematic_props as props, cinematic_retarget as retarget
from blender_extension.cinematic_navigation import LookSession, camera_view_active, RRB_OT_CinematicLook
from blender_extension.cinematic_scene import import_cinematic_scene, add_camera, role_objects, export_cinematic_animation
from blender_extension.rig_import import import_rig, decode_metadata
from blender_extension.player_placeholder import player_placeholder_payload


def world(obj):
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()


def close(a, b, eps=.004):
    if isinstance(a, Matrix):
        a, b = [v for row in a for v in row], [v for row in b for v in row]
    assert max(abs(x-y) for x, y in zip(a, b)) < eps, (a, b)


def snapshots(prop, frames):
    result = {}
    for frame in frames:
        bpy.context.scene.frame_set(frame)
        result[frame] = world(prop)
    return result


def unchanged(prop, before):
    for frame, matrix in before.items():
        bpy.context.scene.frame_set(frame)
        close(world(prop), matrix)


blender_extension.register()
try:
    bundles = []
    for foreign in (False, True):
        scene = bpy.context.scene
        payload = valid_scene()
        payload["scene_id"] += "_handoff_" + str(foreign)
        payload["actors"], payload["cameras"], payload["export_camera"] = [], [], False
        origin = import_cinematic_scene(payload, stud_scale=.28)
        scene.frame_start, scene.frame_end = 0, 60
        actor = import_rig(player_placeholder_payload(), stud_scale=.28, move_to_origin=True)
        names = decode_metadata(actor)["bone_name_by_part"]
        head_name = next(names[p["id"]] for p in decode_metadata(actor)["parts"] if p["name"] == "Head")
        control = actor
        control_bone = head_name
        if foreign:
            data = bpy.data.armatures.new("ExplicitHeadControl")
            control = bpy.data.objects.new("ExplicitHeadControl", data)
            scene.collection.objects.link(control)
            bpy.context.view_layer.objects.active = control
            bpy.ops.object.mode_set(mode="EDIT")
            bone = data.edit_bones.new("ChosenLook")
            bone.head, bone.tail = (0, 0, 0), (0, 0, .2)
            bpy.ops.object.mode_set(mode="OBJECT")
            constraint = actor.pose.bones[head_name].constraints.new("COPY_ROTATION")
            constraint.target, constraint.subtarget = control, "ChosenLook"
            constraint.owner_space, constraint.target_space = "WORLD", "LOCAL"
            control_bone = "ChosenLook"
            del actor["rrb_metadata_zlib_b64"]
        settings = scene.rrb_cinematic_settings
        settings.player_rig, settings.player_start = actor, None
        assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
        rig = retarget.metadata(actor)
        parts = {p["name"]: p["id"] for p in rig["parts"]}
        bones = rig["bone_name_by_part"]
        right, left, head = (bones[parts[name]] for name in ("Right Arm", "Left Arm", "Head"))
        camera = add_camera(origin, "HandoffCamera")
        settings.camera = camera
        assert bpy.ops.rrb.use_cinematic_camera() == {"FINISHED"}
        scene.frame_set(0)
        settings.camera_view = "FIRST_PERSON"
        assert not settings.camera_error
        origin.location, origin.rotation_euler = (8300, -4200, 25), (.13, -.21, .64)
        bpy.context.view_layer.update()
        # Operator poll is the keymap gate, including local camera overrides.
        scene.rrb_settings.workflow = "CINEMATIC"
        view = SimpleNamespace(view_perspective="CAMERA")
        space = SimpleNamespace(region_3d=view, use_local_camera=False, camera=None)
        context = SimpleNamespace(area=SimpleNamespace(type="VIEW_3D"), space_data=space, scene=scene)
        scene.camera = camera
        assert camera_view_active(context) and RRB_OT_CinematicLook.poll(context)
        before = world(camera)
        for perspective in ("PERSP", "ORTHO"):
            view.view_perspective = perspective
            assert not RRB_OT_CinematicLook.poll(context)
        view.view_perspective = "CAMERA"
        space.use_local_camera = True
        assert not RRB_OT_CinematicLook.poll(context)
        space.camera = camera
        assert RRB_OT_CinematicLook.poll(context)
        scene.rrb_settings.workflow = "LEGACY"
        assert not RRB_OT_CinematicLook.poll(context)
        scene.rrb_settings.workflow = "CINEMATIC"
        context.region_data = SimpleNamespace(view_perspective="PERSP")
        assert not RRB_OT_CinematicLook.poll(context), "A different quad viewport intercepted the shortcut"
        context.region_data = None
        close(world(camera), before)
        # Test the actual view button on Blender's background VIEW_3D space.
        area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
        with bpy.context.temp_override(area=area):
            area.spaces.active.region_3d.view_perspective = "PERSP"
            assert not bpy.ops.rrb.cinematic_look.poll()
            assert bpy.ops.rrb.cinematic_camera_view() == {"FINISHED"}
            assert bpy.ops.rrb.cinematic_look.poll()
            area.spaces.active.region_3d.view_perspective = "PERSP"
            assert not bpy.ops.rrb.cinematic_look.poll()
        # Explicit bone mode edits exactly that PoseBone, no skin / root writes.
        scene.frame_set(12)
        settings.look_control, settings.look_bone = control, control_bone
        root = actor.matrix_basis.copy()
        meshes = {o.name: o.matrix_basis.copy() for o in retarget.rig_dependencies(actor) if o.type == "MESH"}
        rotations = {b.name: b.matrix_basis.copy() for b in actor.pose.bones}
        session = LookSession(origin, camera, actor, head, control, control_bone, target_kind="BONE")
        assert session.owner == control.pose.bones[control_bone]
        orientation = world(camera).to_quaternion()
        session.rotate(math.radians(1), -.015)
        assert LookSession._angular_delta(orientation, world(camera).to_quaternion()).length < .028
        close(actor.matrix_basis, root)
        for name, matrix in meshes.items():
            close(scene.objects[name].matrix_basis, matrix)
        for name, matrix in rotations.items():
            if name != head:
                close(actor.pose.bones[name].matrix_basis, matrix)
        session.cancel()
        close(world(camera), before)
        # A disconnected explicit choice must fail, with no fallback to Head.
        try:
            LookSession(origin, camera, actor, head, actor, right, target_kind="BONE")
            raise AssertionError("Unresponsive chosen bone accepted")
        except ValueError:
            pass
        if foreign:
            try:
                LookSession(origin, camera, actor, head, actor, head, target_kind="BONE")
                raise AssertionError("Constrained output bone silently replaced")
            except ValueError:
                pass
        close(world(camera), before)
        session = LookSession(origin, camera, actor, head, target_kind="PART", part_id=parts["Head"])
        assert session.owner == control.pose.bones[control_bone]
        session.rotate(.06, -.03)
        pose = world(camera)
        session.confirm()
        scene.frame_set(0)
        close(world(camera), before)
        scene.frame_set(12)
        close(world(camera), pose)
        # The standard pose bone selection button stores the explicit choice.
        bpy.context.view_layer.objects.active = control
        bpy.ops.object.mode_set(mode="POSE")
        control.data.bones.active = control.data.bones[control_bone]
        assert bpy.ops.rrb.use_look_bone() == {"FINISHED"}
        assert settings.look_control == control and settings.look_bone == control_bone and settings.look_kind == "BONE"
        bpy.ops.object.mode_set(mode="OBJECT")
        # Animate both arms; reparenting one common helper would corrupt history.
        for name, axis in ((right, 1), (left, 0)):
            bone = actor.pose.bones[name]
            bone.rotation_mode = "XYZ"
            for frame, angle in ((0, 0), (60, .8)):
                bone.rotation_euler[axis] = angle
                bone.keyframe_insert("rotation_euler", frame=frame)
        prop = role_objects(origin, "PROP")[0]
        scene.rrb_settings.workflow = "CINEMATIC"
        assert bpy.ops.rrb.prop_attachment(action="OPEN", object_name=prop.name) == {"FINISHED"}
        assert settings.attachment_prop == prop and bpy.context.active_object == prop
        original = snapshots(prop, (0, 9))
        scene.frame_set(10)
        before = world(prop)
        props.attach(origin, prop, actor, right)
        close(world(prop), before)
        first_control = props.animation_control(prop)
        scene.frame_set(15)
        offset = settings.prop_position
        settings.prop_position = (offset[0]+.25, offset[1]-.1, offset[2]+.15)
        settings.prop_rotation = (.1, -.2, .05)
        assert not settings.prop_error, settings.prop_error
        desired = world(prop)
        scene.frame_set(10)
        scene.frame_set(15)
        close(world(prop), desired)
        first_action = [(c.data_path, c.array_index, [tuple(k.co) for k in c.keyframe_points]) for c in props._curves(first_control)]
        earlier = snapshots(prop, (0, 9, 10, 15, 24))
        scene.frame_set(25)
        before = world(prop)
        prop.rrb_prop_bone = left
        assert bpy.ops.rrb.prop_attachment(action="ATTACH") == {"FINISHED"}
        close(world(prop), before)
        second_control = props.animation_control(prop)
        assert second_control != first_control
        assert bpy.context.active_object == second_control and not second_control.hide_get()
        unchanged(prop, earlier)
        scene.frame_set(30)
        settings.prop_rotation = (-.2, .3, .1)
        desired = world(prop)
        scene.frame_set(29)
        scene.frame_set(30)
        close(world(prop), desired)
        assert first_action == [(c.data_path, c.array_index, [tuple(k.co) for k in c.keyframe_points]) for c in props._curves(first_control)]
        unchanged(prop, original)

        # The viewport controls key the real grip offset without changing other segments.
        scene.frame_set(32)
        # Clicking the prop after working on an actor selects the current grip.
        bpy.ops.object.select_all(action="DESELECT")
        actor.select_set(True)
        bpy.context.view_layer.objects.active = actor
        follow_prop_control(bpy.context)
        assert second_control.hide_get() and bpy.context.active_object == actor
        mesh = next(child for child in prop.children if child.type == "MESH")
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = mesh
        follow_prop_control(bpy.context)
        assert actor.select_get() and mesh.select_get()
        actor.select_set(False)
        follow_prop_control(bpy.context)
        assert bpy.context.view_layer.objects.active == second_control and not second_control.hide_get()
        initial = world(prop)
        with bpy.context.temp_override(area=area, region=next(r for r in area.regions if r.type == "WINDOW")):
            assert bpy.ops.transform.translate(value=(.2, -.1, .08), orient_type="GLOBAL") == {"FINISHED"}
            assert bpy.ops.transform.rotate(value=.25, orient_axis="Z", orient_type="GLOBAL") == {"FINISHED"}
        bpy.context.view_layer.update()
        pose = world(prop)
        assert (initial.translation - pose.translation).length > .1
        assert initial.to_quaternion().rotation_difference(pose.to_quaternion()).angle > .1
        assert bpy.ops.rrb.prop_attachment(action="KEY") == {"FINISHED"}
        switches, motion = props.prop_key_frames(prop)
        assert switches == {0, 10, 25} and {10, 15, 25, 30, 32} <= motion
        scene.frame_set(15)
        follow_prop_control(bpy.context)
        assert bpy.context.view_layer.objects.active == first_control and second_control.hide_get()
        scene.frame_set(5)
        follow_prop_control(bpy.context)
        assert bpy.context.view_layer.objects.active == prop and first_control.hide_get()
        scene.frame_set(32)
        follow_prop_control(bpy.context)
        assert bpy.context.view_layer.objects.active == second_control
        close(world(prop), pose)
        assert bpy.ops.rrb.cinematic_focus(target="PROP_BINDING") == {"FINISHED"}
        follow_prop_control(bpy.context)
        assert bpy.context.view_layer.objects.active == prop and second_control.hide_get()

        earlier = snapshots(prop, (0, 15, 24, 25, 30, 34))
        scene.frame_set(35)
        before = world(prop)
        assert bpy.ops.rrb.prop_attachment(action="RELEASE") == {"FINISHED"}
        assert bpy.context.active_object == props.animation_control(prop)
        close(world(prop), before)
        scene.frame_set(39)
        close(world(prop), before)
        unchanged(prop, earlier)
        scene.frame_set(40)
        free_offset = settings.prop_position
        settings.prop_position = (free_offset[0]+.6, free_offset[1], free_offset[2])
        assert not settings.prop_error
        scene.frame_set(45)
        before = world(prop)
        props.attach(origin, prop, actor, head)
        close(world(prop), before)
        scene.frame_set(46)
        before = world(prop)
        props.attach(origin, prop, actor, right)
        close(world(prop), before)
        props.attach(origin, prop, actor, left)
        close(world(prop), before)
        # Inserting another hand-off backwards must leave later segments intact.
        earlier = snapshots(prop, (0, 15, 25, 30, 35, 40, 45, 46, 60))
        scene.frame_set(20)
        before = world(prop)
        props.attach(origin, prop, actor, head)
        close(world(prop), before)
        unchanged(prop, earlier)
        # Legacy bindings migrate only at the new hand-off, retaining old motion.
        legacy = bpy.data.objects.new("LegacyAttachedProp", None)
        prop.users_collection[0].objects.link(legacy)
        legacy.parent = origin
        for key in ("rrb_scene_id", "rrb_scene_role"):
            legacy[key] = prop[key]
        legacy["rrb_scene_object_id"] = "legacy-handoff-" + str(foreign)
        # Recreate a two-state binding using the same transforms but no segment IDs.
        scene.frame_set(10)
        props.attach(origin, legacy, actor, right)
        scene.frame_set(30)
        props.release(legacy)
        for curve in list(props._curves(legacy)):
            if curve.data_path == props.SEGMENT:
                for point in curve.keyframe_points:
                    point.co.y = 0
                curve.update()
        setattr(legacy, props.SEGMENT, 0)
        for constraint in legacy.constraints:
            helper = constraint.target
            for key in ("rrb_prop_segment_id", props.ACTOR_ID, props.PART_ID):
                if key in helper:
                    del helper[key]
            condition = "0.5 < held < 1.5" if constraint.name == props.CONSTRAINT else "held > 1.5"
            props._driver(constraint, legacy, f"1.0 if {condition} else 0.0", legacy=True)
        legacy.update_tag()
        legacy_before = snapshots(legacy, (0, 9, 10, 20, 30, 34))
        scene.frame_set(35)
        before = world(legacy)
        props.attach(origin, legacy, actor, left)
        close(world(legacy), before)
        unchanged(legacy, legacy_before)
        scene.frame_set(40)
        props.release(legacy)
        expected = snapshots(prop, (0, 10, 15, 20, 24, 25, 30, 35, 40, 45, 46, 60))
        raw = export_cinematic_animation(origin, sample_step=9)
        frames = {k["frame"] for k in raw["animated_props"][0]["keyframes"]}
        assert {9, 10, 19, 20, 24, 25, 29, 30, 34, 35, 39, 40, 44, 45, 46} <= frames
        marker = bpy.data.objects.new("HandoffExternalStart", None)
        scene.collection.objects.link(marker)
        marker.parent = origin
        marker.matrix_basis = Matrix.Translation((2, -1, .4)) @ Matrix.Rotation(.42, 4, "Z")
        settings.player_start = marker
        placed = export_cinematic_animation(origin, sample_step=9)
        bundles.append({"raw": raw, "placed": placed})
        with tempfile.TemporaryDirectory(prefix="rrb-handoff-") as directory:
            path = str(Path(directory) / "handoff.blend")
            prop_name, camera_name, origin_name = prop.name, camera.name, origin.name
            from blender_extension.cinematic_ui import _save_ui, restore_ui
            _save_ui(origin, bpy.context)
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
            scene = bpy.context.scene
            prop, camera, origin = (scene.objects[name] for name in (prop_name, camera_name, origin_name))
            restore_ui(bpy.context)
            unchanged(prop, expected)
            props.validate(prop)
            assert all(c.driver.is_valid for c in prop.animation_data.drivers)
            assert scene.rrb_cinematic_settings.look_bone == control_bone
            # Older scenes must not inherit another scene's navigation choice.
            from blender_extension.cinematic_ui import _load_ui
            saved = origin["rrb_ui_settings"]
            legacy_ui = json.loads(saved)
            for field in ("look_kind", "look_part", "look_bone"):
                legacy_ui.pop(field, None)
            origin["rrb_ui_settings"] = json.dumps(legacy_ui)
            scene.rrb_cinematic_settings.look_bone = "OtherSceneBone"
            _load_ui(origin, bpy.context)
            assert scene.rrb_cinematic_settings.look_kind == "BONE"
            assert scene.rrb_cinematic_settings.look_bone == scene.rrb_cinematic_settings.head_bone
            origin["rrb_ui_settings"] = saved
            _load_ui(origin, bpy.context)
        # Cleanup removes only binding selectors, keeping native pose channels.
        action = prop.animation_data.action
        before = world(prop)
        props.remove_binding(prop)
        close(world(prop), before)
        assert prop.animation_data.action == action
        assert not any(c.data_path in {props.STATE, props.SEGMENT} for c in props._curves(prop))
        assert not any(o.get("rrb_binding_owner") == prop["rrb_scene_object_id"] for o in scene.objects)
    (ROOT / "artifacts/cinematic_handoff_roundtrip.json").write_text(json.dumps(bundles, ensure_ascii=False), encoding="utf-8")
    print("RRB_CINEMATIC_HANDOFF_OK: camera view, IK control, viewport grip transforms, keys, hand-offs, legacy offsets, sparse export and save/reload")
finally:
    blender_extension.unregister()
    assert not hasattr(bpy.types.Object, props.SEGMENT)
