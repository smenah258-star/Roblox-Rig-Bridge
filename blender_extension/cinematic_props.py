"""Independent grip/release segments with world-pose preserving hand-offs."""
import zlib

import bpy
from .ui_language import localized_enum, tr
from bpy.props import BoolProperty, FloatProperty, PointerProperty, StringProperty
from mathutils import Euler, Matrix, Vector

from . import cinematic_retarget as retarget
from .cinematic_binding import part_frames
from .cinematic_camera import _copy_constraint, _remove_constraint

PREFIX = "RRB_Prop_"
STATE = "rrb_prop_attached"
SEGMENT = "rrb_prop_segment"
CONSTRAINT = PREFIX + "Attachment"
RELEASE_CONSTRAINT = PREFIX + "Released"
HELPER_ROLE = "RIG_BINDING_HELPER"
TARGET_ID = "rrb_prop_target_id"
ACTOR_ID = "rrb_prop_actor_id"
PART_ID = "rrb_prop_part_id"
_ENUM_STRINGS = {}


def _origin_of(prop):
    origin = prop.parent
    while origin and origin.get("rrb_scene_role") != "ORIGIN":
        origin = origin.parent
    if origin is not None:
        return origin
    scene_id = prop.get("rrb_scene_id")
    return next((obj for obj in bpy.context.scene.objects if obj.get("rrb_scene_role") == "ORIGIN"
                 and obj.get("rrb_scene_id") == scene_id), None)


def _entries(origin, prop):
    from .cinematic_scene import actor_entries

    return [entry for entry in actor_entries(origin) if entry["role"] != "ANIMATED_PROP"
            and (prop is None or entry["id"] != prop.get("rrb_scene_object_id"))]


def _entry(origin, identifier):
    from .cinematic_scene import actor_entry

    if origin is not None and identifier:
        try:
            return actor_entry(origin, identifier)
        except ValueError:
            pass
    return None


def _actor_id(obj):
    return obj.get("rrb_scene_object_id") if isinstance(obj, bpy.types.Object) else None


def attachment_target(origin, prop):
    """Return the selected participant even when its source Armature changes."""
    if origin is None:
        return None
    entries = _entries(origin, prop)
    if TARGET_ID in prop:
        chosen = prop[TARGET_ID]
        return next((entry for entry in entries if entry["id"] == chosen), None)
    legacy = _actor_id(prop.rrb_prop_actor)
    selected = bpy.context.view_layer.objects.active
    current = next((entry for entry in entries if entry["id"] == legacy), None)
    if current is not None:
        return current
    current = next((entry for entry in entries if selected and (selected == entry["source"]
                                                                 or selected == entry["original"])), None)
    return current or (entries[0] if len(entries) == 1 else None)


def _target_rows(prop):
    origin = _origin_of(prop)
    yield ("NONE", tr("Выберите участника"), "", 0)
    if origin is None:
        return
    used = {0}
    for entry in _entries(origin, prop):
        identifier, name = entry["id"], entry["name"]
        number = (zlib.crc32(identifier.encode()) & 0x7fffffff) or 1
        while number in used:
            number = ((number + 1) & 0x7fffffff) or 1
        used.add(number)
        label = name + (tr(" · игрок") if entry["role"] == "PLAYER_PLACEHOLDER" else "")
        if entry["error"]:
            label += tr(" · требуется настройка")
        yield (_ENUM_STRINGS.setdefault(identifier, identifier), _ENUM_STRINGS.setdefault(label, label), "", number)


def _target_get(prop):
    from .cinematic_scene import panel_snapshot

    with panel_snapshot():
        entry = attachment_target(_origin_of(prop), prop)
        return next((number for identifier, _, _, number in _target_rows(prop)
                     if entry and entry["id"] == identifier), 0)


def _target_items(prop, _context):
    from .cinematic_scene import panel_snapshot

    with panel_snapshot():
        return list(_target_rows(prop))


def default_bone(entry):
    if not entry or not entry["rig"] or entry["error"]:
        return ""
    rig = entry["rig"]
    mapped = rig["bone_name_by_part"]
    return next((mapped[part["id"]] for part in rig["parts"] if part["id"] in mapped
                 and retarget._name(part["name"]) in {"righthand", "rightarm"}), "")


def _target_set(prop, number):
    row = next((item for item in _target_rows(prop) if item[3] == number), None)
    if row is None:
        return
    prop[TARGET_ID] = row[0] if number else ""
    if PART_ID in prop:
        del prop[PART_ID]
    prop.rrb_prop_bone = default_bone(attachment_target(_origin_of(prop), prop))


def register():
    bpy.types.Object.rrb_prop_actor = PointerProperty(type=bpy.types.Object)
    bpy.types.Object.rrb_prop_target = localized_enum(name=tr('Целевой участник'), items=_target_items,
        get=_target_get, set=_target_set)
    bpy.types.Object.rrb_prop_bone = StringProperty(name=tr('Кость / часть тела'))
    bpy.types.Object.rrb_prop_whole_scene = BoolProperty(name=tr('Всю сцену'), default=False,
        description=tr('Включено: постоянная привязка. Выключено: прикрепить / отпустить на текущем кадре'))
    bpy.types.Object.rrb_prop_attached = FloatProperty(name=tr('Состояние привязки'), min=0, max=2, default=0,
        update=lambda obj, context: obj.update_tag())
    bpy.types.Object.rrb_prop_segment = FloatProperty(name=tr('Участок привязки'), min=0, default=0,
        update=lambda obj, context: obj.update_tag())


def unregister():
    for name in ("rrb_prop_actor", "rrb_prop_target", "rrb_prop_bone", "rrb_prop_whole_scene", STATE, SEGMENT):
        if hasattr(bpy.types.Object, name):
            delattr(bpy.types.Object, name)
    _ENUM_STRINGS.clear()


def prop_object(obj):
    return obj.get("rrb_scene_role") == "PROP" or (
        obj.type == "ARMATURE" and obj.get("rrb_actor_role") == "ANIMATED_PROP")


def _curves(owner):
    animation = owner.animation_data
    if not animation or not animation.action:
        return []
    action, slot = animation.action, getattr(animation, "action_slot", None)
    curves = list(getattr(action, "fcurves", ()))
    for layer in getattr(action, "layers", ()):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", ()):
                if slot is None or slot.handle == bag.slot_handle:
                    curves.extend(bag.fcurves)
    return curves


def keyed_frames(owner, *, paths=None):
    """Frame numbers from the actual editable Action, including the active slot."""
    curves = _curves(owner)
    if not curves:
        return set()
    scene_time = owner.animation_data.nla_tweak_strip_time_to_scene
    return {scene_time(key.co.x) for curve in curves if paths is None or curve.data_path in paths
            for key in curve.keyframe_points}


def prop_key_frames(prop):
    switches = keyed_frames(prop, paths={STATE, SEGMENT})
    transforms = keyed_frames(prop, paths={"location", "rotation_euler", "rotation_quaternion",
                                           "rotation_axis_angle", "scale", "delta_location",
                                           "delta_rotation_euler", "delta_rotation_quaternion", "delta_scale"})
    for constraint in prop.constraints:
        if _owned_constraint(constraint) and constraint.target:
            transforms.update(keyed_frames(constraint.target))
    return switches, transforms


def _constant(owner, paths):
    for curve in _curves(owner):
        if curve.data_path in paths:
            for key in curve.keyframe_points:
                key.interpolation = "CONSTANT"
            curve.update()


def scale_frames(props, start, end):
    """Keep short size changes even when the export samples every N frames."""
    frames = set()
    for prop in props:
        controls = [prop] + [c.target for c in prop.constraints if _owned_constraint(c) and c.target]
        for control in controls:
            for frame in keyed_frames(control, paths={"scale", "delta_scale"}):
                if start <= frame <= end:
                    frames.add(round(frame))
    return frames


def _key_transform(obj, frame, *, include_scale=False):
    rotation = {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
        obj.rotation_mode, "rotation_euler")
    paths = ("location", rotation, "scale") if include_scale else ("location", rotation)
    for path in paths:
        obj.keyframe_insert(path, frame=frame, group=tr('Предмет — положение'))
    return paths


def binding_actor(prop):
    """Return the last selected Armature for legacy callers."""
    actor = getattr(prop, "rrb_prop_actor", None)
    if actor and actor.get("rrb_scene_id") == prop.get("rrb_scene_id"):
        return actor
    return None


def _helper_for(prop, key):
    return next((o for o in bpy.context.scene.objects if o.get("rrb_binding_owner") == prop.get("rrb_scene_object_id")
                 and o.get("rrb_scene_id") == prop.get("rrb_scene_id") and o.get("rrb_binding_key") == key), None)


def animation_control(prop):
    segment = round(getattr(prop, SEGMENT, 0))
    if segment:
        return _helper_for(prop, f"Segment{segment}")
    state = round(getattr(prop, STATE, 0))
    return _helper_for(prop, "Grip" if state == 1 else "Released") if state in {1, 2} else prop


def _owned_constraint(constraint):
    return constraint.name in {CONSTRAINT, RELEASE_CONSTRAINT} or constraint.name.startswith(PREFIX + "Segment_")


def _is_grip(constraint):
    return constraint.target is not None and constraint.target.get(
        "rrb_prop_kind", "GRIP" if constraint.name == CONSTRAINT else "RELEASED") == "GRIP"


def _grip_ids(prop, control, entry=None):
    identifier = control.get(ACTOR_ID)
    if not identifier:
        identifier = _actor_id(control.get("rrb_prop_actor") or binding_actor(prop))
    part_id = control.get(PART_ID)
    # Legacy Grip controls have no explicit PartId, but their parent is
    # the original stable Part_<id> helper, even after a source is renamed.
    if not part_id and control.parent:
        parent_key = control.parent.get("rrb_binding_key", "")
        if parent_key.startswith("Part_"):
            part_id = parent_key.removeprefix("Part_")
    if not part_id:
        bone = control.get("rrb_prop_bone", prop.get("rrb_binding_bone", prop.rrb_prop_bone))
        rig = entry.get("rig") if entry else None
        if rig:
            matches = retarget.parts_for_source_bone(rig, bone)
            part_id = matches[0]["id"] if len(matches) == 1 else None
    return identifier, part_id


def binding_actor_id(prop):
    """Return the attachment participant at the current evaluated frame."""
    if round(getattr(prop, STATE, 0)) != 1:
        return None
    control = animation_control(prop)
    return _grip_ids(prop, control)[0] if control is not None else None


def attachment_actor_ids(prop):
    return {_grip_ids(prop, constraint.target)[0] for constraint in prop.constraints
            if _owned_constraint(constraint) and _is_grip(constraint)} - {None}


def placement_actor_id(prop):
    """Resolve which participant's start placement applies to this sample."""
    actors = attachment_actor_ids(prop)
    if len(actors) <= 1:
        # Older single-destination tracks applied the player's placement to
        # the entire prop path, including free approach and release motion.
        return next(iter(actors), None)
    if round(getattr(prop, STATE, 0)) == 1:
        return binding_actor_id(prop)
    control = animation_control(prop) if round(getattr(prop, STATE, 0)) == 2 else None
    # A release keeps the last holder's placement until the next hand-off.
    return control.get(ACTOR_ID) if control is not None else None


def _binding_owner(prop):
    scene_id, identifier = prop.get("rrb_scene_id"), prop.get("rrb_scene_object_id")
    if not scene_id or not identifier or any(
            other != prop and prop_object(other) and other.get("rrb_scene_id") == scene_id
            and other.get("rrb_scene_object_id") == identifier for other in bpy.context.scene.objects):
        raise ValueError(tr('{}: нужен отдельный ID предмета. Проверьте «Записи сцены»', prop.name))
    return scene_id, identifier


def validate(prop):
    origin = _origin_of(prop)
    scene_id, owner = _binding_owner(prop)
    for constraint in prop.constraints:
        if not _owned_constraint(constraint):
            continue
        target = constraint.target
        if target is None or target.name not in bpy.context.scene.objects:
            raise ValueError(tr('{}: контроллер привязки удалён; удалите повреждённую привязку', prop.name))
        if target.get("rrb_scene_id") != scene_id or target.get("rrb_binding_owner") != owner:
            raise ValueError(tr('{}: контроллер привязки принадлежит другому предмету', prop.name))
        if _is_grip(constraint):
            identifier, part_id = _grip_ids(prop, target)
            entry = _entry(origin, identifier)
            if entry is None or not entry["source"]:
                raise ValueError(tr('{}: участник привязки удалён или не имеет источника анимации', prop.name))
            if entry["error"]:
                raise ValueError(tr('{}: привязка к «{}» недоступна. {}', prop.name, entry['name'], entry['error']))
            if not part_id:
                _, part_id = _grip_ids(prop, target, entry)
            bone = entry["rig"]["bone_name_by_part"].get(part_id)
            if not bone or bone not in entry["source"].data.bones:
                raise ValueError(tr('{}: часть привязки больше не сопоставлена с костью рига «{}»', prop.name, entry['name']))
            if target.parent is None:
                raise ValueError(tr('{}: опора привязки удалена', prop.name))
    if round(getattr(prop, SEGMENT, 0)) and animation_control(prop) is None:
        raise ValueError(tr('{}: участок привязки удалён', prop.name))


def _helpers(origin, prop):
    owner, scene_id = prop["rrb_scene_object_id"], origin["rrb_scene_id"]
    objects = {o.get("rrb_binding_key"): o for o in bpy.context.scene.objects
               if o.get("rrb_binding_owner") == owner and o.get("rrb_scene_id") == scene_id}

    def helper(key, parent):
        obj = objects.get(key)
        if obj is None:
            obj = bpy.data.objects.new(PREFIX + key, None)
            prop.users_collection[0].objects.link(obj)
            objects[key] = obj
        obj.parent, obj.matrix_parent_inverse = parent, Matrix.Identity(4)
        obj["rrb_scene_id"], obj["rrb_scene_role"] = scene_id, HELPER_ROLE
        obj["rrb_binding_owner"], obj["rrb_binding_key"] = owner, key
        obj.hide_select = obj.hide_render = True
        obj.hide_set(True)
        return obj
    return helper


def _part_frame(origin, prop, entry, part_id):
    make_helper = _helpers(origin, prop)
    return part_frames(origin, entry["source"], entry["rig"], (part_id,),
        lambda key, parent: make_helper(f"Actor_{entry['id']}_{key}", parent),
        lambda owner, kind, target, bone="", name=None: _copy_constraint(
            owner, kind, target, bone, name or PREFIX + kind),
        _remove_constraint, PREFIX)[part_id]


def _record_grip(control, entry, part_id):
    control[ACTOR_ID], control[PART_ID] = entry["id"], part_id
    control["rrb_prop_actor"] = entry["source"]  # Earlier versions read the pointer.
    control["rrb_prop_bone"] = entry["rig"]["bone_name_by_part"][part_id]


def refresh_actor_bindings(origin, actor_id=None):
    """Reconnect existing offsets to the new source without editing Action keys."""
    scene_id = origin["rrb_scene_id"]
    entries = {entry["id"]: entry for entry in _entries(origin, None)}
    for prop in list(bpy.context.scene.objects):
        if not prop_object(prop) or prop.get("rrb_scene_id") != scene_id:
            continue
        frames = {}
        for constraint in prop.constraints:
            if not _owned_constraint(constraint) or not _is_grip(constraint):
                continue
            control = constraint.target
            identifier, part_id = _grip_ids(prop, control)
            if actor_id is not None and identifier != actor_id:
                continue
            entry = entries.get(identifier)
            if not entry or not entry["source"] or entry["error"]:
                continue  # validate() reports incomplete sources without changing valid bindings.
            if not part_id:
                _, part_id = _grip_ids(prop, control, entry)
            bone = entry["rig"]["bone_name_by_part"].get(part_id)
            if not bone or bone not in entry["source"].data.bones:
                continue
            new_key = f"Actor_{identifier}_Part_{part_id}"
            if (actor_id is None and control.parent and control.parent.get("rrb_binding_key") == new_key
                    and control.get("rrb_prop_actor") == entry["source"] and control.get("rrb_prop_bone") == bone):
                continue
            frame_key = (identifier, part_id)
            if frame_key not in frames:
                frames[frame_key] = _part_frame(origin, prop, entry, part_id)
            control.parent, control.matrix_parent_inverse = frames[frame_key], Matrix.Identity(4)
            _record_grip(control, entry, part_id)
        selected = attachment_target(origin, prop)
        if selected and (actor_id is None or selected["id"] == actor_id) and selected["rig"] and not selected["error"]:
            old_part = prop.get(PART_ID)
            if old_part in selected["rig"]["bone_name_by_part"]:
                current_bone = prop.rrb_prop_bone
                if current_bone not in selected["source"].data.bones:
                    prop.rrb_prop_bone = selected["rig"]["bone_name_by_part"][old_part]
    bpy.context.view_layer.update()


def _next_segment(prop):
    # IDs are independent of frame number, including repeated changes on one
    # frame and inserting a hand-off into an already authored timeline.
    prop["rrb_prop_next_segment"] = int(prop.get("rrb_prop_next_segment", 0)) + 1
    return prop["rrb_prop_next_segment"]


def _driver(constraint, prop, expression, *, legacy=False):
    driver = constraint.driver_add("influence").driver
    for variable in list(driver.variables):
        driver.variables.remove(variable)
    for name, path in (("segment", SEGMENT), ("held", STATE)) if legacy else (("segment", SEGMENT),):
        variable = driver.variables.new()
        variable.name, variable.type = name, "SINGLE_PROP"
        variable.targets[0].id, variable.targets[0].data_path = prop, path
    driver.expression = expression


def _switch(prop, segment, state, *, whole_scene=False):
    frame, start = bpy.context.scene.frame_current, bpy.context.scene.frame_start
    for path, value in ((SEGMENT, segment), (STATE, state)):
        if not whole_scene and frame > start and not any(
                c.data_path == path and any(k.co.x < frame for k in c.keyframe_points) for c in _curves(prop)):
            prop.keyframe_insert(path, frame=start, group=tr('Предмет — привязка'))
        setattr(prop, path, value)
        if not whole_scene:
            prop.keyframe_insert(path, frame=frame, group=tr('Предмет — привязка'))
            _constant(prop, {path})
    prop.update_tag()
    bpy.context.view_layer.update()


def _segment_constraint(prop, helper, segment, kind):
    # Legacy constraints keep their original motion for segment zero.
    for constraint in prop.constraints:
        if constraint.name in {CONSTRAINT, RELEASE_CONSTRAINT} and constraint.target and not constraint.target.get("rrb_prop_segment_id"):
            expression = "0.5 < held < 1.5" if constraint.name == CONSTRAINT else "held > 1.5"
            _driver(constraint, prop, f"1.0 if segment < 0.5 and ({expression}) else 0.0", legacy=True)
    preferred = CONSTRAINT if kind == "GRIP" else RELEASE_CONSTRAINT
    name = preferred if not prop.constraints.get(preferred) else PREFIX + f"Segment_{segment}"
    constraint = _copy_constraint(prop, "COPY_TRANSFORMS", helper, name=name)
    _driver(constraint, prop, f"1.0 if abs(segment - {segment}) < 0.5 else 0.0")


def attach(origin, prop, actor, bone, *, whole_scene=False):
    if not prop_object(prop) or prop.get("rrb_scene_id") != origin["rrb_scene_id"]:
        raise ValueError(tr('Выберите подвижный предмет текущей катсцены'))
    entry = actor if isinstance(actor, dict) else _entry(origin, _actor_id(actor))
    if entry is None and actor:
        entry = next((item for item in _entries(origin, prop) if item["source"] == actor), None)
    if not entry or entry["role"] == "ANIMATED_PROP" or not entry["source"]:
        raise ValueError(tr('Выберите участника текущей катсцены с подходящим ригом'))
    if entry["error"]:
        raise ValueError(entry["error"])
    source, rig = entry["source"], entry["rig"]
    if prop == source or source in prop.children_recursive:
        raise ValueError(tr('Предмет нельзя прикрепить к самому себе или своему потомку'))
    mapping = rig["bone_name_by_part"]
    from .control_rig import output_bone
    bone = output_bone(source, bone)
    candidates = retarget.parts_for_source_bone(rig, bone)
    if not candidates:
        candidates = [p for p in rig["parts"] if p["id"] in mapping and bone in {p["id"], p["name"]}]
    if not candidates:
        raise ValueError(tr('Выберите часть тела или итоговую кость из соответствия целевого участника'))
    if len(candidates) != 1:
        raise ValueError(tr('Кость соответствует нескольким частям. Укажите целевую часть тела'))
    if any(not c.mute and c.influence > 0 for c in prop.constraints if not _owned_constraint(c)):
        raise ValueError(tr('У предмета есть другая активная привязка; отключите её перед прикреплением'))
    if whole_scene and any(_owned_constraint(c) for c in prop.constraints):
        raise ValueError(tr('Для смены существующей привязки выключите «Всю сцену»: переход запишется на текущем кадре'))
    if whole_scene and any(c.data_path in {STATE, SEGMENT} and c.keyframe_points for c in _curves(prop)):
        raise ValueError(tr('У предмета уже есть ключи привязки: используйте прикрепление на текущем кадре'))
    if any(name not in source.data.bones for name in mapping.values()):
        raise ValueError(tr('В риге удалена кость: проверьте соответствие перед прикреплением'))
    if entry["foreign"]:
        retarget.source_parts_at_frame(source, rig, origin["rrb_stud_scale"])
    validate(prop)
    old_actors = set()
    # The oldest Grip controls read the prop-wide last actor pointer. Record
    # their actual participant before any new hand-off can change that pointer.
    for constraint in prop.constraints:
        if _owned_constraint(constraint) and _is_grip(constraint):
            previous = constraint.target
            previous_id, previous_part = _grip_ids(prop, previous)
            old_actors.add(previous_id)
            if previous.get(ACTOR_ID):
                continue
            previous_entry = _entry(origin, previous_id)
            if not previous_part:
                _, previous_part = _grip_ids(prop, previous, previous_entry)
            _record_grip(previous, previous_entry, previous_part)
    if len(old_actors) == 1:
        old_actor = next(iter(old_actors))
        for constraint in prop.constraints:
            if _owned_constraint(constraint) and constraint.target and not _is_grip(constraint) and ACTOR_ID not in constraint.target:
                constraint.target[ACTOR_ID] = old_actor
    world = prop.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()
    part_id = candidates[0]["id"]
    target = _part_frame(origin, prop, entry, part_id)
    segment = _next_segment(prop)
    offset = _helpers(origin, prop)(f"Segment{segment}", target)
    offset["rrb_prop_segment_id"], offset["rrb_prop_kind"] = segment, "GRIP"
    _record_grip(offset, entry, part_id)
    bpy.context.view_layer.update()
    target_world = target.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world
    offset.matrix_basis = target_world.inverted() @ world
    scene = bpy.context.scene
    _key_transform(offset, scene.frame_start if whole_scene else scene.frame_current,
                   include_scale=prop.get("rrb_scene_role") == "PROP")
    prop.rrb_prop_actor, prop.rrb_prop_bone = source, mapping[part_id]
    prop["rrb_binding_bone"] = mapping[part_id]
    prop[TARGET_ID], prop[PART_ID] = entry["id"], part_id
    _segment_constraint(prop, offset, segment, "GRIP")
    _switch(prop, segment, 1, whole_scene=whole_scene)


def release(prop):
    validate(prop)
    if round(getattr(prop, STATE, 0)) != 1:
        raise ValueError(tr('На этом кадре предмет уже свободен'))
    prior_actor = binding_actor_id(prop)
    world = prop.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()
    origin = _origin_of(prop)
    if origin is None:
        raise ValueError(tr('Предмет отключён от начала катсцены'))
    segment = _next_segment(prop)
    helper = _helpers(origin, prop)(f"Segment{segment}", origin)
    helper["rrb_prop_segment_id"], helper["rrb_prop_kind"] = segment, "RELEASED"
    if prior_actor:
        helper[ACTOR_ID] = prior_actor
    helper.matrix_basis = origin.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.inverted() @ world
    _key_transform(helper, bpy.context.scene.frame_current, include_scale=prop.get("rrb_scene_role") == "PROP")
    _segment_constraint(prop, helper, segment, "RELEASED")
    _switch(prop, segment, 2)


def remove_binding(prop):
    scene_id, owner = _binding_owner(prop)
    world = prop.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()
    for constraint in list(prop.constraints):
        if _owned_constraint(constraint):
            _remove_constraint(prop, constraint)
    for helper in list(bpy.context.scene.objects):
        if helper.get("rrb_binding_owner") == owner and helper.get("rrb_scene_id") == scene_id:
            bpy.data.objects.remove(helper, do_unlink=True)
    prop.rrb_prop_actor, prop.rrb_prop_bone = None, ""
    for key in ("rrb_binding_bone", TARGET_ID, PART_ID):
        if key in prop:
            del prop[key]
    animation = prop.animation_data
    if animation:
        holders = [animation] + [s for t in animation.nla_tracks for s in t.strips]
        for holder in holders:
            action, slot = holder.action, getattr(holder, "action_slot", None)
            if action:
                groups = [action.fcurves] if hasattr(action, "fcurves") else []
                for layer in getattr(action, "layers", ()):
                    for strip in layer.strips:
                        groups += [bag.fcurves for bag in getattr(strip, "channelbags", ())
                                   if slot is None or slot.handle == bag.slot_handle]
                for group in groups:
                    for curve in list(group):
                        if curve.data_path in {STATE, SEGMENT}:
                            group.remove(curve)
    setattr(prop, STATE, 0)
    setattr(prop, SEGMENT, 0)
    prop.matrix_world = world
    _key_transform(prop, bpy.context.scene.frame_current, include_scale=prop.get("rrb_scene_role") == "PROP")
    prop.update_tag()
    bpy.context.view_layer.update()


def offset_values(origin, prop):
    control = animation_control(prop)
    if control is None:
        raise ValueError(tr('Контроллер предмета удалён'))
    return (tuple(control.matrix_basis.translation / origin["rrb_stud_scale"]),
            tuple(control.matrix_basis.to_euler("XYZ")), tuple(control.scale))


def key_position(prop):
    validate(prop)
    control = animation_control(prop)
    if control is None:
        raise ValueError(tr('Контроллер предмета удалён'))
    _key_transform(control, bpy.context.scene.frame_current, include_scale=prop.get("rrb_scene_role") == "PROP")
    bpy.context.view_layer.update()


def set_offset(origin, prop, *, position=None, rotation=None, size=None):
    """Panel edits key the active segment, never a constrained object's basis."""
    validate(prop)
    control = animation_control(prop)
    if control is None:
        raise ValueError(tr('Контроллер предмета удалён'))
    frame, start = bpy.context.scene.frame_current, bpy.context.scene.frame_start
    if size is not None:
        if prop.get("rrb_scene_role") != "PROP" or not all(0 < v < float("inf") for v in size):
            raise ValueError(tr("Выберите обычный предмет и задайте положительный масштаб"))
        if frame > start and not any(f < frame for f in keyed_frames(control, paths={"scale"})):
            control.keyframe_insert("scale", frame=start, group=tr("Предмет — положение"))
        control.scale = size
        control.keyframe_insert("scale", frame=frame, group=tr("Предмет — положение"))
        control.update_tag()
        prop.update_tag()
        bpy.context.view_layer.update()
        return
    # First edit of an otherwise static controller must preserve earlier
    # poses. Attached segments already have their initial grip key.
    if frame > start and not any(c.data_path in {"location", "rotation_euler", "rotation_quaternion", "rotation_axis_angle"}
                                and any(k.co.x < frame for k in c.keyframe_points) for c in _curves(control)):
        _key_transform(control, start)
    location, quaternion, scale = control.matrix_basis.decompose()
    if position is not None:
        location = Vector(position) * origin["rrb_stud_scale"]
    if rotation is not None:
        quaternion = Euler(rotation, "XYZ").to_quaternion()
    control.matrix_basis = Matrix.LocRotScale(location, quaternion, scale)
    _key_transform(control, frame)
    control.update_tag()
    prop.update_tag()
    bpy.context.view_layer.update()


def active_label(prop):
    control = animation_control(prop)
    if round(getattr(prop, STATE, 0)) != 1:
        return tr("Свободен")
    if control is None:
        return tr("Контроллер привязки удалён")
    identifier, part_id = _grip_ids(prop, control)
    entry = _entry(_origin_of(prop), identifier)
    if entry is None:
        return tr("Участник привязки удалён")
    parts = (entry["target"] or {}).get("parts", ())
    part_name = next((p["name"] for p in parts if p["id"] == part_id), None)
    return tr('Прикреплён: {} · {}', entry['name'], part_name or control.get('rrb_prop_bone', prop.rrb_prop_bone))


def transition_frames(props, start, end):
    props = [p for p in props if any(_owned_constraint(c) for c in p.constraints)]
    if not props:
        return set()
    scene = bpy.context.scene
    previous = scene.frame_current, scene.frame_subframe
    frames, states = set(), {}
    try:
        for frame in range(start, end + 1):
            scene.frame_set(frame)
            for prop in props:
                state = (round(getattr(prop, STATE, 0)), round(getattr(prop, SEGMENT, 0)))
                if prop in states and states[prop] != state:
                    frames.update((frame - 1, frame))
                states[prop] = state
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
    return frames
