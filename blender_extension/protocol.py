"""Validation for Roblox Rig Bridge protocol v1.

This module deliberately has no Blender dependency so it can be tested with a
normal Python interpreter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Iterable


PROTOCOL_VERSION = 1
MAX_GEOMETRY_JSON_BYTES = 64 * 1024 * 1024
MAX_PARTS = 2_000
MAX_MOTORS = 1_999
MAX_VERTICES_PER_PART = 60_000
MAX_FACES_PER_PART = 20_000
MAX_KEYFRAMES = 10_000
MAX_RETARGET_BONES = 256
MAX_TEXTURES = 32
MAX_TEXTURE_DIMENSION = 1_024
MAX_TEXTURE_BASE64_CHARS = 12 * 1024 * 1024
# Repeated meshes take very little space on the wire, but each Blender copy
# needs both a vertex array and three corner records per source triangle.
MAX_REFERENCED_ELEMENTS = 16_000_000
DECAL_FACES = frozenset(("Front", "Back", "Left", "Right", "Top", "Bottom"))


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    referenced_elements: int = 0

    def count_reference(self, elements: int) -> None:
        previous = self.referenced_elements
        self.referenced_elements += elements
        if previous <= MAX_REFERENCED_ELEMENTS < self.referenced_elements:
            self.errors.append("geometry_ref: too many repeated vertices and corners. Transfer a smaller selection.")

    @property
    def ok(self) -> bool:
        return not self.errors

    def require_valid(self) -> None:
        if self.errors:
            raise ProtocolError(self.errors, self.warnings)


class ProtocolError(ValueError):
    def __init__(self, errors: Iterable[str], warnings: Iterable[str] = ()) -> None:
        self.errors = list(errors)
        self.warnings = list(warnings)
        super().__init__("; ".join(self.errors))


def _is_number(value: Any) -> bool:
    try:
        return (isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(float(value)))
    except OverflowError:
        return False


def _required_string(
    value: Any, path: str, result: ValidationResult
) -> str | None:
    if not isinstance(value, str) or not value.strip():
        result.errors.append(f"{path}: expected a non-empty string")
        return None
    return value


def _vector(
    value: Any,
    path: str,
    result: ValidationResult,
    *,
    positive: bool = False,
) -> bool:
    if not isinstance(value, list) or len(value) != 3:
        result.errors.append(f"{path}: expected an array of 3 finite numbers")
        return False
    if not all(_is_number(component) for component in value):
        result.errors.append(f"{path}: contains a non-finite number")
        return False
    if positive and any(float(component) <= 0.0 for component in value):
        result.errors.append(f"{path}: all components must be greater than zero")
        return False
    return True


def _cframe(value: Any, path: str, result: ValidationResult) -> bool:
    if not isinstance(value, list) or len(value) != 12:
        result.errors.append(
            f"{path}: expected 12 CFrame components (x,y,z,R00..R22)"
        )
        return False
    if not all(_is_number(component) for component in value):
        result.errors.append(f"{path}: contains a non-finite number")
        return False
    return True


def _validate_geometry(
    geometry: Any, path: str, result: ValidationResult
) -> None:
    if geometry is None:
        return
    if not isinstance(geometry, dict):
        result.errors.append(f"{path}: expected an object")
        return

    vertices = geometry.get("vertices")
    faces = geometry.get("faces")
    if not isinstance(vertices, list) or not isinstance(faces, list):
        result.errors.append(f"{path}: vertices and faces must be arrays")
        return
    if len(vertices) > MAX_VERTICES_PER_PART:
        result.errors.append(
            f"{path}.vertices: limit is {MAX_VERTICES_PER_PART}"
        )
    if len(faces) > MAX_FACES_PER_PART:
        result.errors.append(f"{path}.faces: limit is {MAX_FACES_PER_PART}")

    for index, vertex in enumerate(vertices):
        _vector(vertex, f"{path}.vertices[{index}]", result)

    vertex_count = len(vertices)
    for index, face in enumerate(faces):
        face_path = f"{path}.faces[{index}]"
        if (
            not isinstance(face, list)
            or len(face) != 3
            or not all(isinstance(item, int) and not isinstance(item, bool) for item in face)
        ):
            result.errors.append(f"{face_path}: expected 3 integer vertex indices")
            continue
        if any(item < 0 or item >= vertex_count for item in face):
            result.errors.append(f"{face_path}: vertex index is out of range")

    uvs = geometry.get("uvs")
    if uvs is not None:
        if not isinstance(uvs, list) or len(uvs) != len(faces):
            result.errors.append(
                f"{path}.uvs: expected one 3-corner UV array per face"
            )
        else:
            for face_index, face_uvs in enumerate(uvs):
                if not isinstance(face_uvs, list) or len(face_uvs) != 3:
                    result.errors.append(
                        f"{path}.uvs[{face_index}]: expected 3 UV coordinates"
                    )
                    continue
                for corner_index, uv in enumerate(face_uvs):
                    if (
                        not isinstance(uv, list)
                        or len(uv) != 2
                        or not all(_is_number(component) for component in uv)
                    ):
                        result.errors.append(
                            f"{path}.uvs[{face_index}][{corner_index}]: "
                            "expected 2 finite numbers"
                        )
    if "smooth" in geometry and not isinstance(geometry.get("smooth"), bool):
        result.errors.append(f"{path}.smooth: expected a boolean")
    for field, width in (("normals", 3), ("colors", 4)):
        if field not in geometry:
            continue
        layer = geometry[field]
        if not isinstance(layer, dict):
            result.errors.append(f"{path}.{field}: expected an indexed corner layer")
            continue
        values, corners = layer.get("values"), layer.get("corners")
        if (not isinstance(values, list) or len(values) > len(faces) * 3
                or any(not isinstance(v, list) or len(v) != width or not all(_is_number(n) for n in v) for v in values)):
            result.errors.append(f"{path}.{field}.values: invalid corner values")
        elif (not isinstance(corners, list) or len(corners) != len(faces)
              or any(not isinstance(f, list) or len(f) != 3
                     or any(type(i) is not int or not -1 <= i < len(values) for i in f) for f in corners)):
            result.errors.append(f"{path}.{field}.corners: invalid corner indices")


def _validate_geometry_refs(entries: list, path: str, result: ValidationResult) -> None:
    """Only direct references to unskinned geometry in the same group are valid."""
    sources = {}
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        mesh = entry.get("geometry")
        if (isinstance(mesh, dict) and "skin" not in mesh and not entry.get("skinned")
                and entry.get("class_name") != "Bone" and "geometry_ref" not in entry
                and isinstance(mesh.get("vertices"), list) and isinstance(mesh.get("faces"), list)
                and mesh["vertices"] and mesh["faces"]):
            sources[entry["id"]] = len(mesh["vertices"]) + 3 * len(mesh["faces"])
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or "geometry_ref" not in entry:
            continue
        ref = entry["geometry_ref"]
        if (not isinstance(ref, str) or ref not in sources or "geometry" in entry
                or entry.get("skinned") or entry.get("class_name") == "Bone"):
            result.errors.append(f"{path}[{index}].geometry_ref: expected a direct rigid mesh reference")
        else:
            result.count_reference(sources[ref])


def resolved_geometry(entries: list[dict]) -> list[dict]:
    """Shallow copies keep the validated packet compact for caching and archives."""
    sources = {entry["id"]: entry["geometry"] for entry in entries if "geometry" in entry}
    return [{**entry, "geometry": sources[entry["geometry_ref"]]} if "geometry_ref" in entry else entry
            for entry in entries]


def _validate_skin(part, part_by_id, parent_of, result):
    host = part.get("skin_host_id", part["id"])
    if "skin_host_id" in part:
        if (not isinstance(host, str) or host not in part_by_id
                or part_by_id[host].get("class_name") == "Bone"
                or part.get("class_name") != "MeshPart" or part.get("skinned") is not True
                or not any(parent_of.get(key) == host and node.get("class_name") == "Bone"
                           for key, node in part_by_id.items())):
            result.errors.append(f"{part['id']}.skin_host_id: expected a skeleton host in the same rig")
            return
    geometry = part.get("geometry")
    if not isinstance(geometry, dict) or "skin" not in geometry:
        return
    skin = geometry["skin"]
    label = f"{part['name'] if 'name' in part else part['id']}.geometry.skin"
    if not isinstance(skin, dict) or not isinstance(skin.get("bones"), list):
        result.errors.append(f"{label}: expected a bone palette and vertex weights")
        return
    palette = skin["bones"]
    if (not palette or len(palette) > MAX_PARTS or not all(isinstance(b, str) for b in palette)
            or len(set(palette)) != len(palette)):
        result.errors.append(f"{label}: invalid bone palette")
        return
    for bone in palette:
        if bone == part["id"] and part.get("skinned") is True and part.get("class_name") == "MeshPart":
            continue
        cursor, seen = bone, set()
        while cursor not in seen and part_by_id.get(cursor, {}).get("class_name") == "Bone":
            seen.add(cursor)
            cursor = parent_of.get(cursor)
        if not seen or cursor != host:
            result.errors.append(f"{label}: bone {bone!r} does not belong to this mesh")
            return
    weights, vertices = skin.get("weights"), geometry.get("vertices")
    if not isinstance(weights, list) or not isinstance(vertices, list) or len(weights) != len(vertices):
        result.errors.append(f"{label}: expected one weight list per vertex")
        return
    for i, row in enumerate(weights):
        if (not isinstance(row, list) or len(row) > len(palette)
                or any(not isinstance(pair, list) or len(pair) != 2 or type(pair[0]) is not int
                       or not 0 <= pair[0] < len(palette) or not _is_number(pair[1])
                       or not 0 < pair[1] <= 1 for pair in row)
                or len({p[0] for p in row}) != len(row)):
            result.errors.append(f"{label}.weights[{i}]: invalid bone index or weight")
            return


def _validate_surface(part, path, result):
    if "classic_clothing" in part:
        _validate_decals(part["classic_clothing"], path + ".classic_clothing", result)
    surface = part.get("surface_appearance")
    if surface is None:
        return
    base = path + ".surface_appearance"
    if not isinstance(surface, dict):
        result.errors.append(base + ": expected an object")
        return
    if "color" in surface and _vector(surface["color"], base + ".color", result):
        if any(not 0 <= v <= 1 for v in surface["color"]):
            result.errors.append(base + ".color: components must be in 0..1")
    if "alpha_mode" in surface:
        _required_string(surface["alpha_mode"], base + ".alpha_mode", result)
    for key in ("normal_ref", "roughness_ref", "metalness_ref"):
        if key in surface:
            _required_string(surface[key], base + "." + key, result)


def _validate_decals(decals: Any, path: str, result: ValidationResult) -> None:
    if not isinstance(decals, list):
        result.errors.append(f"{path}: expected an array")
        return
    for index, decal in enumerate(decals):
        decal_path = f"{path}[{index}]"
        if not isinstance(decal, dict):
            result.errors.append(f"{decal_path}: expected an object")
            continue
        face = decal.get("face")
        if "classic_region" in decal and decal["classic_region"] not in ("Left", "Right", "Torso"):
            result.errors.append(decal_path + ".classic_region: unknown template region")
        if not isinstance(face, str) or face not in DECAL_FACES:
            result.errors.append(f"{decal_path}.face: expected a Roblox face")
        _required_string(decal.get("texture_ref"), f"{decal_path}.texture_ref", result)
        if "texture_id" in decal and not isinstance(decal["texture_id"], str):
            result.errors.append(f"{decal_path}.texture_id: expected a string")
        if "color" in decal:
            _vector(decal["color"], f"{decal_path}.color", result)
        if "tile" in decal:
            tile = decal["tile"]
            if (not isinstance(tile, list) or len(tile) != 4 or not all(_is_number(v) for v in tile)
                    or min(tile[:2]) <= 0):
                result.errors.append(f"{decal_path}.tile: expected positive U/V sizes and two offsets")
        transparency = decal.get("transparency", 0)
        if not _is_number(transparency) or not 0 <= float(transparency) <= 1:
            result.errors.append(f"{decal_path}.transparency: expected a number from 0 to 1")
        order = decal.get("z_index", 1)
        if not isinstance(order, int) or isinstance(order, bool):
            result.errors.append(f"{decal_path}.z_index: expected an integer")


def validate_rig_payload(payload: Any) -> ValidationResult:
    result = ValidationResult()
    if not isinstance(payload, dict):
        result.errors.append("payload: expected an object")
        return result

    if payload.get("protocol_version") != PROTOCOL_VERSION:
        result.errors.append(
            "protocol_version: unsupported version "
            f"{payload.get('protocol_version')!r}; expected {PROTOCOL_VERSION}"
        )
    if payload.get("kind") != "rig":
        result.errors.append("kind: expected 'rig'")

    _required_string(payload.get("correlation_id"), "correlation_id", result)
    _required_string(payload.get("rig_id"), "rig_id", result)
    _required_string(payload.get("name"), "name", result)
    root_part_id = _required_string(
        payload.get("root_part_id"), "root_part_id", result
    )

    parts = payload.get("parts")
    motors = payload.get("motors")
    if not isinstance(parts, list):
        result.errors.append("parts: expected an array")
        parts = []
    if not isinstance(motors, list):
        result.errors.append("motors: expected an array")
        motors = []
    if not parts:
        result.errors.append("parts: at least one BasePart is required")
    if not motors:
        result.errors.append("motors: at least one Motor6D is required")
    if len(parts) > MAX_PARTS:
        result.errors.append(f"parts: limit is {MAX_PARTS}")
    if len(motors) > MAX_MOTORS:
        result.errors.append(f"motors: limit is {MAX_MOTORS}")

    part_ids: set[str] = set()
    part_by_id: dict[str, dict[str, Any]] = {}
    texture_ids: set[str] = set()
    textures = payload.get("textures", [])
    if not isinstance(textures, list):
        result.errors.append("textures: expected an array")
        textures = []
    elif len(textures) > MAX_TEXTURES:
        result.errors.append(f"textures: limit is {MAX_TEXTURES}")
    for texture_index, texture in enumerate(textures):
        texture_path = f"textures[{texture_index}]"
        if not isinstance(texture, dict):
            result.errors.append(f"{texture_path}: expected an object")
            continue
        texture_id = _required_string(
            texture.get("id"), f"{texture_path}.id", result
        )
        if texture_id:
            if texture_id in texture_ids:
                result.errors.append(
                    f"{texture_path}.id: duplicate id {texture_id!r}"
                )
            texture_ids.add(texture_id)
        width = texture.get("width")
        height = texture.get("height")
        for key, value in (("width", width), ("height", height)):
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < 1
                or value > MAX_TEXTURE_DIMENSION
            ):
                result.errors.append(
                    f"{texture_path}.{key}: expected an integer from 1 to "
                    f"{MAX_TEXTURE_DIMENSION}"
                )
        encoded = texture.get("rgba_base64")
        if not isinstance(encoded, str) or not encoded:
            result.errors.append(
                f"{texture_path}.rgba_base64: expected a non-empty string"
            )
        elif len(encoded) > MAX_TEXTURE_BASE64_CHARS:
            result.errors.append(
                f"{texture_path}.rgba_base64: encoded texture is too large"
            )

    for index, part in enumerate(parts):
        path = f"parts[{index}]"
        if not isinstance(part, dict):
            result.errors.append(f"{path}: expected an object")
            continue
        part_id = _required_string(part.get("id"), f"{path}.id", result)
        _required_string(part.get("name"), f"{path}.name", result)
        _required_string(part.get("class_name"), f"{path}.class_name", result)
        _vector(part.get("size"), f"{path}.size", result, positive=True)
        _cframe(part.get("cframe"), f"{path}.cframe", result)
        if "color" in part:
            _vector(part.get("color"), f"{path}.color", result)
        _validate_surface(part, path, result)
        if "decals" in part:
            _validate_decals(part["decals"], f"{path}.decals", result)
        if "material" in part:
            _required_string(part.get("material"), f"{path}.material", result)
        if "reflectance" in part:
            reflectance = part.get("reflectance")
            if (
                not _is_number(reflectance)
                or float(reflectance) < 0.0
                or float(reflectance) > 1.0
            ):
                result.errors.append(
                    f"{path}.reflectance: expected a number from 0 to 1"
                )
        if "texture_ref" in part:
            texture_ref = _required_string(
                part.get("texture_ref"), f"{path}.texture_ref", result
            )
            if texture_ref and texture_ref not in texture_ids:
                result.warnings.append(
                    f"{path}.texture_ref: embedded pixels are unavailable; "
                    "body color will be used"
                )
        visual = part.get("visual")
        if visual is not None:
            if not isinstance(visual, dict):
                result.errors.append(f"{path}.visual: expected an object")
            else:
                _required_string(
                    visual.get("kind"), f"{path}.visual.kind", result
                )
                _required_string(
                    visual.get("mesh_type"),
                    f"{path}.visual.mesh_type",
                    result,
                )
                if "mesh_id" in visual and visual.get("mesh_id") != "":
                    _required_string(
                        visual.get("mesh_id"),
                        f"{path}.visual.mesh_id",
                        result,
                    )
                if "scale" in visual:
                    _vector(
                        visual.get("scale"), f"{path}.visual.scale", result
                    )
                if "offset" in visual:
                    _vector(
                        visual.get("offset"), f"{path}.visual.offset", result
                    )
        if part_id:
            if part_id in part_ids:
                result.errors.append(f"{path}.id: duplicate id {part_id!r}")
            else:
                part_ids.add(part_id)
                part_by_id[part_id] = part
        _validate_geometry(part.get("geometry"), f"{path}.geometry", result)

    _validate_geometry_refs(parts, "parts", result)
    if root_part_id and root_part_id not in part_ids:
        result.errors.append("root_part_id: does not reference a serialized part")

    motor_ids: set[str] = set()
    parent_of: dict[str, str] = {}
    children: dict[str, list[str]] = {}
    for index, motor in enumerate(motors):
        path = f"motors[{index}]"
        if not isinstance(motor, dict):
            result.errors.append(f"{path}: expected an object")
            continue
        motor_id = _required_string(motor.get("id"), f"{path}.id", result)
        _required_string(motor.get("name"), f"{path}.name", result)
        part0_id = _required_string(
            motor.get("part0_id"), f"{path}.part0_id", result
        )
        part1_id = _required_string(
            motor.get("part1_id"), f"{path}.part1_id", result
        )
        _cframe(motor.get("c0"), f"{path}.c0", result)
        _cframe(motor.get("c1"), f"{path}.c1", result)

        if motor_id:
            if motor_id in motor_ids:
                result.errors.append(f"{path}.id: duplicate id {motor_id!r}")
            motor_ids.add(motor_id)
        if part0_id and part0_id not in part_ids:
            result.errors.append(f"{path}.part0_id: unknown part {part0_id!r}")
        if part1_id and part1_id not in part_ids:
            result.errors.append(f"{path}.part1_id: unknown part {part1_id!r}")
        if part0_id and part1_id:
            if part0_id == part1_id:
                result.errors.append(f"{path}: Part0 and Part1 are the same part")
            previous_parent = parent_of.get(part1_id)
            if previous_parent is not None:
                result.errors.append(
                    f"{path}.part1_id: part already has parent {previous_parent!r}"
                )
            else:
                parent_of[part1_id] = part0_id
                children.setdefault(part0_id, []).append(part1_id)

    for part in part_by_id.values():
        _validate_skin(part, part_by_id, parent_of, result)

    # A parent chain is enough to detect cycles in this single-parent graph.
    for part_id in parent_of:
        visited: set[str] = set()
        cursor = part_id
        while cursor in parent_of:
            if cursor in visited:
                result.errors.append(
                    f"motors: cycle detected at part {cursor!r}"
                )
                break
            visited.add(cursor)
            cursor = parent_of[cursor]

    if root_part_id:
        if root_part_id in parent_of:
            result.errors.append("root_part_id: root part has an incoming Motor6D")
        reachable: set[str] = {root_part_id}
        stack = [root_part_id]
        while stack:
            current = stack.pop()
            for child in children.get(current, []):
                if child not in reachable:
                    reachable.add(child)
                    stack.append(child)
        motor_parts = set(parent_of) | set(parent_of.values())
        disconnected = sorted(motor_parts - reachable)
        if disconnected:
            result.errors.append(
                "motors: parts are disconnected from root: "
                + ", ".join(disconnected[:10])
            )
        loose = part_ids - reachable
        for identifier, part in part_by_id.items():
            if "rigid_parent_id" in part:
                parent = part["rigid_parent_id"]
                if (identifier in reachable or not isinstance(parent, str) or parent not in reachable
                        or part_by_id.get(parent, {}).get("class_name") == "Bone"):
                    result.errors.append(f"{identifier}.rigid_parent_id: expected an articulated host part")
                loose.discard(identifier)
        static_parts = sorted(loose)
        if static_parts:
            result.warnings.append(
                f"{len(static_parts)} part(s) are not controlled by Motor6D "
                "and will be attached to the root bone"
            )

    return result


def validate_animation_payload(payload: Any) -> ValidationResult:
    return _validate_animation(payload, "animation")


def validate_retarget_animation_payload(payload: Any) -> ValidationResult:
    return _validate_animation(payload, "retarget_animation")


def _validate_animation(payload: Any, kind: str) -> ValidationResult:
    result = ValidationResult()
    if not isinstance(payload, dict):
        result.errors.append("payload: expected an object")
        return result

    if payload.get("protocol_version") != PROTOCOL_VERSION:
        result.errors.append(
            "protocol_version: unsupported version "
            f"{payload.get('protocol_version')!r}; expected {PROTOCOL_VERSION}"
        )
    if payload.get("kind") != kind:
        result.errors.append(f"kind: expected {kind!r}")
    _required_string(payload.get("correlation_id"), "correlation_id", result)
    bone_ids: set[str] | None = None
    if kind == "retarget_animation":
        bone_ids = set()
        bones = payload.get("bones")
        if not isinstance(bones, list) or not 1 <= len(bones) <= MAX_RETARGET_BONES:
            result.errors.append(f"bones: expected 1–{MAX_RETARGET_BONES} source bones")
            return result
        for index, bone in enumerate(bones):
            path = f"bones[{index}]"
            if not isinstance(bone, dict):
                result.errors.append(f"{path}: expected an object")
                continue
            name = _required_string(bone.get("name"), f"{path}.name", result)
            if name in bone_ids:
                result.errors.append(f"{path}.name: duplicate source bone")
            if name:
                bone_ids.add(name)
            if not isinstance(bone.get("deform"), bool):
                result.errors.append(f"{path}.deform: expected a boolean")
            if "target_part" in bone:
                _required_string(bone["target_part"], f"{path}.target_part", result)
            _cframe(bone.get("rest"), f"{path}.rest", result)
    else:
        _required_string(payload.get("rig_id"), "rig_id", result)
    _required_string(payload.get("name"), "name", result)
    _required_string(payload.get("priority"), "priority", result)

    fps = payload.get("fps")
    if not _is_number(fps) or float(fps) <= 0:
        result.errors.append("fps: expected a finite number greater than zero")
    if not isinstance(payload.get("loop"), bool):
        result.errors.append("loop: expected a boolean")

    keyframes = payload.get("keyframes")
    if not isinstance(keyframes, list) or not keyframes:
        result.errors.append("keyframes: expected a non-empty array")
        return result
    if len(keyframes) > MAX_KEYFRAMES:
        result.errors.append(f"keyframes: limit is {MAX_KEYFRAMES}")

    previous_time = -1.0
    for key_index, keyframe in enumerate(keyframes):
        path = f"keyframes[{key_index}]"
        if not isinstance(keyframe, dict):
            result.errors.append(f"{path}: expected an object")
            continue
        time_value = keyframe.get("time")
        if not _is_number(time_value) or float(time_value) < 0:
            result.errors.append(f"{path}.time: expected a non-negative number")
        elif float(time_value) < previous_time:
            result.errors.append(f"{path}.time: keyframes must be sorted")
        else:
            previous_time = float(time_value)

        poses = keyframe.get("poses")
        if not isinstance(poses, list):
            result.errors.append(f"{path}.poses: expected an array")
            continue
        seen_parts: set[str] = set()
        for pose_index, pose in enumerate(poses):
            pose_path = f"{path}.poses[{pose_index}]"
            if not isinstance(pose, dict):
                result.errors.append(f"{pose_path}: expected an object")
                continue
            part_id = _required_string(
                pose.get("part_id"), f"{pose_path}.part_id", result
            )
            _cframe(pose.get("transform"), f"{pose_path}.transform", result)
            if part_id:
                if part_id in seen_parts:
                    result.errors.append(
                        f"{pose_path}.part_id: duplicate pose for {part_id!r}"
                    )
                seen_parts.add(part_id)
        if bone_ids is not None and seen_parts != bone_ids:
            result.errors.append(f"{path}.poses: expected one pose for each source bone")
    return result


def validate_camera_animation_payload(payload: Any) -> ValidationResult:
    result = ValidationResult()
    if not isinstance(payload, dict):
        result.errors.append("payload: expected an object")
        return result
    if payload.get("protocol_version") != PROTOCOL_VERSION:
        result.errors.append(
            "protocol_version: unsupported version "
            f"{payload.get('protocol_version')!r}; expected {PROTOCOL_VERSION}"
        )
    if payload.get("kind") != "camera_animation":
        result.errors.append("kind: expected 'camera_animation'")
    _required_string(payload.get("correlation_id"), "correlation_id", result)
    _required_string(payload.get("name"), "name", result)
    mode = payload.get("mode")
    if mode not in {"WORLD", "TARGET", "FIRST_PERSON"}:
        result.errors.append(
            "mode: expected WORLD, TARGET, or FIRST_PERSON"
        )
    if mode in {"TARGET", "FIRST_PERSON"}:
        _required_string(
            payload.get("reference_part_name"),
            "reference_part_name",
            result,
        )
    fps = payload.get("fps")
    if not _is_number(fps) or float(fps) <= 0:
        result.errors.append("fps: expected a finite number greater than zero")
    if not isinstance(payload.get("loop"), bool):
        result.errors.append("loop: expected a boolean")

    keyframes = payload.get("keyframes")
    if not isinstance(keyframes, list) or not keyframes:
        result.errors.append("keyframes: expected a non-empty array")
        return result
    if len(keyframes) > MAX_KEYFRAMES:
        result.errors.append(f"keyframes: limit is {MAX_KEYFRAMES}")
    previous_time = -1.0
    for index, keyframe in enumerate(keyframes):
        path = f"keyframes[{index}]"
        if not isinstance(keyframe, dict):
            result.errors.append(f"{path}: expected an object")
            continue
        time_value = keyframe.get("time")
        if not _is_number(time_value) or float(time_value) < 0:
            result.errors.append(f"{path}.time: expected a non-negative number")
        elif float(time_value) < previous_time:
            result.errors.append(f"{path}.time: keyframes must be sorted")
        else:
            previous_time = float(time_value)
        _cframe(keyframe.get("cframe"), f"{path}.cframe", result)
        if "cut" in keyframe and not isinstance(keyframe["cut"], bool):
            result.errors.append(f"{path}.cut: camera cuts must be boolean")
        fov = keyframe.get("field_of_view")
        if not _is_number(fov) or not 1.0 <= float(fov) <= 120.0:
            result.errors.append(
                f"{path}.field_of_view: expected a number from 1 to 120"
            )
    return result


def validate_payload(payload: Any) -> ValidationResult:
    if isinstance(payload, dict):
        if payload.get("kind") == "cinematic_scene" or payload.get("kind") == "cinematic_animation":
            from .cinematic_protocol import validate_scene_payload, validate_cinematic_animation
            return (validate_scene_payload(payload) if payload["kind"] == "cinematic_scene"
                    else validate_cinematic_animation(payload))
        if payload.get("kind") == "animation":
            return validate_animation_payload(payload)
        if payload.get("kind") == "retarget_animation":
            return validate_retarget_animation_payload(payload)
        if payload.get("kind") == "camera_animation":
            return validate_camera_animation_payload(payload)
    return validate_rig_payload(payload)
