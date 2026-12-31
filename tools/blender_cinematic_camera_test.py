"""Camera authoring UI and externally controlled output rig, in real Blender."""
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import blender_extension
from cinematic_samples import valid_scene
from blender_extension import cinematic_camera as camera_tools, cinematic_props as props, cinematic_retarget as retarget
from blender_extension.cinematic_scene import (
    import_cinematic_scene, add_camera, adopt_camera, export_cinematic_animation,
    member_records, missing_camera_ids, remember_member_names, role_objects, validate_blender_scene, _vertical_fov,
)
from blender_extension.camera_export import _part_pose_builder, export_camera_animation
from blender_extension.cinematic_navigation import LookSession
from blender_extension.rig_import import import_rig, decode_metadata
from blender_extension.player_placeholder import player_placeholder_payload
from blender_extension.matrix_codec import roblox_camera_to_blender_matrix
from blender_extension.cinematic_lifecycle import dependencies, copy_actor


def close(a, b, eps=5e-5):
    if isinstance(a, Matrix):
        a, b = [v for row in a for v in row], [v for row in b for v in row]
    assert max(abs(x-y) for x, y in zip(a, b)) < eps, (a, b)


def world(obj):
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()


def curves(owner):
    action = owner.animation_data.action
    return [curve for layer in action.layers for strip in layer.strips for bag in strip.channelbags
            if bag.slot_handle == owner.animation_data.action_slot.handle for curve in bag.fcurves]


def check_adjacent_cuts():
    shot = valid_scene()
    shot.update(scene_id="adjacent-cuts", actors=[], animated_props=[],
                frame_start=105, frame_end=147, duration=42/30)
    origin = import_cinematic_scene(shot)
    scene = bpy.context.scene
    camera, = role_objects(origin, "CAMERA")
    for frame, value in ((105, -2), (118, 0), (119, 12), (129, 14), (130, 15), (131, 16)):
        camera.location.x = value
        camera.keyframe_insert("location", frame=frame)
    for frame, angle in ((123, .2), (124, 1.2)):
        camera.rotation_euler.z = angle
        camera.keyframe_insert("rotation_euler", frame=frame)
    for frame, fov in ((132, 45.), (133, 80.), (142, 90.)):
        camera["rrb_cinematic_fov"] = fov
        camera.keyframe_insert(camera_tools.FOV_PATH, frame=frame)
    fov_curve = next(c for c in curves(camera) if c.data_path == camera_tools.FOV_PATH)
    fov_curve.keyframe_points[1].interpolation = "CONSTANT"
    scene.frame_set(115)
    for step in (1, 7):
        for data in (export_cinematic_animation(origin, sample_step=step)["cameras"][0],
                     export_camera_animation(camera, mode="WORLD", armature_object=None, stud_scale=.28, sample_step=step)):
            keys = data["keyframes"]
            assert [k["frame"] for k in keys if k.get("cut")] == [119, 124, 133, 142]
            assert {118, 123, 132, 141} <= {k["frame"] for k in keys}
            assert scene.frame_current == 115
    print("RRB_CUT_OK: isolated adjacent keys, constant FOV, dense motion, sparse sampling and both exports")


def check_free_look():
    scene = bpy.context.scene
    origin = bpy.data.objects.new("Test parent", None)
    scene.collection.objects.link(origin)
    camera = bpy.data.objects.new("Test free camera", bpy.data.cameras.new("Test free camera"))
    scene.collection.objects.link(camera)
    origin.rotation_euler, origin.scale = (.23, -.32, .41), (2, 2, 2)
    camera.parent = origin
    camera.matrix_parent_inverse = Matrix.Rotation(.45, 4, 'Z')
    for mode in ("XYZ", "ZYX", "QUATERNION"):
        camera.animation_data_clear()
        camera.rotation_mode = mode
        for frame, degrees in ((0, 179), (20, -179)):
            scene.frame_set(frame)
            z = math.radians(degrees)
            if mode == "QUATERNION":
                camera.rotation_quaternion = (math.cos(z/2), 0, 0, math.sin(z/2))
            else:
                camera.rotation_euler = (0, 0, z)
            camera_tools.key_pose(camera)
        scene.frame_set(10)
        # The midpoint is a half turn, not a spin through zero.
        assert camera.matrix_basis[0][0] < -.9999
        start = world(camera)
        session = LookSession(origin, camera)
        assert session.direct
        session.rotate(.15, -.07)
        expected = session.orientation()
        session.move((0, 0, -1), 2)
        current = world(camera)
        close(current.translation, start.translation + expected @ Vector((0, 0, -2)))
        assert LookSession._angular_delta(expected, current.to_quaternion()).length < 1e-5
        session.cancel()
        close(world(camera), start)
    camera.animation_data_clear()
    camera.rotation_mode = "XYZ"
    scene.frame_set(0)
    camera.rotation_euler = (0, 0, 0)
    camera_tools.key_pose(camera)
    scene.frame_set(20)
    camera.rotation_euler.z = 4 * math.pi
    camera_tools.key_pose(camera)
    scene.frame_set(20)
    assert abs(camera.rotation_euler.z - 4 * math.pi) < 1e-5
    bpy.data.objects.remove(camera, do_unlink=True)
    bpy.data.objects.remove(origin, do_unlink=True)


def check_channels(origin):
    camera = add_camera(origin, "Dope Sheet")
    scene = bpy.context.scene
    from blender_extension import cinematic_ui
    original = scene.camera
    scene.rrb_settings.workflow = "CINEMATIC"
    scene.rrb_cinematic_settings.camera = None
    cinematic_ui._selection_changed()
    assert scene.rrb_cinematic_settings.camera == camera and scene.camera == original
    initial = curves(camera)
    assert all(not f.keyframe_points for f in initial)
    assert {f.group.name for f in initial} == {"Location", "Rotation", "Camera mode", "FieldOfView"}
    # Recreate an older Action with all nine channels in the same group.
    camera.animation_data_clear()
    for frame in (1, 12.5, 28):
        camera.location.x = frame / 10
        for path in ("location", "rotation_euler", "scale"):
            camera.keyframe_insert(path, frame=frame, group="Камера — поза")
    camera["other"] = .7
    camera.keyframe_insert('["other"]', frame=2, group="Keep")
    def keyed():
        return {(f.data_path, f.array_index): [(tuple(k.co), tuple(k.handle_left), tuple(k.handle_right),
                  k.interpolation) for k in f.keyframe_points] for f in curves(camera) if f.keyframe_points}
    before = keyed()
    for _ in range(2):
        assert bpy.ops.rrb.cinematic_focus(target="CAMERA") == {"FINISHED"}
        assert keyed() == before and len(curves(camera)) == 12
    groups = {f.data_path: f.group.name for f in curves(camera)}
    assert groups["location"] == "Location" and groups["rotation_euler"] == "Rotation"
    assert groups["scale"] == "Scale" and groups['["other"]'] == "Keep"
    assert groups[camera_tools.FOV_PATH] == "FieldOfView"
    assert groups[camera_tools.STYLE_PROPERTY] == "Camera mode"
    for frame, value in ((2, 50.), (15, 80.)):
        scene.frame_set(frame)
        camera["rrb_cinematic_fov"] = value
        assert bpy.ops.rrb.key_camera_fov() == {"FINISHED"}
    assert props.keyed_frames(camera, paths={camera_tools.FOV_PATH}) == {2, 15}
    assert props.keyed_frames(camera, paths={"location"}) == {1, 12.5, 28}
    bpy.data.objects.remove(camera, do_unlink=True)
    from blender_extension.cinematic_scene import forget_missing_cameras
    forget_missing_cameras(origin)


def check_camera_replacement():
    scene = bpy.context.scene
    payload = valid_scene()
    payload["scene_id"], payload["name"], payload["actors"] = "camera-recovery", "Camera recovery", []
    origin = import_cinematic_scene(payload)
    settings = scene.rrb_cinematic_settings
    settings.player_rig = None
    original, = role_objects(origin, "CAMERA")
    original_id = original["rrb_scene_object_id"]
    old_frame = bpy.data.objects.new("Previous camera frame", None)
    original.users_collection[0].objects.link(old_frame)
    old_frame.parent, original.parent = origin, old_frame
    old_frame["rrb_scene_id"] = origin["rrb_scene_id"]
    old_frame["rrb_scene_role"] = "CAMERA_FRAME"
    old_frame["rrb_camera_owner"], old_frame["rrb_camera_helper_key"] = original_id, "Frame"
    old_frame.location = (7, 1, 3)
    survivor = add_camera(origin, "Surviving camera")
    survivor_id = survivor["rrb_scene_object_id"]
    survivor_world = world(survivor)
    bpy.data.objects.remove(original, do_unlink=True)
    assert missing_camera_ids(origin) == [original_id]
    assert not validate_blender_scene(origin).ok

    data = bpy.data.cameras.new("Replacement lens")
    camera = bpy.data.objects.new("Native replacement", data)
    scene.collection.objects.link(camera)
    frames = (scene.frame_start, scene.frame_end)
    for index, frame in enumerate(frames):
        camera.location, camera.rotation_euler = (1 + index, -.8, 2 + index), (.3, index * .1, .2)
        data.lens = 35 + 10 * index
        camera.keyframe_insert("location", frame=frame)
        camera.keyframe_insert("rotation_euler", frame=frame)
        data.keyframe_insert("lens", frame=frame)
    camera_action, lens_action = camera.animation_data.action, data.animation_data.action
    poses = {}
    for frame in frames:
        scene.frame_set(frame)
        poses[frame] = world(camera)

    # The scene's active perspective camera can replace a vanished camera on export.
    settings.camera = None
    bpy.context.view_layer.objects.active = None
    scene.camera = camera
    assert bpy.ops.rrb.export_cinematic() == {"FINISHED"}
    assert camera["rrb_scene_object_id"] == original_id
    assert camera["rrb_camera_helper_owner"] != old_frame["rrb_camera_owner"]
    assert camera.parent != old_frame and old_frame.parent == origin
    assert scene.camera == camera and missing_camera_ids(origin) == []
    assert camera.animation_data.action == camera_action and data.animation_data.action == lens_action
    for frame in frames:
        scene.frame_set(frame)
        close(world(camera), poses[frame])
    assert survivor["rrb_scene_object_id"] == survivor_id
    close(world(survivor), survivor_world)
    exported = export_cinematic_animation(origin)
    assert [track["id"] for track in exported["cameras"]] == [original_id, survivor_id]
    assert exported["cameras"][0]["keyframes"][0]["cframe"] != exported["cameras"][0]["keyframes"][-1]["cframe"]
    data.lens = 40
    data.keyframe_insert("lens", frame=12.5)
    assert props.keyed_frames(camera.data) - props.keyed_frames(camera) == {12.5}
    assert bpy.ops.rrb.cinematic_focus(target="CAMERA") == {"FINISHED"}
    assert bpy.context.view_layer.objects.active == camera
    assert next(f for f in curves(data) if f.data_path == "lens").group.name == "Lens"
    scene.frame_set(12, subframe=.5)
    assert (scene.frame_current, scene.frame_subframe) == (12, .5)

    bpy.data.objects.remove(camera, do_unlink=True)
    generated = add_camera(origin, "Bridge replacement")
    assert generated["rrb_scene_object_id"] == original_id and missing_camera_ids(origin) == []

    # A file can already have a replacement registered under a new ID.
    other_id = add_camera(origin, "Previous version replacement")["rrb_scene_object_id"]
    bpy.data.objects.remove(generated, do_unlink=True)
    assert missing_camera_ids(origin) == [original_id]
    assert bpy.ops.rrb.cinematic_tool(tool="FORGET_CAMERAS") == {"FINISHED"}
    assert set(json.loads(origin["rrb_expected_members"])["CAMERA"]) == {survivor_id, other_id}
    assert validate_blender_scene(origin).ok

    orphan_ids = []
    cameras = [add_camera(origin, f"Unassigned {index}") for index in range(2)]
    cameras[1].name = "Renamed shot"
    remember_member_names(origin)
    for obsolete in cameras:
        orphan_ids.append(obsolete["rrb_scene_object_id"])
        bpy.data.objects.remove(obsolete, do_unlink=True)
    active = add_camera(origin, "Another shot")
    temporary_id = active["rrb_scene_object_id"]
    assert temporary_id not in orphan_ids
    assert missing_camera_ids(origin) == orphan_ids
    assert not validate_blender_scene(origin).ok
    missing = {entry["id"]: entry["name"] for entry in member_records(origin) if entry["object"] is None}
    assert missing == dict(zip(orphan_ids, ("Unassigned 0", "Renamed shot")))
    settings.camera = active
    assert bpy.ops.rrb.cinematic_member(action="REPLACE", role="CAMERA", member_id=orphan_ids[1]) == {"FINISHED"}
    assert active["rrb_scene_object_id"] == orphan_ids[1]
    assert active["rrb_camera_helper_owner"] == temporary_id and missing_camera_ids(origin) == orphan_ids[:1]
    assert bpy.ops.rrb.cinematic_member(action="FORGET", role="CAMERA", member_id=orphan_ids[0]) == {"FINISHED"}
    assert missing_camera_ids(origin) == []
    assert {track["id"] for track in export_cinematic_animation(origin)["cameras"]} == {
        survivor_id, other_id, active["rrb_scene_object_id"],
    }


blender_extension.register()
bpy.context.scene.rrb_settings.language = "RU"
try:
    scene = bpy.context.scene
    payload = valid_scene()
    payload["actors"], payload["cameras"], payload["export_camera"] = [], [], False
    scale = .28
    origin = import_cinematic_scene(payload, stud_scale=scale)
    check_channels(origin)
    scene.frame_end = 48
    actor = import_rig(player_placeholder_payload(), stud_scale=scale, move_to_origin=True)
    native_rig = decode_metadata(actor)
    names = native_rig["bone_name_by_part"]
    head_id = next(p["id"] for p in native_rig["parts"] if p["name"] == "Head")
    torso_id = next(p["id"] for p in native_rig["parts"] if p["name"] == "Torso")
    # The foreign fixture has a coincident root/torso joint. It is an output
    # skeleton with independent controls, rather than a connected edit bone.
    bpy.context.view_layer.objects.active = actor
    bpy.ops.object.mode_set(mode="EDIT")
    torso_edit = actor.data.edit_bones[names[torso_id]]
    torso_edit.use_connect = False
    torso_edit.head = (0, 0, 0)
    bpy.ops.object.mode_set(mode="OBJECT")
    del actor["rrb_metadata_zlib_b64"]
    controls_data = bpy.data.armatures.new("SeparateControls")
    controls = bpy.data.objects.new("SeparateControls", controls_data)
    scene.collection.objects.link(controls)
    for selected in bpy.context.selected_objects:
        selected.select_set(False)
    controls.select_set(True)
    bpy.context.view_layer.objects.active = controls
    bpy.ops.object.mode_set(mode="EDIT")
    bone = controls_data.edit_bones.new("Body")
    bone.head, bone.tail = (0, 0, 0), (0, 0, .3)
    bpy.ops.object.mode_set(mode="OBJECT")
    torso = actor.pose.bones[names[torso_id]]
    for kind in ("COPY_LOCATION", "COPY_ROTATION"):
        constraint = torso.constraints.new(kind)
        constraint.target, constraint.subtarget = controls, "Body"
        constraint.target_space = constraint.owner_space = "WORLD"
    head = actor.pose.bones[names[head_id]]
    head.rotation_mode = "XYZ"
    for frame, factor in ((0, 0), (48, 1)):
        controls.pose.bones["Body"].location = Vector((.8, -.2, .15)) * factor + Vector((-.6, .4, -.3))
        controls.pose.bones["Body"].keyframe_insert("location", frame=frame)
        head.rotation_euler = (0, 0, math.radians(1)*factor)
        head.keyframe_insert("rotation_euler", frame=frame)
        head.location.x = .03*factor
        head.keyframe_insert("location", frame=frame)
    # Rigid meshes controlled by bone constraints must accompany this rig.
    mesh = bpy.data.objects.new("RigidHeadOutsideHierarchy", bpy.data.meshes.new("RigidHead"))
    scene.collection.objects.link(mesh)
    c = mesh.constraints.new("COPY_TRANSFORMS")
    c.target, c.subtarget = actor, head.name
    scene.frame_set(0)
    settings = scene.rrb_cinematic_settings
    settings.player_rig = actor
    assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
    assert controls.parent == origin and mesh.parent == origin
    camera = add_camera(origin, "CameraAuthoring")
    settings.camera = camera
    assert bpy.ops.rrb.use_cinematic_camera() == {"FINISHED"}
    origin.location = (8300, -4200, 25)
    origin.rotation_euler = (.15, -.22, .61)
    settings.camera_view = "FIRST_PERSON"
    assert not settings.camera_error, settings.camera_error
    assert bpy.ops.rrb.key_camera_style() == {"FINISHED"}
    assert bpy.ops.rrb.key_camera_pose() == {"FINISHED"}
    assert bpy.ops.rrb.key_camera_fov() == {"FINISHED"}
    view = Matrix(roblox_camera_to_blender_matrix([0, .15, -.55, 1, 0, 0, 0, 1, 0, 0, 0, 1], scale))
    for frame in (0, 48, 7, 30, 1, 48, 0):
        scene.frame_set(frame)
        evaluated = actor.evaluated_get(bpy.context.evaluated_depsgraph_get())
        independent = _part_pose_builder(evaluated, native_rig, scale)
        rig = retarget.metadata(actor)
        parts = retarget.parts_at_frame(actor, rig, scale)
        identifiers = {p["name"]: p["id"] for p in rig["parts"]}
        for part in native_rig["parts"]:
            close(parts[identifiers[part["name"]]], independent(part["id"]), eps=.003)
        close(world(camera), independent(head_id) @ view, eps=.003)
    # The 1-degree source head rotation remains 1 degree relative to its torso.
    scene.frame_set(0)
    initial_rotation = world(camera).to_quaternion()
    scene.frame_set(48)
    angle = initial_rotation.rotation_difference(world(camera).to_quaternion()).angle
    assert abs(angle-math.radians(1)) < 1e-4, angle

    scene.frame_set(12)
    attached = world(camera)
    settings.camera_view = "FREE"
    close(world(camera), attached, eps=.003)
    assert bpy.ops.rrb.key_camera_style() == {"FINISHED"}
    close(world(camera), attached, eps=.003)
    scene.frame_set(24)
    camera.location += Vector((.4, -.2, .3))
    assert bpy.ops.rrb.key_camera_pose() == {"FINISHED"}
    free = world(camera)
    scene.frame_set(12)
    close(world(camera), attached, eps=.003)
    scene.frame_set(24)
    close(world(camera), free)
    scene.frame_set(28)
    settings.camera_view = "FOLLOW"
    assert bpy.ops.rrb.key_camera_style() == {"FINISHED"}
    scene.frame_set(36)
    settings.camera_view = "FIRST_PERSON"
    assert bpy.ops.rrb.key_camera_style() == {"FINISHED"}
    scene.frame_set(48)
    camera["rrb_cinematic_fov"] = 120.0
    assert bpy.ops.rrb.key_camera_fov() == {"FINISHED"}
    assert abs(_vertical_fov(camera.evaluated_get(bpy.context.evaluated_depsgraph_get()), scene)-120) < 1e-4
    # Overshooting custom FOV curves cannot create an invalid lens driver.
    camera["rrb_cinematic_fov"] = 200.0
    camera.update_tag()
    bpy.context.view_layer.update()
    assert abs(_vertical_fov(camera.evaluated_get(bpy.context.evaluated_depsgraph_get()), scene)-120) < 1e-4
    scene.frame_set(48)

    helpers = set(obj for obj in scene.objects if obj.get("rrb_camera_owner") == camera["rrb_scene_object_id"])
    for _ in range(3):
        camera_tools.configure(origin, camera, actor)
        assert set(obj for obj in scene.objects if obj.get("rrb_camera_owner") == camera["rrb_scene_object_id"]) == helpers
    lens_driver = camera.data.animation_data.drivers[0].driver
    lens_driver.expression = "24.0 / (2 * tan(fov * pi / 360))"
    camera_tools.configure(origin, camera, actor)
    assert "min(120, max(1, fov))" in lens_driver.expression
    try:
        camera_tools.configure(origin, camera, actor, "DeletedHead", "DeletedRoot")
        raise AssertionError("Deleted bone accepted")
    except ValueError:
        pass
    assert helpers <= set(scene.objects)
    scale_before = actor.scale.copy()
    actor.scale.y = 2
    actor.update_tag()
    bpy.context.view_layer.update()
    try:
        retarget.parts_at_frame(actor, retarget.metadata(actor), scale)
        raise AssertionError("Nonuniform source scale accepted")
    except ValueError:
        pass
    actor.scale = scale_before
    actor.update_tag()
    bpy.context.view_layer.update()
    # Export must keep an explicit camera reference override.
    settings.head_bone = torso.name
    assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
    assert settings.head_bone == torso.name
    stale_head = "Part_" + next(p["id"] for p in retarget.metadata(actor)["parts"] if p["name"] == "Head")
    assert not any(obj.get("rrb_camera_owner") == camera["rrb_scene_object_id"]
                   and str(obj.get("rrb_camera_helper_key", "")).startswith(stale_head) for obj in scene.objects)
    settings.head_bone = head.name
    assert bpy.ops.rrb.use_cinematic_player() == {"FINISHED"}
    helpers = set(obj for obj in scene.objects if obj.get("rrb_camera_owner") == camera["rrb_scene_object_id"])
    # Camera-generated dependencies must never be copied as part of a player.
    deps = dependencies(actor)
    assert mesh in deps and controls in deps and not (deps & helpers) and camera not in deps
    copy_origin = bpy.data.objects.new("TemporaryOrigin", None)
    scene.collection.objects.link(copy_origin)
    copy_origin["rrb_scene_id"], copy_origin["rrb_scene_role"] = "temporary-copy", "ORIGIN"
    clone = copy_actor(copy_origin, actor, scene.collection)
    clone_deps = dependencies(clone)
    assert controls not in clone_deps and actor not in clone_deps
    assert any(obj.name.startswith(mesh.name) and obj != mesh for obj in clone_deps)

    # Native cameras keep their original lens Action; show/key degrees even
    # with AUTO fitting, portrait renders and non-square pixels.
    data = bpy.data.cameras.new("NativeLens")
    native = bpy.data.objects.new("NativeLens", data)
    scene.collection.objects.link(native)
    native.matrix_world = origin.matrix_world @ view
    data.lens = 35
    data.keyframe_insert("lens", frame=0)
    lens_action = data.animation_data.action
    adopt_camera(origin, native)
    settings.camera = native
    for fit, width, height, px, py in (("AUTO", 1920, 1080, 1, 1), ("AUTO", 800, 1200, 1, 1),
                                      ("HORIZONTAL", 1000, 600, 1, 1.5), ("VERTICAL", 1920, 1080, 1.2, 1)):
        data.sensor_fit = fit
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.render.pixel_aspect_x, scene.render.pixel_aspect_y = px, py
        bpy.context.view_layer.update()
        settings.camera_fov = 60.0
        assert not settings.camera_error, settings.camera_error
        assert abs(settings.camera_fov-60) < 1e-4, (fit, settings.camera_fov)
    assert bpy.ops.rrb.key_camera_fov() == {"FINISHED"}
    assert data.animation_data.action == lens_action
    assert all(curve.data_path == "lens" for curve in curves(data))
    duplicate = bpy.data.objects.new("SharedLens", data)
    scene.collection.objects.link(duplicate)
    duplicate.matrix_world = native.matrix_world
    adopt_camera(origin, duplicate)
    assert duplicate.data != data and duplicate.data.animation_data.action != lens_action
    # A user's own lens driver is left intact and cannot receive inert keys.
    own_driver = duplicate.data.driver_add("lens").driver
    own_driver.expression = "35.0"
    try:
        camera_tools.key_fov(duplicate)
        raise AssertionError("Accepted a key on a driver-controlled lens")
    except ValueError:
        pass
    duplicate.data.driver_remove("lens")
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.pixel_aspect_x, scene.render.pixel_aspect_y = 1, 1
    settings.camera = camera
    exported = export_cinematic_animation(origin, sample_step=7)
    primary = next(entry for entry in exported["cameras"] if entry["id"] == camera["rrb_scene_object_id"])
    cuts = [key["frame"] for key in primary["keyframes"] if key.get("cut")]
    assert cuts == [12, 28, 36], cuts
    master_frames = [key["frame"] for key in primary["keyframes"]]
    for entry in exported["actors"]:
        assert [key["frame"] for key in entry["animation"]["keyframes"]] == master_frames
        assert [key["frame"] for key in entry["root_motion"]["keyframes"]] == master_frames
    for entry in exported["cameras"]:
        assert all(1 <= key["field_of_view"] <= 120 for key in entry["keyframes"])
        assert all(max(abs(value) for value in key["cframe"][:3]) < 50 for key in entry["keyframes"])
    (ROOT/"artifacts"/"cinematic_camera_roundtrip.json").write_text(json.dumps(exported, ensure_ascii=False), encoding="utf-8")
    # The same mode cuts remain stable when the Action moves into NLA.
    animation = camera.animation_data
    action, slot = animation.action, animation.action_slot
    track = animation.nla_tracks.new()
    strip = track.strips.new("CameraModes", 0, action)
    strip.action_slot = slot
    strip.blend_type = "REPLACE"
    animation.action = None
    camera_tools.constant_style_keys(camera)
    for frame, expected in ((36, "FIRST_PERSON"), (12, "FREE"), (28, "FOLLOW"), (0, "FIRST_PERSON"), (24, "FREE")):
        scene.frame_set(frame)
        assert camera.rrb_cinematic_camera_style == expected, (frame, camera.rrb_cinematic_camera_style)
    animation.nla_tracks.remove(track)
    animation.action, animation.action_slot = action, slot
    camera_name = camera.name
    scene.frame_set(48)
    before = world(camera)
    with tempfile.TemporaryDirectory(prefix="rrb-camera-") as temp:
        path = str(Path(temp)/"camera.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        camera = bpy.context.scene.objects[camera_name]
        bpy.context.scene.frame_set(48)
        close(world(camera), before)
    check_camera_replacement()
    check_adjacent_cuts()
    check_free_look()
    print("RRB_CINEMATIC_CAMERA_OK: camera keys, native lens, far rotated origin, reload and managed replacement records")
finally:
    blender_extension.unregister()
