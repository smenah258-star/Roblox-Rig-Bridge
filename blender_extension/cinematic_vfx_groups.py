"""Group cues live on the Timeline. Studio plays ordinary per-effect tracks."""

from bisect import bisect_right
import uuid

import bpy
from bpy.props import StringProperty

from . import cinematic_events
from .cinematic_protocol import MAX_BURSTS, MAX_BURST_SIZE
from .ui_language import tr


def members(scene, obj):
    key = obj.get("rrb_vfx_group")
    if not key:
        return []
    return [item for item in scene.objects if item.get("rrb_scene_role") == "VFX"
            and item.get("rrb_scene_id") == obj["rrb_scene_id"] and item.get("rrb_vfx_group") == key]


def tag(obj):
    key = obj["rrb_scene_id"] + "/" + obj["rrb_vfx_group"]
    return " [VG:" + uuid.uuid5(uuid.NAMESPACE_URL, key).hex[:14] + "]"


def markers(scene, obj, index=None):
    if not obj.get("rrb_vfx_group"):
        return {}
    suffix = tag(obj)
    result = {}
    for marker in scene.timeline_markers if index is None else index.get(suffix, ()):
        if not marker.camera and suffix in marker.name:
            if marker.frame in result:
                raise ValueError(tr("Два запуска группы на кадре {}. Разнесите маркеры.", marker.frame))
            result[marker.frame] = marker
    return result


def _marker_name(obj):
    suffix = tag(obj)
    name = obj["rrb_vfx_group_name"].encode("utf-8")[:58-len(suffix)].decode("utf-8", "ignore")
    return name + suffix


def _create(scene, obj, frame):
    return scene.timeline_markers.new(_marker_name(obj), frame=frame)


def configure(obj, group, ratio=1.):
    obj["rrb_vfx_group"] = group["id"]
    obj["rrb_vfx_group_name"] = group["name"]
    obj["rrb_vfx_include"] = group.get("include", True)
    for field, default, low, high in (("delay", 0, 0, 10000), ("duration", 3, 1, 10000),
                                      ("count", obj.get("rrb_vfx_count", 10), 1, MAX_BURST_SIZE)):
        value = group.get(field, default)
        key = "rrb_vfx_group_" + field
        obj[key] = min(high, max(low, round(value * (1 if field == "count" else ratio))))
        obj.id_properties_ui(key).update(min=low, max=high, soft_max=100)


def restore(scene, obj, group, remap, created, ratio=1.):
    configure(obj, group, ratio)
    if markers(scene, obj):
        return
    for frame in group.get("frames", ()):
        created.append(_create(scene, obj, remap(frame)))
    markers(scene, obj)


def starts(obj, frames):
    if not obj.get("rrb_vfx_include", False):
        return []
    delay = obj["rrb_vfx_group_delay"]
    return [f + delay for f in frames]


def pulse(obj, times, frame):
    i = bisect_right(times, frame) - 1
    return i >= 0 and frame < times[i] + obj["rrb_vfx_group_duration"]


def plan(scene, effects):
    """Keep a single marker editable, with optional stagger and independent keys."""
    schedules, groups = {}, {}
    for obj in effects:
        key = obj.get("rrb_vfx_group")
        if not key:
            continue
        if key not in groups:
            groups[key] = sorted(markers(scene, obj))
        frames = groups[key]
        times = starts(obj, frames)
        if (len(frames) > MAX_BURSTS or (frames and (frames[0] < scene.frame_start or frames[-1] > scene.frame_end))
                or (times and times[-1] > scene.frame_end)):
            raise ValueError(tr("Проверьте диапазон и задержку группы «{}».", obj["rrb_vfx_group_name"]))
        schedules[obj] = (frames, times)
    return schedules


def boundaries(scene, schedules):
    result = set()
    for obj, (_, times) in schedules.items():
        if obj["rrb_vfx_kind"] == "ParticleEmitter":
            continue
        for start in times:
            end = start + obj["rrb_vfx_group_duration"]
            result.update(f for f in (start-1, start, end-1, end) if scene.frame_start <= f <= scene.frame_end)
    return result


def apply(track, obj, schedule):
    if schedule is None:
        return
    frames, times = schedule
    settings = {"id": obj["rrb_vfx_group"], "name": obj["rrb_vfx_group_name"],
                "include": bool(obj["rrb_vfx_include"])}
    settings.update({field: obj["rrb_vfx_group_"+field] for field in ("count", "duration", "delay")})
    if frames:
        settings["frames"] = frames
    track["group"] = settings
    if track["kind"] == "ParticleEmitter" and times:
        # An individual burst on the same frame is a deliberate local override.
        by_frame = {b["frame"]: b for b in track.get("bursts", ())}
        for frame in times:
            by_frame.setdefault(frame, {"frame": frame, "count": settings["count"], "grouped": True})
        if len(by_frame) > MAX_BURSTS:
            raise ValueError(tr("Слишком много выбросов у «{}».", obj.name))
        track["bursts"] = [by_frame[f] for f in sorted(by_frame)]


def _valid(scene, obj):
    return (obj and obj.get("rrb_scene_role") == "VFX"
            and obj.get("rrb_scene_id") == scene.get("rrb_active_cinematic"))


def _groups(self, context, edit_text):
    return sorted({obj["rrb_vfx_group_name"] for obj in context.scene.objects
                   if _valid(context.scene, obj) and obj.get("rrb_vfx_group")})


def redraw(context):
    for area in context.screen.areas if context.screen else ():
        if area.type in {"VIEW_3D", "DOPESHEET_EDITOR"}:
            area.tag_redraw()


class RRB_OT_VFXGroup(bpy.types.Operator):
    bl_idname = "rrb.vfx_group"
    bl_label = "Группа VFX"
    bl_options = {"UNDO"}
    command: StringProperty(options={"SKIP_SAVE"})
    target: StringProperty(options={"SKIP_SAVE"})
    group_name: StringProperty(maxlen=60, search=_groups, options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, props):
        if props.command == "FIRE":
            return tr("Один маркер для всей группы на текущем кадре")
        if props.command == "DELETE":
            return tr("Удалить запуск группы на текущем кадре")
        return tr("Объединить выделенные эффекты или добавить их в существующую группу")

    def invoke(self, context, _event):
        if self.command != "ASSIGN":
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(self, title=tr("Группа VFX"), translate=False)

    def draw(self, context):
        self.layout.prop(self, "group_name", text=tr("Название"), translate=False)
        self.layout.label(text=tr("Новое имя или существующая группа"), translate=False)

    def execute(self, context):
        scene = context.scene
        obj = scene.objects.get(self.target) if self.target else context.active_object
        if not _valid(scene, obj):
            return {"CANCELLED"}
        try:
            if self.command == "ASSIGN":
                chosen = [o for o in context.selected_objects if _valid(scene, o)] or [obj]
                name = self.group_name.strip()
                if not name:
                    raise ValueError(tr("Введите имя группы VFX."))
                ids = {o["rrb_vfx_group"] for o in scene.objects if _valid(scene, o)
                       and o.get("rrb_vfx_group_name") == name}
                if len(ids) > 1:
                    raise ValueError(tr("У нескольких групп такое имя. Задайте другое."))
                # Naming a whole selection that is already one group is a rename.
                rename = not ids and set(chosen) == set(members(scene, obj))
                uid = obj["rrb_vfx_group"] if rename else next(iter(ids), uuid.uuid4().hex)
                existing = markers(scene, obj) if rename else {}
                for o in chosen:
                    if (o.get("rrb_vfx_group") != uid and markers(scene, o)
                            and all(member in chosen for member in members(scene, o))):
                        raise ValueError(tr("Сначала удалите маркеры прежней группы или оставьте в ней эффект."))
                for o in chosen:
                    if o.get("rrb_vfx_group"):
                        o["rrb_vfx_group"], o["rrb_vfx_group_name"] = uid, name
                    else:
                        configure(o, {"id": uid, "name": name})
                for marker in existing.values():
                    marker.name = _marker_name(obj)
            elif self.command in {"FIRE", "DELETE"} and obj.get("rrb_vfx_group"):
                frame = scene.frame_current
                existing = markers(scene, obj)
                if self.command == "DELETE":
                    if frame not in existing:
                        return {"CANCELLED"}
                    scene.timeline_markers.remove(existing[frame])
                else:
                    active = [item for item in members(scene, obj) if item["rrb_vfx_include"]]
                    if not active:
                        raise ValueError(tr("Включите хотя бы один эффект в группе."))
                    if (frame < scene.frame_start or any(frame+item["rrb_vfx_group_delay"] > scene.frame_end for item in active)
                            or (frame not in existing and len(existing) >= MAX_BURSTS)):
                        raise ValueError(tr("Проверьте диапазон и задержку группы «{}».", obj["rrb_vfx_group_name"]))
                    cinematic_events.focus_marker(context, existing.get(frame) or _create(scene, obj, frame))
            else:
                return {"CANCELLED"}
        except (ValueError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        redraw(context)
        return {"FINISHED"}


def button(row, obj, command, text, icon):
    op = row.operator("rrb.vfx_group", text=text, icon=icon, translate=False)
    op.command, op.target = command, obj.name


def draw(layout, scene, obj):
    group = members(scene, obj)
    try:
        cues = markers(scene, obj)
    except ValueError as exc:
        layout.label(text=str(exc), translate=False, icon="ERROR")
        return
    if len(group) > 1 or cues:
        row = layout.row(align=True)
        button(row, obj, "FIRE", tr("Запустить · {}", obj["rrb_vfx_group_name"]), "PLAY")
        if scene.frame_current in cues:
            button(row, obj, "DELETE", "", "X")
        header, panel = layout.panel("RRB_vfx_group_controls", default_closed=True)
        header.label(text=tr("Состав группы · {}", len(group)), icon="GROUP", translate=False)
        if panel:
            panel.label(text=tr("Частиц или кадров · Задержка в кадрах"), translate=False)
            for child in group:
                row = panel.row(align=True)
                row.prop(child, '["rrb_vfx_include"]', text="", translate=False)
                select = row.operator("rrb.animate_cinematic_object", text=child.name,
                                      translate=False, depress=child == obj)
                select.object_name = child.name
                values = row.row(align=True)
                values.enabled = child["rrb_vfx_include"]
                particle = child["rrb_vfx_kind"] == "ParticleEmitter"
                values.prop(child, '["rrb_vfx_group_count"]' if particle else '["rrb_vfx_group_duration"]',
                            text="×" if particle else "Frames", translate=False)
                values.prop(child, '["rrb_vfx_group_delay"]', text="+", translate=False)
            button(panel, obj, "ASSIGN", tr("Назначить группу"), "GROUP")
    else:
        button(layout, obj, "ASSIGN", tr("Назначить группу"), "GROUP")
