"""Blender UI and main-thread orchestration."""

from __future__ import annotations

from collections import deque
import threading
import traceback
import textwrap
import sys
from typing import Any

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

from .animation_export import TARGET_PART_PROPERTY, export_active_action, export_retarget_action
from .bridge_server import (
    BridgeState,
    DEFAULT_HOST,
    DEFAULT_PORT,
    Listener,
    start_listener,
)
from .camera_export import export_camera_animation
from .geometry import geometry_source
from .rig_import import decode_metadata, import_rig, repair_legacy_mesh_parents
from .studio_obj_import import replace_proxies_from_studio_obj, draw_obj_options, organized_path
from . import cinematic_ui, control_rig, control_rig_r15
from .cinematic_scene import repair_prop_parents
from . import registration
from .release_info import ADDON_VERSION
from .ui_language import tr, message as ui_message, sync_language, localized_enum, register_class, current_language, RNA_CONTEXT


_LOG_LINES: deque[tuple[str, str]] = deque(maxlen=50)
_LOG_LOCK = threading.Lock()
_STATE: BridgeState | None = None
_LISTENER: Listener | None = None
_TIMER_REGISTERED = False
_PENDING_RIG: dict[str, Any] | None = None
_IMPORT_DIALOG_OPEN = False
_LAST_AUTO_PROMPT_ID: str | None = None
_CONNECTION_ERROR = ""
_REPAIR_MESH_PARENTS = True


def _log(level: str, message: str, correlation_id: str | None = None) -> None:
    message = ui_message(message)
    suffix = f" [{correlation_id}]" if correlation_id else ""
    label = {"INFO":tr("ИНФО"), "WARNING":tr("ВНИМАНИЕ"), "ERROR":tr("ОШИБКА")}.get(level, level)
    line = f"[RobloxRigBridge][{label}] {message}{suffix}"
    print(line)
    with _LOG_LOCK:
        _LOG_LINES.append((current_language(), line))


def _last_logs(count: int = 5) -> list[str]:
    with _LOG_LOCK:
        return [line for lang, line in _LOG_LINES if lang == current_language()][-count:]


def _ensure_state() -> BridgeState:
    global _STATE
    if _STATE is None:
        _STATE = BridgeState(log_callback=_log)
    return _STATE


def _selected_armature(context: bpy.types.Context) -> bpy.types.Object | None:
    obj = context.active_object
    if obj is None or obj.type == "ARMATURE":
        return obj
    parent = obj.parent
    if parent and parent.type == "ARMATURE":
        return parent
    rigs = {modifier.object for modifier in obj.modifiers
            if modifier.type == "ARMATURE" and modifier.object}
    return next(iter(rigs)) if len(rigs) == 1 else None


def _reference_rig(context: bpy.types.Context) -> bpy.types.Object | None:
    rig = _selected_armature(context)
    if rig and rig.get("rrb_rig_id"):
        return rig
    # The camera can be active after a switch from posing to framing.
    # Never guess between several imports.
    match = None
    for obj in context.scene.objects:
        if obj.type == "ARMATURE" and obj.get("rrb_rig_id"):
            if match is not None:
                return None
            match = obj
    return match


def _material_preview(context: bpy.types.Context, *, only_solid: bool = False) -> int:
    if context.screen is None:
        return 0
    areas = [area for area in context.screen.areas if area.type == "VIEW_3D"]
    for area in areas:
        if not only_solid or area.spaces.active.shading.type == "SOLID":
            area.spaces.active.shading.type = "MATERIAL"
    return len(areas)


@persistent
def _on_blend_load(_unused):
    global _REPAIR_MESH_PARENTS
    _REPAIR_MESH_PARENTS = True


def _start(port: int) -> None:
    global _LISTENER, _CONNECTION_ERROR
    if _LISTENER is not None:
        return
    try:
        _LISTENER = start_listener(_ensure_state(), DEFAULT_HOST, int(port))
        if _TIMER_REGISTERED:
            registration.claim(sys.modules[__name__])
        _CONNECTION_ERROR = ""
    except Exception as exc:
        _CONNECTION_ERROR = (current_language(), ui_message(exc), port)
        raise


def _stop() -> None:
    global _LISTENER
    if _LISTENER is not None:
        _LISTENER.stop()
        _log("INFO", tr("Локальный сервер остановлен"))
        _LISTENER = None


def _process_import_queue() -> float | None:
    global _IMPORT_DIALOG_OPEN, _LAST_AUTO_PROMPT_ID, _PENDING_RIG
    global _REPAIR_MESH_PARENTS
    if not _TIMER_REGISTERED:
        return None
    if getattr(bpy.context, "scene", None) is None:
        return 0.2
    if _REPAIR_MESH_PARENTS:
        _REPAIR_MESH_PARENTS = False
        sync_language(bpy.context.scene.rrb_settings)
        repair_prop_parents()
        count = repair_legacy_mesh_parents()
        if count:
            _log("INFO", tr('Меши существующих ригов привязаны к скелетам: {}', count))
    state = _ensure_state()
    redraw = cinematic_ui.restore_ui(bpy.context)
    # Box selection and undo don't always publish bone selection changes.
    control_rig.sync_active_pairs()
    redraw = cinematic_ui.follow_prop_control(bpy.context) or redraw
    if cinematic_ui.process_queue() or redraw:
        manager = getattr(bpy.context, "window_manager", None)
        for window in manager.windows if manager else ():
            for area in window.screen.areas if window.screen else ():
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    if _PENDING_RIG is None:
        _PENDING_RIG = state.pop_rig_nowait()
    pending_id = (
        str(_PENDING_RIG.get("correlation_id"))
        if _PENDING_RIG is not None
        else None
    )
    if (
        _PENDING_RIG is not None
        and not _IMPORT_DIALOG_OPEN
        and pending_id != _LAST_AUTO_PROMPT_ID
    ):
        payload = _PENDING_RIG
        correlation_id = payload.get("correlation_id")
        _LAST_AUTO_PROMPT_ID = pending_id
        try:
            result = bpy.ops.rrb.import_pending_rig("INVOKE_DEFAULT")
            if "RUNNING_MODAL" in result:
                _IMPORT_DIALOG_OPEN = True
            else:
                _log(
                    "WARNING",
                    tr("Риг ожидает подтверждения: нажмите «Импортировать риг»"),
                    correlation_id,
                )
        except Exception as exc:
            _log(
                "WARNING",
                tr('Не удалось открыть окно импорта: {}', ui_message(exc)),
                correlation_id,
            )
    return 0.2


class RRB_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__
    language: EnumProperty(translation_context=RNA_CONTEXT, items=[("RU", "RU", ""), ("EN", "EN", "")], default="EN")


def _preferences():
    entry = bpy.context.preferences.addons.get(__package__)
    return entry.preferences if entry else None


def _get_language(settings):
    prefs = _preferences()
    if prefs is not None:
        return 0 if prefs.language == "RU" else 1
    return settings.get("language", 1)


def _set_language(settings, index):
    prefs = _preferences()
    if prefs is not None:
        prefs.language = "RU" if index == 0 else "EN"
    settings["language"] = index


def _language_changed(settings, context):
    sync_language(settings)
    # Discard transient warnings formatted before the language change.
    scene = getattr(context, "scene", None)
    controls = getattr(scene, "rrb_cinematic_settings", None)
    if controls is not None:
        controls.camera_error = controls.prop_error = controls.mapping_error = ""
    cinematic_ui.clear_panel_cache()


class RRB_Settings(bpy.types.PropertyGroup):
    language: EnumProperty(
        name="RU / EN", translation_context=RNA_CONTEXT, items=[("RU", "RU", ""), ("EN", "EN", "")],
        get=_get_language, set=_set_language,
        default="EN", options=set(), update=_language_changed,
    )
    workflow: localized_enum(
        name=tr('Режим'), items=[("CINEMATIC", "Катсцена", "Риги, окружение и камера на общей шкале времени"),
                            ("LEGACY", "Риг и камера", "Отдельные анимации рига и камеры")],
        default="CINEMATIC",
    )
    port: IntProperty(
        name=tr('Порт'),
        description=tr('Локальный порт для связи с Roblox Studio'),
        default=DEFAULT_PORT,
        min=1024,
        max=65535,
    )
    stud_scale: FloatProperty(
        name=tr('Масштаб stud'),
        description=tr('Единиц Blender на один stud Roblox'),
        default=1.0,
        min=0.0001,
        max=1000.0,
        precision=4,
    )
    move_to_origin_default: BoolProperty(
        name=tr('Перенести риг к нулю'),
        description=(
            tr('Убрать мировое смещение Roblox, сохранив поворот и взаимное расположение частей')
        ),
        default=True,
    )
    sample_step: IntProperty(
        name=tr('Шаг кадров'),
        description=tr('Сохранять один ключ на каждые N кадров Blender'),
        default=1,
        min=1,
        max=120,
    )
    loop_animation: BoolProperty(
        name=tr('Повтор'),
        description=tr('Повторять созданную анимацию'),
        default=False,
    )
    priority: localized_enum(
        name=tr('Приоритет'),
        items=[
            ("Core", "Базовый", ""),
            ("Idle", "Ожидание", ""),
            ("Movement", "Движение", ""),
            ("Action", "Действие", ""),
            ("Action2", "Действие 2", ""),
            ("Action3", "Действие 3", ""),
            ("Action4", "Действие 4", ""),
        ],
        default="Core",
    )
    camera_mode: localized_enum(
        name=tr('Пространство камеры'),
        description=tr('Система координат экспортируемой камеры'),
        items=[
            (
                "WORLD",
                "Мировое",
                "Камера в мировых координатах",
            ),
            (
                "TARGET",
                "Относительно рига",
                "Камера относительно корня выбранного рига",
            ),
            (
                "FIRST_PERSON",
                "От первого лица",
                "Камера относительно анимированной головы",
            ),
        ],
        default="TARGET",
    )
    camera_sample_step: IntProperty(
        name=tr('Шаг кадров камеры'),
        description=tr('Сохранять один ключ камеры на каждые N кадров'),
        default=1,
        min=1,
        max=120,
    )
    camera_loop: BoolProperty(
        name=tr('Повтор камеры'),
        description=tr('Повторять движение камеры в Roblox'),
        default=False,
    )


class RRB_OT_StartServer(bpy.types.Operator):
    bl_idname = "rrb.start_server"
    bl_label = "Подключить"
    bl_description = "Запустить локальное соединение с Roblox Studio"

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            _start(context.scene.rrb_settings.port)
        except Exception as exc:
            _log("ERROR", tr('Не удалось запустить сервер: {}', ui_message(exc)))
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, tr('Сервер слушает {}:{}', DEFAULT_HOST, _LISTENER.port))
        return {"FINISHED"}


class RRB_OT_StopServer(bpy.types.Operator):
    bl_idname = "rrb.stop_server"
    bl_label = "Отключить"

    def execute(self, context: bpy.types.Context) -> set[str]:
        _stop()
        return {"FINISHED"}


class RRB_OT_ImportPendingRig(bpy.types.Operator):
    bl_idname = "rrb.import_pending_rig"
    bl_label = "Импортировать риг"
    bl_description = "Проверить и импортировать риг из Roblox Studio"

    move_to_origin: BoolProperty(
        name=tr('Перенести риг к нулю'),
        description=(
            tr('Разместить Armature в точке 0, 0, 0, сохранив поворот и взаимное расположение частей')
        ),
        default=True,
    )

    @classmethod
    def poll(cls, _context: bpy.types.Context) -> bool:
        return _PENDING_RIG is not None

    def invoke(
        self, context: bpy.types.Context, _event: bpy.types.Event
    ) -> set[str]:
        self.move_to_origin = context.scene.rrb_settings.move_to_origin_default
        return context.window_manager.invoke_props_dialog(self, width=430, title=tr(self._rrb_label), translate=False)

    def draw(self, _context: bpy.types.Context) -> None:
        layout = self.layout
        payload = _PENDING_RIG
        if payload is None:
            layout.label(text=tr("Нет рига для импорта"), translate=False)
            return
        box = layout.box()
        box.label(text=payload.get("name", tr("Без имени")), translate=False)
        parts = payload["parts"]
        bones = sum(part["class_name"] == "Bone" for part in parts)
        box.label(text=tr('Деталей {}   ·   Motor6D {}   ·   Костей {}', len(parts) - bones, len(payload['motors']) - bones, bones), translate=False)
        proxies = sum(geometry_source(part) == "bounds" and "geometry_ref" not in part for part in parts)
        if proxies:
            box.label(text=tr('Упрощённых деталей {}. Подключите OBJ после импорта.', proxies), translate=False)

        layout.prop(self, "move_to_origin", text=tr("Перенести риг к нулю"), translate=False)
        if self.move_to_origin:
            layout.label(text=tr("Риг будет расположен в точке 0, 0, 0"), translate=False)
        else:
            layout.label(text=tr("Сохранятся исходные мировые координаты Roblox"), translate=False)

    def execute(self, context: bpy.types.Context) -> set[str]:
        global _IMPORT_DIALOG_OPEN, _PENDING_RIG
        payload = _PENDING_RIG
        if payload is None:
            self.report({"WARNING"}, tr("Нет рига для импорта"))
            return {"CANCELLED"}
        correlation_id = payload.get("correlation_id")
        try:
            import_rig(
                payload,
                stud_scale=context.scene.rrb_settings.stud_scale,
                move_to_origin=self.move_to_origin,
                log=_log,
            )
        except Exception as exc:
            _IMPORT_DIALOG_OPEN = False
            _log("ERROR", tr('Ошибка импорта рига: {}', ui_message(exc)), correlation_id)
            traceback.print_exc()
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        _PENDING_RIG = None
        _IMPORT_DIALOG_OPEN = False
        if payload.get("textures") or any(part.get("decals") for part in payload["parts"]):
            _material_preview(context, only_solid=True)
        self.report({"INFO"}, tr('Импортирован {}', payload.get('name', 'rig')))
        return {"FINISHED"}

    def cancel(self, _context: bpy.types.Context) -> None:
        global _IMPORT_DIALOG_OPEN
        _IMPORT_DIALOG_OPEN = False
        _log("INFO", tr("Импорт отменён; риг остаётся в очереди"))


class RRB_OT_ОтклонитьPendingRig(bpy.types.Operator):
    bl_idname = "rrb.discard_pending_rig"
    bl_label = "Отклонить риг"
    bl_description = "Удалить полученный риг из очереди импорта"

    @classmethod
    def poll(cls, _context: bpy.types.Context) -> bool:
        return _PENDING_RIG is not None

    def execute(self, _context: bpy.types.Context) -> set[str]:
        global _IMPORT_DIALOG_OPEN, _PENDING_RIG
        name = _PENDING_RIG.get("name", "rig") if _PENDING_RIG else "rig"
        _PENDING_RIG = None
        _IMPORT_DIALOG_OPEN = False
        _log("INFO", tr('Отклонён риг {}', repr(name)))
        return {"FINISHED"}


class RRB_OT_EnableMaterialPreview(bpy.types.Operator):
    bl_idname = "rrb.enable_material_preview"
    bl_label = "Показать материалы Roblox"
    bl_description = (
        "Включить просмотр материалов и текстур Roblox в 3D-окнах"
    )

    def execute(self, context: bpy.types.Context) -> set[str]:
        if not _material_preview(context):
            self.report({"WARNING"}, tr("Нет открытого 3D-окна"))
            return {"CANCELLED"}
        self.report({"INFO"}, tr("Просмотр материалов включён"))
        return {"FINISHED"}


class RRB_OT_AttachStudioOBJ(bpy.types.Operator, ImportHelper):
    bl_idname = "rrb.attach_studio_obj"
    bl_label = "Подключить точный OBJ из Studio"
    bl_description = (
        "Заменить упрощённую геометрию точным OBJ из Studio, "
        "сохранив привязки костей Motor6D"
    )
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".obj"
    filter_glob: bpy.props.StringProperty(
        default="*.obj",
        options={"HIDDEN"},
    )
    geometry_only: BoolProperty(default=False)
    organize_files: BoolProperty(default=False, options={"SKIP_SAVE"})

    def draw(self, context):
        draw_obj_options(self)

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return _reference_rig(context) is not None

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            rig = _reference_rig(context)
            count = replace_proxies_from_studio_obj(rig, self.filepath, log=_log, geometry_only=self.geometry_only)
            rig["rrb_exact_obj_filepath"] = organized_path(self)
        except Exception as exc:
            _log("ERROR", tr('Ошибка подключения OBJ: {}', ui_message(exc)))
            traceback.print_exc()
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, tr('Точная геометрия подключена: {} частей', count))
        return {"FINISHED"}


class RRB_OT_PrepareAnimation(bpy.types.Operator):
    bl_idname = "rrb.prepare_animation"
    bl_label = "Экспортировать анимацию рига"
    bl_description = "Сохранить анимацию активного рига для импорта в Studio"

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return _selected_armature(context) is not None

    def execute(self, context: bpy.types.Context) -> set[str]:
        settings = context.scene.rrb_settings
        armature = _selected_armature(context)
        native = bool(armature.get("rrb_metadata_zlib_b64"))
        options = {"sample_step": settings.sample_step, "loop": settings.loop_animation,
                   "priority": settings.priority}
        try:
            payload = (export_active_action(armature, log=_log, **options) if native
                       else export_retarget_action(armature, **options))
            _ensure_state().publish_animation(payload)
        except Exception as exc:
            _log("ERROR", tr('Ошибка экспорта анимации: {}', ui_message(exc)))
            traceback.print_exc()
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report(
            {"INFO"},
            tr('{} ключей готово. ', len(payload['keyframes']))
            + (tr("Заберите анимацию в Studio") if native else tr("Выберите целевую Model в Studio и заберите анимацию")),
        )
        return {"FINISHED"}


def _bone_target_changed(operator, context):
    armature = _selected_armature(context)
    bone = armature.data.bones.get(operator.source_bone) if armature else None
    operator.target_part = str(bone.get(TARGET_PART_PROPERTY, "")) if bone else ""


class RRB_OT_BoneTarget(bpy.types.Operator):
    bl_idname = "rrb.bone_target"
    bl_label = "Сопоставление костей"
    bl_description = "Указать имя части Roblox для кости с нестандартным названием"
    bl_options = {"UNDO"}

    source_bone: StringProperty(name=tr('Кость Blender'), update=_bone_target_changed)
    target_part: StringProperty(name=tr('Часть Studio'))

    @classmethod
    def poll(cls, context):
        armature = _selected_armature(context)
        return armature is not None and not armature.get("rrb_metadata_zlib_b64")

    def invoke(self, context, _event):
        armature = _selected_armature(context)
        bone = armature.data.bones.active
        if bone:
            self.source_bone = bone.name
        return context.window_manager.invoke_props_dialog(self, title=tr(self._rrb_label), translate=False)

    def draw(self, context):
        self.layout.prop_search(self, "source_bone", _selected_armature(context).data, "bones", text=tr("Кость Blender"), translate=False)
        self.layout.prop(self, "target_part", text=tr("Часть Studio"), translate=False)
        self.layout.label(text=tr("Пустое имя включает автоматический подбор"), translate=False)

    def execute(self, context):
        armature = _selected_armature(context)
        bone = armature.data.bones.get(self.source_bone)
        if bone is None:
            self.report({"ERROR"}, tr("Выберите кость Blender"))
            return {"CANCELLED"}
        target = self.target_part.strip()
        if target:
            bone[TARGET_PART_PROPERTY] = target
        elif TARGET_PART_PROPERTY in bone:
            del bone[TARGET_PART_PROPERTY]
        return {"FINISHED"}


class RRB_OT_PrepareCamera(bpy.types.Operator):
    bl_idname = "rrb.prepare_camera"
    bl_label = "Экспортировать камеру"
    bl_description = (
        "Сохранить движение активной камеры для импорта в Studio"
    )

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return bool(context.scene and context.scene.camera)

    def execute(self, context: bpy.types.Context) -> set[str]:
        settings = context.scene.rrb_settings
        reference = None
        if settings.camera_mode != "WORLD":
            reference = _reference_rig(context)
            if reference is None:
                self.report({"ERROR"}, tr("Сначала выберите опорный Roblox-риг"))
                return {"CANCELLED"}
        try:
            payload = export_camera_animation(
                context.scene.camera,
                mode=settings.camera_mode,
                armature_object=reference,
                stud_scale=settings.stud_scale,
                sample_step=settings.camera_sample_step,
                loop=settings.camera_loop,
                log=_log,
            )
            _ensure_state().publish_camera_animation(payload)
        except Exception as exc:
            _log("ERROR", tr('Ошибка экспорта камеры: {}', ui_message(exc)))
            traceback.print_exc()
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        self.report(
            {"INFO"},
            tr('{} ключей камеры готово для Studio', len(payload['keyframes'])),
        )
        return {"FINISHED"}


class RRB_OT_ValidateActiveRig(bpy.types.Operator):
    bl_idname = "rrb.validate_active_rig"
    bl_label = "Проверить выбранный риг"
    bl_description = "Проверить данные Roblox и обязательные кости"

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return _selected_armature(context) is not None

    def execute(self, context: bpy.types.Context) -> set[str]:
        armature = _selected_armature(context)
        if not armature.get("rrb_metadata_zlib_b64"):
            self.report({"INFO"}, tr("Сторонний риг. Соответствие костей будет проверено на выбранной Model в Studio"))
            return {"FINISHED"}
        try:
            metadata = decode_metadata(armature)
            bone_names = metadata.get("bone_name_by_part", {})
            missing = [
                name
                for name in bone_names.values()
                if armature.pose.bones.get(name) is None
            ]
            if missing:
                raise ValueError(
                    tr("Не найдены обязательные кости: ") + ", ".join(missing[:10])
                )
        except Exception as exc:
            _log("ERROR", tr('Риг не прошёл проверку: {}', ui_message(exc)))
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        bones = sum(p["class_name"] == "Bone" for p in metadata["parts"])
        message = tr('Деталей {}   ·   Motor6D {}   ·   Костей {}', len(metadata["parts"]) - bones,
                     len(metadata["motors"]) - bones, bones)
        _log("INFO", message)
        self.report({"INFO"}, message)
        return {"FINISHED"}


def draw_connected(layout):
    if _LISTENER is not None:
        status = layout.row(align=True)
        status.label(text=tr('Порт {}   ·   v{}', _LISTENER.port, ADDON_VERSION), translate=False)
        status.operator("rrb.stop_server", text=tr("Отключить"), translate=False)


class RRB_PT_MainPanel(bpy.types.Panel):
    bl_label = "Roblox Rig Bridge"
    bl_idname = "RRB_PT_main_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Roblox"

    def draw(self, context: bpy.types.Context) -> None:
        layout = self.layout
        settings = context.scene.rrb_settings
        sync_language(settings)
        cinematic = settings.workflow == "CINEMATIC"
        if not cinematic:
            language = layout.row(align=True)
            language.label(text=tr("Язык"), translate=False)
            language.prop(settings, "language", expand=True, text="", translate=False)
        modes = layout.row(align=True)
        modes.scale_y = 1.25
        modes.prop(settings, "workflow", expand=True, text=tr("Режим"), translate=False)
        if cinematic:
            modes.prop(settings, "language", text="", translate=False)
            if _LISTENER is not None and context.scene.get("rrb_active_cinematic"):
                return
        server = layout.box()
        if _LISTENER is None:
            status = server.row(align=True)
            status.label(text=tr('Нет связи   ·   {}', ADDON_VERSION), translate=False)
            status.prop(settings, "port", text=tr("Порт"), translate=False)
            server.operator("rrb.start_server", text=tr("Подключить Studio"), translate=False)
            if _CONNECTION_ERROR:
                lang, reason, port = _CONNECTION_ERROR
                if lang != current_language():
                    reason = tr("Не удалось подключиться к порту {}. Проверьте другие копии Rig Bridge.", port)
                for line in textwrap.wrap(reason, width=34):
                    server.label(text=line, translate=False)
        else:
            draw_connected(server)
        if settings.workflow == "CINEMATIC":
            return
        armature = _selected_armature(context)
        control_rig.draw(layout, armature)

        if _PENDING_RIG is not None:
            pending = layout.box()
            pending.label(text=tr('Из Studio   ·   {}', _PENDING_RIG.get('name') or tr('Без имени')), translate=False)
            row = pending.row(align=True)
            row.scale_y = 1.2
            row.operator("rrb.import_pending_rig", text=tr("Импортировать"), translate=False)
            row.operator("rrb.discard_pending_rig", text=tr("Отклонить"), translate=False)
        elif armature:
            layout.label(text=tr('Риг   ·   {}', armature.name), translate=False)
        else:
            layout.label(text=tr("В Studio нажмите «Отправить риг»."), translate=False)

        header, body = layout.panel("RRB_rig_import", default_closed=False)
        header.label(text=tr("Геометрия из Studio"), translate=False)
        if body:
            body.prop(settings, "stud_scale", text=tr("Масштаб stud"), translate=False)
            body.prop(settings, "move_to_origin_default", text=tr("Перенести риг к нулю"), translate=False)
            if armature:
                proxies = sum(obj.get("rrb_geometry_source") == "bounds" for obj in armature.children)
                estimates = sum(obj.get("rrb_weight_source") == "estimated" for obj in armature.children)
                if estimates:
                    body.label(text=tr("Приблизительные веса · {}", estimates), translate=False)
                    body.label(text=tr("Проверьте сгибы в режиме позы."), translate=False)
                if proxies:
                    body.label(text=tr('Упрощённых деталей   ·   {}', proxies), translate=False)
            body.operator("rrb.attach_studio_obj", text=tr("Подключить OBJ из Studio"), translate=False)
            body.operator("rrb.enable_material_preview", text=tr("Показать материалы"), translate=False)

        scene = context.scene
        header, body = layout.panel("RRB_rig_time", default_closed=False)
        header.label(text=tr("Таймлайн Blender"), translate=False)
        if body:
            limits = body.row(align=True)
            limits.prop(scene, "frame_preview_start" if scene.use_preview_range else "frame_start", text=tr("Начало"), translate=False)
            limits.prop(scene, "frame_preview_end" if scene.use_preview_range else "frame_end", text=tr("Конец"), translate=False)
            body.prop(scene, "frame_current", text=tr("Кадр"), translate=False)
            transport = body.row(align=True)
            transport.operator("screen.frame_jump", text="|‹", translate=False).end = False
            playing = context.screen is not None and context.screen.is_animation_playing
            transport.operator("screen.animation_play", text=tr("Пауза") if playing else tr("Пуск"), translate=False)
            transport.operator("screen.frame_jump", text="›|", translate=False).end = True

        header, body = layout.panel("RRB_rig_export", default_closed=False)
        header.label(text=tr("Анимация рига"), translate=False)
        if body:
            body.prop(settings, "sample_step", text=tr("Шаг кадров"), translate=False)
            body.prop(settings, "loop_animation", text=tr("Повтор"), translate=False)
            body.prop(settings, "priority", text=tr("Приоритет"), translate=False)
            if armature and not armature.get("rrb_metadata_zlib_b64"):
                body.operator("rrb.bone_target", text=tr("Сопоставление костей"), translate=False)
            else:
                body.operator("rrb.validate_active_rig", text=tr("Проверить выбранный риг"), translate=False)
            send = body.row()
            send.scale_y = 1.35
            send.operator("rrb.prepare_animation", text=tr("Отправить анимацию в Studio"), translate=False)

        header, body = layout.panel("RRB_camera_export", default_closed=True)
        header.label(text=tr("Камера"), translate=False)
        if body:
            body.prop(settings, "camera_mode", text=tr("Пространство камеры"), translate=False)
            body.prop(settings, "camera_sample_step", text=tr("Шаг кадров камеры"), translate=False)
            body.prop(settings, "camera_loop", text=tr("Повтор камеры"), translate=False)
            if settings.camera_mode != "WORLD":
                body.label(text=tr("Выберите опорный риг."), translate=False)
            body.operator("rrb.prepare_camera", text=tr("Отправить камеру в Studio"), translate=False)

        logs = _last_logs(4)
        if logs:
            header, body = layout.panel("RRB_log", default_closed=True)
            header.label(text=tr("Журнал"), translate=False)
            if body:
                for line in reversed(logs):
                    for chunk in textwrap.wrap(line.removeprefix("[RobloxRigBridge]"), width=36)[:4]:
                        body.label(text=chunk, translate=False)



_CLASSES = (
    RRB_Preferences,
    RRB_Settings,
    RRB_OT_StartServer,
    RRB_OT_StopServer,
    RRB_OT_ImportPendingRig,
    RRB_OT_ОтклонитьPendingRig,
    RRB_OT_EnableMaterialPreview,
    RRB_OT_AttachStudioOBJ,
    RRB_OT_PrepareAnimation,
    RRB_OT_BoneTarget,
    RRB_OT_PrepareCamera,
    RRB_OT_ValidateActiveRig,
    *control_rig.CLASSES,
    *control_rig_r15.CLASSES,
    RRB_PT_MainPanel,
)


def register() -> None:
    global _TIMER_REGISTERED, _REPAIR_MESH_PARENTS
    module = sys.modules[__name__]
    if registration.complete(module):
        return
    registration.dispose(module)
    registration.claim(module)
    try:
        register_class(RRB_Preferences)
        prefs = _preferences()
        if prefs is not None:
            sync_language(prefs)
        for cls in _CLASSES[1:]:
            register_class(cls)
        bpy.types.Scene.rrb_settings = bpy.props.PointerProperty(type=RRB_Settings)
        cinematic_ui.register(_ensure_state, _log)
        _ensure_state()
        _TIMER_REGISTERED = True
        _REPAIR_MESH_PARENTS = True
        bpy.app.handlers.load_post.append(_on_blend_load)
        bpy.app.timers.register(_process_import_queue, first_interval=0.2, persistent=True)
        try:
            _start(DEFAULT_PORT)
        except Exception as exc:
            _log("ERROR", tr("Автоподключение не удалось. Нажмите «Подключить Studio». {}", ui_message(exc)))
        registration.claim(module)
    except Exception:
        unregister()
        raise


def unregister() -> None:
    global _IMPORT_DIALOG_OPEN, _LAST_AUTO_PROMPT_ID, _PENDING_RIG
    global _TIMER_REGISTERED, _STATE
    module = sys.modules[__name__]
    if registration.owned_elsewhere(module):
        return
    _TIMER_REGISTERED = False
    if bpy.app.timers.is_registered(_process_import_queue):
        bpy.app.timers.unregister(_process_import_queue)
    if _on_blend_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_blend_load)
    _stop()
    cinematic_ui.unregister()
    if hasattr(bpy.types.Scene, "rrb_settings"):
        del bpy.types.Scene.rrb_settings
    registration.unregister_classes(_CLASSES)
    _STATE = None
    with _LOG_LOCK:
        _LOG_LINES.clear()
    _PENDING_RIG = None
    _IMPORT_DIALOG_OPEN = False
    _LAST_AUTO_PROMPT_ID = None
    registration.release(module)
