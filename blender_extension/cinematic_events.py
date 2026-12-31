"""Discrete scene markers. Independent of Blender frame sampling and pose baking."""

import re
import uuid

from .ui_language import tr

MAX_EVENTS = 4096
MAX_ID = 2_147_483_647
CHANNELS = {"S": "SERVER", "V": "VISUAL", "C": "CAMERA"}


def focus_marker(context, target):
    """Expose the current cue without switching editors or moving the playhead."""
    for marker in context.scene.timeline_markers:
        marker.select = marker == target
    for area in context.screen.areas if context.screen else ():
        if area.type == "DOPESHEET_EDITOR" and area.spaces.active.mode in {"TIMELINE", "DOPESHEET"}:
            area.spaces.active.show_markers = True
            area.tag_redraw()


def valid_name(value):
    return (isinstance(value, str) and value and value == value.strip(" ")
            and not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value)
            and "[RB:" not in value and len(value.encode("utf8")) <= 32)


def _tag(origin):
    # TimelineMarker doesn't support ID properties. Keep a short, persistent
    # scene key in its visible suffix so dragging and saving need no handler.
    return " [RB:" + uuid.uuid5(uuid.NAMESPACE_URL, origin["rrb_scene_id"]).hex[:11] + ":"


def marker_name(origin, name, channel, serial):
    name = name.strip()
    if not valid_name(name):
        raise ValueError(tr("Введите имя события до 32 байт без управляющих знаков и [RB:"))
    if channel not in CHANNELS or not 1 <= serial <= MAX_ID:
        raise ValueError(tr("Неверный канал или номер события"))
    return f"{name}{_tag(origin)}{channel}:{serial}]"


def rows(scene, origin):
    tag = _tag(origin)
    result = []
    for marker in scene.timeline_markers:
        if tag not in marker.name or marker.camera:
            continue
        name, _, suffix = marker.name.rpartition(tag)
        match = re.fullmatch(r"([SVC]):([1-9][0-9]{0,9})\]", suffix)
        if not match or not valid_name(name) or int(match[2]) > MAX_ID:
            raise ValueError(tr("Повреждён маркер {}. Удалите его на таймлайне и добавьте заново.", marker.name))
        result.append((marker, name, match[1], int(match[2])))
    result.sort(key=lambda item: (item[0].frame, item[3]))
    return result


def collect(scene, origin):
    events = []
    seen = set()
    for marker, name, channel, serial in rows(scene, origin):
        if serial in seen:
            raise ValueError(tr("Дубликат маркера {}. Создайте повтор через «Добавить событие».", name))
        if not scene.frame_start <= marker.frame <= scene.frame_end:
            raise ValueError(tr("Событие {} на кадре {} вне диапазона сцены", name, marker.frame))
        seen.add(serial)
        events.append({"id": serial, "frame": marker.frame, "name": name, "channel": CHANNELS[channel]})
    if len(events) > MAX_EVENTS:
        raise ValueError(tr("В сцене больше {} событий", MAX_EVENTS))
    return events


def validate(payload, errors):
    events = payload.get("events")
    if payload.get("scene_version") != 3:
        if "events" in payload:
            errors.append("events: expected scene_version 3")
        return
    if not isinstance(events, list) or not 1 <= len(events) <= MAX_EVENTS:
        errors.append(f"events: expected 1..{MAX_EVENTS} events")
        return
    seen, previous = set(), None
    for index, event in enumerate(events):
        label = f"events[{index}]"
        if not isinstance(event, dict) or set(event) != {"id", "frame", "name", "channel"}:
            errors.append(f"{label}: expected id, frame, name, channel")
            continue
        serial, frame = event["id"], event["frame"]
        if type(serial) is not int or not 1 <= serial <= MAX_ID or serial in seen:
            errors.append(f"{label}.id: expected a unique positive integer")
            continue
        seen.add(serial)
        if not valid_name(event["name"]) or event["channel"] not in CHANNELS.values():
            errors.append(f"{label}: invalid name or channel")
        if type(frame) is not int or not payload["frame_start"] <= frame <= payload["frame_end"]:
            errors.append(f"{label}.frame: outside the scene range")
        elif previous is not None and (frame, serial) <= previous:
            errors.append(f"{label}: events must be sorted by frame and id")
        else:
            previous = frame, serial
