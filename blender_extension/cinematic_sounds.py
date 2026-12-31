"""Cutscene audio cues. Only asset IDs and timing cross the bridge."""
import math
import re
import uuid

from .ui_language import tr

MAX_SOUNDS = 256
EXAMPLE = "rbxasset://sounds/action_jump.mp3"
LAND = "rbxasset://sounds/action_jump_land.mp3"
FIELDS = {"name", "asset_id", "channel", "frame", "end_frame", "volume", "offset"}

EXTRA = {"source_id", "speed", "looped"}


def asset_id(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if value in (EXAMPLE, LAND):
        return value
    match = re.fullmatch(r"(?:rbxassetid://)?([1-9][0-9]{0,18})", value)
    return "rbxassetid://" + match[1] if match else None


def _valid_name(name):
    return (isinstance(name, str) and name.strip() and "[RS:" not in name
            and not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", name)
            and len(name.encode()) <= 36)


def validate(payload, errors):
    if "sounds" not in payload:
        return
    tracks = payload["sounds"]
    if not isinstance(tracks, list) or not 1 <= len(tracks) <= MAX_SOUNDS:
        errors.append(f"sounds: expected 1..{MAX_SOUNDS} audio cues")
        return
    previous = payload["frame_start"]
    for i, cue in enumerate(tracks):
        label = f"sounds[{i}]"
        if not isinstance(cue, dict) or not FIELDS <= set(cue) <= FIELDS | EXTRA:
            errors.append(label + ": invalid sound fields")
            continue
        if not _valid_name(cue["name"]) or not cue["asset_id"] or asset_id(cue["asset_id"]) != cue["asset_id"]:
            errors.append(label + ": invalid sound name or asset ID")
        if cue["channel"] not in ("VISUAL", "CAMERA"):
            errors.append(label + ": expected VISUAL or CAMERA")
        start, end = cue["frame"], cue["end_frame"]
        if not (type(start) is int and type(end) is int and previous <= start < end <= payload["frame_end"]):
            errors.append(label + ": invalid sound frame range or order")
        else:
            previous = start
        speed = cue.get("speed", 1.)
        if (type(speed) not in (int, float) or not 0 < speed <= 20
                or type(cue.get("looped", False)) is not bool
                or ("source_id" in cue and (not isinstance(cue["source_id"], str) or not 1 <= len(cue["source_id"]) <= 160))):
            errors.append(label + ": invalid Studio sound settings")
        for key, limit in (("offset", 86400), ("volume", 10)):
            x = cue[key]
            if type(x) not in (int, float) or not 0 <= x <= limit or not math.isfinite(x):
                errors.append(label + ": invalid " + key)


def _tag(origin):
    return " [RS:" + uuid.uuid5(uuid.NAMESPACE_URL, origin["rrb_scene_id"]).hex[:11] + ":"


def _key(origin):
    return "rrb_audio_" + _tag(origin)[5:-1]


def _strips(editor):
    return editor.strips if hasattr(editor, "strips") else editor.sequences


def activate(scene, scene_id):
    """Silence only bridge-linked strips of other cutscenes. Preserve manual mutes."""
    if not scene.sequence_editor:
        return
    for strip in _strips(scene.sequence_editor):
        owner = strip.get("rrb_audio_scene") if strip.type == "SOUND" else None
        if not owner:
            continue
        if owner != scene_id and not strip.mute:
            strip["rrb_audio_suspended"] = True
            strip.mute = True
        elif owner == scene_id and strip.get("rrb_audio_suspended"):
            strip.mute = False
            del strip["rrb_audio_suspended"]


def _range(s):
    if hasattr(s, "left_handle"):
        return s.left_handle, s.right_handle, s.content_start, s.content_trim_start
    return s.frame_final_start, s.frame_final_end, s.frame_start, s.animation_offset_start


def fps(scene):
    return scene.render.fps / scene.render.fps_base


def _strip_row(scene, strip):
    start, end, content, trim = _range(strip)
    start = max(start, scene.frame_start)
    offset = (start - content + trim) / fps(scene)
    channel = scene.sequence_editor.channels[strip.channel]
    return {"name": strip["rrb_audio_name"], "frame": start, "end_frame": min(end, scene.frame_end),
            "offset": round(max(0, offset), 9), "asset_id": strip["rrb_audio_asset"],
            "volume": strip.volume, "channel": strip["rrb_audio_channel"],
            "_mute": (strip.mute and not strip.get("rrb_audio_suspended")) or channel.mute,
            "_strip": strip, "_key": "s:" + strip.name}


def rows(scene, origin):
    result = []
    if scene.sequence_editor:
        for strip in _strips(scene.sequence_editor):
            if strip.type == 'SOUND' and strip.get("rrb_audio_scene") == origin["rrb_scene_id"]:
                result.append(_strip_row(scene, strip))
    tag = _tag(origin)
    cues = scene.get(_key(origin), {})
    for marker in scene.timeline_markers:
        if tag not in marker.name or marker.camera:
            continue
        name, _, suffix = marker.name.rpartition(tag)
        cue = cues.get(suffix[:-1])
        if cue is None or not suffix.endswith("]"):
            raise ValueError(tr("Повреждён маркер звука {}.", marker.name))
        length = cue["length"]
        result.append(dict(cue, name=name, frame=marker.frame, _marker=marker, _key="m:" + marker.name,
                           end_frame=min(scene.frame_end, marker.frame + length) if length else scene.frame_end))
    result.sort(key=lambda item: (item["frame"], item["_key"]))
    return result


def collect(scene, origin):
    result = []
    for row in rows(scene, origin):
        if row.get("_mute"):
            continue
        strip = row.get("_strip")
        if strip and (abs(getattr(strip, "sound_offset", 0)) > 1e-6
                      or abs(getattr(strip, "speed_factor", 1) - 1) > 1e-6
                      or len(getattr(strip, "retiming_keys", [])) > 2):
            raise ValueError(tr("Уберите ретайминг и сдвиг аудио у звука {}.", row["name"]))
        if not scene.frame_start <= row["frame"] < row["end_frame"] <= scene.frame_end:
            raise ValueError(tr("Звук {} вне диапазона катсцены.", row["name"]))
        result.append({k: row[k] for k in sorted(FIELDS | (EXTRA & row.keys()))})
    if result:
        errors = []
        validate(dict(sounds=result, frame_start=scene.frame_start, frame_end=scene.frame_end), errors)
        if errors:
            raise ValueError(errors[0])
    return result


def _marker(scene, origin, name, cue, marker=None):
    key = _key(origin)
    if key not in scene:
        scene[key] = {}
    tag = _tag(origin)
    store = scene[key]
    serial = marker.name.rpartition(tag)[2][:-1] if marker else uuid.uuid4().hex[:8]
    # TimelineMarker fits 63 UTF-8 bytes, including the scene and cue key.
    title = name + tag + serial + "]"
    if len(title.encode()) > 63:
        raise ValueError(tr("Сократите название звука до 36 байт."))
    if marker is None:
        marker = scene.timeline_markers.new(title, frame=cue["frame"])
    else:
        marker.name, marker.frame = title, cue["frame"]
    store[serial] = {k: cue[k] for k in ("asset_id", "volume", "offset", "channel", "length")}
    store[serial].update({k: cue[k] for k in EXTRA if k in cue})
    return marker


def restore(scene, origin, payload, created):
    # A Studio package never chooses local files. Recover timing as markers.
    if not payload.get("sounds") or rows(scene, origin):
        return
    for cue in payload["sounds"]:
        name = cue["name"].encode()[:36].decode("utf8", errors="ignore")
        created.append(_marker(scene, origin, name, dict(cue, length=cue["end_frame"]-cue["frame"])))


def _tag_strip(strip, origin, cue):
    strip["rrb_audio_scene"] = origin["rrb_scene_id"]
    strip["rrb_audio_asset"] = cue["asset_id"]
    strip["rrb_audio_channel"] = cue["channel"]
    strip["rrb_audio_name"] = cue["name"]
    strip.volume = cue["volume"]


def _new_strip(scene, origin, cue, path):
    import bpy
    from pathlib import Path
    source = Path(bpy.path.abspath(path))
    if not source.is_file() or source.suffix.lower() not in {".mp3", ".wav", ".ogg", ".flac", ".aac", ".m4a"}:
        raise ValueError(tr("Выберите существующий аудиофайл для Blender."))
    editor = scene.sequence_editor_create()
    strips = _strips(editor)
    # Never let the sequencer push an existing strip out of the way.
    occupied = {s.channel for s in strips if (s.right_handle if hasattr(s, "right_handle") else s.frame_final_end) > cue["frame"]}
    channel = next((i for i in range(1, min(len(editor.channels), 129))
                    if i not in occupied and not editor.channels[i].lock and not editor.channels[i].mute), None)
    if channel is None:
        raise ValueError(tr("Нет свободного канала для звука."))
    strip = strips.new_sound("RRB · " + cue["name"], str(source), channel, cue["frame"])
    try:
        _tag_strip(strip, origin, cue)
        strip["rrb_audio_owned"] = True
        strip.show_waveform = True
        strip.select = False
        if _range(strip)[1] <= cue["frame"]:
            raise ValueError(tr("Выберите существующий аудиофайл для Blender."))
        return strip
    except Exception:
        strips.remove(strip)
        raise


def add(scene, origin, name, asset, frame, volume=1.0, channel="VISUAL", offset=0., length=0,
        path="", existing=None, edit=None):
    name = name.strip()
    if not _valid_name(name):
        raise ValueError(tr("Укажите название звука до 36 байт."))
    if not asset_id(asset):
        raise ValueError(tr("Укажите числовой ID звука Roblox."))
    if not edit and len(rows(scene, origin)) >= MAX_SOUNDS:
        raise ValueError(tr("В сцене больше {} звуков.", MAX_SOUNDS))
    cue = dict(name=name, asset_id=asset_id(asset), frame=frame, channel=channel,
               volume=volume, offset=offset, length=length)
    if edit and asset_id(asset) == edit["asset_id"]:
        cue.update({k: edit[k] for k in EXTRA if k in edit})
    if existing is not None:
        if (existing.type != "SOUND" or existing.get("rrb_audio_scene")
                or not any(s == existing for s in _strips(scene.sequence_editor))):
            raise ValueError(tr("Выберите свободный звуковой клип в видеоредакторе."))
        _tag_strip(existing, origin, cue)
    elif edit and edit.get("_strip"):
        _tag_strip(edit["_strip"], origin, cue)
    elif not scene.frame_start <= frame < scene.frame_end:
        raise ValueError(tr("Звук {} вне диапазона катсцены.", name))
    elif path:
        return _new_strip(scene, origin, cue, path)
    else:
        return _marker(scene, origin, name, cue, edit.get("_marker") if edit else None)


def remove(scene, origin, row):
    if "_marker" in row:
        marker = row["_marker"]
        serial = marker.name.rpartition(_tag(origin))[2][:-1]
        scene.timeline_markers.remove(marker)
        if not any(m.name.endswith(_tag(origin) + serial + "]") for m in scene.timeline_markers):
            del scene[_key(origin)][serial]
        return
    strip = row["_strip"]
    if strip.get("rrb_audio_owned"):
        _strips(scene.sequence_editor).remove(strip)
    else:
        for prop in ("rrb_audio_scene", "rrb_audio_name", "rrb_audio_asset", "rrb_audio_channel"):
            del strip[prop]
