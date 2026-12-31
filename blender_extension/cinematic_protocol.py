"""Versioned cinematic data contract; no bpy or runtime playback dependency."""

from __future__ import annotations

from .ui_language import tr
from . import cinematic_events, cinematic_sounds
import math
import base64
import binascii
from typing import Any

from .matrix_codec import (
    cframe_to_matrix, identity, matmul, matrix_to_cframe, rigid_inverse,
)
from .protocol import (
    PROTOCOL_VERSION, MAX_KEYFRAMES, MAX_TEXTURES,
    ValidationResult, _cframe, _is_number, _required_string,
    _validate_decals, _validate_surface, _validate_geometry, _validate_geometry_refs, _vector, validate_animation_payload, validate_rig_payload,
)

SCENE_VERSION = 2
MAX_ACTORS = 64
MAX_SCENE_NODES = 10_000
IDENTITY_CFRAME = matrix_to_cframe(identity())
VISUAL_CLASSES = {"Part", "MeshPart", "WedgePart", "CornerWedgePart", "IntersectOperation", "NegateOperation",
                  "UnionOperation", "TrussPart", "Seat", "VehicleSeat", "SpawnLocation"}
GROUP_CLASSES = {"Model", "Folder"}
ACTOR_ROLES = {"ACTOR", "PLAYER_PLACEHOLDER", "ANIMATED_PROP"}


def _visual_scale(visual: dict, path: str, result: ValidationResult) -> None:
    # FileMesh reflections are already baked into vertices and corner order by Studio.
    scale = visual["scale"]
    reflected = visual.get("mesh_type") == "FileMesh"
    if _vector(scale, path, result, positive=not reflected) and reflected and 0 in scale:
        result.errors.append(f"{path}: FileMesh scale must be nonzero on each axis")


def local_cframe(origin: list[float], world: list[float]) -> list[float]:
    """Roblox SceneOrigin:ToObjectSpace(world), including origin rotation."""
    return matrix_to_cframe(matmul(rigid_inverse(cframe_to_matrix(origin)),
                                  cframe_to_matrix(world)))


def placed_cframe(anchor: list[float], local: list[float]) -> list[float]:
    return matrix_to_cframe(matmul(cframe_to_matrix(anchor), cframe_to_matrix(local)))


def apply_player_start(payload: dict[str, Any], *, following_actors=(), following_props=(), following_lights=()) -> None:
    """Bake start once; preserve motion relative to the authored first root.

    All output stays SCENE_LOCAL. Attached views share the player's placement;
    free camera, NPCs, props and skeletal joint poses retain their own data.
    The legacy runtime's PlayerDelta becomes identity for this new export,
    while it still handles previously saved, unaligned bundles.
    """
    start = payload.get("player_start")
    if not start:
        return
    actor = next(item for item in payload["actors"] if item["id"] == start["actor_id"])
    keys = actor["root_motion"]["keyframes"]
    initial, target = keys[0]["cframe"].copy(), start["cframe"].copy()
    if initial == target:
        return
    for key in keys:
        key["cframe"] = placed_cframe(target, local_cframe(initial, key["cframe"]))
    keys[0]["cframe"] = target.copy()  # exact equality: runtime cannot reapply it
    def place_attached(entry_id, keys, following):
        if entry_id not in following:
            return
        # A set of IDs means entire tracks (older callers). Per-frame maps
        # keep a prop on the right participant through pick-up and hand-offs.
        frames = following[entry_id] if isinstance(following, dict) else None
        for key in keys:
            if frames is None or key["frame"] in frames:
                key["cframe"] = placed_cframe(target, local_cframe(initial, key["cframe"]))

    for entry in payload["actors"]:
        if entry is not actor:
            place_attached(entry["id"], entry["root_motion"]["keyframes"], following_actors)
    for entry in payload["animated_props"]:
        place_attached(entry["id"], entry["keyframes"], following_props)
    for entry in payload.get("lights", ()):
        place_attached(entry["id"], entry["keyframes"], following_lights)
    for camera in payload["cameras"]:
        for key in camera["keyframes"]:
            if key.get("player_actor_id") == actor["id"]:
                key["cframe"] = placed_cframe(target, local_cframe(initial, key["cframe"]))


def sample_frames(start: int, end: int, step: int = 1, *, max_samples=MAX_KEYFRAMES) -> list[int]:
    if any(not isinstance(v, int) or isinstance(v, bool) for v in (start, end, step)):
        raise ValueError("Timeline frames and sample step must be integers")
    if end < start or step < 1:
        raise ValueError("Timeline end must follow start; sample step must be positive")
    count = (end - start) // step + 1 + int((end - start) % step != 0)
    if count > max_samples:
        from .ui_language import tr
        raise ValueError(tr("На таймлайне больше {} отсчётов. Уменьшите диапазон или увеличьте шаг экспорта.", max_samples))
    frames = list(range(start, end + 1, step))
    if frames[-1] != end:
        frames.append(end)
    return frames


def rigid_cframe(value: Any, path: str, result: ValidationResult) -> bool:
    if not _cframe(value, path, result):
        return False
    matrix = cframe_to_matrix(value)
    rotation = [row[:3] for row in matrix[:3]]
    valid = all(abs(sum(rotation[k][i] * rotation[k][j] for k in range(3))
                    - float(i == j)) < 1e-4 for i in range(3) for j in range(3))
    a, b, c = rotation
    determinant = (a[0] * (b[1]*c[2]-b[2]*c[1])
                   - a[1] * (b[0]*c[2]-b[2]*c[0])
                   + a[2] * (b[0]*c[1]-b[1]*c[0]))
    if not valid or abs(determinant - 1) > 1e-4:
        result.errors.append(f"{path}: rotation must be rigid (no scale, shear or reflection)")
        return False
    return True


def _array(value: Any, path: str, result: ValidationResult, limit: int) -> list:
    if not isinstance(value, list):
        result.errors.append(f"{path}: expected an array")
        return []
    if len(value) > limit:
        result.errors.append(f"{path}: limit is {limit}")
        return []
    return value


def _entry_id(entry: dict, path: str, seen: set[str], result: ValidationResult) -> None:
    value = _required_string(entry.get("id"), f"{path}.id", result)
    _required_string(entry.get("name"), f"{path}.name", result)
    if value:
        if value in seen:
            result.errors.append(f"{path}.id: duplicate identifier {value!r}")
        seen.add(value)


def _merge(result: ValidationResult, nested: ValidationResult, path: str) -> None:
    result.count_reference(nested.referenced_elements)
    result.errors.extend(f"{path}.{error}" for error in nested.errors)
    result.warnings.extend(f"{path}.{warning}" for warning in nested.warnings)


def _header(payload: Any, kind: str, result: ValidationResult) -> bool:
    if not isinstance(payload, dict):
        result.errors.append("Scene: expected an object")
        return False
    if payload.get("protocol_version") != PROTOCOL_VERSION:
        result.errors.append("protocol_version: unsupported bridge version")
    versions = (SCENE_VERSION, 3)
    if payload.get("scene_version") not in versions:
        result.errors.append(f"scene_version: unsupported metadata version; expected {versions}")
    if payload.get("kind") != kind:
        result.errors.append(f"kind: expected {kind}")
    if payload.get("coordinate_space") != "SCENE_LOCAL":
        result.errors.append("coordinate_space: cinematic transforms must be SCENE_LOCAL")
    for field in ("scene_id", "name", "correlation_id"):
        _required_string(payload.get(field), field, result)
    fps = payload.get("fps")
    if not _is_number(fps) or not 0 < fps <= 240:
        result.errors.append("fps: expected a common scene FPS in (0, 240]")
    start, end = payload.get("frame_start"), payload.get("frame_end")
    if any(not isinstance(v, int) or isinstance(v, bool) for v in (start, end)) or end < start:
        result.errors.append("Timeline: frame_start/frame_end must be ordered integers")
    duration = payload.get("duration")
    if not _is_number(duration) or duration < 0:
        result.errors.append("duration: expected non-negative seconds")
    elif (kind == "cinematic_scene" or payload.get("scene_version") == 3) and _is_number(fps) and fps > 0 and isinstance(start, int) and isinstance(end, int):
        if abs(duration - (end - start) / fps) > 1e-6:
            result.errors.append("duration: does not match the common FPS and frame range")
    origin = payload.get("origin")
    if not isinstance(origin, dict):
        result.errors.append("Virtual scene frame metadata is missing; export the scene again")
    else:
        _required_string(origin.get("id"), "origin.id", result)
        if rigid_cframe(origin.get("cframe"), "origin.cframe", result):
            if any(abs(a-b) > 1e-6 for a, b in zip(origin["cframe"], IDENTITY_CFRAME)):
                result.errors.append("origin.cframe: exported scene origin must be identity; world placement belongs to runtime")
    if "environment" in payload and kind == "cinematic_animation":
        result.errors.append("Environment must not participate in animation export")
    for forbidden in ("world_cframe", "world_transform", "source_world_cframe"):
        if forbidden in payload:
            result.errors.append(f"{forbidden}: absolute placement must not be baked into a cinematic")
    return True


def _nodes(group: Any, path: str, result: ValidationResult, seen: set[str]) -> int:
    if not isinstance(group, dict):
        result.errors.append(f"{path}: expected a visual group")
        return 0
    nodes = _array(group.get("nodes"), path + ".nodes", result, MAX_SCENE_NODES)
    _validate_geometry_refs(nodes, path + ".nodes", result)
    by_id: dict[str, dict] = {}
    for index, node in enumerate(nodes):
        node_path = f"{path}.nodes[{index}]"
        if not isinstance(node, dict):
            result.errors.append(f"{node_path}: expected a visual node")
            continue
        _entry_id(node, node_path, seen, result)
        if isinstance(node.get("id"), str):
            by_id[node["id"]] = node
        _required_string(node.get("roblox_path"), node_path + ".roblox_path", result)
        class_name = node.get("class_name")
        if not isinstance(class_name, str) or class_name not in VISUAL_CLASSES | GROUP_CLASSES:
            result.errors.append(f"{node_path}: only visual geometry, Model and Folder are allowed")
        rigid_cframe(node.get("local_transform"), node_path + ".local_transform", result)
        if isinstance(class_name, str) and class_name in VISUAL_CLASSES:
            _vector(node.get("size"), node_path + ".size", result, positive=True)
            _validate_geometry(node.get("geometry"), node_path + ".geometry", result)
            _validate_surface(node, node_path, result)
            if "texture_ref" in node:
                _required_string(node["texture_ref"], node_path + ".texture_ref", result)
            if "decals" in node:
                _validate_decals(node["decals"], node_path + ".decals", result)
            if isinstance(node.get("geometry"), dict) and "skin" in node["geometry"]:
                result.errors.append(f"{node_path}.geometry.skin: weights require a rig")
            visual = node.get("visual")
            if visual is not None and not isinstance(visual, dict):
                result.errors.append(f"{node_path}.visual: expected an object")
            elif visual and "scale" in visual:
                _visual_scale(visual, node_path + ".visual.scale", result)
            if isinstance(visual, dict):
                if "offset" in visual:
                    _vector(visual["offset"], node_path + ".visual.offset", result)
                for field in ("kind", "mesh_type"):
                    _required_string(visual.get(field), node_path + ".visual." + field, result)
            if "color" in node:
                if _vector(node["color"], node_path + ".color", result):
                    if any(not 0 <= v <= 1 for v in node["color"]):
                        result.errors.append(f"{node_path}.color: components must be in 0..1")
            for field in ("reflectance", "transparency"):
                if field in node and (not _is_number(node[field]) or not 0 <= node[field] <= 1):
                    result.errors.append(f"{node_path}.{field}: expected 0..1")
        elif isinstance(class_name, str) and class_name in GROUP_CLASSES:
            if any(field in node for field in ("size", "geometry", "geometry_ref", "visual", "decals")):
                result.errors.append(f"{node_path}: Model/Folder groups cannot contain part geometry fields")
        for forbidden in ("motors", "animator", "animation_controller", "world_cframe", "cframe"):
            if forbidden in node:
                result.errors.append(f"{node_path}.{forbidden}: static/rigid visual nodes cannot contain rig or world data")
        parent = node.get("parent_id")
        if parent is not None and not isinstance(parent, str):
            result.errors.append(f"{node_path}.parent_id: expected a node ID or null")
    for node_id, node in by_id.items():
        parent = node.get("parent_id")
        if parent is not None and isinstance(parent, str) and parent not in by_id:
            result.errors.append(f"{path}: node {node_id!r} references a missing parent")
        visited = {node_id}
        while isinstance(parent, str) and parent in by_id:
            if parent in visited:
                result.errors.append(f"{path}: hierarchy cycle at {node_id!r}")
                break
            visited.add(parent)
            parent = by_id[parent].get("parent_id")
    # Reuse legacy image validation without pretending static geometry is a rig.
    textures = _array(group.get("textures", []), path + ".textures", result, MAX_TEXTURES)
    texture_ids: set[str] = set()
    for index, texture in enumerate(textures):
        p = f"{path}.textures[{index}]"
        if not isinstance(texture, dict):
            result.errors.append(f"{p}: expected a texture object")
            continue
        tex_id = _required_string(texture.get("id"), p + ".id", result)
        if tex_id and tex_id in texture_ids:
            result.errors.append(f"{p}.id: duplicate texture")
        if tex_id:
            texture_ids.add(tex_id)
        width, height = texture.get("width"), texture.get("height")
        valid_size = all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 1024
                         for v in (width, height))
        if not valid_size:
            result.errors.append(f"{p}: texture dimensions must be 1..1024")
        encoded = texture.get("rgba_base64")
        try:
            if not isinstance(encoded, str) or len(encoded) > 12*1024*1024:
                raise ValueError("invalid size")
            raw = base64.b64decode(encoded, validate=True)
            if valid_size and len(raw) != width*height*4:
                raise ValueError("pixel count")
        except (ValueError, binascii.Error):
            result.errors.append(f"{p}: invalid RGBA pixel buffer")
    return len(nodes)


ATMOSPHERE_FIELDS = {
    "Lighting": {
        "ClockTime": (0, 24, "Время суток"),
        "Brightness": (0, 100, "Яркость"),
        "ExposureCompensation": (-5, 5, "Экспозиция"),
        "Ambient": ("color", 0, "Фоновый свет"),
        "OutdoorAmbient": ("color", 0, "Наружный свет"),
        "GlobalShadows": ("flag", 0, "Глобальные тени"),
        "ShadowSoftness": (0, 1, "Мягкость теней"),
        "EnvironmentDiffuseScale": (0, 1, "Рассеянный свет"),
        "EnvironmentSpecularScale": (0, 1, "Отражённый свет"),
        "FogColor": ("color", 0, "Цвет тумана"),
        "FogStart": (0, 10000000, "Начало тумана"),
        "FogEnd": (0, 10000000, "Конец тумана"),
    },
    "Atmosphere": {
        "Density": (0, 1, "Плотность"),
        "Offset": (-1, 1, "Смещение"),
        "Color": ("color", 0, "Цвет"),
        "Decay": ("color", 0, "Затухание"),
        "Haze": (0, 10, "Дымка"),
        "Glare": (0, 10, "Свечение"),
        "StartDistance": (0, 10000000, "Начало дымки"),
    },
}


def _atmosphere(payload, result, seen, *, animation):
    if "atmosphere" not in payload:
        return
    records = _array(payload["atmosphere"], "atmosphere", result, 32)
    if not records:
        result.errors.append("Empty atmosphere track")
    global_seen = False
    for index, item in enumerate(records):
        path = f"atmosphere[{index}]"
        if not isinstance(item, dict) or item.get("kind") not in ("Lighting", "Atmosphere"):
            result.errors.append(path + ": unknown kind")
            continue
        _entry_id(item, path, seen, result)
        if item["kind"] == "Lighting":
            if global_seen:
                result.errors.append(path + ": duplicate Lighting")
            global_seen = True
        fields = ATMOSPHERE_FIELDS[item["kind"]]
        keys = _array(item.get("keyframes"), path, result, MAX_KEYFRAMES) if animation else [item]
        if not keys:
            result.errors.append(path + ": empty track")
        layout, previous = None, -1.
        for n, key in enumerate(keys):
            if not isinstance(key, dict) or not isinstance(key.get("values"), dict) or not key["values"]:
                result.errors.append(path + ": expected values")
                continue
            if animation:
                f, t = key.get("frame"), key.get("time")
                if (type(f) is not int or not _is_number(t) or t <= previous or f > payload["frame_end"]
                        or (not n and f != payload["frame_start"]) or abs(t-(f-payload["frame_start"])/payload["fps"]) > 1e-6):
                    result.errors.append(path + ": invalid sample clock")
                    continue
                previous = t
            values = key["values"]
            if layout is None:
                layout = values.keys()
            if layout != values.keys() or not layout <= fields.keys():
                result.errors.append(path + ": unsupported or inconsistent fields")
                continue
            for name, value in values.items():
                low, high, _ = fields[name]
                if low == "color":
                    valid = isinstance(value, list) and len(value) == 3 and all(_is_number(c) and 0 <= c <= 1 for c in value)
                elif low == "flag":
                    valid = type(value) is bool
                else:
                    valid = _is_number(value) and low <= value <= high
                if not valid:
                    result.errors.append(path + ": " + name)


VFX_FIELDS = {"ParticleEmitter": ("rate",), "Beam": ("width0", "width1"), "Trail": ("lifetime",)}
MAX_EFFECTS, MAX_BURSTS, MAX_BURST_SIZE = 256, 1024, 1000


def _vfx_textures(payload, result):
    """Validate transfer bounds. A missing reference or unreadable image falls back at display time."""
    ids = set()
    for i, entry in enumerate(_array(payload.get("vfx_textures", []), "vfx_textures", result, MAX_TEXTURES)):
        path = f"vfx_textures[{i}]"
        if not isinstance(entry, dict):
            result.errors.append(path + ": expected image")
            continue
        key = _required_string(entry.get("id"), path + ".id", result)
        if key in ids:
            result.errors.append(path + ": duplicate image")
        ids.add(key)
        if not all(type(entry.get(k)) is int and 1 <= entry[k] <= 1024 for k in ("width", "height")):
            result.errors.append(path + ": invalid dimensions")
        encoded = entry.get("rgba_base64")
        if not isinstance(encoded, str) or len(encoded) > 4*((1024*1024*4+2)//3):
            result.errors.append(path + ": invalid image buffer")


def _effect_preview(preview, path, result):
    if not isinstance(preview, dict):
        result.errors.append(path + ": invalid preview")
        return

    def valid(x, lo=-1e6, hi=1e6):
        return _is_number(x) and lo <= x <= hi

    def vector(v, length):
        return isinstance(v, list) and len(v) == length and all(valid(x) for x in v)

    for key, value in preview.items():
        if key == "endpoint" and isinstance(value, dict):
            rigid_cframe(value.get("local_transform"), path + ".endpoint", result)
            for field in ("target_id", "part_id"):
                if field in value:
                    _required_string(value[field], path + "." + field, result)
            continue
        if key == "texture_ref":
            _required_string(value, path + ".texture_ref", result)
            continue
        if key == "flipbook":
            ok = (isinstance(value, dict) and all(type(value.get(k)) is int and 1 <= value[k] <= 1024
                                                  for k in ("columns", "rows"))
                  and value.get("mode") in ("Loop", "OneShot", "PingPong", "Random")
                  and type(value.get("random_start", False)) is bool and vector(value.get("fps"), 2)
                  and 0 <= value["fps"][0] <= value["fps"][1] <= 1000)
        elif key in ("color", "size", "alpha", "width", "squash"):
            ok = (isinstance(value, list) and 1 <= len(value) <= 32
                  and all(vector(p, 4 if key == "color" else 3) and valid(p[0], 0, 1) for p in value)
                  and all(x[0] < y[0] for x, y in zip(value, value[1:])))
        elif key in ("speed", "life", "spread", "curve", "acceleration", "rotation", "spin"):
            ok = vector(value, 3 if key == "acceleration" else 2)
            if ok and key in ("speed", "life"):
                ok = 0 <= value[0] <= value[1]
        elif key in ("glow", "inherit", "drag", "clock", "texture_length", "texture_speed", "offset",
                     "light_influence", "brightness"):
            ok = valid(value)
        elif key == "texture_mode":
            ok = value in ("Wrap", "Static", "Stretch")
        elif key == "orientation":
            ok = value in ("FacingCamera", "FacingCameraWorldUp", "VelocityParallel", "VelocityPerpendicular")
        elif key == "direction":
            ok = value in ("Top", "Bottom", "Front", "Back", "Left", "Right")
        elif key in ("locked", "face_camera", "texture_missing"):
            ok = type(value) is bool
        else:
            ok = False
        if not ok:
            result.errors.append(f"{path}: invalid VFX preview field {key}")


def _effect_group(group, path, start, end, result, groups):
    if not isinstance(group, dict):
        result.errors.append(path + ": invalid VFX group")
        return
    uid = _required_string(group.get("id"), path + ".group.id", result)
    name = _required_string(group.get("name"), path + ".group.name", result)
    if type(group.get("include")) is not bool:
        result.errors.append(path + ": invalid group switch")
    for field, low, high in (("count", 1, MAX_BURST_SIZE), ("delay", 0, 10000), ("duration", 1, 10000)):
        if type(group.get(field)) is not int or not low <= group[field] <= high:
            result.errors.append(f"{path}: invalid group {field}")
    frames = _array(group.get("frames", []), path + ".group.frames", result, MAX_BURSTS)
    if (any(type(f) is not int or not start <= f <= end for f in frames)
            or frames != sorted(set(frames))):
        result.errors.append(path + ": invalid group frames")
    if uid and frames and groups.setdefault(uid, frames) != frames:
        result.errors.append(f"{path}: inconsistent VFX group {name}")


def _effects(payload, result, seen, *, animation):
    if "effects" not in payload:
        return
    if (type(payload.get("frame_start")) is not int or type(payload.get("frame_end")) is not int
            or not _is_number(payload.get("fps")) or payload["fps"] <= 0):
        return  # Header reports an invalid clock.
    records = _array(payload["effects"], "effects", result, MAX_EFFECTS)
    groups = {}
    if not records:
        result.errors.append("effects: expected at least one effect")
    for i, item in enumerate(records):
        path = f"effects[{i}]"
        if not isinstance(item, dict) or item.get("kind") not in tuple(VFX_FIELDS):
            result.errors.append(f"{path}: invalid VFX type")
            continue
        _entry_id(item, path, seen, result)
        fields = VFX_FIELDS[item["kind"]]

        def values(key):
            if not isinstance(key.get("enabled"), bool):
                result.errors.append(f"{path}: invalid Enabled")
            if "base_enabled" in key and type(key["base_enabled"]) is not bool:
                result.errors.append(f"{path}: invalid base_enabled")
            for name in fields:
                if not _is_number(key.get(name)) or not 0 <= key[name] <= 1e6:
                    result.errors.append(f"{path}: invalid {name}")

        if not animation:
            rigid_cframe(item.get("local_transform"), path + ".local_transform", result)
            if "preview" in item:
                _effect_preview(item["preview"], path, result)
            for field in ("target_id", "part_id"):
                if field in item:
                    _required_string(item[field], f"{path}.{field}", result)
            if "emit_count" in item and (item["kind"] != "ParticleEmitter" or type(item["emit_count"]) is not int
                                         or not 1 <= item["emit_count"] <= MAX_BURST_SIZE):
                result.errors.append(f"{path}: invalid EmitCount")
            values(item)
        start, end = payload["frame_start"], payload["frame_end"]
        if "group" in item:
            _effect_group(item["group"], path, start, end, result, groups)
        if animation or "keyframes" in item:
            keys = _array(item.get("keyframes"), path + ".keyframes", result, MAX_KEYFRAMES)
            if not keys:
                result.errors.append(f"{path}: missing VFX keys")
            previous = start - 1
            for index, key in enumerate(keys):
                f = key.get("frame") if isinstance(key, dict) else None
                if (type(f) is not int or not previous < f <= end or (index == 0 and f != start)
                        or not _is_number(key.get("time")) or abs(key["time"]-(f-start)/payload["fps"]) > 1e-6):
                    result.errors.append(f"{path}: invalid VFX sample clock")
                    break
                previous = f
                values(key)
        if "bursts" in item:
            if item["kind"] != "ParticleEmitter":
                result.errors.append(f"{path}: only ParticleEmitter can emit bursts")
            previous = start - 1
            for burst in _array(item["bursts"], path + ".bursts", result, MAX_BURSTS):
                f = burst.get("frame") if isinstance(burst, dict) else None
                if (type(f) is not int or not previous < f <= end or type(burst.get("grouped", False)) is not bool
                        or type(burst.get("count")) is not int or not 1 <= burst["count"] <= MAX_BURST_SIZE):
                    result.errors.append(f"{path}: invalid burst frame or count")
                    break
                previous = f


def _lights(payload, result, seen, *, animation):
    if "lights" not in payload:
        return
    lights = _array(payload["lights"], "lights", result, 128)
    if not lights:
        result.errors.append("lights: expected at least one light")
    for i, entry in enumerate(lights):
        path = f"lights[{i}]"
        if not isinstance(entry, dict):
            result.errors.append(f"{path}: expected a light")
            continue
        _entry_id(entry, path, seen, result)
        kind = entry.get("kind")
        if kind not in ("PointLight", "SpotLight", "SurfaceLight"):
            result.errors.append(f"{path}: invalid light type")
            continue
        if "on_attachment" in entry and (kind != "SurfaceLight" or not isinstance(entry["on_attachment"], bool)):
            result.errors.append(f"{path}: invalid surface light attachment")
        if animation:
            times = _track(entry, payload, path, result)
            if times and (times[0][0] != payload["frame_start"] or times[-1][0] > payload["frame_end"]):
                result.errors.append(f"{path}: invalid light timeline")
            keys = entry.get("keyframes")
            if not isinstance(keys, list) or len(keys) > MAX_KEYFRAMES:
                continue
        else:
            rigid_cframe(entry.get("local_transform"), path + ".local_transform", result)
            for field in ("target_id", "part_id"):
                if field in entry:
                    _required_string(entry[field], path + "." + field, result)
            keys = [entry]
        for index, key in enumerate(keys):
            if not isinstance(key, dict):
                continue
            label = f"{path}[{index}]"
            color = key.get("color")
            if _vector(color, label + ".color", result) and not all(0 <= c <= 1 for c in color):
                result.errors.append(f"{label}: color components must be in 0..1")
            for flag in ("enabled", "shadows"):
                if not isinstance(key.get(flag), bool):
                    result.errors.append(f"{label}.{flag}: expected a boolean")
            fields = [("brightness", 0, 3.4e38), ("range", 0, 120)]
            if kind != "PointLight":
                fields.append(("angle", 0, 180))
            if kind == "SurfaceLight":
                fields.extend((("width", .001, 2048), ("height", .001, 2048)))
            for field, low, high in fields:
                if not _is_number(key.get(field)) or not low <= key[field] <= high:
                    result.errors.append(f"{label}.{field}: expected {low}..{high}")
            if "player_actor_id" in key:
                result.errors.append(f"{label}: unexpected player binding")


def validate_scene_payload(payload: Any) -> ValidationResult:
    result = ValidationResult()
    if not _header(payload, "cinematic_scene", result) or result.errors:
        return result
    if "studio_rotation" in payload:
        rotation = payload["studio_rotation"]
        if not isinstance(rotation, list) or len(rotation) != 9:
            result.errors.append("studio_rotation: expected a 3x3 rotation")
        else:
            rigid_cframe([0, 0, 0, *rotation], "studio_rotation", result)
    cinematic_events.validate(payload, result.errors)
    cinematic_sounds.validate(payload, result.errors)
    seen: set[str] = set()
    rig_ids: set[str] = set()
    part_ids: set[str] = set()
    for index, actor in enumerate(_array(payload.get("actors"), "actors", result, MAX_ACTORS)):
        path = f"actors[{index}]"
        if not isinstance(actor, dict):
            result.errors.append(f"{path}: expected an actor")
            continue
        _entry_id(actor, path, seen, result)
        if not isinstance(actor.get("role"), str) or actor["role"] not in ACTOR_ROLES or actor.get("rig_type") not in ("MOTOR6D", "SKINNED"):
            result.errors.append(f"{path}: actors require a supported rig and explicit actor role")
        rig = actor.get("rig")
        _merge(result, validate_rig_payload(rig), path + ".rig")
        if isinstance(rig, dict):
            if rig.get("coordinate_space") != "SCENE_LOCAL":
                result.errors.append(f"{path}.rig: part CFrames must be scene-local")
            rig_id = rig.get("rig_id")
            if isinstance(rig_id, str):
                if rig_id in rig_ids:
                    result.errors.append(f"{path}: duplicate rig identifier")
                rig_ids.add(rig_id)
            for part in rig.get("parts", []) if isinstance(rig.get("parts"), list) else []:
                if isinstance(part, dict):
                    if isinstance(part.get("id"), str):
                        if part["id"] in part_ids:
                            result.errors.append(f"{path}: overlapping actor part identifier")
                        part_ids.add(part["id"])
                    rigid_cframe(part.get("cframe"), path + ".rig.part.cframe", result)
                    visual = part.get("visual")
                    if isinstance(visual, dict) and "scale" in visual:
                        _visual_scale(visual, path + ".rig.part.visual.scale", result)
            for motor in rig.get("motors", []) if isinstance(rig.get("motors"), list) else []:
                if isinstance(motor, dict):
                    rigid_cframe(motor.get("c0"), path + ".rig.motor.c0", result)
                    rigid_cframe(motor.get("c1"), path + ".rig.motor.c1", result)
    node_seen = set(part_ids)
    count = _nodes(payload.get("environment"), "environment", result, node_seen)
    if "terrain_obj" in payload and not isinstance(payload["terrain_obj"], bool):
        result.errors.append("terrain_obj: expected a boolean")
    for index, prop in enumerate(_array(payload.get("animated_props"), "animated_props", result, MAX_ACTORS)):
        path = f"animated_props[{index}]"
        if not isinstance(prop, dict):
            result.errors.append(f"{path}: expected an explicitly animated prop")
            continue
        _entry_id(prop, path, seen, result)
        rigid_cframe(prop.get("local_transform"), path + ".local_transform", result)
        count += _nodes(prop, path, result, node_seen)
    if count > MAX_SCENE_NODES:
        result.errors.append(f"Scene visual nodes exceed {MAX_SCENE_NODES}")
    cameras = _array(payload.get("cameras"), "cameras", result, MAX_ACTORS)
    if not isinstance(payload.get("export_camera"), bool):
        result.errors.append("export_camera: expected a boolean")
    if payload.get("export_camera") and not cameras:
        result.errors.append("Camera export is enabled: add a camera reference")
    for index, camera in enumerate(cameras):
        path = f"cameras[{index}]"
        if not isinstance(camera, dict):
            result.errors.append(f"{path}: expected a camera")
            continue
        _entry_id(camera, path, seen, result)
        rigid_cframe(camera.get("local_transform"), path + ".local_transform", result)
        fov = camera.get("field_of_view")
        if not _is_number(fov) or not 1 <= fov <= 120:
            result.errors.append(f"{path}.field_of_view: expected 1..120 degrees (vertical)")
    _atmosphere(payload, result, seen, animation=False)
    _lights(payload, result, seen, animation=False)
    _vfx_textures(payload, result)
    _effects(payload, result, seen, animation=False)
    return result


def _track(track: Any, payload: dict, path: str, result: ValidationResult,
           *, camera: bool = False, prop: bool = False) -> list[tuple[int, float]]:
    if not isinstance(track, dict):
        result.errors.append(f"{path}: expected a transform track")
        return []
    keys = _array(track.get("keyframes"), path + ".keyframes", result, MAX_KEYFRAMES)
    if not keys:
        result.errors.append(f"{path}: track has no samples")
        return []
    clock: list[tuple[int, float]] = []
    previous = -math.inf
    for index, key in enumerate(keys):
        p = f"{path}.keyframes[{index}]"
        if not isinstance(key, dict):
            result.errors.append(f"{p}: expected a sample")
            continue
        frame, time = key.get("frame"), key.get("time")
        if not isinstance(frame, int) or isinstance(frame, bool) or not _is_number(time):
            result.errors.append(f"{p}: invalid frame/time")
        elif payload.get("scene_version") == 3 and not payload["frame_start"] <= frame <= payload["frame_end"]:
            result.errors.append(f"{p}: outside the scene range")
        elif time < 0 or time <= previous:
            result.errors.append(f"{p}.time: samples must be strictly increasing and non-negative")
        else:
            previous = time
            clock.append((frame, time))
            fps, start = payload.get("fps"), payload.get("frame_start")
            if _is_number(fps) and fps > 0 and isinstance(start, int):
                if abs(time - (frame - start) / fps) > 1e-6:
                    result.errors.append(f"{p}.time: sample differs from the common scene clock")
        rigid_cframe(key.get("cframe"), p + ".cframe", result)
        if "scale" in key:
            if prop:
                if _vector(key["scale"], p + ".scale", result, positive=True) and max(key["scale"]) >= 3.4e38:
                    result.errors.append(f"{p}.scale: multiplier is out of range")
            else:
                result.errors.append(f"{p}.scale: scale is only supported on rigid props")
        if "cut" in key and (not camera or not isinstance(key["cut"], bool)):
            result.errors.append(f"{p}.cut: camera cuts must be boolean")
        if camera:
            fov = key.get("field_of_view")
            if not _is_number(fov) or not 1 <= fov <= 120:
                result.errors.append(f"{p}.field_of_view: expected 1..120 degrees")
    return clock


def _bindings(entry: dict, animation: dict, path: str, result: ValidationResult) -> None:
    if "part_bindings" not in entry:
        return
    bindings = _array(entry["part_bindings"], path + ".part_bindings", result, 2000)
    by_id = {}
    ids: set[str] = set()
    has_rest = any(isinstance(binding, dict) and ("rest_transform" in binding or "size" in binding)
                   for binding in bindings)
    for binding in bindings:
        if not isinstance(binding, dict):
            result.errors.append(f"{path}.part_bindings: expected a name/parent binding")
            continue
        _entry_id(binding, path + ".part_bindings", ids, result)
        if has_rest:
            rigid_cframe(binding.get("rest_transform"), path + ".binding.rest_transform", result)
            _vector(binding.get("size"), path + ".binding.size", result, positive=True)
            if binding.get("parent_id"):
                rigid_cframe(binding.get("joint_c0"), path + ".binding.joint_c0", result)
                rigid_cframe(binding.get("joint_c1"), path + ".binding.joint_c1", result)
        if isinstance(binding.get("id"), str):
            by_id[binding["id"]] = binding
    root = animation.get("root_part_id")
    if not isinstance(root, str) or root not in by_id or by_id[root].get("parent_id"):
        result.errors.append(f"{path}.part_bindings: root binding is missing or has a parent")
    for binding in by_id.values():
        parent, visited = binding.get("parent_id"), {binding["id"]}
        while parent is not None:
            if not isinstance(parent, str) or parent not in by_id or parent in visited:
                result.errors.append(f"{path}.part_bindings: missing parent or cycle")
                break
            visited.add(parent)
            parent = by_id[parent].get("parent_id")
    for key in animation.get("keyframes", []) if isinstance(animation.get("keyframes"), list) else []:
        if not isinstance(key, dict):
            continue
        for pose in key.get("poses", []) if isinstance(key.get("poses"), list) else []:
            if isinstance(pose, dict):
                part_id = pose.get("part_id")
                if not isinstance(part_id, str) or part_id not in by_id or not by_id[part_id].get("parent_id"):
                    result.errors.append(f"{path}.part_bindings: pose references an unknown joint part")


def validate_cinematic_animation(payload: Any) -> ValidationResult:
    result = ValidationResult()
    if not _header(payload, "cinematic_animation", result) or result.errors:
        return result
    cinematic_events.validate(payload, result.errors)
    cinematic_sounds.validate(payload, result.errors)
    seen: set[str] = set()
    rig_ids: set[str] = set()
    for group in ("actors", "animated_props", "cameras"):
        for index, entry in enumerate(_array(payload.get(group), group, result, MAX_ACTORS)):
            path = f"{group}[{index}]"
            if not isinstance(entry, dict):
                result.errors.append(f"{path}: expected a track object")
                continue
            _entry_id(entry, path, seen, result)
            track = entry.get("root_motion") if group == "actors" else entry
            clock = _track(track, payload, path, result, camera=group == "cameras", prop=group == "animated_props")
            if group == "actors":
                if not isinstance(entry.get("role"), str) or entry["role"] not in ACTOR_ROLES:
                    result.errors.append(f"{path}: invalid actor role")
                animation = entry.get("animation")
                _merge(result, validate_animation_payload(animation), path + ".animation")
                if isinstance(animation, dict):
                    _bindings(entry, animation, path, result)
                    rig_id = animation.get("rig_id")
                    if isinstance(rig_id, str):
                        if rig_id in rig_ids:
                            result.errors.append(f"{path}: duplicate rig identifier")
                        rig_ids.add(rig_id)
                    if animation.get("fps") != payload.get("fps"):
                        result.errors.append(f"{path}: actor FPS differs from common FPS")
                    keys = animation.get("keyframes")
                    previous = -math.inf
                    for key in keys if isinstance(keys, list) else []:
                        if isinstance(key, dict):
                            frame, time = key.get("frame"), key.get("time")
                            fps, start = payload.get("fps"), payload.get("frame_start")
                            if (not isinstance(frame, int) or isinstance(frame, bool)
                                    or not _is_number(time) or time < 0 or time <= previous):
                                result.errors.append(f"{path}.animation: invalid or unordered frame/time")
                            else:
                                previous = time
                                if (_is_number(fps) and fps > 0 and isinstance(start, int)
                                        and abs(time-(frame-start)/fps) > 1e-6):
                                    result.errors.append(f"{path}.animation: pose sample differs from the common scene clock")
                            for pose in key.get("poses", []) if isinstance(key.get("poses"), list) else []:
                                if isinstance(pose, dict):
                                    rigid_cframe(pose.get("transform"), path + ".pose.transform", result)
                    if isinstance(track, dict) and track.get("root_part_id") != animation.get("root_part_id"):
                        result.errors.append(f"{path}: root motion references another root part")
    if not isinstance(payload.get("export_camera"), bool):
        result.errors.append("export_camera: expected a boolean")
    if payload.get("export_camera") and not payload.get("cameras"):
        result.errors.append("Camera export is enabled but no camera track was exported")
    _atmosphere(payload, result, seen, animation=True)
    _lights(payload, result, seen, animation=True)
    _effects(payload, result, seen, animation=True)
    if not any(payload.get(k) for k in ("lights", "atmosphere", "sounds", "effects")) and all(payload.get(group) == [] for group in ("actors", "animated_props", "cameras")):
        result.errors.append(tr('Нет анимации для экспорта: добавьте персонажа, подвижный предмет или камеру. Окружение обратно не экспортируется.'))
    players = [actor for actor in payload.get("actors", []) if isinstance(actor, dict) and actor.get("role") == "PLAYER_PLACEHOLDER"] if isinstance(payload.get("actors"), list) else []
    if len(players) > 1:
        result.errors.append(tr('Для одной катсцены поддерживается один риг игрока; остальные риги используйте как NPC'))
    if "player_start" in payload:
        start = payload["player_start"]
        if not isinstance(start, dict):
            result.errors.append("player_start: expected local start transform")
        else:
            if not any(actor.get("id") == start.get("actor_id") for actor in players):
                result.errors.append("player_start: must reference the player actor")
            rigid_cframe(start.get("cframe"), "player_start.cframe", result)
    player_ids = {actor["id"] for actor in players if isinstance(actor.get("id"), str)}
    for group in ("actors", "animated_props", "cameras"):
        for entry in payload.get(group, []) if isinstance(payload.get(group), list) else []:
            if not isinstance(entry, dict):
                continue
            track = entry.get("root_motion", {}) if group == "actors" else entry
            for key in track.get("keyframes", []) if isinstance(track, dict) and isinstance(track.get("keyframes"), list) else []:
                if isinstance(key, dict) and "player_actor_id" in key:
                    if group != "cameras" or not isinstance(key["player_actor_id"], str) or key["player_actor_id"] not in player_ids:
                        result.errors.append("player_actor_id: camera sample must reference the player actor")
    return result
