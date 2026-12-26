"""Optional cinematic tools, registered alongside the existing bridge panel."""

import json
import uuid
import zlib

import bpy
from bpy.app.handlers import persistent
from bpy.props import IntProperty, BoolProperty, FloatProperty, FloatVectorProperty, PointerProperty, StringProperty, CollectionProperty
from mathutils import Matrix
from bpy_extras.io_utils import ImportHelper, ExportHelper

from .animation_export import _components
from .cinematic_protocol import IDENTITY_CFRAME, local_cframe
from .cinematic_scene import (
    import_cinematic_scene, export_cinematic_animation, scene_origin, role_objects,
    add_camera, adopt_camera, missing_camera_ids, forget_missing_cameras,
    rebase_scene, validate_blender_scene, _tag, _set_parent,
    cached_scene, scene_collection, cinematic_origins, activate_scene, object_scene_id,
    actor_entries, actor_entry, set_actor_source, remember_actor_role,
    panel_snapshot, clear_panel_cache, player_stand_in,
    expected_members, remember_member, remember_member_names, member_records, forget_missing_member,
)
from .matrix_codec import roblox_to_blender_matrix
from .rig_import import decode_metadata, encode_metadata, import_rig
from .cinematic_obj import replace_scene_geometry
from .cinematic_archive import open_geometry, pack_geometry
from .player_placeholder import player_placeholder_payload
from . import cinematic_retarget as retarget
from . import cinematic_camera
from . import cinematic_props
from . import control_rig
from . import cinematic_navigation
from . import cinematic_lifecycle, cinematic_events, cinematic_sounds
from . import registration
from .ui_language import tr, message as ui_message, sync_language, localized_enum, register_class

_state_provider = None
_log = None
_pending = None
_scene_items_cache = []
_scene_strings_cache = {}
_part_items_cache = []
_switching = False
_ui_restore_pending = False
_prop_edit = None
_binding_focus = None
_selection_owner = object()


def _scene_items(_settings, context):
    global _scene_items_cache
    used = {0}
    items = [("NONE", tr("Нет сцены"), tr("Импортируйте сцену из Studio"), 0)]
    scene = getattr(context, "scene", None)
    for origin in cinematic_origins(scene) if scene is not None else ():
        identifier = origin["rrb_scene_id"]
        number = (zlib.crc32(identifier.encode()) & 0x7fffffff) or 1
        while number in used:
            number = (number + 1) & 0x7fffffff or 1
        used.add(number)
        identifier = _scene_strings_cache.setdefault(identifier, identifier)
        label = origin.get("rrb_scene_name") or origin.name
        label = _scene_strings_cache.setdefault(label, label)
        items.append((identifier, label, tr("Открыть таймлайн этой катсцены"), number))
    _scene_items_cache = items
    return items


def _scene_get(settings):
    scene = getattr(bpy.context, "scene", None)
    if scene is None:
        return 0
    current = scene.get("rrb_active_cinematic")
    return next((item[3] for item in _scene_items(settings, bpy.context) if item[0] == current), 0)


def _save_ui(origin, context):
    settings = context.scene.rrb_cinematic_settings
    saved = {field: getattr(settings, field).name if getattr(settings, field) else None
             for field in ("player_rig", "camera", "target_rig", "player_start", "attachment_prop", "look_control")}
    saved["refs"] = {}
    for field in ("player_rig", "camera", "target_rig", "player_start", "attachment_prop", "look_control"):
        obj = getattr(settings, field)
        if obj:
            if not obj.get("rrb_ui_ref_id"):
                obj["rrb_ui_ref_id"] = str(uuid.uuid4())
            saved["refs"][field] = obj["rrb_ui_ref_id"]
    saved.update({field: getattr(settings, field) for field in ("target_kind", "head_bone", "root_bone", "show_bones", "look_bone", "look_kind", "look_part")})
    saved["bones"] = {item.part_id: item.bone for item in settings.bones}
    origin["rrb_ui_settings"] = json.dumps(saved, ensure_ascii=False)
    remember_member_names(origin)


def _load_ui(origin, context):
    global _switching
    settings = context.scene.rrb_cinematic_settings
    saved = json.loads(origin.get("rrb_ui_settings", "{}"))
    _switching = True
    try:
        for field in ("player_rig", "camera", "target_rig", "player_start", "attachment_prop", "look_control"):
            reference = saved.get("refs", {}).get(field)
            obj = next((obj for obj in context.scene.objects if reference and obj.get("rrb_ui_ref_id") == reference), None)
            setattr(settings, field, obj or context.scene.objects.get(saved.get(field) or ""))
        if not settings.player_rig:
            settings.player_rig = next((actor for actor in role_objects(origin, "ACTOR")
                if actor.get("rrb_actor_role") == "PLAYER_PLACEHOLDER"), None)
        if not settings.camera:
            settings.camera = next(iter(role_objects(origin, "CAMERA")), None)
        settings.target_kind = saved.get("target_kind", settings.player_rig.get("rrb_target_kind", "R6") if settings.player_rig else "R6")
        _refresh_mapping(settings, context)
        for item in settings.bones:
            item.bone = saved.get("bones", {}).get(item.part_id, item.bone)
        for field in ("head_bone", "root_bone", "show_bones"):
            if field in saved:
                setattr(settings, field, saved[field])
        settings.look_kind = saved.get("look_kind", "BONE")
        settings.look_bone = saved.get("look_bone") or settings.head_bone
        part = saved.get("look_part", "NONE")
        settings.look_part = part if any(item[0] == part for item in _look_part_items(settings, context)) else "NONE"
        context.scene.camera = settings.camera
    finally:
        _switching = False
    _select_start(settings, context)


def _switch_scene(origin, context):
    try:
        previous = scene_origin(context.scene)
    except ValueError:
        previous = None
    if previous and previous != origin:
        _finish_prop_edit(context)
        _save_ui(previous, context)
    activate_scene(origin, context.scene)
    _load_ui(origin, context)


def _scene_set(settings, value):
    scene = getattr(bpy.context, "scene", None)
    if scene is None:
        return
    identifier = next((item[0] for item in _scene_items(settings, bpy.context) if item[3] == value), None)
    origin = next((obj for obj in cinematic_origins(scene) if obj["rrb_scene_id"] == identifier), None)
    if origin:
        _switch_scene(origin, bpy.context)


def _start_poll(_settings, obj):
    scene = getattr(bpy.context, "scene", None)
    if scene is None or obj.type not in {"EMPTY", "MESH"} or obj.name not in scene.objects:
        return False
    return object_scene_id(obj) in {None, scene.get("rrb_active_cinematic")}


def _select_start(settings, context):
    if _switching:
        return
    try:
        origin = scene_origin(context.scene)
    except ValueError:
        return
    if settings.player_start:
        origin["rrb_player_start_object"] = settings.player_start.name
    elif "rrb_player_start_object" in origin:
        del origin["rrb_player_start_object"]


def _rig_poll(_settings, obj):
    scene = getattr(bpy.context, "scene", None)
    return scene is not None and obj.type == "ARMATURE" and obj.name in scene.objects


def _template_poll(_settings, obj):
    return _rig_poll(_settings, obj) and bool(obj.get("rrb_metadata_zlib_b64"))


def _camera_poll(_settings, obj):
    scene = getattr(bpy.context, "scene", None)
    return (scene is not None and obj.type == "CAMERA" and obj.name in scene.objects
            and obj.get("rrb_scene_id") in {None, scene.get("rrb_active_cinematic")})


def _refresh_mapping_impl(settings, context):
    settings.bones.clear()
    actor = settings.player_rig
    if not actor:
        return
    settings.head_bone, settings.root_bone = retarget.camera_bones(actor)
    if actor.get("rrb_metadata_zlib_b64") and not retarget.is_foreign(actor):
        settings.head_bone, settings.root_bone = retarget.camera_bones(actor)
        return
    if settings.target_kind == "TEMPLATE" and not settings.target_rig and not retarget.is_foreign(actor):
        return
    if (retarget.is_foreign(actor) and settings.target_kind == actor.get("rrb_target_kind", "R6")
            and (settings.target_kind == "R6" or not settings.target_rig
                 or settings.target_rig.get("rrb_rig_id") == retarget.metadata(actor)["rig_id"])):
        saved = retarget.metadata(actor)
        rig = {k: v for k, v in saved.items() if k != "bone_name_by_part"}
        guesses = saved["bone_name_by_part"]
    else:
        rig = retarget.template(settings.target_rig if settings.target_kind == "TEMPLATE" else None)
        guesses = retarget.guess_bones(rig, actor)
    settings.template_json = json.dumps(rig, ensure_ascii=False)
    for part in rig["parts"]:
        item = settings.bones.add()
        item.part_id, item.part_name = part["id"], part["name"]
        item.bone = guesses.get(part["id"], "")
        if part["id"] == rig["root_part_id"]:
            settings.root_bone = item.bone
        if part["name"].casefold() in {"head", "голова"}:
            settings.head_bone = item.bone


def _refresh_mapping(settings, context):
    settings.template_json, settings.mapping_error = "", ""
    try:
        _refresh_mapping_impl(settings, context)
    except (ValueError, KeyError, TypeError) as exc:
        settings.bones.clear()
        settings.mapping_error = ui_message(exc)


def _select_player(settings, context):
    if _switching:
        return
    actor = settings.player_rig
    try:
        if actor and retarget.is_foreign(actor):
            settings.target_kind = actor.get("rrb_target_kind", "R6")
            if settings.target_kind == "TEMPLATE":
                rig_id = retarget.metadata(actor)["rig_id"]
                settings.target_rig = next((obj for obj in context.scene.objects if obj != actor
                    and _template_poll(settings,obj) and obj.get("rrb_rig_id") == rig_id),None)
    except (ValueError, KeyError, TypeError) as exc:
        settings.bones.clear()
        settings.template_json, settings.mapping_error = "", ui_message(exc)
        return
    _refresh_mapping(settings, context)
    camera_binding = cinematic_camera.binding_config(settings.camera)
    if camera_binding.get("selected") and (not actor or camera_binding.get("actor_id") != actor.get("rrb_scene_object_id")):
        return
    if actor is None:
        settings.look_control, settings.look_bone = None, ""
    elif settings.look_control and settings.look_control not in retarget.rig_dependencies(actor):
        settings.look_control, settings.look_bone = None, settings.head_bone
    elif not settings.look_bone or settings.look_bone not in (settings.look_control or actor).data.bones:
        settings.look_bone = settings.head_bone


class RRB_CinematicBoneBinding(bpy.types.PropertyGroup):
    part_id: StringProperty()
    part_name: StringProperty()
    bone: StringProperty(name=tr('Кость Blender'))
    ignore: BoolProperty(name=tr('Пропустить'), default=False)
    is_root: BoolProperty(default=False)
    original: BoolProperty(default=False)


def _fill_actor_mapping(settings, context):
    settings.actor_bones.clear()
    source = settings.actor_source
    if not settings.actor_edit_id:
        return
    try:
        entry = actor_entry(scene_origin(context.scene), settings.actor_edit_id)
    except ValueError:
        return
    target = entry["target"]
    source = source or entry["original"]
    if not target or not source:
        return
    original = source == entry["original"]
    if original:
        try:
            guesses = retarget.metadata(source)["bone_name_by_part"]
        except (KeyError, ValueError):
            return
    else:
        guesses = (entry["mapping"] if entry["custom"] and source == entry["source"]
                   else retarget.guess_actor_bones(target, source))
    mesh_root = target["root_part_id"] if not original and retarget.skin_root_bone(target) else None
    for part in target["parts"]:
        if part["id"] == mesh_root:
            continue
        row = settings.actor_bones.add()
        row.part_id, row.part_name = part["id"], part["name"]
        row.bone = guesses.get(part["id"], "")
        row.original = original
        row.is_root = part["id"] == target["root_part_id"]
        row.ignore = not row.is_root and part["id"] in entry["ignored"]


class RRB_OT_CinematicActorSource(bpy.types.Operator):
    bl_idname = "rrb.cinematic_actor_source"
    bl_label = "Источник анимации"
    bl_description = "Настроить, проверить или сменить Armature участника"
    bl_options = {"UNDO"}

    actor_id: StringProperty(options={"SKIP_SAVE"})
    restore_original: BoolProperty(options={"SKIP_SAVE"})

    def invoke(self, context, _event):
        if self.restore_original:
            return self.execute(context)
        settings = context.scene.rrb_cinematic_settings
        try:
            entry = actor_entry(scene_origin(context.scene), self.actor_id)
        except ValueError as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        settings.actor_edit_id = self.actor_id
        settings.actor_source = entry["source"] if entry["custom"] else None
        _fill_actor_mapping(settings, context)
        return context.window_manager.invoke_props_dialog(self, width=550, title=tr(self._rrb_label), translate=False)

    def draw(self, context):
        settings = context.scene.rrb_cinematic_settings
        self.layout.use_property_split = True
        self.layout.prop(settings, "actor_source", text=tr("Скелет Blender"), translate=False)
        source = settings.actor_source
        if source is None:
            self.layout.label(text=tr("Пустое поле выбирает исходный риг Roblox."), translate=False)
            with panel_snapshot():
                source = actor_entry(scene_origin(context.scene), self.actor_id)["original"]
        if not source or not settings.actor_bones:
            return
        names = [row.bone for row in settings.actor_bones if not row.ignore or row.is_root]
        missing = sum(name not in source.data.bones for name in names)
        duplicates = len([name for name in names if name]) - len(set(names) - {""})
        if missing:
            self.layout.label(text=tr('Укажите кости для {} частей Roblox.', missing), translate=False, icon="ERROR")
        elif duplicates:
            self.layout.label(text=tr("Одну кость нельзя назначить нескольким частям."), translate=False, icon="ERROR")
        else:
            self.layout.label(text=tr('Сопоставлено костей: {}', len(names)), translate=False, icon="CHECKMARK")
        if len(names) < len(settings.actor_bones):
            self.layout.label(text=tr("Без ключей · {}. Крепление к родителю сохранится.", len(settings.actor_bones)-len(names)), translate=False, icon="INFO")
        for mapping in settings.actor_bones:
            row = self.layout.row(align=True)
            row.use_property_split = False
            name = row.split(factor=.32)
            name.label(text=mapping.part_name, translate=False)
            fields = name.split(factor=.68)
            picker = fields.row(align=True)
            picker.enabled = not mapping.ignore
            if mapping.original:
                picker.label(text=mapping.bone, translate=False, icon="BONE_DATA")
            else:
                picker.prop_search(mapping, "bone", source.data, "bones", text="", translate=False)
            if mapping.is_root:
                fields.label(text=tr("Корень"), translate=False, icon="LOCKED")
            else:
                fields.prop(mapping, "ignore", text=tr("Пропустить"), translate=False, toggle=True)

    def execute(self, context):
        settings = context.scene.rrb_cinematic_settings
        if not self.restore_original and settings.actor_edit_id != self.actor_id:
            self.report({"ERROR"}, tr("Откройте сопоставление для выбранного участника"))
            return {"CANCELLED"}
        source = None if self.restore_original else settings.actor_source
        mapping = {row.part_id: row.bone for row in settings.actor_bones}
        ignored = [] if self.restore_original else [row.part_id for row in settings.actor_bones if row.ignore]
        try:
            entry = set_actor_source(scene_origin(context.scene), self.actor_id, source, mapping, ignored=ignored)
        except (ValueError, KeyError, TypeError, RuntimeError) as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{entry['name']} → {entry['source'].name}")
        return {"FINISHED"}


def _camera_view_get(settings):
    style = getattr(settings.camera, cinematic_camera.STYLE_PROPERTY, "FREE")
    return next(item[3] for item in cinematic_camera.STYLES if item[0] == style)


def _camera_entry(settings, context, origin=None):
    camera = settings.camera
    if not camera:
        return None
    try:
        return cinematic_camera.target_entry(origin or scene_origin(getattr(context, "scene", None)), camera)
    except (ValueError, KeyError, TypeError):
        return None


_camera_items_cache = {}


def _camera_enum(key, rows):
    used, items = {0}, []
    for identifier, name, description in rows:
        number = (zlib.crc32(identifier.encode()) & 0x7fffffff) or 1
        while number in used:
            number = (number + 1) & 0x7fffffff or 1
        used.add(number)
        identifier = _scene_strings_cache.setdefault(identifier, identifier)
        name = _scene_strings_cache.setdefault(name, name)
        description = _scene_strings_cache.setdefault(description, description)
        items.append((identifier, name, description, number))
    _camera_items_cache[key] = items
    return items


def _camera_target_items(settings, context):
    # Blender also queries enums outside Panel.draw, e.g. for tooltips.
    with panel_snapshot():
        try:
            participants = actor_entries(scene_origin(getattr(context, "scene", None)))
        except (ValueError, KeyError, TypeError):
            participants = []
        selected = _camera_entry(settings, context)
    items = _camera_enum("target", ((entry["id"], entry["name"], entry["source"].name)
                         for entry in participants if entry.get("source") and entry.get("rig")))
    if not selected:
        items.insert(0, ("NONE", tr("Выберите участника"), tr("Для свободной камеры цель необязательна"), 0))
    return items


def _camera_target_get(settings):
    context = bpy.context
    with panel_snapshot():
        entry = _camera_entry(settings, context)
        return next((item[3] for item in _camera_target_items(settings, context)
                     if entry and item[0] == entry["id"]), 0)


def _camera_target_set(settings, value):
    from .cinematic_scene import actor_entries

    settings.camera_error = ""
    context = bpy.context
    try:
        target = next(item[0] for item in _camera_target_items(settings, context) if item[3] == value)
        if target == "NONE":
            return
        origin = scene_origin(context.scene)
        entry = next(item for item in actor_entries(origin) if item["id"] == target)
        previous = cinematic_camera.binding_config(settings.camera)
        same_target = previous.get("actor_id") == target
        cinematic_camera.configure(origin, settings.camera, entry["source"], entry=entry, selected=True,
            head_part=previous.get("head_part") if same_target else None,
            follow_part=previous.get("follow_part") if same_target else None)
        if not same_target:
            settings.look_control, settings.look_part = None, "NONE"
            settings.look_bone = cinematic_camera.binding_config(settings.camera)["head"]
    except Exception as exc:
        settings.camera_error = ui_message(exc)


def _camera_part_items(settings, context):
    with panel_snapshot():
        entry = _camera_entry(settings, context)
    return _part_options(entry)


def _part_options(entry):
    if not entry:
        return [("NONE", tr("Нет участника"), tr("Сначала выберите цель камеры"), 0)]
    mapping = entry["rig"]["bone_name_by_part"]
    return _camera_enum("camera_parts", ((part["id"], part["name"], mapping[part["id"]])
                           for part in entry["rig"]["parts"] if part["id"] in mapping))


def _camera_part_get(settings, key):
    with panel_snapshot():
        entry = _camera_entry(settings, bpy.context)
    if not entry:
        return 0
    config = cinematic_camera.binding_config(settings.camera)
    try:
        head, follow = cinematic_camera.camera_parts(entry["rig"], entry["source"],
            head_part=config.get("head_part"), follow_part=config.get("follow_part"))
        part_id = head[0] if key == "head_part" else follow[0]
    except (ValueError, KeyError, TypeError):
        return 0
    return next((item[3] for item in _part_options(entry) if item[0] == part_id), 0)


def _camera_part_set(settings, value, key):
    settings.camera_error = ""
    context = bpy.context
    try:
        origin = scene_origin(context.scene)
        entry = _camera_entry(settings, context, origin)
        if not entry:
            raise ValueError(tr("Выберите участника для привязки камеры"))
        part_id = next(item[0] for item in _camera_part_items(settings, context) if item[3] == value)
        parts = cinematic_camera.binding_config(settings.camera)
        parts[key] = part_id
        cinematic_camera.configure(origin, settings.camera, entry["source"], entry=entry, selected=True,
            head_part=parts.get("head_part"), follow_part=parts.get("follow_part"))
        if key == "head_part" and not settings.look_control:
            settings.look_bone = cinematic_camera.binding_config(settings.camera)["head"]
    except Exception as exc:
        settings.camera_error = ui_message(exc)


def _prepare_camera_target(settings, context, origin):
    camera = settings.camera
    style = getattr(camera, cinematic_camera.STYLE_PROPERTY)
    existing = cinematic_camera.binding_config(camera).get("actor_id")
    legacy_player = settings.player_rig and settings.head_bone and settings.root_bone
    if style == "FREE" and not existing and not legacy_player:
        return
    entry = _camera_entry(settings, context, origin)
    if entry:
        try:
            cinematic_camera.configure_selection(origin, camera, None, "", "", entry)
        except ValueError:
            if style != "FREE":
                raise


def _camera_view_set(settings, value):
    settings.camera_error = ""
    try:
        if settings.camera is None:
            raise ValueError(tr("Выберите камеру"))
        style = next(item[0] for item in cinematic_camera.STYLES if item[3] == value)
        origin = scene_origin()
        cinematic_camera.set_style(origin, settings.camera, style, keyframe=True,
                                   entry=_camera_entry(settings, bpy.context, origin) if style != "FREE" else None)
    except Exception as exc:
        settings.camera_error = ui_message(exc)


def _prop_poll(_settings, obj):
    scene = getattr(bpy.context, "scene", None)
    return scene is not None and cinematic_props.prop_object(obj) and obj.get("rrb_scene_id") == scene.get("rrb_active_cinematic")


def _focus_object(context, obj):
    if context.object and context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    def reveal(layer):
        if obj.name in layer.collection.all_objects:
            layer.exclude = layer.hide_viewport = layer.collection.hide_viewport = False
            for child in layer.children:
                reveal(child)

    obj.hide_viewport = False
    if obj.name in context.view_layer.objects:
        obj.hide_set(False)
    if obj.name not in context.view_layer.objects or not obj.visible_get():
        reveal(context.view_layer.layer_collection)
        context.view_layer.update()
    if obj.name not in context.view_layer.objects:
        raise ValueError(tr("Объект недоступен в текущем слое Blender"))
    for selected in context.selected_objects:
        selected.select_set(False)
    obj.hide_select = False
    obj.hide_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


def _finish_prop_edit(context):
    global _prop_edit
    edit = _prop_edit
    if edit is None or edit[:2] != (context.scene, context.view_layer):
        return
    _prop_edit = None
    _, _, prop, control = edit
    try:
        if control != prop and control.name in context.view_layer.objects:
            control.select_set(False)
            control.hide_set(True)
            control.hide_select = True
            if context.view_layer.objects.active == control:
                context.view_layer.objects.active = None
    except ReferenceError:
        pass  # A user can delete the controller while editing it.


def _edit_prop_in_viewport(context, prop):
    global _prop_edit, _binding_focus
    control = cinematic_props.animation_control(prop)
    if control is None:
        raise ValueError(tr("Контроллер текущего участка удалён"))
    _binding_focus = None
    _finish_prop_edit(context)
    context.scene.rrb_cinematic_settings.attachment_prop = prop
    _focus_object(context, control)
    if control != prop:
        control.show_in_front = True
        control.empty_display_size = max(.05, scene_origin(context.scene)["rrb_stud_scale"] * .35)
    _prop_edit = (context.scene, context.view_layer, prop, control)


def _selected_prop(context, active):
    """Resolve a single viewport click without taking over multi-select or Pose Mode."""
    if (not active or context.mode != "OBJECT" or not active.select_get()
            or context.scene.rrb_settings.workflow != "CINEMATIC"
            or active.get("rrb_scene_id") != context.scene.get("rrb_active_cinematic")
            or not active.get("rrb_scene_id")):
        return None
    prop = active
    while prop and prop.get("rrb_scene_role") in {"PROP_VISUAL", "ACTOR_VISUAL"}:
        prop = prop.parent
    if (not prop or not _prop_poll(None, prop) or prop.hide_select or not prop.visible_get()
            or (prop.type == "ARMATURE" and (prop == active or not getattr(prop, cinematic_props.STATE, 0)))
            or len(getattr(context, "selected_objects", ())) != 1):
        return None
    return prop


def follow_prop_control(context):
    """Use the selected prop's current segment, leaving binding keys separately editable."""
    global _binding_focus
    if not getattr(context, "scene", None) or (context.screen and context.screen.is_animation_playing):
        return False
    try:
        active = context.view_layer.objects.active
        if _binding_focus:
            if _binding_focus == (context.scene, context.view_layer, active) and active and active.select_get():
                return False
            _binding_focus = None
        editing = _prop_edit and _prop_edit[:2] == (context.scene, context.view_layer)
        if (not editing and active and active.get("rrb_prop_segment_id")
                and active.get("rrb_scene_id") == context.scene.get("rrb_active_cinematic")
                and context.mode == "OBJECT" and active.select_get()
                and len(getattr(context, "selected_objects", ())) == 1):
            # A .blend can reopen with the grip still selected and the
            # module's transient edit state gone. Resume tracking the segment.
            prop = context.scene.rrb_cinematic_settings.attachment_prop
            if prop and active.get("rrb_binding_owner") == prop.get("rrb_scene_object_id"):
                _edit_prop_in_viewport(context, prop)
                return True
        if editing:
            _, _, prop, control = _prop_edit
            if (active == control and context.mode == "OBJECT" and control.select_get()
                    and prop.name in context.scene.objects
                    and context.scene.rrb_cinematic_settings.attachment_prop == prop
                    and prop.get("rrb_scene_id") == context.scene.get("rrb_active_cinematic")):
                if (control.get("rrb_prop_segment_id") == round(getattr(prop, cinematic_props.SEGMENT, 0))
                        or cinematic_props.animation_control(prop) == control):
                    return False
                if len(getattr(context, "selected_objects", ())) != 1:
                    return False
                _edit_prop_in_viewport(context, prop)
                return True
            _finish_prop_edit(context)
        prop = _selected_prop(context, active)
        if prop:
            _edit_prop_in_viewport(context, prop)
            return True
        return bool(editing)
    except (ReferenceError, ValueError, RuntimeError):
        _finish_prop_edit(context)
        return False


def _selection_changed():
    # Run after Blender commits a click, before the next G/R/S. The existing
    # bridge timer also handles timeline scrubs and selection after undo.
    follow_prop_control(bpy.context)


def _look_part_items(settings, context):
    global _part_items_cache
    items = [("NONE", tr("Часть камеры"), tr("Управлять частью, к которой прикреплена камера"), 0)]
    with panel_snapshot():
        entry = _camera_entry(settings, context)
    if entry:
        try:
            labels = {"Head": tr("Голова"), "Torso": tr("Туловище"), "HumanoidRootPart": tr("Корень"),
                      "Right Arm": tr("Правая рука"), "Left Arm": tr("Левая рука"), "Right Leg": tr("Правая нога"), "Left Leg": tr("Левая нога")}
            used = {0}
            rig = entry["rig"]
            for part in rig["parts"]:
                if part["id"] not in rig["bone_name_by_part"]:
                    continue
                number = (zlib.crc32(part["id"].encode()) & 0x7fffffff) or 1
                while number in used:
                    number = (number + 1) & 0x7fffffff or 1
                used.add(number)
                identifier = _scene_strings_cache.setdefault(part["id"], part["id"])
                label = labels.get(part["name"], part["name"])
                label = _scene_strings_cache.setdefault(label, label)
                items.append((identifier, label, tr("Поворот через кость / контроллер этой Roblox-части"), number))
        except (ValueError, KeyError):
            pass
    _part_items_cache = items
    return items


def _prop_offset_get(settings, index):
    try:
        if settings.attachment_prop:
            return cinematic_props.offset_values(scene_origin(), settings.attachment_prop)[index]
    except (ValueError, ReferenceError):
        pass
    return (1.0, 1.0, 1.0) if index == 2 else (0.0, 0.0, 0.0)


def _prop_offset_set(settings, value, index):
    settings.prop_error = ""
    try:
        if settings.attachment_prop is None:
            raise ValueError(tr("Выберите подвижный предмет"))
        cinematic_props.set_offset(scene_origin(), settings.attachment_prop,
                                  **{("position", "rotation", "size")[index]: value})
    except Exception as exc:
        settings.prop_error = ui_message(exc)


def _camera_fov_get(settings):
    camera = settings.camera
    scene = getattr(bpy.context, "scene", None)
    if not camera or scene is None:
        return 70.0
    if "rrb_cinematic_fov" in camera:
        return float(camera["rrb_cinematic_fov"])
    return cinematic_camera.vertical_fov(camera.evaluated_get(bpy.context.evaluated_depsgraph_get()), scene)


def _camera_fov_set(settings, value):
    settings.camera_error = ""
    try:
        if settings.camera is None:
            raise ValueError(tr("Выберите камеру"))
        cinematic_camera.set_fov(settings.camera, value, bpy.context.scene)
    except Exception as exc:
        settings.camera_error = ui_message(exc)


class RRB_CinematicSettings(bpy.types.PropertyGroup):
    cinematic: localized_enum(name=tr('Катсцена'), items=_scene_items, get=_scene_get, set=_scene_set)
    actor_edit_id: StringProperty(options={"SKIP_SAVE"})
    actor_source: PointerProperty(name=tr("Скелет Blender"), type=bpy.types.Object, poll=_rig_poll,
        update=_fill_actor_mapping, options={"SKIP_SAVE"})
    actor_bones: CollectionProperty(type=RRB_CinematicBoneBinding, options={"SKIP_SAVE"})
    player_rig: PointerProperty(name=tr('Риг игрока'), type=bpy.types.Object, poll=_rig_poll, update=_select_player,
        description=tr('Ваш Armature, включая сторонний IK-риг'))
    camera: PointerProperty(name=tr('Камера'), type=bpy.types.Object, poll=_camera_poll,
        description=tr('Выберите существующую Blender Camera'))
    camera_target: localized_enum(name=tr('Цель камеры'), items=_camera_target_items,
        get=_camera_target_get, set=_camera_target_set, options=set(),
        description=tr('Любой участник катсцены, включая NPC. Свободная камера работает самостоятельно'))
    camera_head_part: localized_enum(name=tr('Первое лицо'), items=_camera_part_items, options=set(),
        get=lambda s: _camera_part_get(s, "head_part"), set=lambda s, v: _camera_part_set(s, v, "head_part"))
    camera_follow_part: localized_enum(name=tr('Привязка'), items=_camera_part_items, options=set(),
        get=lambda s: _camera_part_get(s, "follow_part"), set=lambda s, v: _camera_part_set(s, v, "follow_part"))
    camera_view: localized_enum(name=tr('Вид'), items=cinematic_camera.STYLES,
        get=_camera_view_get, set=_camera_view_set, options=set(),
        description=tr('Смена вида сразу записывает ключ на текущем кадре. Свободный пролёт начинается из текущего положения привязанной камеры'))
    camera_fov: FloatProperty(name=tr('Угол обзора (°)'), min=1.0, max=120.0,
        get=_camera_fov_get, set=_camera_fov_set, options=set(),
        description=tr('Вертикальный угол в градусах → «Ключ угла обзора». Исходные ключи объектива сохраняются'))
    camera_error: StringProperty(options={"SKIP_SAVE"})
    target_kind: localized_enum(name=tr('Скелет Roblox'),
        items=[("R6", "R6", "Стандартные части и суставы R6"),
               ("TEMPLATE", "Из импортированного рига", "R15 или custom Motor6D: выберите его импортированный Armature")],
        default="R6", update=_refresh_mapping)
    target_rig: PointerProperty(name=tr('Целевой Roblox-риг'), type=bpy.types.Object, poll=_template_poll, update=_refresh_mapping)
    bones: CollectionProperty(type=RRB_CinematicBoneBinding)
    template_json: StringProperty()
    mapping_error: StringProperty()
    show_bones: BoolProperty(name=tr('Соответствие костей'), default=False)
    head_bone: StringProperty(name=tr('Голова камеры'))
    root_bone: StringProperty(name=tr('Корень камеры'))
    player_start: PointerProperty(name=tr('Точка старта'), type=bpy.types.Object, poll=_start_poll, update=_select_start,
        description=tr('Часть своего рига → HumanoidRootPart на первом кадре. Отдельный Empty / объект комнаты → перенести всю траекторию к его pivot. Пусто → первый кадр корня'))
    attachment_prop: PointerProperty(name=tr('Предмет'), type=bpy.types.Object, poll=_prop_poll)
    look_control: PointerProperty(name=tr('Armature взгляда'), type=bpy.types.Object, poll=_rig_poll,
        description=tr('Риг выбранной кости взгляда. Пусто: цель камеры. Можно выбрать отдельный Armature с контроллерами IK'))
    look_bone: StringProperty(name=tr('Кость взгляда'))
    look_kind: localized_enum(name=tr('Управлять'), items=[("BONE", "Костью", "Вращать только выбранную кость, включая IK-контроллер"),
        ("PART", "Частью тела", "Вращать кость / контроллер выбранной Roblox-части, сохраняя skeletal animation")])
    look_part: localized_enum(name=tr('Часть тела'), items=_look_part_items)
    prop_position: FloatVectorProperty(name=tr('Смещение (studs)'), size=3, options=set(),
        get=lambda s: _prop_offset_get(s, 0), set=lambda s, v: _prop_offset_set(s, v, 0),
        description=tr('Положение относительно текущей руки; у свободного предмета — относительно сцены. Изменение сразу записывает ключ'))
    prop_rotation: FloatVectorProperty(name=tr('Поворот'), size=3, subtype="EULER", unit="ROTATION", options=set(),
        get=lambda s: _prop_offset_get(s, 1), set=lambda s, v: _prop_offset_set(s, v, 1),
        description=tr('Поворот предмета при активной привязке или после отпускания. Изменение сразу записывает ключ'))
    prop_scale: FloatVectorProperty(name=tr("Масштаб"), size=3, subtype="XYZ", options=set(),
        min=0.000001, default=(1, 1, 1), precision=3,
        get=lambda s: _prop_offset_get(s, 2), set=lambda s, v: _prop_offset_set(s, v, 2),
        description=tr("Масштаб предмета по осям Blender. 1 соответствует исходному размеру. Изменение записывает ключ"))
    prop_show_offsets: BoolProperty(name=tr('Точные координаты'), default=False)
    prop_error: StringProperty(options={"SKIP_SAVE"})


def _use_player(context, origin):
    settings = context.scene.rrb_cinematic_settings
    actor = settings.player_rig
    if actor is None:
        raise ValueError(tr("Выберите ваш риг в списке «Риг игрока»"))
    if actor.get("rrb_scene_id") not in {None, origin["rrb_scene_id"]}:
        actor = cinematic_lifecycle.copy_actor(origin, actor, _collection(origin, "ACTORS"))
        settings.player_rig = actor
    if actor.get("rrb_metadata_zlib_b64") and not retarget.is_foreign(actor):
        if actor.get("rrb_scene_id") is None:
            _attach_actor(origin, actor, "PLAYER_PLACEHOLDER")
        elif actor.get("rrb_actor_role") in {"ACTOR", "ANIMATED_PROP"}:
            actor["rrb_before_player_role"] = actor["rrb_actor_role"]
        actor["rrb_scene_role"] = "ACTOR"
        actor["rrb_actor_role"] = "PLAYER_PLACEHOLDER"
    else:
        if not settings.template_json or not settings.bones:
            _refresh_mapping(settings, context)
        if not settings.template_json or not settings.bones:
            raise ValueError(tr("Выберите целевой Roblox-скелет и настройте соответствие костей"))
        rig = json.loads(settings.template_json)
        retarget.bind(origin, actor, rig, {item.part_id: item.bone for item in settings.bones})
        actor["rrb_target_kind"] = settings.target_kind
        if settings.target_kind == "TEMPLATE" and settings.target_rig != actor:
            _retire_player(origin, settings.target_rig, "RETARGET_TEMPLATE")
    previous_id = origin.get("rrb_player_actor_id")
    for previous in role_objects(origin, "ACTOR"):
        if previous != actor and (previous.get("rrb_scene_object_id") == previous_id
                                  or previous.get("rrb_actor_role") == "PLAYER_PLACEHOLDER"):
            _retire_player(origin, previous, "INACTIVE_PLAYER")
    origin["rrb_player_actor_id"] = actor["rrb_scene_object_id"]
    head, root = retarget.camera_bones(actor)
    if settings.head_bone not in actor.data.bones:
        settings.head_bone = head
    if settings.root_bone not in actor.data.bones:
        settings.root_bone = root
    remember_member(origin, actor)
    remember_actor_role(origin, actor)
    if settings.head_bone and settings.root_bone:
        for camera in role_objects(origin, "CAMERA"):
            config = cinematic_camera.binding_config(camera)
            implicit_player = not config.get("selected") and config.get("actor_id") in {None, previous_id, actor["rrb_scene_object_id"]}
            if implicit_player and (config or camera == settings.camera):
                cinematic_camera.configure(origin, camera, actor, settings.head_bone, settings.root_bone)
    # Explicit targets keep their actor, even if its role changes to or from player.
    cinematic_camera.refresh_actor_bindings(origin, actor["rrb_scene_object_id"])
    if previous_id and previous_id != actor["rrb_scene_object_id"]:
        cinematic_camera.refresh_actor_bindings(origin, previous_id)
    _select_start(settings, context)
    _save_ui(origin, context)
    return actor


def _retire_player(origin, actor, role):
    if actor is None or actor.get("rrb_scene_id") != origin["rrb_scene_id"]:
        return
    if role == "INACTIVE_PLAYER" and actor.get("rrb_before_player_role"):
        actor["rrb_scene_role"], actor["rrb_actor_role"] = "ACTOR", actor["rrb_before_player_role"]
        remember_actor_role(origin, actor)
        return
    expected = expected_members(origin)
    expected["ACTOR"] = [identifier for identifier in expected.get("ACTOR", [])
                         if identifier != actor.get("rrb_scene_object_id")]
    origin["rrb_expected_members"] = json.dumps(expected)
    actor["rrb_scene_role"] = role


class RRB_OT_UseCinematicPlayer(bpy.types.Operator):
    bl_idname = "rrb.use_cinematic_player"
    bl_label = "Использовать риг игрока"
    bl_description = "Подключить выбранный риг; его кости, IK, Action и контроллеры сохраняются"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            actor = _use_player(context, scene_origin())
        except Exception as exc:
            context.scene.rrb_cinematic_settings.show_bones = True
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, tr('Игрок: {}. Анимируйте ваш исходный риг', actor.name))
        return {"FINISHED"}


class RRB_OT_UseCinematicCamera(bpy.types.Operator):
    bl_idname = "rrb.use_cinematic_camera"
    bl_label = "Использовать камеру"
    bl_description = "Подключить выбранную камеру к катсцене"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rrb_cinematic_settings
        try:
            if not settings.camera:
                raise ValueError(tr("Выберите камеру в выпадающем списке"))
            origin = scene_origin()
            camera = adopt_camera(origin, settings.camera)
            context.scene.camera = camera
            _prepare_camera_target(settings, context, origin)
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RRB_OT_KeyCameraStyle(bpy.types.Operator):
    bl_idname = "rrb.key_camera_style"
    bl_label = "Ключ вида"
    bl_description = "Записать вид на текущем кадре. При переходе в свободный вид записывается и начальная поза камеры"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rrb_cinematic_settings
        try:
            camera = settings.camera
            if not camera:
                raise ValueError(tr("Выберите камеру"))
            origin = scene_origin()
            cinematic_camera.key_style(origin, camera, entry=_camera_entry(settings, context, origin)
                                       if getattr(camera, cinematic_camera.STYLE_PROPERTY) != "FREE" else None)
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RRB_OT_KeyCameraPose(bpy.types.Operator):
    bl_idname = "rrb.key_camera_pose"
    bl_label = "Ключ позы"
    bl_description = "Свободная камера: ключ положения и поворота. Привязанная: ключ смещения и поворота относительно головы / корня"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            camera = context.scene.rrb_cinematic_settings.camera
            if camera is None:
                raise ValueError(tr("Выберите камеру"))
            cinematic_camera.key_pose(camera)
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RRB_OT_KeyCameraFOV(bpy.types.Operator):
    bl_idname = "rrb.key_camera_fov"
    bl_label = "Ключ угла обзора"
    bl_description = "Записать угол обзора выбранной камеры на текущем кадре; для существующей камеры сохраняется её Action объектива"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            camera = context.scene.rrb_cinematic_settings.camera
            if camera is None:
                raise ValueError(tr("Выберите камеру"))
            cinematic_camera.key_fov(camera)
            cinematic_camera.organize_channels(camera)
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RRB_OT_CinematicFocus(bpy.types.Operator):
    bl_idname = "rrb.cinematic_focus"
    bl_label = "Выбрать для анимации"
    bl_options = {"UNDO"}
    target: localized_enum(items=(
        ("CAMERA", "Ключи камеры", "Выбрать камеру и показать её ключи в таймлайне Blender"),
        ("PROP_POSE", "Двигать в 3D", "Выбрать контроллер текущего участка. G — перемещение, R — поворот, S — размер обычного предмета, I — ключ"),
        ("PROP_BINDING", "Ключи привязки", "Выбрать предмет, чтобы редактировать ключи захвата и отпускания в Dope Sheet"),
    ))

    def execute(self, context):
        global _binding_focus
        settings = context.scene.rrb_cinematic_settings
        try:
            obj = settings.camera if self.target == "CAMERA" else settings.attachment_prop
            if not obj or obj.name not in context.scene.objects:
                raise ValueError(tr("Сначала выберите камеру или предмет катсцены"))
            if self.target == "PROP_POSE":
                _edit_prop_in_viewport(context, obj)
            else:
                _finish_prop_edit(context)
                _focus_object(context, obj)
                if self.target == "PROP_BINDING":
                    _binding_focus = (context.scene, context.view_layer, obj)
                if self.target == "CAMERA":
                    cinematic_camera.organize_channels(obj, prepare=True)
        except (ValueError, RuntimeError, ReferenceError) as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RRB_OT_PropAttachment(bpy.types.Operator):
    bl_idname = "rrb.prop_attachment"
    bl_label = "Привязка предмета"
    bl_description = "Прикрепить / перепривязать / отпустить без скачка. Предыдущие участки таймлайна сохраняются"
    bl_options = {"REGISTER", "UNDO"}
    action: localized_enum(items=[("OPEN", "Настроить", ""), ("ATTACH", "Прикрепить", ""), ("RELEASE", "Отпустить", ""),
                              ("REMOVE", "Удалить привязку", "Удалить всю привязку и её ключи, сохранив текущую позу предмета"),
                              ("KEY", "Записать положение", "Записать позу предмета, включая масштаб обычного предмета")])
    object_name: StringProperty()

    def execute(self, context):
        settings = context.scene.rrb_cinematic_settings
        try:
            prop = context.scene.objects.get(self.object_name) if self.object_name else settings.attachment_prop
            if prop is None or not cinematic_props.prop_object(prop):
                raise ValueError(tr("Выберите подвижный предмет"))
            if self.action == "OPEN":
                entry = cinematic_props.attachment_target(scene_origin(), prop)
                if entry and cinematic_props.TARGET_ID not in prop:
                    prop[cinematic_props.TARGET_ID] = entry["id"]
                if not prop.rrb_prop_bone:
                    prop.rrb_prop_bone = cinematic_props.default_bone(entry)
                _edit_prop_in_viewport(context, prop)
            elif self.action == "ATTACH":
                origin = scene_origin()
                target = cinematic_props.attachment_target(origin, prop)
                has_binding = any(cinematic_props._owned_constraint(c) for c in prop.constraints)
                cinematic_props.attach(origin, prop, target, prop.rrb_prop_bone,
                                       whole_scene=prop.rrb_prop_whole_scene and not has_binding)
                _edit_prop_in_viewport(context, prop)
                self.report({"INFO"}, tr("Предмет прикреплён без изменения его текущего положения"))
            elif self.action == "RELEASE":
                cinematic_props.release(prop)
                _edit_prop_in_viewport(context, prop)
                self.report({"INFO"}, tr("Предмет отпущен; его положение сохранено"))
            elif self.action == "REMOVE":
                _finish_prop_edit(context)
                cinematic_props.remove_binding(prop)
                _edit_prop_in_viewport(context, prop)
                self.report({"INFO"}, tr("Привязка удалена; текущая поза предмета сохранена"))
            else:
                cinematic_props.key_position(prop)
                self.report({"INFO"}, tr("Поза предмета записана на текущем кадре"))
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RRB_OT_CinematicMember(bpy.types.Operator):
    bl_idname = "rrb.cinematic_member"
    bl_label = "Запись катсцены"
    bl_options = {"UNDO"}
    role: StringProperty(options={"SKIP_SAVE"})
    member_id: StringProperty(options={"SKIP_SAVE"})
    action: localized_enum(items=(
        ("SELECT", "Выбрать объект", "Выбрать объект этой записи в Blender"),
        ("FORGET", "Убрать запись", "Убрать запись отсутствующего объекта из текущей катсцены"),
        ("REPLACE", "Назначить камеру", "Назначить камеру из поля «Камера для замены» этой дорожке"),
    ), options={"SKIP_SAVE"})

    def execute(self, context):
        try:
            origin = scene_origin(context.scene)
            if self.action == "FORGET":
                forget_missing_member(origin, self.role, self.member_id)
                self.report({"INFO"}, tr("Запись отсутствующего объекта убрана"))
            elif self.action == "REPLACE":
                settings = context.scene.rrb_cinematic_settings
                if self.role != "CAMERA" or not settings.camera:
                    raise ValueError(tr("Выберите камеру в поле «Камера для замены»"))
                adopt_camera(origin, settings.camera, replace_id=self.member_id)
                _save_ui(origin, context)
            else:
                entry = next((record for record in member_records(origin) if record["role"] == self.role
                              and record["id"] == self.member_id), None)
                if not entry or not entry["object"] or entry["duplicate"]:
                    raise ValueError(tr("Запись не указывает на один доступный объект"))
                _finish_prop_edit(context)
                _focus_object(context, entry["object"])
        except (ValueError, KeyError, TypeError, RuntimeError, ReferenceError) as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RRB_OT_UseLookBone(bpy.types.Operator):
    bl_idname = "rrb.use_look_bone"
    bl_label = "Взять выделенную кость"
    bl_description = "Использовать выбранную в режиме позы кость или IK-контроллер для Shift+ё"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.rrb_cinematic_settings
        obj, bone = context.object, context.active_pose_bone
        entry = _camera_entry(settings, context)
        if not entry or obj not in retarget.rig_dependencies(entry["source"]) or bone is None:
            self.report({"ERROR"}, tr("В режиме позы выделите кость цели камеры или её IK-контроллера"))
            return {"CANCELLED"}
        settings.look_kind, settings.look_control, settings.look_bone = "BONE", obj, bone.name
        return {"FINISHED"}


def configure(state_provider, log):
    global _state_provider, _log
    _state_provider, _log = state_provider, log


@persistent
def _restore_after_load(_unused):
    global _ui_restore_pending, _prop_edit, _binding_focus
    clear_panel_cache()
    _ui_restore_pending = True
    _prop_edit = None
    _binding_focus = None


def restore_ui(context):
    """Restore saved selection only after Blender exits RestrictBlend/load."""
    global _ui_restore_pending
    if not _ui_restore_pending:
        return False
    scene = getattr(context, "scene", None)
    if scene is None:
        return False
    cinematic_navigation.register_shortcut(context)
    bpy.msgbus.clear_by_owner(_selection_owner)
    bpy.msgbus.subscribe_rna(key=(bpy.types.LayerObjects, "active"), owner=_selection_owner,
                             args=(), notify=_selection_changed)
    _ui_restore_pending = False
    try:
        origin = scene_origin(scene)
    except ValueError:
        return False
    try:
        _load_ui(origin, context)
        cinematic_camera.refresh_actor_bindings(origin)
        remember_member_names(origin)
    except Exception as exc:
        if _log:
            _log("WARNING", tr('Не удалось восстановить настройки катсцены: {}', ui_message(exc)))
    return True


def process_queue():
    global _pending
    if _state_provider:
        received = _state_provider().pop_scene_nowait(_pending["scene_id"] if _pending else None)
        if received is not None:
            _pending = received
            return True
    return False


def _collection(origin, role):
    return scene_collection(origin, role)


def _attach_actor(origin, actor, role="ACTOR"):
    if actor.type != "ARMATURE":
        raise ValueError(tr("Выберите Armature, импортированный из Roblox"))
    if actor.get("rrb_scene_id") == origin["rrb_scene_id"] and actor.get("rrb_scene_role") == "INACTIVE_PLAYER":
        actor["rrb_scene_role"], actor["rrb_actor_role"] = "ACTOR", role
        remember_member(origin, actor)
        return
    if actor.get("rrb_scene_id"):
        raise ValueError(tr("Персонаж уже подключён к катсцене"))
    metadata = decode_metadata(actor)
    scale = origin["rrb_stud_scale"]
    if abs(actor.get("rrb_stud_scale", 1.0) - scale) > 1e-8:
        raise ValueError(tr("Масштаб stud рига отличается от масштаба сцены"))
    root = next(p for p in metadata["parts"] if p["id"] == metadata["root_part_id"])
    source_inverse = Matrix(roblox_to_blender_matrix(root["cframe"], scale)).inverted()
    actor_local = origin.matrix_world.inverted() @ actor.matrix_world
    for part in metadata["parts"]:
        part["cframe"] = _components(actor_local @ source_inverse
                                     @ Matrix(roblox_to_blender_matrix(part["cframe"], scale)), scale)
    metadata["coordinate_space"] = "SCENE_LOCAL"
    actor["rrb_metadata_zlib_b64"] = encode_metadata(metadata)
    actor["rrb_actor_role"] = role
    identifier = str(uuid.uuid4())
    _tag(actor, origin["rrb_scene_id"], "ACTOR", identifier)
    actor["rrb_external_member"] = True
    retarget.connect_hierarchy(actor, origin)
    remember_member(origin, actor)
    for collection in list(actor.users_collection):
        for mesh in collection.objects:
            if mesh.type == "MESH" and any(mod.type == "ARMATURE" and mod.object == actor for mod in mesh.modifiers):
                world = mesh.matrix_world.copy()
                _tag(mesh, origin["rrb_scene_id"], "ACTOR_VISUAL", f"{identifier}:{mesh.get('rrb_part_id')}")
                _set_parent(mesh, actor, actor.matrix_world.inverted() @ world)
        # This collection belongs to the user. Keep it outside imported scene
        # ownership so deleting a cinematic cannot delete the chosen player rig.
        for mesh in collection.objects:
            if mesh.get("rrb_scene_id") == origin["rrb_scene_id"]:
                mesh["rrb_external_member"] = True


_EVENT_CHANNELS = (("S", "Сервер", "Одно игровое действие на запуск"),
                   ("V", "Зрители", "Локально для зрителей анимации"),
                   ("C", "Камера", "Локально для зрителей камеры"))


class RRB_OT_TimelineSound(bpy.types.Operator):
    bl_idname = "rrb.timeline_sound"
    bl_label = "Звук на таймлайне"
    bl_description = "Связать кадр или звуковой клип Blender со звуком Roblox"
    bl_options = {"UNDO"}

    command: StringProperty(default="ADD", options={"SKIP_SAVE"})
    key: StringProperty(options={"SKIP_SAVE"})
    title: StringProperty(options={"SKIP_SAVE"})
    asset: StringProperty(options={"SKIP_SAVE"})
    local_file: StringProperty(subtype='FILE_PATH', options={"SKIP_SAVE"})
    frame: IntProperty(options={"SKIP_SAVE"})
    volume: FloatProperty(min=0, max=10, default=1, options={"SKIP_SAVE"})
    offset: FloatProperty(min=0, max=86400, options={"SKIP_SAVE"})
    length: IntProperty(min=0, options={"SKIP_SAVE"})
    channel: localized_enum(items=(("VISUAL", *_EVENT_CHANNELS[1][1:]), ("CAMERA", *_EVENT_CHANNELS[2][1:])),
                            default="VISUAL", options={"SKIP_SAVE"})

    def _row(self, scene, origin):
        rows = [row for row in cinematic_sounds.rows(scene, origin) if row["_key"] == self.key]
        if len(rows) != 1:
            raise ValueError(tr("Клип звука исчез или повторяется."))
        return rows[0]

    def invoke(self, context, event):
        scene = context.scene
        self.frame = scene.frame_current
        if self.command in {"JUMP", "EXAMPLE"}:
            return self.execute(context)
        if self.command == "DELETE":
            return context.window_manager.invoke_confirm(self, event, title=tr("Убрать звук из катсцены?"), translate=False)
        self.title = tr("Звук")
        if self.command == "LINK":
            strip = scene.sequence_editor and scene.sequence_editor.active_strip
            if not strip or strip.type != 'SOUND':
                self.report({'ERROR'}, tr("Выберите свободный звуковой клип в видеоредакторе."))
                return {'CANCELLED'}
            self.key = "s:" + strip.name
            self.volume = strip.volume
        if self.command == "EDIT":
            try:
                row = self._row(scene, scene_origin())
            except ValueError as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}
            self.title, self.frame, self.asset = row["name"], row["frame"], row["asset_id"]
            self.volume, self.channel = row["volume"], row["channel"]
            self.offset, self.length = row["offset"], row.get("length", 0)
        return context.window_manager.invoke_props_dialog(self, title=tr(self._rrb_label), translate=False, width=420)

    def draw(self, context):
        layout = self.layout
        def field(prop, label):
            layout.prop(self, prop, text=tr(label), translate=False)
        field("title", "Название")
        field("asset", "ID звука Roblox")
        field("channel", "Канал")
        field("volume", "Громкость")
        if self.key.startswith("s:"):
            layout.label(text=tr("Время и обрезка — в видеоредакторе Blender."), translate=False)
        else:
            field("frame", "Кадр")
            if self.command == "ADD":
                field("local_file", "Файл для Blender (необязательно)")
            if not self.local_file:
                field("offset", "Начать с (сек.)")
                field("length", "Длина в кадрах (0 до конца)")
        layout.label(text=tr("В Studio передаётся ID. Файл остаётся на компьютере."), translate=False)

    def execute(self, context):
        scene = context.scene
        try:
            origin = scene_origin()
            row = self._row(scene, origin) if self.command in {"EDIT", "JUMP", "DELETE"} else None
            if self.command == "DELETE":
                cinematic_sounds.remove(scene, origin, row)
            elif self.command == "JUMP":
                scene.frame_set(row["frame"])
            elif self.command == "EXAMPLE":
                from .builtin_assets import content_file
                path = content_file("sounds/action_jump.mp3")
                cinematic_sounds.add(scene, origin, tr("Прыжок"), cinematic_sounds.EXAMPLE,
                                     scene.frame_current, .6, path=str(path) if path else "")
                if not path:
                    self.report({'INFO'}, tr("Локальный файл не найден. Звук доступен в Studio."))
            else:
                strip = None
                if self.command == "LINK":
                    strip = scene.sequence_editor and scene.sequence_editor.active_strip
                    if not strip or self.key != "s:" + strip.name:
                        raise ValueError(tr("Выберите свободный звуковой клип в видеоредакторе."))
                cinematic_sounds.add(scene, origin, self.title, self.asset, self.frame, self.volume,
                                     self.channel, self.offset, self.length, self.local_file, strip, row)
        except (KeyError, ValueError, RuntimeError, OSError) as exc:
            self.report({'ERROR'}, ui_message(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def _draw_sounds(layout, scene, origin):
    box = layout.box()
    box.prop(scene, "rrb_sounds_open", text=tr("Звуки таймлайна"), translate=False, emboss=False,
             icon="TRIA_DOWN" if scene.rrb_sounds_open else "TRIA_RIGHT")
    if not scene.rrb_sounds_open:
        return
    try:
        entries = cinematic_sounds.rows(scene, origin)
    except ValueError as exc:
        box.label(text=str(exc), translate=False, icon="ERROR")
        return
    line = box.row(align=True)
    line.operator("rrb.timeline_sound", text=tr("Добавить звук"), translate=False, icon="ADD").command = "ADD"
    line.operator("rrb.timeline_sound", text=tr("Пример · Прыжок"), translate=False).command = "EXAMPLE"
    active = scene.sequence_editor and scene.sequence_editor.active_strip
    if active and active.type == "SOUND" and not active.get("rrb_audio_scene"):
        box.operator("rrb.timeline_sound", text=tr("Привязать выбранный аудиоклип"), translate=False).command = "LINK"
    if len(entries) > 8:
        box.prop(scene, "rrb_sound_page", text=tr("Страница · всего {}", (len(entries)+7)//8), translate=False)
    page = min(scene.rrb_sound_page - 1, max(0, (len(entries) - 1) // 8))
    for item in entries[page*8:page*8+8]:
        row = box.row(align=True)
        row.alert = not item.get("_mute") and not scene.frame_start <= item["frame"] < item["end_frame"]
        scope = tr("Камера") if item["channel"] == "CAMERA" else tr("Зрители")
        icon = "HIDE_ON" if item.get("_mute") else "SOUND" if "_strip" in item else "MARKER"
        for action, label, symbol in (("JUMP", str(item["frame"]), icon),
                                      ("EDIT", item["name"] + " · " + scope, "GREASEPENCIL"),
                                      ("DELETE", "", "X")):
            op = row.operator("rrb.timeline_sound", text=label, icon=symbol, translate=False)
            op.command, op.key = action, item["_key"]
    if entries:
        box.label(text=tr("Клипы — в видеоредакторе. Маркеры — на таймлайне."), translate=False)


class RRB_OT_TimelineEvent(bpy.types.Operator):
    bl_idname = "rrb.timeline_event"
    bl_label = "Событие на таймлайне"
    bl_description = "Поставьте маркер на кадр. После экспорта его имя вызывает привязанный обработчик в игре"
    bl_options = {"UNDO"}

    command: StringProperty(options={"SKIP_SAVE"}, default="ADD")
    marker: StringProperty(options={"SKIP_SAVE"})
    event_name: StringProperty(options={"SKIP_SAVE"})
    frame: IntProperty(options={"SKIP_SAVE"})
    channel: localized_enum(items=_EVENT_CHANNELS, default="S", options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, props):
        return tr({"JUMP": "Перейти к кадру события", "DELETE": "Удалить событие",
                   "EDIT": "Изменить имя, кадр или канал события"}.get(props.command, cls._rrb_description))

    def invoke(self, context, event):
        if self.command == "JUMP":
            return self.execute(context)
        if self.command == "DELETE":
            return context.window_manager.invoke_confirm(self, event, title=tr("Удалить событие"), translate=False)
        self.frame = context.scene.frame_current
        if self.command == "EDIT":
            try:
                m, self.event_name, self.channel, _ = self._find(context.scene, scene_origin())
                self.frame = m.frame
            except ValueError as exc:
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
        return context.window_manager.invoke_props_dialog(self, title=tr(self._rrb_label), translate=False)

    def draw(self, context):
        self.layout.prop(self, "event_name", text=tr("Название"), translate=False)
        self.layout.prop(self, "frame", text=tr("Кадр"), translate=False)
        self.layout.prop(self, "channel", text=tr("Канал"), translate=False)
        self.layout.label(text=tr("Одинаковое имя вызывает один обработчик в разные моменты."), translate=False)

    def _find(self, scene, origin):
        matches = [row for row in cinematic_events.rows(scene, origin) if row[0].name == self.marker]
        if len(matches) != 1:
            raise ValueError(tr("Маркер исчез или повторяется. Проверьте таймлайн."))
        return matches[0]

    def execute(self, context):
        scene = context.scene
        try:
            origin = scene_origin()
            if self.command == "ADD":
                entries = cinematic_events.rows(scene, origin)
                if len(entries) >= cinematic_events.MAX_EVENTS:
                    raise ValueError(tr("В сцене больше {} событий", cinematic_events.MAX_EVENTS))
                serial = 1 + max([origin.get("rrb_event_serial", 0)] + [e[3] for e in entries])
            else:
                marker, _, _, serial = self._find(scene, origin)
                if self.command == "DELETE":
                    scene.timeline_markers.remove(marker)
                    return {"FINISHED"}
                if self.command == "JUMP":
                    scene.frame_set(marker.frame)
                    return {"FINISHED"}
            if not scene.frame_start <= self.frame <= scene.frame_end:
                raise ValueError(tr("Событие {} на кадре {} вне диапазона сцены", self.event_name, self.frame))
            name = cinematic_events.marker_name(origin, self.event_name, self.channel, serial)
            if self.command == "ADD":
                scene.timeline_markers.new(name, frame=self.frame)
                origin["rrb_event_serial"] = serial
            else:
                marker.name = name
                marker.frame = self.frame
        except (ValueError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def _draw_events(layout, scene, origin):
    box = layout.box()
    expanded = scene.rrb_events_open
    box.prop(scene, "rrb_events_open", text=tr("События таймлайна"), translate=False,
             icon="TRIA_DOWN" if expanded else "TRIA_RIGHT", emboss=False)
    if not expanded:
        return
    box.operator("rrb.timeline_event", text=tr("Добавить событие"), translate=False, icon="ADD")
    try:
        rows = cinematic_events.rows(scene, origin)
    except ValueError as exc:
        box.label(text=str(exc), translate=False, icon="ERROR")
        return
    box.label(text=tr("Двигайте маркеры на таймлайне. Сохраните суффикс [RB:…]."), translate=False)
    page = min(scene.rrb_event_page - 1, max(0, (len(rows) - 1) // 8))
    if len(rows) > 8:
        box.prop(scene, "rrb_event_page", text=tr("Страница · всего {}", (len(rows)+7)//8), translate=False)
    for marker, name, channel, serial in rows[page * 8:page * 8 + 8]:
        row = box.row(align=True)
        row.alert = not scene.frame_start <= marker.frame <= scene.frame_end
        channel_text = tr(next(label for key, label, hint in _EVENT_CHANNELS if key == channel))
        for action, caption, icon in (("JUMP", str(marker.frame), "MARKER"),
                                      ("EDIT", f"{name} · {channel_text}", "GREASEPENCIL"),
                                      ("DELETE", "", "X")):
            op = row.operator("rrb.timeline_event", text=caption, translate=False, icon=icon)
            op.command, op.marker = action, marker.name


class RRB_OT_RenameCinematic(bpy.types.Operator):
    bl_idname = "rrb.rename_cinematic"
    bl_label = "Название катсцены"
    bl_description = "То же имя вернётся в Studio при импорте анимации"
    bl_options = {"REGISTER", "UNDO"}
    scene_name: StringProperty(name=tr('Название'))

    def invoke(self, context, event):
        self.scene_name = scene_origin().get("rrb_scene_name", "")
        return context.window_manager.invoke_props_dialog(self, title=tr(self._rrb_label), translate=False)

    def draw(self, context):
        self.layout.prop(self, "scene_name", text=tr("Название"), translate=False)

    def execute(self, context):
        name = self.scene_name.strip()
        if not name or len(name.encode("utf-8")) > 160 or any(ord(char) < 32 for char in name):
            self.report({"ERROR"}, tr("Введите название от 1 до 160 байт без управляющих символов"))
            return {"CANCELLED"}
        origin = scene_origin()
        if any(obj != origin and obj.get("rrb_scene_name", "").casefold() == name.casefold()
               for obj in cinematic_origins(context.scene)):
            self.report({"ERROR"}, tr("Катсцена с таким названием уже существует"))
            return {"CANCELLED"}
        origin["rrb_scene_name"] = name
        scene_collection(origin, "SCENE").name = name
        return {"FINISHED"}


class RRB_OT_ImportCinematic(bpy.types.Operator):
    bl_idname = "rrb.import_cinematic"
    bl_label = "Импортировать сцену из Studio"
    bl_description = "Импортировать персонажей, предметы и защищённое от случайного выбора окружение"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _pending is not None or bool(context.scene.get("rrb_last_cinematic_source"))

    def execute(self, context):
        global _pending
        previous_mode = context.object.mode if context.object else "OBJECT"
        try:
            if previous_mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            payload = _pending if _pending is not None else cached_scene(context.scene)
            try:
                _save_ui(scene_origin(), context)
            except ValueError:
                pass
            if not any((payload["actors"], payload["animated_props"], payload["cameras"], payload["environment"]["nodes"])):
                raise ValueError(tr("Studio прислала пустую сцену. Добавьте риг, предмет, камеру или окружение."))
            origin = import_cinematic_scene(payload, stud_scale=context.scene.rrb_settings.stud_scale, log=_log)
            _load_ui(origin, context)
        except Exception as exc:
            if previous_mode != "OBJECT" and context.object:
                bpy.ops.object.mode_set(mode=previous_mode)
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        _pending = None
        meshes = sum(obj.type == "MESH" and obj.get("rrb_scene_id") == origin["rrb_scene_id"] for obj in context.scene.objects)
        prop_rigs = sum(a["role"] == "ANIMATED_PROP" for a in payload["actors"])
        self.report({"INFO"}, tr('Импорт: персонажи {}, предметы {}, меши {}. Для предмета нажмите «Анимировать».', len(payload['actors']) - prop_rigs, len(payload['animated_props']) + prop_rigs, meshes))
        return {"FINISHED"}


class RRB_OT_AnimateCinematicObject(bpy.types.Operator):
    bl_idname = "rrb.animate_cinematic_object"
    bl_label = "Анимировать"
    bl_description = "Выбрать предмет; для модели с Motor6D открыть кости в Pose Mode, для обычного предмета — его контроллер"
    object_name: StringProperty()

    def execute(self, context):
        obj = context.scene.objects.get(self.object_name)
        if obj is None:
            self.report({"ERROR"}, tr("Объект удалён; импортируйте сцену заново"))
            return {"CANCELLED"}
        try:
            if obj.type != "ARMATURE" and cinematic_props.prop_object(obj):
                context.scene.rrb_cinematic_settings.attachment_prop = obj
                _edit_prop_in_viewport(context, obj)
                return {"FINISHED"}
            _finish_prop_edit(context)
            _focus_object(context, obj)
        except (ValueError, RuntimeError, ReferenceError) as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        if obj.type == "ARMATURE":
            if not obj.data.bones:
                self.report({"ERROR"}, tr("У предмета нет костей; повторите импорт сцены из Studio"))
                return {"CANCELLED"}
            obj.show_in_front = True
            if control_rig.generated(obj) and control_rig.BODY in obj.pose.bones:
                control_rig.select_control(obj, control_rig.BODY)
                return {"FINISHED"}
            for bone in obj.data.bones:
                bone.hide = False
            for collection in obj.data.collections:
                collection.is_visible = True
            bpy.ops.object.mode_set(mode="POSE")
            bone = obj.data.bones.active or next((b for b in obj.data.bones if b.parent), obj.data.bones[0])
            bpy.ops.pose.select_all(action="DESELECT")
            obj.data.bones.active = bone
            pose_bone = obj.pose.bones[bone.name]
            if hasattr(pose_bone, "select"):
                pose_bone.select = True
            else:
                bone.select = True
        return {"FINISHED"}


class RRB_OT_ОтклонитьCinematic(bpy.types.Operator):
    bl_idname = "rrb.discard_cinematic"
    bl_label = "Отклонить сцену"

    def execute(self, context):
        global _pending
        _pending = None
        return {"FINISHED"}


class RRB_OT_CinematicTool(bpy.types.Operator):
    bl_idname = "rrb.cinematic_tool"
    bl_label = "Инструмент катсцены"
    bl_options = {"REGISTER", "UNDO"}

    tool: localized_enum(name=tr('Действие'), items=[(key, label, "") for key, label in (
        ("CREATE","Пустая сцена"), ("ACTIVATE","Открыть сцену"), ("CAMERA","Новая камера"),
        ("FORGET_CAMERAS", "Убрать записи удалённых камер"),
        ("ACTOR","Добавить персонажа"), ("PLAYER","Стандартный риг R6"), ("PROP","Добавить предмет"),
        ("ENVIRONMENT","Добавить окружение"), ("HIDE_ENV","Видимость окружения"),
        ("LOCK_ENV","Выбор окружения"), ("WIRE_ENV","Каркас окружения"),
        ("CONTROLS","Видимость контроллеров"), ("REBASE","Перенести к нулю"), ("VALIDATE","Проверить сцену"))])

    @classmethod
    def description(cls, context, properties):
        return {
            "CAMERA": tr("Создать Blender-камеру с анимируемым углом обзора"),
            "FORGET_CAMERAS": tr("Убрать из списка экспорта записи камер, которых больше нет в катсцене"),
            "PLAYER": tr("Добавить стандартный R6-риг для постановки сцены"),
            "ACTOR": tr("Подключить Roblox-риг; анимировать кости на общем таймлайне"),
            "PROP": tr("Анимировать предмет через его Empty; в Roblox вернётся его движение"),
            "ENVIRONMENT": tr("Статичное окружение для постановки; анимация для него не экспортируется"),
            "REBASE": tr("Перенести сцену к нулю, сохранив локальную анимацию"),
        }.get(properties.tool, tr("Управление текущей катсценой"))

    def execute(self, context):
        try:
            if self.tool == "CREATE":
                fps = context.scene.render.fps / context.scene.render.fps_base
                payload = {"protocol_version": 1, "scene_version": 2, "kind": "cinematic_scene",
                    "coordinate_space": "SCENE_LOCAL", "correlation_id": str(uuid.uuid4()),
                    "scene_id": str(uuid.uuid4()), "name": "CinematicScene", "fps": fps,
                    "frame_start": context.scene.frame_start, "frame_end": context.scene.frame_end,
                    "duration": (context.scene.frame_end-context.scene.frame_start)/fps,
                    "origin": {"id": str(uuid.uuid4()), "name": "SceneOrigin", "cframe": IDENTITY_CFRAME.copy()},
                    "actors": [], "environment": {"nodes": [], "textures": []},
                    "animated_props": [], "cameras": [], "export_camera": False}
                import_cinematic_scene(payload, stud_scale=context.scene.rrb_settings.stud_scale)
                return {"FINISHED"}
            if self.tool == "ACTIVATE":
                selected = context.active_object
                if selected is None or not selected.get("rrb_scene_id"):
                    raise ValueError(tr("Выберите объект нужной катсцены"))
                origin = next(obj for obj in cinematic_origins() if obj["rrb_scene_id"] == selected["rrb_scene_id"])
                _switch_scene(origin, context)
                return {"FINISHED"}
            origin = scene_origin()
            if self.tool == "CAMERA":
                transform = IDENTITY_CFRAME.copy()
                transform[:3] = [0, 5, 12]
                camera = add_camera(origin, transform=transform)
                settings = context.scene.rrb_cinematic_settings
                settings.camera = camera
                _prepare_camera_target(settings, context, origin)
            elif self.tool == "FORGET_CAMERAS":
                removed = forget_missing_cameras(origin)
                self.report({"INFO"}, tr('Убрано записей удалённых камер: {}', removed))
            elif self.tool == "ACTOR":
                actors = [obj for obj in context.selected_objects if obj.type == "ARMATURE"]
                if not actors:
                    raise ValueError(tr("Выберите Armature, импортированный через Rig Bridge"))
                for actor in actors:
                    _attach_actor(origin, actor)
            elif self.tool == "PLAYER":
                actor = import_rig(player_placeholder_payload(), stud_scale=origin["rrb_stud_scale"])
                actor.matrix_world = origin.matrix_world @ actor.matrix_world
                for collection in actor.users_collection:
                    for mesh in collection.objects:
                        if mesh.type == "MESH":
                            mesh.matrix_world = origin.matrix_world @ mesh.matrix_world
                bpy.context.view_layer.update()
                _attach_actor(origin, actor, "PLAYER_PLACEHOLDER")
                context.scene.rrb_cinematic_settings.player_rig = actor
                _use_player(context, origin)
            elif self.tool in {"ENVIRONMENT", "PROP"}:
                selected_set = set(context.selected_objects)
                for obj in list(selected_set):
                    selected_set.update(obj.children_recursive)
                selected = list(selected_set)
                if not selected or any(obj.type not in {"MESH", "EMPTY"} or obj == origin for obj in selected):
                    raise ValueError(tr("Выберите меши или Empty; скелеты добавляйте как персонажей"))
                if any(obj.get("rrb_scene_role") not in {None, "ENVIRONMENT"} for obj in selected):
                    raise ValueError(tr("В выделении есть персонаж, камера или уже подключённый предмет"))
                role = "ENVIRONMENT" if self.tool == "ENVIRONMENT" else "PROP_VISUAL"
                target = _collection(origin, "ENVIRONMENT" if self.tool == "ENVIRONMENT" else "ANIMATED_PROPS")
                parent = origin
                if self.tool == "PROP":
                    parent = bpy.data.objects.new("AnimatedProp", None)
                    target.objects.link(parent)
                    identifier = str(uuid.uuid4())
                    _tag(parent, origin["rrb_scene_id"], "PROP", identifier)
                    local = origin.matrix_world.inverted() @ context.active_object.matrix_world
                    _set_parent(parent, origin, local)
                    bpy.context.view_layer.update()
                    remember_member(origin, parent)
                worlds = {obj: obj.matrix_world.copy() for obj in selected}
                for obj in selected:
                    world = worlds[obj]
                    identifier = str(uuid.uuid4())
                    _tag(obj, origin["rrb_scene_id"], role, identifier)
                    if obj.parent not in selected_set:
                        _set_parent(obj, parent, parent.matrix_world.inverted() @ world)
                    for existing in list(obj.users_collection):
                        existing.objects.unlink(obj)
                    target.objects.link(obj)
                    obj.hide_select = role == "ENVIRONMENT"
            elif self.tool in {"HIDE_ENV", "LOCK_ENV", "WIRE_ENV"}:
                objects = role_objects(origin, "ENVIRONMENT")
                if not objects:
                    raise ValueError(tr("В сцене нет окружения"))
                hidden = not objects[0].hide_get()
                locked = not objects[0].hide_select
                wire = objects[0].display_type != "WIRE"
                for obj in objects:
                    if self.tool == "HIDE_ENV":
                        obj.hide_set(hidden)
                    elif self.tool == "LOCK_ENV":
                        obj.hide_select = locked
                    else:
                        obj.display_type = "WIRE" if wire else "SOLID"
            elif self.tool == "CONTROLS":
                for actor in role_objects(origin, "ACTOR"):
                    if control_rig.generated(actor):
                        group = actor.data.collections_all.get(control_rig.GROUP)
                        if group:
                            group.is_visible = not group.is_visible
                        continue
                    controls = [bone for bone in actor.data.bones if bone.get("rrb_ik_control")]
                    hidden = not controls[0].hide if controls else False
                    for bone in controls:
                        bone.hide = hidden
            elif self.tool == "REBASE":
                rebase_scene(origin)
            elif self.tool == "VALIDATE":
                result = validate_blender_scene(origin)
                result.require_valid()
                self.report({"WARNING"} if result.warnings else {"INFO"},
                            "\n".join(map(ui_message, result.warnings)) if result.warnings else tr("Катсцена прошла проверку"))
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RRB_OT_ExportCinematic(bpy.types.Operator):
    bl_idname = "rrb.export_cinematic"
    bl_label = "Экспортировать анимацию в Studio"
    bl_description = "Экспортировать всех персонажей, движение корней, предметы и камеры на общем таймлайне"

    def execute(self, context):
        try:
            settings = context.scene.rrb_settings
            cinematic = context.scene.rrb_cinematic_settings
            origin = scene_origin(context.scene)
            if cinematic.player_rig:
                _use_player(context, origin)
            if cinematic.camera:
                context.scene.camera = adopt_camera(origin, cinematic.camera)
            selected = context.active_object
            if selected and selected.type == "CAMERA" and not selected.get("rrb_scene_role"):
                cinematic.camera = adopt_camera(origin, selected)
            elif (not cinematic.camera and (not selected or selected.type != "CAMERA")
                    and origin.get("rrb_export_camera", True) and missing_camera_ids(origin)):
                active_camera = context.scene.camera
                if (active_camera and _camera_poll(cinematic, active_camera)
                        and active_camera.data.type == "PERSP"):
                    cinematic.camera = adopt_camera(origin, active_camera)
            payload = export_cinematic_animation(origin, sample_step=settings.sample_step,
                loop=settings.loop_animation, priority=settings.priority, log=_log)
            _state_provider().publish_cinematic(payload)
            _save_ui(origin, context)
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, tr("В Studio выберите «Забрать анимацию» или «Обновить сцену». Событий: {}", len(payload.get("events", ()))))
        return {"FINISHED"}


class RRB_OT_AttachSceneOBJ(bpy.types.Operator, ImportHelper):
    bl_idname = "rrb.attach_scene_obj"
    bl_label = "Загрузить точную геометрию"
    bl_description = "Выберите только .obj или один пакет .rrbscene; материалы и текстуры подключаются автоматически"
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".obj"
    filter_glob: bpy.props.StringProperty(default="*.obj;*.rrbscene;*.zip", options={"HIDDEN"})

    def execute(self, context):
        try:
            with open_geometry(self.filepath) as (obj_path, payload):
                if payload:
                    origin = next((obj for obj in cinematic_origins(context.scene) if obj["rrb_scene_id"] == payload["scene_id"]), None)
                    if origin:
                        _switch_scene(origin, context)
                    else:
                        try:
                            _save_ui(scene_origin(), context)
                        except ValueError:
                            pass
                        origin = import_cinematic_scene(payload, stud_scale=context.scene.rrb_settings.stud_scale, log=_log)
                        _load_ui(origin, context)
                else:
                    try:
                        origin = scene_origin()
                    except ValueError:
                        if bpy.ops.rrb.import_cinematic.poll():
                            result = bpy.ops.rrb.import_cinematic()
                            if result != {"FINISHED"}:
                                return {"CANCELLED"}
                        origin = scene_origin()
                count = replace_scene_geometry(str(obj_path), origin)
                origin["rrb_exact_obj_path"] = self.filepath
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, tr('Точная геометрия подключена: {} частей сцены', count))
        return {"FINISHED"}


class RRB_OT_PackSceneOBJ(bpy.types.Operator, ExportHelper):
    bl_idname = "rrb.pack_scene_obj"
    bl_label = "Сохранить геометрию одним файлом"
    bl_description = "Собрать OBJ, MTL, текстуры и исходные данные сцены в один пакет; Actions Blender сохраняйте в .blend"
    filename_ext = ".rrbscene"
    filter_glob: bpy.props.StringProperty(default="*.rrbscene", options={"HIDDEN"})

    def execute(self, context):
        try:
            origin = scene_origin()
            source = origin.get("rrb_exact_obj_path")
            if not source:
                raise ValueError(tr("Сначала загрузите точный OBJ из Studio"))
            try:
                payload = cached_scene(context.scene, origin["rrb_scene_id"])
                if payload["scene_id"] != origin["rrb_scene_id"]:
                    payload = None
            except ValueError:
                payload = None
            if payload:
                payload["name"] = origin.get("rrb_scene_name") or payload["name"]
            with open_geometry(source) as (obj, packaged):
                pack_geometry(obj, self.filepath, payload or packaged)
        except Exception as exc:
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, tr("Один пакет готов: OBJ, материалы, текстуры и исходная сцена"))
        return {"FINISHED"}


def _draw_member_records(layout, origin, settings):
    try:
        records = list(member_records(origin))
    except (ValueError, TypeError) as exc:
        layout.label(text=ui_message(exc), translate=False, icon="ERROR")
        return
    if not records:
        layout.label(text=tr("В катсцене пока нет записей"), translate=False)
        return
    if any(row["role"] == "CAMERA" and row["object"] is None for row in records):
        layout.prop(settings, "camera", text=tr("Камера для замены"), translate=False)
    for record in records:
        row = layout.row(align=True)
        role, identifier = record["role"], record["id"]
        icon = {"ACTOR": "ARMATURE_DATA", "PROP": "OBJECT_ORIGIN", "CAMERA": "CAMERA_DATA"}[role]
        if record["duplicate"]:
            row.label(text=tr('{} · ID повторяется', record['name']), translate=False, icon="ERROR")
        elif record["object"] is not None:
            row.label(text=record["name"], translate=False, icon=icon)
            op = row.operator("rrb.cinematic_member", text="", translate=False, icon="RESTRICT_SELECT_OFF")
            op.role, op.member_id, op.action = role, identifier, "SELECT"
        else:
            row.label(text=tr('{} · отсутствует', record['name']), translate=False, icon="ERROR")
            if role == "CAMERA":
                op = row.operator("rrb.cinematic_member", text=tr("Заменить"), translate=False)
                op.role, op.member_id, op.action = role, identifier, "REPLACE"
            elif record["actor"] and record["actor"]["target"]:
                op = row.operator("rrb.cinematic_actor_source", text=tr("Восстановить"), translate=False)
                op.actor_id, op.restore_original = identifier, True
            op = row.operator("rrb.cinematic_member", text="", translate=False, icon="X")
            op.role, op.member_id, op.action = role, identifier, "FORGET"


class RRB_PT_Cinematic(bpy.types.Panel):
    bl_label = ""
    bl_idname = "RRB_PT_cinematic"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Roblox"

    @classmethod
    def poll(cls, context):
        return context.scene.rrb_settings.workflow == "CINEMATIC"

    def draw_header(self, context):
        sync_language(context.scene.rrb_settings)
        self.layout.label(text=tr("Катсцена"), translate=False)

    def draw(self, context):
        with panel_snapshot():
            RRB_PT_Cinematic._draw_panel(self, context)

    def _draw_panel(self, context):
        sync_language(context.scene.rrb_settings)
        layout = self.layout
        settings = context.scene.rrb_cinematic_settings
        if cinematic_origins(context.scene):
            row = layout.row(align=True)
            row.scale_y = 1.15
            row.prop(settings, "cinematic", text=tr("Сцена"), translate=False)
            row.operator("rrb.rename_cinematic", text="", translate=False, icon="GREASEPENCIL")
        if _pending:
            box = layout.box()
            box.label(text=_pending["name"], translate=False, icon="IMPORT")
            prop_rigs = sum(a["role"] == "ANIMATED_PROP" for a in _pending["actors"])
            box.label(text=tr('Персонажи {}   ·   Предметы {}', len(_pending['actors']) - prop_rigs, len(_pending['animated_props']) + prop_rigs), translate=False)
            box.label(text=tr('Окружение {}   ·   {} кадр/с', len(_pending['environment']['nodes']), format(_pending['fps'], 'g')), translate=False)
            buttons = box.row(align=True)
            buttons.scale_y = 1.35
            buttons.operator("rrb.import_cinematic", text=tr("Импортировать сцену"), translate=False, icon="IMPORT")
            buttons.operator("rrb.discard_cinematic", text="", translate=False, icon="X")
        origin = None
        try:
            origin = scene_origin()
        except ValueError:
            if _pending is None:
                intro = layout.box()
                intro.label(text=tr("Начните в Roblox Studio"), translate=False, icon="INFO")
                intro.label(text=tr("Создайте катсцену и добавьте риги."), translate=False)
                intro.label(text=tr("Нажмите «Отправить сцену в Blender»."), translate=False)
                if context.scene.get("rrb_last_cinematic_source"):
                    intro.operator("rrb.import_cinematic", text=tr("Восстановить сцену"), translate=False, icon="IMPORT")
        if not origin:
            layout.operator("rrb.attach_scene_obj", text=tr("Открыть пакет сцены"), translate=False, icon="FILE_FOLDER")
            layout.operator("rrb.cinematic_tool", text=tr("Создать пустую сцену"), translate=False, icon="ADD").tool = "CREATE"
            layout.operator("rrb.cinematic_tool", text=tr("Сцена выделенного объекта"), translate=False).tool = "ACTIVATE"
            layout.prop(context.scene.rrb_settings, "stud_scale", text=tr("Масштаб stud"), translate=False)
            return
        primary = layout.column()
        if origin:
            details = primary.box()
            remaining = sum(obj.get("rrb_geometry_source") == "bounds" and obj.get("rrb_scene_id") == origin["rrb_scene_id"]
                            for obj in context.scene.objects)
            if remaining:
                details.label(text=tr('Упрощённых деталей   ·   {}', remaining), translate=False, icon="INFO")
            row = details.row(align=True)
            row.operator("rrb.attach_scene_obj", text=tr("Подключить OBJ / пакет"), translate=False, icon="MESH_DATA")
            row.operator("rrb.enable_material_preview", text="", translate=False, icon="MATERIAL")

            props = role_objects(origin, "PROP") + [obj for obj in role_objects(origin, "ACTOR")
                                                     if obj.get("rrb_actor_role") == "ANIMATED_PROP"]
            if props:
                box = primary.box()
                box.label(text=tr("Подвижные предметы"), translate=False)
                for obj in props:
                    row = box.row(align=True)
                    row.label(text=obj.name, translate=False, icon="ARMATURE_DATA" if obj.type == "ARMATURE" else "OBJECT_ORIGIN")
                    row.operator("rrb.animate_cinematic_object", text=tr("Анимировать"), translate=False).object_name = obj.name
                    op = row.operator("rrb.prop_attachment", text="", translate=False, icon="CONSTRAINT_BONE")
                    op.action, op.object_name = "OPEN", obj.name
                prop = settings.attachment_prop
                if prop in props:
                    binding = box.box()
                    binding.label(text=tr('Привязка: {}', prop.name), translate=False)
                    binding.prop(prop, "rrb_prop_target", text=tr("Целевой участник"), translate=False)
                    target = cinematic_props.attachment_target(origin, prop)
                    available = target and target["source"] and not target["error"]
                    if available:
                        binding.prop_search(prop, "rrb_prop_bone", target["source"].data, "bones", text=tr("Кость / часть тела"), translate=False)
                        if not any(cinematic_props._owned_constraint(c) for c in prop.constraints):
                            binding.prop(prop, "rrb_prop_whole_scene", text=tr("Всю сцену"), translate=False)
                    elif target and target["error"]:
                        binding.label(text=ui_message(target["error"]), translate=False, icon="ERROR")
                    row = binding.row(align=True)
                    attach_button = row.row()
                    attach_button.enabled = bool(available and prop.rrb_prop_bone)
                    attach_button.operator("rrb.prop_attachment", text=tr("Прикрепить / сменить"), translate=False).action = "ATTACH"
                    release_button = row.row()
                    release_button.enabled = round(getattr(prop, cinematic_props.STATE, 0)) == 1
                    release_button.operator("rrb.prop_attachment", text=tr("Отпустить"), translate=False).action = "RELEASE"
                    binding.label(text=cinematic_props.active_label(prop), translate=False)
                    row = binding.row(align=True)
                    row.operator("rrb.prop_attachment", text=tr("Ключ позы"), translate=False, icon="KEY_HLT").action = "KEY"
                    if prop.get("rrb_scene_role") == "PROP":
                        binding.label(text=tr("G — движение · R — поворот · S — размер · I — ключ"), translate=False)
                        binding.prop(settings, "prop_scale", text=tr("Масштаб"), translate=False)
                    else:
                        binding.label(text=tr("G — переместить · R — повернуть · I — ключ"), translate=False)
                    binding.operator("rrb.cinematic_focus", text=tr("Ключи привязки"), translate=False, icon="ACTION").target = "PROP_BINDING"
                    binding.prop(settings, "prop_show_offsets", toggle=True, text=tr("Точные координаты"), translate=False)
                    if settings.prop_show_offsets:
                        binding.prop(settings, "prop_position", text=tr("Смещение (studs)"), translate=False)
                        binding.prop(settings, "prop_rotation", text=tr("Поворот"), translate=False)
                    if settings.prop_error:
                        binding.label(text=settings.prop_error, translate=False, icon="ERROR")
        if origin:
            participants = actor_entries(origin)
            if participants:
                stand_in = player_stand_in(participants)
                actors_box = primary.box()
                actors_box.label(text=tr("Участники катсцены"), translate=False)
                for entry in participants:
                    if stand_in and entry["id"] == stand_in[0]:
                        continue
                    card = actors_box.box()
                    role = tr("Игрок") if entry["role"] == "PLAYER_PLACEHOLDER" or (stand_in and entry["id"] == stand_in[1]) else (
                        tr("Предмет") if entry["role"] == "ANIMATED_PROP" else tr("Персонаж"))
                    rig_type = tr("Меш с костями") if entry["rig_type"] == "Bone" else entry["rig_type"]
                    card.label(text=f"{entry['name']} · {rig_type} · {role}", translate=False)
                    source = entry["source"]
                    if entry["error"]:
                        card.label(text=ui_message(entry["error"].splitlines()[0]), translate=False, icon="ERROR")
                    elif source:
                        card.label(text=tr('{} · {} костей', source.name, len(set(entry['rig']['bone_name_by_part'].values()))), translate=False, icon="CHECKMARK")
                        if entry["ignored"]:
                            card.label(text=tr("Пропущено костей · {}", len(entry["ignored"])), translate=False)
                        estimates = sum(obj.get("rrb_weight_source") == "estimated" for obj in source.children)
                        if estimates:
                            card.label(text=tr("Приблизительные веса · {}", estimates), translate=False, icon="INFO")
                            card.label(text=tr("Проверьте сгибы в режиме позы."), translate=False)
                    row = card.row(align=True)
                    row.enabled = bool(entry["target"])
                    row.operator("rrb.cinematic_actor_source", text=tr("Источник и кости"), translate=False).actor_id = entry["id"]
                    if entry["custom"] or entry["ignored"] or entry["original"] is None:
                        restore = row.operator("rrb.cinematic_actor_source", text=tr("Исходный риг"), translate=False)
                        restore.actor_id, restore.restore_original = entry["id"], True
        header, player_box = layout.panel("RRB_scene_player", default_closed=False)
        header.label(text=tr("Игрок"), translate=False)
        if player_box:
            player_box.prop(settings, "player_rig", text=tr("Риг игрока"), translate=False)
            actor = settings.player_rig
            if actor and (retarget.is_foreign(actor) or not actor.get("rrb_metadata_zlib_b64")):
                player_box.prop(settings, "target_kind", text=tr("Скелет Roblox"), translate=False)
                if settings.target_kind == "TEMPLATE":
                    player_box.prop(settings, "target_rig", text=tr("Целевой Roblox-риг"), translate=False)
                    player_box.label(text=tr("R15 / custom: импортированный Roblox-скелет"), translate=False)
                missing = [item.part_name for item in settings.bones if item.bone not in actor.data.bones]
                if missing:
                    player_box.label(text=tr('Нужно выбрать кости: {}', len(missing)), translate=False)
                player_box.prop(settings, "show_bones", toggle=True, text=tr("Соответствие костей"), translate=False)
                if settings.show_bones or missing:
                    for item in settings.bones:
                        label = {"HumanoidRootPart":tr("Корень"), "Torso":tr("Туловище"), "Head":tr("Голова"),
                                 "Left Arm":tr("Левая рука"), "Right Arm":tr("Правая рука"),
                                 "Left Leg":tr("Левая нога"), "Right Leg":tr("Правая нога")}.get(item.part_name, item.part_name)
                        player_box.prop_search(item, "bone", actor.data, "bones", text=label, translate=False)
                player_box.label(text=tr("IK и контроллеры вашего рига сохраняются."), translate=False)
            if settings.mapping_error:
                for line in settings.mapping_error.splitlines()[:3]:
                    player_box.label(text=line, translate=False)
            player_box.operator("rrb.use_cinematic_player", text=tr("Использовать риг игрока"), translate=False)
            if actor:
                player_box.prop(settings, "player_start", text=tr("Точка старта"), translate=False)
                if settings.player_start and not cinematic_lifecycle.is_actor_member(actor, settings.player_start):
                    player_box.label(text=tr("Старт по выбранной опоре."), translate=False)
                else:
                    player_box.label(text=tr("Старт по корню первого кадра."), translate=False)
        header, camera_box = layout.panel("RRB_scene_camera", default_closed=False)
        header.label(text=tr("Камера"), translate=False)
        if camera_box:
            camera_box.prop(settings, "camera", text=tr("Камера"), translate=False)
            row = camera_box.row(align=True)
            row.operator("rrb.use_cinematic_camera", text=tr("Использовать"), translate=False)
            row.operator("rrb.cinematic_tool", text=tr("Новая камера"), translate=False).tool = "CAMERA"
            if origin and (missing := missing_camera_ids(origin)):
                camera_box.label(text=tr('Камер отсутствует — {}', len(missing)), translate=False, icon="ERROR")
                camera_box.operator("rrb.cinematic_tool", text=tr("Убрать записи удалённых камер"), translate=False).tool = "FORGET_CAMERAS"
            camera = settings.camera
            if origin and camera and camera.get("rrb_scene_id") == origin["rrb_scene_id"]:
                camera_entry = _camera_entry(settings, context, origin)
                camera_actor = camera_entry["source"] if camera_entry else None
                camera_box.prop(settings, "camera_target", text=tr("Цель камеры"), translate=False)
                row = camera_box.row(align=True)
                row.prop(settings, "camera_view", text=tr("Вид"), translate=False)
                row.operator("rrb.key_camera_style", text=tr("Ключ вида"), translate=False)
                camera_box.label(text=tr("Смена вида ставит ключ."), translate=False)
                camera_box.operator("rrb.cinematic_camera_view", icon="VIEW_CAMERA", text=tr("Смотреть через камеру"), translate=False)
                if camera.rrb_cinematic_camera_style == "FIRST_PERSON" and camera_actor:
                    camera_box.prop(settings, "camera_head_part", text=tr("Часть для первого лица"), translate=False)
                    look = camera_box.box()
                    look.label(text=tr("Управление взглядом"), translate=False)
                    look.prop(settings, "look_kind", expand=True, text=tr("Управлять"), translate=False)
                    if settings.look_kind == "BONE":
                        look.prop(settings, "look_control", text=tr("Риг кости"), translate=False)
                        control = settings.look_control or camera_actor
                        look.prop_search(settings, "look_bone", control.data, "bones", text=tr("Кость"), translate=False)
                        look.operator("rrb.use_look_bone", icon="BONE_DATA", text=tr("Взять выделенную кость"), translate=False)
                        look.label(text=tr("Пустой риг кости = цель камеры."), translate=False)
                    else:
                        look.prop(settings, "look_part", text=tr("Часть тела"), translate=False)
                        look.label(text=tr("Поворот через кость / контроллер части тела."), translate=False)
                camera_box.operator("rrb.cinematic_look", text=tr("Управлять взглядом — Shift+ё"), translate=False)
                camera_box.label(text=tr("Shift+ё работает только в виде из камеры."), translate=False)
                camera_box.label(text=tr("ЛКМ / Enter — ключ, Esc — отмена."), translate=False)
                if camera.rrb_cinematic_camera_style in cinematic_camera.OFFSETS:
                    if camera.rrb_cinematic_camera_style == "FOLLOW" and camera_actor:
                        camera_box.prop(settings, "camera_follow_part", text=tr("Часть для привязки"), translate=False)
                    position, rotation = cinematic_camera.OFFSETS[camera.rrb_cinematic_camera_style]
                    camera_box.prop(camera, position, text=tr("Смещение (studs)"), translate=False)
                    camera_box.prop(camera, rotation, text=tr("Поворот"), translate=False)
                    camera_box.label(text=tr("Смещение относительно выбранной части."), translate=False)
                else:
                    camera_box.label(text=tr("Свободная: обычные ключи положения / поворота."), translate=False)
                camera_box.operator("rrb.key_camera_pose", icon="KEY_HLT", text=tr("Ключ позы"), translate=False)
                if "rrb_cinematic_fov" in camera:
                    camera_box.prop(camera, '["rrb_cinematic_fov"]', text=tr("Угол обзора (°)"), translate=False)
                else:
                    camera_box.prop(settings, "camera_fov", text=tr("Угол обзора (°)"), translate=False)
                camera_box.operator("rrb.key_camera_fov", icon="KEY_HLT", text=tr("Ключ угла обзора"), translate=False)
                camera_box.operator("rrb.cinematic_focus", text=tr("Каналы камеры"), translate=False, icon="ACTION").target = "CAMERA"
                if settings.camera_error:
                    camera_box.label(text=settings.camera_error, translate=False, icon="ERROR")
                if camera.rrb_cinematic_camera_style != "FREE" and not camera_entry:
                    camera_box.label(text=tr("Выберите участника для привязанной камеры."), translate=False)
        primary = layout.column()

        if origin:
            _draw_events(primary, context.scene, origin)
            _draw_sounds(primary, context.scene, origin)
            records = primary.box()
            expanded = context.scene.rrb_cinematic_members
            records.prop(context.scene, "rrb_cinematic_members", text=tr("Записи сцены"), translate=False, emboss=False,
                         icon="TRIA_DOWN" if expanded else "TRIA_RIGHT")
            if expanded:
                _draw_member_records(records, origin, settings)
        send = primary.row()
        send.scale_y = 1.35
        send.operator("rrb.export_cinematic", text=tr("Отправить анимацию в Studio"), translate=False, icon="EXPORT")
        primary.operator("rrb.cinematic_tool", text=tr("Показать / скрыть окружение"), translate=False, icon="HIDE_OFF").tool = "HIDE_ENV"
        layout.prop(context.scene, "rrb_cinematic_help", text=tr("? Как сделать катсцену"), translate=False, icon="QUESTION", toggle=True)
        if context.scene.rrb_cinematic_help:
            box = layout.box()
            for text in (
                tr("1. Studio: добавьте предмет и окружение."),
                tr("   Экспортируйте сцену; импортируйте её здесь."),
                tr("2. Игрок нужен? Выберите и подключите ваш риг."),
                tr("   Сторонний IK-риг: проверьте список костей."),
                tr("3. Выберите камеру либо создайте новую."),
                tr("   Вид сразу ставит ключ на текущем кадре."),
                tr("   Смотреть через камеру → Shift+ё: взгляд."),
                tr("   Для привязки выберите участника и часть тела."),
                tr("4. От первого лица: смещение / поворот ниже."),
                tr("   Положение / поворот → Ключ позы."),
                tr("   Угол обзора (°) → Ключ угла обзора."),
                tr("   Анимируйте Empty предмета вместо меша."),
                tr("   Предмет в руке: значок кости → прикрепить."),
                tr("   Другая кость → Прикрепить / сменить."),
                tr("   Клик по предмету → G / R / S → Ключ позы."),
                tr("5. Задайте FPS и начало / конец таймлайна."),
                tr("6. Экспорт здесь → импорт / просмотр в Studio."),
                tr("Окружение возвращаться как анимация не будет."),
            ):
                box.label(text=text, translate=False)
        layout.prop(context.scene, "rrb_cinematic_advanced", text=tr("Дополнительно"), translate=False, icon="PREFERENCES", toggle=True)
        if context.scene.rrb_cinematic_advanced:
            advanced = layout.box()
            if settings.attachment_prop:
                advanced.operator("rrb.prop_attachment", text=tr("Удалить всю привязку предмета"), translate=False, icon="X").action = "REMOVE"
            advanced.prop(context.scene.rrb_settings, "stud_scale", text=tr("Масштаб stud"), translate=False)
            advanced.label(text=tr("Масштаб применяется при импорте новой сцены."), translate=False)
            advanced.prop(context.scene.rrb_settings, "sample_step", text=tr("Шаг кадров"), translate=False)
            if origin and origin.get("rrb_exact_obj_path"):
                advanced.operator("rrb.pack_scene_obj", icon="EXPORT", text=tr("Сохранить геометрию одним файлом"), translate=False)
            advanced.operator("rrb.cinematic_tool", text=tr("Создать пустую сцену"), translate=False).tool = "CREATE"
            advanced.operator("rrb.cinematic_tool", text=tr("Открыть сцену выделенного объекта"), translate=False).tool = "ACTIVATE"
            tools = advanced.column()
            tools.enabled = origin is not None
            if origin:
                tools.prop(origin, '["rrb_export_camera"]', text=tr("Экспортировать камеры"), translate=False)
            if settings.player_rig:
                tools.prop_search(settings, "head_bone", settings.player_rig.data, "bones", text=tr("Голова камеры"), translate=False)
                tools.prop_search(settings, "root_bone", settings.player_rig.data, "bones", text=tr("Корень камеры"), translate=False)
            for tool, label in (
                ("ACTOR", tr("Добавить выделенный Roblox-риг")), ("ENVIRONMENT", tr("Добавить выделенное окружение")),
                ("PROP", tr("Добавить подвижный предмет")), ("LOCK_ENV", tr("Разрешить / запретить выбор окружения")),
                ("WIRE_ENV", tr("Каркас / сплошное окружение")), ("CONTROLS", tr("Показать / скрыть контроллеры")),
                ("REBASE", tr("Перенести сцену к нулю")), ("VALIDATE", tr("Проверить сцену"))):
                tools.operator("rrb.cinematic_tool", text=label, translate=False).tool = tool


CLASSES = (RRB_OT_TimelineEvent, RRB_OT_TimelineSound, RRB_CinematicBoneBinding, RRB_CinematicSettings, RRB_OT_RenameCinematic, RRB_OT_CinematicActorSource,
           RRB_OT_UseCinematicPlayer, RRB_OT_UseCinematicCamera, RRB_OT_KeyCameraStyle,
           RRB_OT_KeyCameraPose, RRB_OT_KeyCameraFOV, RRB_OT_CinematicFocus, RRB_OT_CinematicMember,
           RRB_OT_PropAttachment, RRB_OT_UseLookBone, cinematic_navigation.RRB_OT_CinematicLook,
           cinematic_navigation.RRB_OT_CinematicCameraView,
           RRB_OT_AnimateCinematicObject,
           RRB_OT_ImportCinematic, RRB_OT_ОтклонитьCinematic, RRB_OT_CinematicTool,
           RRB_OT_ExportCinematic, RRB_OT_AttachSceneOBJ, RRB_OT_PackSceneOBJ, RRB_PT_Cinematic)


def register(state_provider, log):
    global _ui_restore_pending
    configure(state_provider, log)
    for cls in CLASSES:
        register_class(cls)
    bpy.types.Scene.rrb_cinematic_settings = PointerProperty(type=RRB_CinematicSettings)
    cinematic_camera.register()
    cinematic_props.register()
    bpy.types.Scene.rrb_cinematic_help = BoolProperty(default=False)
    bpy.types.Scene.rrb_cinematic_advanced = BoolProperty(default=False)
    bpy.types.Scene.rrb_cinematic_members = BoolProperty(default=False)
    bpy.types.Scene.rrb_events_open = BoolProperty(default=False)
    bpy.types.Scene.rrb_sounds_open = BoolProperty(default=False)
    bpy.types.Scene.rrb_sound_page = IntProperty(default=1, min=1, options={"SKIP_SAVE"})
    bpy.types.Scene.rrb_event_page = IntProperty(default=1, min=1, options={"SKIP_SAVE"})
    # addon_utils.enable runs inside RestrictBlend: no active Scene or data.
    # The existing main-thread timer performs scene access once context is ready.
    _ui_restore_pending = True
    bpy.app.handlers.load_post.append(_restore_after_load)


def unregister():
    global _pending, _state_provider, _log, _ui_restore_pending, _prop_edit, _binding_focus
    bpy.msgbus.clear_by_owner(_selection_owner)
    _binding_focus = None
    clear_panel_cache()
    for handler in list(bpy.app.handlers.load_post):
        if handler.__module__ == __name__ and handler.__name__ == "_restore_after_load":
            bpy.app.handlers.load_post.remove(handler)
    cinematic_navigation.unregister()
    cinematic_props.unregister()
    cinematic_camera.unregister()
    for name in ("rrb_cinematic_settings", "rrb_cinematic_help", "rrb_cinematic_advanced", "rrb_cinematic_members",
                 "rrb_events_open", "rrb_event_page", "rrb_sounds_open", "rrb_sound_page"):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
    registration.unregister_classes(CLASSES)
    _pending = _state_provider = _log = None
    _ui_restore_pending = False
    _prop_edit = None
