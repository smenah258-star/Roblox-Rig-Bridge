"""Native free animation and keyed offsets from any cinematic participant."""
import json
import math

import bpy
from mathutils import Euler, Matrix, Quaternion
from bpy.props import EnumProperty, FloatVectorProperty

from .matrix_codec import ROBLOX_TO_BLENDER_BASIS, roblox_to_blender_matrix
from . import cinematic_retarget as retarget
from .cinematic_binding import part_frames
from .ui_language import EN, tr, localized_enum

PREFIX = "RRB_Cinematic_"
STYLE_PROPERTY = "rrb_cinematic_camera_style"
FOV_PATH = '["rrb_cinematic_fov"]'
PENDING_FREE = "rrb_camera_pending_free"
OFFSETS = {
    "FIRST_PERSON": ("rrb_cinematic_first_person_offset", "rrb_cinematic_first_person_rotation"),
    "FOLLOW": ("rrb_cinematic_follow_offset", "rrb_cinematic_follow_rotation"),
}
STYLES = [
    ("FREE", "Свободная", "Анимируйте обычное положение и поворот камеры", 0),
    ("FIRST_PERSON", "От первого лица", "Следовать голове; анимируйте отдельное смещение и поворот ниже", 1),
    ("FOLLOW", "За персонажем", "Следовать части выбранного рига; настраивайте смещение и поворот ниже", 2),
]

_OLD_CHANNELS = {
    "location": "Положение",
    "rotation_euler": "Поворот",
    "rotation_quaternion": "Поворот",
    "rotation_axis_angle": "Поворот",
    "scale": "Масштаб",
    FOV_PATH: "Угол обзора (°)",
    STYLE_PROPERTY: "Вид камеры",
    OFFSETS["FIRST_PERSON"][0]: "От головы · смещение",
    OFFSETS["FIRST_PERSON"][1]: "От головы · поворот",
    OFFSETS["FOLLOW"][0]: "Слежение · смещение",
    OFFSETS["FOLLOW"][1]: "Слежение · поворот",
    "lens": "Объектив (мм)",
}
_CHANNELS = {path: EN[name] for path, name in _OLD_CHANNELS.items()}
_CHANNELS.update({"location": "Location", FOV_PATH: "FieldOfView", "lens": "Lens"})
_BRIDGE_GROUPS = set(_OLD_CHANNELS.values()) | {"Камера — поза", "Камера — вид", "Камера — угол обзора"}
_BRIDGE_GROUPS.update(EN.get(label, label) for label in tuple(_BRIDGE_GROUPS))
_BRIDGE_GROUPS.update(_CHANNELS.values())


def _rotation_path(camera):
    return {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
        camera.rotation_mode, "rotation_euler")


def _channel_bags(animation):
    """Use only this owner's slot. Other cameras can share the same Action."""
    action = animation.action
    if getattr(action, "layers", None):
        slot = getattr(animation, "action_slot", None)
        if slot:
            for layer in action.layers:
                for strip in layer.strips:
                    for bag in getattr(strip, "channelbags", ()):
                        if bag.slot_handle == slot.handle:
                            yield bag
    elif hasattr(action, "fcurves"):
        yield action


def group_channels(owner, paths, *, prepare, labels=_CHANNELS, known_groups=_BRIDGE_GROUPS, title="Камера"):
    """Organize editable channels in this owner's slot, preserving custom groups."""
    animation = owner.animation_data
    if owner.library or (animation and animation.use_tweak_mode):
        return
    if not animation or not animation.action:
        if not prepare or (animation and animation.nla_tracks):
            return
        animation = owner.animation_data_create()
        animation.action = bpy.data.actions.new(owner.name + " · " + tr(title))
    action = animation.action
    if action.library or (getattr(action, "slots", ()) and not animation.action_slot):
        return
    driven = {curve.data_path for curve in animation.drivers}
    existing = set()
    for bag in _channel_bags(animation):
        # Reassigning the last curve can remove the old group and reorder the bag.
        for curve in list(bag.fcurves):
            path = curve.data_path
            existing.add((path, curve.array_index))
            if path not in labels or path in driven:
                continue
            current = curve.group
            name = labels[path]
            if current and (current.name == name or current.name not in known_groups
                            or current.lock or current.mute):
                continue
            group = bag.groups.get(name)
            if group is None:
                group = bag.groups.new(name)
                group.show_expanded = False
            if not group.mute and not group.lock:
                curve.group = group
    if not prepare:
        return
    # Empty, editable channels do not invent first-frame keys or lock the
    # current pose. Key insertion in Blender reuses the group and the curve.
    for path in paths:
        if path in driven:
            continue
        value = owner.path_resolve(path)
        width = len(value) if not isinstance(value, (str, int, float)) else 1
        name = labels[path]
        for index in range(width):
            if (path, index) in existing:
                continue
            if hasattr(action, "fcurve_ensure_for_datablock"):
                curve = action.fcurve_ensure_for_datablock(owner, path, index=index, group_name=name)
            elif hasattr(action, "fcurves"):
                curve = action.fcurves.new(path, index=index, action_group=name)
            else:
                continue
            curve.update_autoflags(owner)
            if curve.group:
                curve.group.show_expanded = False


def organize_channels(camera, *, prepare=False):
    """Group the editable camera curves without sampling, moving or deleting keys."""
    paths = ["location", _rotation_path(camera)]
    if "rrb_cinematic_fov" in camera:
        paths.append(FOV_PATH)
    paths.append(STYLE_PROPERTY)
    group_channels(camera, paths, prepare=prepare)
    if "rrb_cinematic_fov" not in camera:
        group_channels(camera.data, ["lens"], prepare=prepare)


def _changed(camera, context):
    # RNA properties need an explicit dependency update when changed in the
    # sidebar; otherwise a driver can retain the preceding mode until playback.
    camera.update_tag()


def register():
    bpy.types.Object.rrb_cinematic_camera_style = localized_enum(
        name="Camera mode", items=STYLES, default="FREE", update=_changed,
        description=tr('В панели выберите вид на нужном кадре: ключ записывается сразу. Переключение происходит точно на кадре ключа'),
    )
    for style, default in (("FIRST_PERSON", (0, .15, -.55)), ("FOLLOW", (0, 1.5, 3))):
        position, rotation = OFFSETS[style]
        setattr(bpy.types.Object, position, FloatVectorProperty(
            name="Offset", default=default, update=_changed,
            description=tr('Относительно головы / корня: X — вправо, Y — вверх, Z — назад. Ключи: курсор + I'),
        ))
        setattr(bpy.types.Object, rotation, FloatVectorProperty(
            name="Rotation", subtype="EULER", default=(0, 0, 0), update=_changed,
            description=tr('Независимый поворот привязанной камеры. Ключи: курсор + I'),
        ))


def unregister():
    for prop in (STYLE_PROPERTY, *(name for pair in OFFSETS.values() for name in pair)):
        if hasattr(bpy.types.Object, prop):
            delattr(bpy.types.Object, prop)


def constant_style_keys(camera):
    """Support both legacy Actions (4.2) and slotted/layered Actions (4.4+)."""
    animation = camera.animation_data
    if not animation:
        return
    holders = [animation] + [strip for track in animation.nla_tracks for strip in track.strips]
    for holder in holders:
        action = holder.action
        if not action:
            continue
        curves = list(getattr(action, "fcurves", ()))
        slot = getattr(holder, "action_slot", None)
        for layer in getattr(action, "layers", ()):
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", ()):
                    if slot is None or bag.slot_handle == slot.handle:
                        curves.extend(bag.fcurves)
        for curve in curves:
            if curve.data_path == STYLE_PROPERTY:
                for key in curve.keyframe_points:
                    key.interpolation = "CONSTANT"
                curve.update()


def set_style(origin, camera, style, actor=None, head_bone="", root_bone="", *, keyframe=False, entry=None):
    """An interactive change can snap; evaluating an animated enum never can."""
    previous = getattr(camera, STYLE_PROPERTY)
    native_basis = camera.matrix_basis.copy()
    world = camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()
    if style != "FREE":
        if actor is None and entry is None:
            entry = target_entry(origin, camera)
        configure_selection(origin, camera, actor, head_bone, root_bone, entry)
    if keyframe and bpy.context.scene.frame_current > bpy.context.scene.frame_start:
        # The first key otherwise extrapolates backwards over the whole scene.
        curves = style_curves(camera)
        if not any(key.co.x < bpy.context.scene.frame_current for curve in curves for key in curve.keyframe_points):
            setattr(camera, STYLE_PROPERTY, previous)
            camera.keyframe_insert(STYLE_PROPERTY, frame=bpy.context.scene.frame_start, group=_CHANNELS[STYLE_PROPERTY])
    setattr(camera, STYLE_PROPERTY, style)
    if style == "FREE" and previous != "FREE":
        parent = camera.parent.matrix_world if camera.parent else Matrix.Identity(4)
        basis = (parent @ camera.matrix_parent_inverse).inverted() @ world
        camera.matrix_basis = basis
        # Keep the snapped pose until the adjacent Mode Key button records it.
        # Existing FREE FCurves can otherwise overwrite it during a graph update.
        camera[PENDING_FREE] = json.dumps({"frame": bpy.context.scene.frame_current,
                                          "basis": [list(row) for row in basis],
                                          "native_basis": [list(row) for row in native_basis]})
    else:
        if PENDING_FREE in camera:
            del camera[PENDING_FREE]
    if keyframe:
        # Insert before a graph update can evaluate the preceding enum key.
        key_style(origin, camera, actor, head_bone, root_bone, desired=style, configured=True)
        if getattr(camera.evaluated_get(bpy.context.evaluated_depsgraph_get()), STYLE_PROPERTY) != style:
            raise ValueError(tr('Вид перекрыт анимацией NLA или драйвером: отключите этот канал либо выйдите из редактирования NLA'))
        return
    camera.update_tag()
    bpy.context.view_layer.update()
    if style == "FREE" and PENDING_FREE in camera:
        pending = json.loads(camera[PENDING_FREE])
        pending["shown_basis"] = [list(row) for row in camera.matrix_basis]
        camera[PENDING_FREE] = json.dumps(pending)


def _continuous_rotation(camera, path, frame):
    """Choose an equivalent rotation close to the current animation, only for the new key."""
    if path == "rotation_axis_angle":
        return
    from .cinematic_props import _curves
    values = tuple(getattr(camera, path))
    previous = list(values)
    keyed = False
    for curve in _curves(camera):
        if curve.data_path == path and curve.keyframe_points and curve.array_index < len(values):
            previous[curve.array_index] = curve.evaluate(frame)
            keyed = True
    if not keyed:
        return
    if path == "rotation_quaternion":
        rotation = Quaternion(values)
        if rotation.dot(Quaternion(previous)) < 0:
            rotation.negate()
            setattr(camera, path, rotation)
    elif (max(abs(v) for v in values) <= math.pi + 1e-5
          and max(abs(a - b) for a, b in zip(values, previous)) > math.pi - 1e-5):
        # Keep explicit multiple turns and all previous curve points untouched.
        order = camera.rotation_mode if path == "rotation_euler" else "XYZ"
        rotation = Euler(values, order).to_quaternion()
        setattr(camera, path, rotation.to_euler(order, Euler(previous, order)))


def key_pose(camera):
    frame = bpy.context.scene.frame_current
    style = getattr(camera, STYLE_PROPERTY)
    if style in OFFSETS:
        paths = OFFSETS[style]
    else:
        pending = json.loads(camera.get(PENDING_FREE, "{}"))
        shown = Matrix(pending.get("shown_basis", pending.get("basis", Matrix.Identity(4))))
        unchanged = max(abs(camera.matrix_basis[i][j]-shown[i][j]) for i in range(4) for j in range(4)) < 1e-6
        if pending.get("frame") == frame and unchanged:
            camera.matrix_basis = Matrix(pending["basis"])
        paths = ("location", _rotation_path(camera), "scale")
        if pending.get("frame") == frame and "native_basis" in pending and frame > bpy.context.scene.frame_start:
            from .cinematic_props import _curves
            if not any(curve.data_path in paths and any(k.co.x < frame for k in curve.keyframe_points)
                       for curve in _curves(camera)):
                basis = camera.matrix_basis.copy()
                camera.matrix_basis = Matrix(pending["native_basis"])
                for path in paths:
                    camera.keyframe_insert(path, frame=bpy.context.scene.frame_start, group=_CHANNELS[path])
                camera.matrix_basis = basis
    _continuous_rotation(camera, paths[1], frame)
    for path in paths:
        camera.keyframe_insert(path, frame=frame, group=_CHANNELS[path])
    organize_channels(camera)
    if PENDING_FREE in camera:
        del camera[PENDING_FREE]
    camera.update_tag()
    bpy.context.view_layer.update()


def vertical_fov(camera, scene):
    projection = camera.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(),
        x=scene.render.resolution_x, y=scene.render.resolution_y,
        scale_x=scene.render.pixel_aspect_x, scale_y=scene.render.pixel_aspect_y)
    return math.degrees(2 * math.atan(1 / projection[1][1]))


def prepare_fov(camera):
    """Give an adopted camera its own lens and migrate our previous driver."""
    if camera.data.users > 1:
        camera.data = camera.data.copy()
        animation = camera.data.animation_data
        if animation and animation.action:
            animation.action = animation.action.copy()
    animation = camera.data.animation_data
    if not animation or "rrb_cinematic_fov" not in camera:
        return
    for curve in animation.drivers:
        driver = curve.driver
        if curve.data_path != "lens" or len(driver.variables) != 1:
            continue
        variable = driver.variables[0]
        target = variable.targets[0]
        if variable.name == "fov" and variable.type == "SINGLE_PROP" and target.data_path == FOV_PATH:
            target.id = camera
            driver.expression = "24.0 / (2 * tan(min(120, max(1, fov)) * pi / 360))"


def set_fov(camera, degrees, scene):
    if camera.data.type != "PERSP":
        raise ValueError(tr('Угол обзора доступен для перспективной камеры'))
    if "rrb_cinematic_fov" in camera:
        camera["rrb_cinematic_fov"] = float(degrees)
    else:
        animation = camera.data.animation_data
        if animation and any(curve.data_path == "lens" for curve in animation.drivers):
            raise ValueError(tr('Объектив управляется вашим драйвером; меняйте его источник или создайте новую cinematic-камеру'))
        evaluated = camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
        current = vertical_fov(evaluated, scene)
        camera.data.lens = evaluated.data.lens * math.tan(math.radians(current)/2) / math.tan(math.radians(degrees)/2)
    camera.update_tag()
    camera.data.update_tag()
    bpy.context.view_layer.update()


def key_fov(camera):
    if camera.data.type != "PERSP":
        raise ValueError(tr('Выберите перспективную камеру'))
    owner, path = (camera, FOV_PATH) if "rrb_cinematic_fov" in camera else (camera.data, "lens")
    animation = owner.animation_data
    if animation and any(curve.data_path == path for curve in animation.drivers):
        raise ValueError(tr('Угол обзора управляется вашим драйвером; ключуйте его источник'))
    owner.keyframe_insert(path, frame=bpy.context.scene.frame_current, group=_CHANNELS[path])
    owner.update_tag()
    bpy.context.view_layer.update()


def _copy_constraint(owner, kind, target, bone="", name=None):
    name = name or PREFIX + kind
    constraint = owner.constraints.get(name) or owner.constraints.new(kind)
    constraint.name, constraint.target = name, target
    if hasattr(constraint, "subtarget"):
        constraint.subtarget = bone
    constraint.owner_space = constraint.target_space = "WORLD"
    return constraint


def _remove_constraint(owner, constraint):
    constraint.driver_remove("influence")
    owner.constraints.remove(constraint)


def binding_config(camera):
    if camera is None:
        return {}
    config = json.loads(camera.get("rrb_camera_modes", "{}"))
    if not config.get("actor_id"):
        # Older files keep the object reference on the evaluated eye helper.
        for style in OFFSETS:
            constraint = camera.constraints.get(PREFIX + style + "Transform")
            target = constraint.target if constraint else None
            actor = target.get("rrb_camera_actor") if target else None
            if isinstance(actor, bpy.types.Object) and actor.get("rrb_scene_object_id"):
                config["actor_id"] = actor["rrb_scene_object_id"]
                break
        if not config.get("actor_id") and config.get("actor"):
            scene = getattr(bpy.context, "scene", None)
            actor = scene.objects.get(config["actor"]) if scene else None
            if (actor and actor.get("rrb_scene_role") == "ACTOR"
                    and actor.get("rrb_scene_id") == camera.get("rrb_scene_id")):
                config["actor_id"] = actor.get("rrb_scene_object_id")
    return config


def target_entry(origin, camera):
    from .cinematic_scene import actor_entries

    actor_id = binding_config(camera).get("actor_id")
    entries = [entry for entry in actor_entries(origin) if entry.get("source") and entry.get("rig")]
    if actor_id:
        return next((entry for entry in entries if entry["id"] == actor_id), None)
    player_id = origin.get("rrb_player_actor_id")
    return next((entry for entry in entries if entry["id"] == player_id),
                entries[0] if len(entries) == 1 else None)


def configure_selection(origin, camera, actor, head_bone, root_bone, entry):
    if entry:
        config = binding_config(camera)
        same_target = config.get("actor_id") == entry["id"]
        configure(origin, camera, entry["source"], head_bone, root_bone, entry=entry,
                  head_part=config.get("head_part") if same_target else None,
                  follow_part=config.get("follow_part") if same_target else None)
    elif actor is not None:
        configure(origin, camera, actor, head_bone, root_bone)
    else:
        raise ValueError(tr('Для привязки камеры выберите участника катсцены'))


def camera_parts(rig, actor, *, head_bone="", root_bone="", head_part=None, follow_part=None):
    mapping = rig["bone_name_by_part"]
    parts = rig["parts"]
    default_head = next((part["id"] for part in parts if part["id"] in mapping
                         and retarget._name(part["name"]) in {"head", "голова"}), rig["root_part_id"])

    def resolve(part_id, bone, default):
        if not part_id and bone:
            matched = [part["id"] for part in retarget.parts_for_source_bone(rig, bone)]
            part_id = default if default in matched else next(iter(matched), None)
            if part_id is None:
                raise ValueError(tr('Кость камеры «{}» не связана с Roblox-частью', bone))
        part_id = part_id or default
        bone_name = mapping.get(part_id)
        if not bone_name or bone_name not in actor.data.bones:
            raise ValueError(tr('Для части камеры {} не назначена существующая кость источника', part_id))
        return part_id, bone_name

    return resolve(head_part, head_bone, default_head), resolve(follow_part, root_bone, rig["root_part_id"])


def configure(origin, camera, actor, head_bone="", root_bone="", *, entry=None, head_part=None,
              follow_part=None, selected=None):
    if camera.type != "CAMERA" or actor.type != "ARMATURE":
        raise ValueError(tr('Выберите камеру и Armature участника'))
    if entry is None and (actor.get("rrb_scene_id") != origin["rrb_scene_id"]
                         or actor.get("rrb_scene_role") != "ACTOR"):
        raise ValueError(tr('Подключите выбранный риг к этой катсцене'))
    rig = entry["rig"] if entry else retarget.metadata(actor)
    actor_id = entry["id"] if entry else actor["rrb_scene_object_id"]
    actor_role = entry["role"] if entry else actor.get("rrb_actor_role", "ACTOR")
    config = binding_config(camera)
    selected = bool(config.get("selected")) if selected is None else selected
    (head_id, head_bone), (root_id, root_bone) = camera_parts(
        rig, actor, head_bone=head_bone, root_bone=root_bone, head_part=head_part, follow_part=follow_part)
    scale = origin["rrb_stud_scale"]
    owner_id = camera.get("rrb_camera_helper_owner") or camera["rrb_scene_object_id"]
    if rig.get("source_basis") is not None:
        # Fail before migrating any existing binding if a mapped intermediate
        # bone was removed or the target's Motor6D chain is disconnected.
        retarget.source_parts_at_frame(actor, rig, scale)
    prepare_fov(camera)
    helpers = {obj.get("rrb_camera_helper_key"): obj for obj in bpy.context.scene.objects
               if obj.get("rrb_camera_owner") == owner_id and obj.get("rrb_scene_id") == origin["rrb_scene_id"]}
    used_helpers = set()

    def helper(key, parent, role="CAMERA_HELPER"):
        used_helpers.add(key)
        obj = helpers.get(key)
        if obj is None:
            obj = bpy.data.objects.new(PREFIX + key, None)
            camera.users_collection[0].objects.link(obj)
            helpers[key] = obj
        obj.parent, obj.matrix_parent_inverse = parent, Matrix.Identity(4)
        obj["rrb_scene_id"], obj["rrb_scene_role"] = origin["rrb_scene_id"], role
        obj["rrb_camera_owner"], obj["rrb_camera_helper_key"] = owner_id, key
        obj.hide_select, obj.hide_render, obj.empty_display_size = True, True, .04
        obj.hide_set(True)
        return obj

    if camera.parent and camera.parent.get("rrb_scene_role") == "CAMERA_FRAME":
        frame = camera.parent
        used_helpers.add(frame.get("rrb_camera_helper_key"))
    else:
        frame = helper("Frame", origin, "CAMERA_FRAME")
        inverse, basis = camera.matrix_parent_inverse.copy(), camera.matrix_basis.copy()
        camera.parent = frame
        camera.matrix_parent_inverse, camera.matrix_basis = inverse, basis
    # Migrate legacy helpers. Its frame constraint added the native FREE Action
    # on top of the eye; those channels must never be applied twice.
    legacy_helpers = set()
    for constraint in list(frame.constraints):
        if constraint.name.startswith(PREFIX):
            if constraint.target:
                legacy_helpers.update((constraint.target, constraint.target.parent))
            _remove_constraint(frame, constraint)
    for obj in legacy_helpers:
        if obj and obj.get("rrb_scene_role") == "CAMERA_HELPER" and not obj.get("rrb_camera_owner"):
            bpy.data.objects.remove(obj, do_unlink=True)
    frame.matrix_basis = Matrix.Identity(4)

    # Reconstruct the same rigid target parts used by the animation exporter.
    # A foreign bone head is often at the neck, not the Roblox Head center;
    # source lengths/roll/scale must not decide where the runtime eye sits.
    outputs = part_frames(origin, actor, rig, (head_id, root_id), helper, _copy_constraint, _remove_constraint, PREFIX)

    for mode, style, identifier in ((1, "FIRST_PERSON", head_id), (2, "FOLLOW", root_id)):
        axes = helper(style + "Axes", outputs[identifier])
        axes.matrix_basis = Matrix(ROBLOX_TO_BLENDER_BASIS)
        eye = helper(style + "Offset", axes)
        eye["rrb_camera_actor"] = actor
        eye["rrb_camera_actor_id"], eye["rrb_camera_actor_role"] = actor_id, actor_role
        eye.matrix_basis = Matrix.Identity(4)
        position_prop, rotation_prop = OFFSETS[style]
        for data_path, prop in (("location", position_prop), ("rotation_euler", rotation_prop)):
            for index in range(3):
                driver = eye.driver_add(data_path, index).driver
                for variable in list(driver.variables):
                    driver.variables.remove(variable)
                variable = driver.variables.new()
                variable.name, variable.type = "offset", "SINGLE_PROP"
                variable.targets[0].id = camera
                variable.targets[0].data_path = f"{prop}[{index}]"
                driver.expression = f"offset * {scale!r}" if data_path == "location" else "offset"
        constraint = _copy_constraint(camera, "COPY_TRANSFORMS", eye, name=PREFIX + style + "Transform")
        driver = constraint.driver_add("influence").driver
        for variable in list(driver.variables):
            driver.variables.remove(variable)
        variable = driver.variables.new()
        variable.name, variable.type = "mode", "SINGLE_PROP"
        variable.targets[0].id, variable.targets[0].data_path = camera, STYLE_PROPERTY
        driver.expression = f"1.0 if mode == {mode} else 0.0"
    camera["rrb_camera_modes"] = json.dumps({"version": 4, "actor_id": actor_id,
        "head_part": head_id, "follow_part": root_id, "head": head_bone, "root": root_bone, "selected": selected})
    for key, obj in helpers.items():
        if key not in used_helpers and obj != frame:
            bpy.data.objects.remove(obj, do_unlink=True)
    constant_style_keys(camera)
    bpy.context.view_layer.update()


def refresh_actor_bindings(origin, actor_id=None):
    from .cinematic_scene import actor_entries, role_objects

    entries = {entry["id"]: entry for entry in actor_entries(origin) if entry.get("source") and entry.get("rig")}
    for camera in role_objects(origin, "CAMERA"):
        config = binding_config(camera)
        target_id = config.get("actor_id")
        if (actor_id is None or target_id == actor_id) and target_id in entries:
            entry = entries[target_id]
            configure(origin, camera, entry["source"], entry=entry,
                      head_part=config.get("head_part"), follow_part=config.get("follow_part"),
                      head_bone=config.get("head", "") if not config.get("head_part") else "",
                      root_bone=config.get("root", "") if not config.get("follow_part") else "")


def _binding_drivers_ready(camera):
    def valid(obj, path, index=0):
        animation = obj.animation_data
        curve = animation.drivers.find(path, index=index) if animation else None
        return curve and curve.is_valid and curve.driver.is_valid

    for style in OFFSETS:
        constraint = camera.constraints.get(PREFIX + style + "Transform")
        if not constraint or not constraint.target or not valid(camera, constraint.path_from_id("influence")):
            return False
        for channel in ("location", "rotation_euler"):
            if not all(valid(constraint.target, channel, index) for index in range(3)):
                return False
    return True


def prepare_export_bindings(origin, cameras):
    """Blender can load a file before the mode and offset properties are registered."""
    for camera in cameras:
        actor_id = binding_config(camera).get("actor_id")
        if actor_id and not _binding_drivers_ready(camera):
            refresh_actor_bindings(origin, actor_id)
            if not _binding_drivers_ready(camera):
                raise ValueError(tr("{} · Не удалось восстановить привязку камеры. Выберите цель заново.", camera.name))


def check_frame_binding(camera, frame):
    style = getattr(camera, STYLE_PROPERTY, "FREE")
    if style != "FREE":
        constraint = camera.constraints.get(PREFIX + style + "Transform")
        if not constraint or not constraint.is_valid or constraint.mute or constraint.influence < .999:
            raise ValueError(tr("{} · Привязка камеры не работает на кадре {}", camera.name, frame))
    return style


def key_style(origin, camera, actor=None, head_bone="", root_bone="", *, desired=None, configured=False, entry=None):
    # Dependency graph updates inside configure may re-evaluate an existing
    # mode FCurve. Keep the user's selected value until the key is inserted.
    desired = desired or getattr(camera, STYLE_PROPERTY)
    if desired != "FREE" and not configured:
        if actor is None and entry is None:
            entry = target_entry(origin, camera)
        configure_selection(origin, camera, actor, head_bone, root_bone, entry)
    setattr(camera, STYLE_PROPERTY, desired)
    camera.keyframe_insert(STYLE_PROPERTY, frame=bpy.context.scene.frame_current, group=_CHANNELS[STYLE_PROPERTY])
    organize_channels(camera)
    constant_style_keys(camera)
    if desired == "FREE" and PENDING_FREE in camera:
        key_pose(camera)
    bpy.context.view_layer.update()


def style_curves(camera):
    """Only the editable Action's mode curves; NLA evaluation is left intact."""
    animation = camera.animation_data
    if not animation or not animation.action:
        return []
    action, slot = animation.action, getattr(animation, "action_slot", None)
    curves = list(getattr(action, "fcurves", ()))
    for layer in getattr(action, "layers", ()):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", ()):
                if slot is None or bag.slot_handle == slot.handle:
                    curves.extend(bag.fcurves)
    return [curve for curve in curves if curve.data_path == STYLE_PROPERTY]


def player_binding(camera):
    style = getattr(camera, STYLE_PROPERTY, "FREE")
    if style == "FREE":
        return None
    constraint = camera.constraints.get(PREFIX + style + "Transform")
    eye = constraint.target if constraint else None
    actor = eye.get("rrb_camera_actor") if eye else None
    if not isinstance(actor, bpy.types.Object) or actor.type != "ARMATURE":
        raise ValueError(tr('{}: выберите участника для привязанной камеры', camera.name))
    actor, source = actor.original, camera.original
    if eye.get("rrb_camera_actor_id"):
        if eye.get("rrb_scene_id") != source.get("rrb_scene_id"):
            raise ValueError(tr('{}: привязка камеры принадлежит другой катсцене', camera.name))
        actor_id = eye["rrb_camera_actor_id"]
        role = eye.get("rrb_camera_actor_role")
        if actor.get("rrb_scene_object_id") == actor_id and actor.get("rrb_scene_id") == source.get("rrb_scene_id"):
            if actor.get("rrb_scene_role") != "ACTOR":
                raise ValueError(tr('{}: цель камеры больше не участвует в катсцене', camera.name))
            role = actor.get("rrb_actor_role")
        return actor_id if role == "PLAYER_PLACEHOLDER" else None
    if actor.get("rrb_scene_id") != source.get("rrb_scene_id") or actor.get("rrb_scene_role") != "ACTOR":
        raise ValueError(tr('{}: камера связана с ригом вне текущей сцены', camera.name))
    return actor["rrb_scene_object_id"] if actor.get("rrb_actor_role") == "PLAYER_PLACEHOLDER" else None


def validate(camera):
    player_binding(camera)


def authored_cuts(camera, start, end):
    """Find cuts in the author's keys, never in the per-frame export samples."""
    paths = {"location", _rotation_path(camera), "delta_location", "delta_rotation_euler",
             "delta_rotation_quaternion", FOV_PATH, *OFFSETS["FIRST_PERSON"], *OFFSETS["FOLLOW"]}
    cuts = set()
    for owner, channels in ((camera, paths), (camera.data, {"lens"})):
        animation = owner.animation_data
        if not animation or not animation.action or animation.use_tweak_mode or not animation.action_influence:
            continue
        for bag in _channel_bags(animation):
            for curve in bag.fcurves:
                if (curve.data_path not in channels or curve.mute or (curve.group and curve.group.mute)
                        or not curve.is_valid):
                    continue
                keys = curve.keyframe_points
                for i in range(1, len(keys)):
                    a, b = keys[i - 1], keys[i]
                    frame = round(b.co.x)
                    if not start < frame <= end or abs(frame - b.co.x) > .0001 or a.co.y == b.co.y:
                        continue
                    # A single pair on adjacent frames is the common Blender
                    # editing gesture for a cut. A run of baked keys is motion.
                    pair = (abs(a.co.x - (frame - 1)) < .0001
                            and (i < 2 or keys[i - 2].co.x < frame - 2.0001)
                            and (i + 1 == len(keys) or keys[i + 1].co.x > frame + 1.0001))
                    if pair or a.interpolation == "CONSTANT":
                        cuts.add(frame)
    return cuts


def transition_frames(cameras, start, end):
    """Keep hard switches exact even with sparse export or NLA-driven modes."""
    scene = bpy.context.scene
    previous_frame, previous_subframe = scene.frame_current, scene.frame_subframe
    frames, styles = set(), {}
    try:
        for frame in range(start, end + 1):
            scene.frame_set(frame)
            for camera in cameras:
                style = getattr(camera, STYLE_PROPERTY, "FREE")
                if camera in styles and styles[camera] != style:
                    frames.update((frame - 1, frame))
                styles[camera] = style
    finally:
        scene.frame_set(previous_frame, subframe=previous_subframe)
    return frames
