"""Scene-local cinematic import/export, composed with the legacy rig pipeline."""

from __future__ import annotations

from .ui_language import tr
from contextlib import contextmanager
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
import math
import uuid
import base64
import zlib
from typing import Any

import bpy
from mathutils import Matrix

CINEMATIC_SENSOR_HEIGHT = 24.0
MEMBER_ROLES = ("ACTOR", "PROP", "CAMERA")

from .animation_export import export_active_action, _components
from .cinematic_sampling import MAX_SCENE_SAMPLES, TrackWriter, sync_transitions
from .camera_export import _part_pose_builder, _components as camera_components
from .cinematic_protocol import (
    ACTOR_ROLES, IDENTITY_CFRAME, SCENE_VERSION, sample_frames, apply_player_start,
    validate_scene_payload, validate_cinematic_animation,
)
from .matrix_codec import roblox_to_blender_matrix, roblox_camera_to_blender_matrix
from .geometry import geometry_source
from .protocol import ValidationResult, resolved_geometry
from .rig_import import (
    import_rig, decode_metadata, decode_rig_data, encode_metadata, _create_visual_mesh,
    _create_embedded_images, _create_material,
)
from . import cinematic_retarget as retarget
from . import cinematic_camera, cinematic_lights, cinematic_vfx
from . import cinematic_props
from . import cinematic_rigid_props
from . import cinematic_lifecycle as lifecycle


def _matrix(components: list[float], scale: float, *, camera: bool = False) -> Matrix:
    convert = roblox_camera_to_blender_matrix if camera else roblox_to_blender_matrix
    return Matrix(convert(components, scale))


def studio_basis(rotation):
    """Map the stored scene-local axes to Studio's horizontal plane in Blender."""
    if rotation is None:
        return Matrix.Identity(4)
    # Re-orthogonalize the serialized floats. There is no world translation.
    return _matrix([0, 0, 0, *rotation], 1.).to_quaternion().to_matrix().to_4x4()


def studio_frame(origin):
    """User placement after cancelling the reference model's display rotation."""
    return origin.matrix_world @ studio_basis(origin.get("rrb_studio_rotation")).transposed()


def orient_scene(origin, rotation):
    # One common parent for actors, scenery, cameras, and the scene-local OBJ.
    # Export already factors its world matrix out of every sampled transform.
    basis = studio_basis(rotation)
    basis.translation = origin.matrix_basis.translation
    origin.matrix_basis = basis
    origin["rrb_studio_rotation"] = [float(n) for n in rotation]


def _tag(obj: bpy.types.Object, scene_id: str, role: str, identifier: str) -> None:
    invalidate_display()
    obj["rrb_scene_id"] = scene_id
    obj["rrb_scene_role"] = role
    obj["rrb_scene_object_id"] = identifier


def object_scene_id(obj):
    while obj:
        identifier = obj.get("rrb_scene_id") or obj.get("rrb_attachment_scene")
        if identifier:
            return identifier
        obj = obj.parent
    return None


def _collection(parent: bpy.types.Collection, name: str, scene_id: str, role: str) -> bpy.types.Collection:
    collection = bpy.data.collections.new(name)
    parent.children.link(collection)
    collection["rrb_scene_id"] = scene_id
    collection["rrb_scene_role"] = role
    return collection


def scene_origin(scene: bpy.types.Scene | None = None) -> bpy.types.Object:
    scene = scene or bpy.context.scene
    active_id = scene.get("rrb_active_cinematic")
    origins = [obj for obj in _origins(scene)
               if active_id is None or obj.get("rrb_scene_id") == active_id]
    if len(origins) != 1:
        raise ValueError(tr('Импортируйте сцену из Studio либо выберите её объект и откройте сцену через «Дополнительно»'))
    return origins[0]


def scene_collection(origin, role):
    """Resolve beneath this origin, never in orphaned collections from an old import."""
    roots = [c for c in origin.users_collection if c.get("rrb_scene_role") == "SCENE"]
    for root in roots:
        for collection in (root, *root.children_recursive):
            if collection.get("rrb_scene_role") == role and collection.get("rrb_scene_id") == origin["rrb_scene_id"]:
                return collection
    raise ValueError(tr('В сцене отсутствует коллекция {}; восстановите удалённую иерархию', role))


def _origins(scene):
    if _panel_entries is not None:
        return _display_index(scene)[0].get("ORIGIN", ())
    return (obj for obj in scene.objects if obj.get("rrb_scene_role") == "ORIGIN")


def cinematic_origins(scene=None):
    return sorted(_origins(scene or bpy.context.scene),
                  key=lambda obj: obj.get("rrb_scene_name") or obj.name)


def remember_timeline(origin, scene=None):
    scene = scene or bpy.context.scene
    origin["rrb_timeline"] = json.dumps([scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base,
                                       scene.frame_current, scene.frame_subframe])


def activate_scene(origin, scene=None):
    from . import cinematic_sounds
    scene = scene or bpy.context.scene
    previous = next((o for o in cinematic_origins(scene) if o.get("rrb_scene_id") == scene.get("rrb_active_cinematic")), None)
    if previous and previous != origin:
        remember_timeline(previous, scene)
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    scene["rrb_active_cinematic"] = origin["rrb_scene_id"]
    cinematic_sounds.activate(scene, origin["rrb_scene_id"])
    if origin.get("rrb_timeline"):
        timeline = json.loads(origin["rrb_timeline"])
        start, end, fps, base = timeline[:4]
        scene.frame_start, scene.frame_end = int(start), int(end)
        scene.render.fps, scene.render.fps_base = int(fps), float(base)
        if len(timeline) > 4:
            scene.frame_set(int(timeline[4]), subframe=float(timeline[5]))
    for obj in scene.objects:
        if obj.name not in bpy.context.view_layer.objects:
            continue
        identifier = obj.get("rrb_scene_id") or obj.get("rrb_attachment_scene")
        cursor = obj.parent
        while not identifier and cursor:
            identifier = cursor.get("rrb_scene_id") or cursor.get("rrb_attachment_scene")
            cursor = cursor.parent
        if identifier and obj.get("rrb_scene_role") != "ORIGIN":
            if identifier != origin["rrb_scene_id"]:
                if "rrb_switch_hidden" not in obj:
                    obj["rrb_switch_hidden"] = obj.hide_get()
                obj.hide_set(True)
                obj.select_set(False)
            elif "rrb_switch_hidden" in obj:
                obj.hide_set(bool(obj["rrb_switch_hidden"]))
                del obj["rrb_switch_hidden"]
    cameras = role_objects(origin, "CAMERA")
    scene.camera = next(iter(cameras), None)
    active = bpy.context.view_layer.objects.active
    if active and active.hide_get():
        bpy.context.view_layer.objects.active = next(iter(role_objects(origin, "ACTOR") or role_objects(origin, "PROP")), None)
    bpy.context.view_layer.update()


def cached_scene(scene, scene_id=None):
    sources = json.loads(scene.get("rrb_cinematic_sources", "{}"))
    wanted = scene_id or scene.get("rrb_active_cinematic")
    encoded = sources.get(wanted) or scene.get("rrb_last_cinematic_source")
    if not encoded:
        raise ValueError(tr('Сначала экспортируйте сцену из Roblox Studio'))
    try:
        payload = json.loads(zlib.decompress(base64.b64decode(encoded)).decode("utf-8"))
    except (ValueError, zlib.error) as exc:
        raise ValueError(tr('Сохранённый пакет повреждён; повторите экспорт из Studio')) from exc
    if wanted and payload["scene_id"] != wanted:
        raise ValueError(tr('Для выбранной сцены нет сохранённого пакета; экспортируйте её из Studio'))
    return payload


def role_objects(origin: bpy.types.Object, role: str) -> list[bpy.types.Object]:
    scene_id = origin.get("rrb_scene_id")
    if _panel_entries is not None and role in _DISPLAY_ROLES:
        objects = _display_index(bpy.context.scene)[0].get(role, ())
        return [obj for obj in objects if obj.get("rrb_scene_id") == scene_id]
    return [obj for obj in bpy.context.scene.objects
            if obj.get("rrb_scene_role") == role and obj.get("rrb_scene_id") == scene_id]


def expected_members(origin):
    """Read the stable export IDs used by old and new .blend files."""
    raw = json.loads(origin.get("rrb_expected_members", "{}"))
    if not isinstance(raw, dict):
        raise ValueError(tr('Список записей катсцены повреждён'))
    result = {}
    for role in MEMBER_ROLES:
        ids = raw.get(role, [])
        if not isinstance(ids, list) or any(not isinstance(item, str) or not item for item in ids):
            raise ValueError(tr('Список записей катсцены повреждён'))
        result[role] = list(dict.fromkeys(ids))
    return result


def _member_names(origin):
    try:
        names = json.loads(origin.get("rrb_member_names", "{}"))
    except (ValueError, TypeError):
        return {}
    return names if isinstance(names, dict) else {}


def remember_member(origin, obj):
    role, identifier = obj["rrb_scene_role"], obj["rrb_scene_object_id"]
    expected = expected_members(origin)
    if identifier not in expected[role]:
        expected[role].append(identifier)
        origin["rrb_expected_members"] = json.dumps(expected)
    names = _member_names(origin)
    if names.get(identifier) != obj.name:
        names[identifier] = obj.name
        origin["rrb_member_names"] = json.dumps(names, ensure_ascii=False)


def remember_member_names(origin):
    names = _member_names(origin)
    updated = {**names, **{obj["rrb_scene_object_id"]: obj.name for role in MEMBER_ROLES
                           for obj in role_objects(origin, role) if obj.get("rrb_scene_object_id")}}
    if updated != names:
        origin["rrb_member_names"] = json.dumps(updated, ensure_ascii=False)


def _actor_records(origin):
    return json.loads(origin.get("rrb_actor_sources", "{}"))


# Rig data is keyed by the exact serialized value. Operators and export
# always read fresh, mutable data.
_panel_metadata = lru_cache(maxsize=16)(decode_rig_data)
_panel_records = lru_cache(maxsize=4)(json.loads)
_panel_entries = None
_DISPLAY_ROLES = frozenset((*MEMBER_ROLES, "ORIGIN", "TERRAIN", "VFX", "LIGHT", "ATMOSPHERE"))
_display_cache = None


@bpy.app.handlers.persistent
def invalidate_display(*_args):
    global _display_cache
    _display_cache = None


class _DisplayCache:
    """Only plain values survive a redraw. Never retain RNA objects across undo."""

    def __init__(self, stamp):
        self.stamp = stamp
        self.names, self.bounds, self.estimates = [], {}, {}

    def scan(self, scene):
        roles = {}
        for obj in scene.objects:
            role = obj.get("rrb_scene_role")
            if role in _DISPLAY_ROLES:
                roles.setdefault(role, []).append(obj)
                self.names.append((obj.name, obj.as_pointer(), role))
            if obj.get("rrb_geometry_source") == "bounds":
                owner = obj.get("rrb_scene_id")
                self.bounds[owner] = self.bounds.get(owner, 0) + 1
            # Object.children itself walks all objects once per actor.
            if obj.get("rrb_weight_source") == "estimated" and obj.parent:
                parent = obj.parent.as_pointer()
                self.estimates[parent] = self.estimates.get(parent, 0) + 1
        return roles

    def resolve(self):
        roles = {}
        for name, pointer, role in self.names:
            obj = bpy.data.objects.get(name)
            if obj is None or obj.as_pointer() != pointer or obj.get("rrb_scene_role") != role:
                # Renames may happen without an evaluated transform update.
                return None
            roles.setdefault(role, []).append(obj)
        return roles


def _display_index(scene):
    """One pass for all panel sections, even with nested RNA callbacks."""
    global _display_cache
    key = ("objects", scene.as_pointer())
    if key not in _panel_entries:
        stamp = (key[1], len(scene.objects))
        roles = _display_cache.resolve() if _display_cache and _display_cache.stamp == stamp else None
        if roles is None:
            cache = _DisplayCache(stamp)
            roles = cache.scan(scene)
            _display_cache = cache
        _panel_entries[key] = roles, _display_cache
    return _panel_entries[key]


def panel_counts(scene):
    """Read the counters captured alongside the live members of this snapshot."""
    with panel_snapshot():
        return _display_index(scene)[1]


@contextmanager
def panel_snapshot():
    """Share live lookups between the panel, RNA getters and enum lists."""
    global _panel_entries
    if _panel_entries is not None:
        yield
        return
    _panel_entries = {}
    try:
        yield
    finally:
        # Do not retain Blender object pointers across frame changes or undo.
        _panel_entries = None


def clear_panel_cache():
    invalidate_display()
    _panel_metadata.cache_clear()
    _panel_records.cache_clear()


def _actor_source_key(identifier):
    return "rrb_actor_source_" + hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:32]


def _actor_record(name, role, rig):
    return {"name": name, "role": role, "target": retarget.actor_template(rig)}


def remember_actor_role(origin, actor):
    records = _actor_records(origin)
    identifier = actor.get("rrb_scene_object_id")
    if identifier in records and records[identifier]["role"] != actor.get("rrb_actor_role"):
        records[identifier]["role"] = actor["rrb_actor_role"]
        origin["rrb_actor_sources"] = json.dumps(records, ensure_ascii=False)


def actor_entries(origin):
    """Resolve participant identity, target skeleton and evaluated source separately."""
    if _panel_entries is None:
        return _resolve_actors(origin, _actor_records(origin), False)
    key = origin.as_pointer()
    if key not in _panel_entries:
        records = _panel_records(origin.get("rrb_actor_sources", "{}"))
        _panel_entries[key] = _resolve_actors(origin, records, True)
    return _panel_entries[key]


def _resolve_actors(origin, records, display):
    expected = expected_members(origin)["ACTOR"]
    originals = {obj.get("rrb_scene_object_id"): obj for obj in role_objects(origin, "ACTOR")}
    identifiers = dict.fromkeys([*expected, *originals])
    entries = []
    for identifier in identifiers:
        original = originals.get(identifier)
        record = records.get(identifier, {})
        if original is None and not record:
            continue
        name = record.get("name") or (original.get("rrb_roblox_name", original.name) if original else identifier)
        role = original.get("rrb_actor_role") if original else record.get("role")
        source = origin.get(_actor_source_key(identifier)) if record.get("custom") else original
        target, rig, error = record.get("target"), None, ""
        foreign = bool(record.get("custom") or source and retarget.is_foreign(source))
        ignored = frozenset(record.get("ignored", ()))
        try:
            if source is None or source.name not in bpy.context.scene.objects:
                raise ValueError(tr('Источник анимации отсутствует. Выберите Armature или восстановите исходный риг.'))
            if source.type != "ARMATURE":
                raise ValueError(tr('Источником анимации должен быть Armature'))
            if record.get("custom"):
                rig = retarget.calibrated_actor(source, target, record.get("bones", {}), ignored=ignored)
            else:
                rig = (_panel_metadata(source.get("rrb_metadata_zlib_b64"))
                       if display and not foreign else retarget.metadata(source))
                target = target or retarget.actor_template(rig)
                rig = retarget.animation_skeleton(rig, ignored)
            if rig.get("coordinate_space") != "SCENE_LOCAL":
                raise ValueError(tr('Повторите импорт скелета из Roblox Studio для локальных координат'))
            for bone in rig["bone_name_by_part"].values():
                if source.pose.bones.get(bone) is None:
                    raise ValueError(tr('Удалена или переименована обязательная кость {}', f'{bone!r}'))
        except (ValueError, KeyError, TypeError) as exc:
            error, rig = str(exc), None
        names = {part["name"].casefold().replace(" ", "") for part in (target or {}).get("parts", [])}
        rig_type = ("R15" if {"lowertorso", "uppertorso", "leftlowerarm", "rightlowerleg"} <= names
                    else "R6" if {"torso", "leftarm", "rightarm", "leftleg", "rightleg", "head"} <= names
                    else "Bone" if any(part["class_name"] == "Bone" for part in (target or {}).get("parts", [])) else "Motor6D")
        entries.append(dict(id=identifier, name=name, role=role, original=original, source=source,
                            target=target, rig=rig, foreign=foreign, error=error, rig_type=rig_type,
                            custom=bool(record.get("custom")), mapping=record.get("bones", {}), ignored=ignored))
    return entries


def member_records(origin):
    """Resolve live objects independently of names and keep missing IDs visible."""
    expected, names = expected_members(origin), _member_names(origin)
    actors = {entry["id"]: entry for entry in actor_entries(origin)}
    for role in MEMBER_ROLES:
        objects = {}
        for obj in role_objects(origin, role):
            identifier = obj.get("rrb_scene_object_id")
            if identifier:
                objects.setdefault(identifier, []).append(obj)
        for identifier in dict.fromkeys([*expected[role], *objects]):
            matches = objects.get(identifier, [])
            obj = matches[0] if matches else None
            actor = actors.get(identifier) if role == "ACTOR" else None
            source = actor["source"] if actor else None
            if source and source.name in bpy.context.scene.objects and (obj is None or not actor["error"]):
                obj = source
            name = obj.name if obj else actor["name"] if actor else names.get(identifier) or identifier[:12]
            yield dict(role=role, id=identifier, name=name, object=obj, actor=actor, duplicate=len(matches) > 1)


def forget_missing_member(origin, role, identifier):
    record = next((row for row in member_records(origin) if row["role"] == role and row["id"] == identifier), None)
    if record is None or record["object"] is not None:
        raise ValueError(tr('Можно убрать запись только отсутствующего объекта'))
    if role == "ACTOR":
        cameras = [camera.name for camera in role_objects(origin, "CAMERA")
                   if cinematic_camera.binding_config(camera).get("actor_id") == identifier]
        props = [obj.name for obj in bpy.context.scene.objects if cinematic_props.prop_object(obj)
                 and obj.get("rrb_scene_id") == origin["rrb_scene_id"]
                 and identifier in cinematic_props.attachment_actor_ids(obj)]
        if cameras or props:
            raise ValueError(tr('Сначала смените или снимите привязку у: ') + ", ".join(cameras + props))
        actors = _actor_records(origin)
        actors.pop(identifier, None)
        origin["rrb_actor_sources"] = json.dumps(actors, ensure_ascii=False)
        for key in (_actor_source_key(identifier), "rrb_player_actor_id"):
            if key in origin and (key != "rrb_player_actor_id" or origin[key] == identifier):
                del origin[key]
    _forget_member_ids(origin, role, {identifier})


def _forget_member_ids(origin, role, identifiers):
    expected, names = expected_members(origin), _member_names(origin)
    expected[role] = [identifier for identifier in expected[role] if identifier not in identifiers]
    for identifier in identifiers:
        names.pop(identifier, None)
    origin["rrb_expected_members"] = json.dumps(expected)
    origin["rrb_member_names"] = json.dumps(names, ensure_ascii=False)


def actor_entry(origin, identifier):
    entry = next((entry for entry in actor_entries(origin) if entry["id"] == identifier), None)
    if entry is None:
        raise ValueError(tr('Участник катсцены больше не существует'))
    return entry


def actor_parts_at_frame(entry, scale):
    if entry["error"]:
        raise ValueError(entry["error"])
    source, rig = entry["source"], entry["rig"]
    if entry["foreign"]:
        return retarget.source_parts_at_frame(source, rig, scale)
    evaluated = source.evaluated_get(bpy.context.evaluated_depsgraph_get())
    part_pose = _part_pose_builder(evaluated, rig, scale)
    return {identifier: part_pose(identifier) for identifier in rig["bone_name_by_part"]}


def set_actor_source(origin, identifier, source, bones=None, *, ignored=()):
    entry = actor_entry(origin, identifier)
    if source == entry["original"]:
        source = None
    target = entry["target"]
    if not target:
        raise ValueError(tr('Целевой скелет отсутствует; восстановите участника из Roblox Studio'))
    ignored = sorted(set(ignored))
    if source is not None:
        if source.type != "ARMATURE" or source.name not in bpy.context.scene.objects:
            raise ValueError(tr('Выберите Armature из текущей сцены Blender'))
        if object_scene_id(source) not in {None, origin["rrb_scene_id"]}:
            raise ValueError(tr('Риг принадлежит другой катсцене'))
        bones = dict(bones) if bones is not None else retarget.guess_actor_bones(target, source)
        retarget.calibrated_actor(source, target, bones, ignored=ignored)
        scales = source.matrix_world.to_scale()
        if min(scales) <= 0 or max(scales) - min(scales) > 1e-4:
            raise ValueError(tr('Сторонний риг требует положительный равномерный масштаб'))
    else:
        retarget.animation_skeleton(target, ignored)
        if entry["original"] is None:
            _restore_actor_reference(origin, entry)
        else:
            native = retarget.animation_skeleton(retarget.metadata(entry["original"]), ignored)
            for bone in native["bone_name_by_part"].values():
                if bone not in entry["original"].pose.bones:
                    raise ValueError(tr('Удалена или переименована обязательная кость {}', f'{bone!r}'))
    records = _actor_records(origin)
    record = {**records.get(identifier, {}), "name": entry["name"], "role": entry["role"],
              "target": target, "custom": source is not None, "bones": bones or {}, "ignored": ignored}
    key = _actor_source_key(identifier)
    previous_records, previous_source = origin.get("rrb_actor_sources"), origin.get(key)
    def refresh():
        for module in (cinematic_camera, cinematic_props, cinematic_lights):
            rebind = getattr(module, "refresh_actor_bindings", None)
            if rebind:
                rebind(origin, identifier)
    try:
        if source is not None:
            origin[key] = source
        elif key in origin:
            del origin[key]
        records[identifier] = record
        origin["rrb_actor_sources"] = json.dumps(records, ensure_ascii=False)
        refresh()
    except Exception:
        if previous_records is None:
            if "rrb_actor_sources" in origin:
                del origin["rrb_actor_sources"]
        else:
            origin["rrb_actor_sources"] = previous_records
        if previous_source is not None:
            origin[key] = previous_source
        elif key in origin:
            del origin[key]
        refresh()
        raise
    return actor_entry(origin, identifier)


def _set_parent(obj: bpy.types.Object, parent: bpy.types.Object, local: Matrix) -> None:
    obj.parent = parent
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_basis = local


def _texture_refs(node):
    if "texture_ref" in node:
        yield node["texture_ref"]
    for layer in (*node.get("decals", ()), *node.get("classic_clothing", ())):
        yield layer["texture_ref"]
    for key, value in sorted((node.get("surface_appearance") or {}).items()):
        if key.endswith("_ref"):
            yield value


def _visual_versions(group):
    """Compare appearance separately from transforms. Hash shared mesh/texture data once."""
    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    textures = {item["id"]: digest(item) for item in group.get("textures", ())}
    meshes = {}
    def version(node):
        record = {k: v for k, v in node.items() if k not in {
            "local_transform", "id", "parent_id", "roblox_path", "name", "geometry_ref", "geometry"}}
        if node.get("geometry"):
            key = id(node["geometry"])
            if key not in meshes:
                meshes[key] = digest(node["geometry"])
            record["mesh"] = meshes[key]
        record["images"] = [textures.get(key) for key in _texture_refs(node)]
        return digest(record)
    return version


def _import_visual_group(group: dict, collection: bpy.types.Collection,
                         parent: bpy.types.Object, scene_id: str, role: str,
                         scale: float, log=None, *, existing=None, refresh=None) -> int:
    """Install missing nodes under the actual handles, including nested scenery."""
    existing = existing or {}
    nodes = resolved_geometry(group["nodes"])
    if not refresh and all(n["id"] in existing for n in nodes):
        return 0
    objects = {}
    transforms = {}
    images = None
    version = _visual_versions(group)

    def new_mesh(node):
        nonlocal images
        if images is None:
            if existing:
                # A new untextured prop should not duplicate a whole room of packed textures.
                parts = [n for n in nodes if "size" in n and (n["id"] not in existing or
                         (refresh and existing[n["id"]].get("rrb_visual_version") != version(n)))]
                refs = {ref for part in parts for ref in _texture_refs(part)}
                images = _create_embedded_images({"nodes": parts, "textures": [
                    entry for entry in group.get("textures", ()) if entry["id"] in refs]}, log, None)
            else:
                images = _create_embedded_images(group, log, None)
        part = {**node, "cframe": node["local_transform"]}
        mesh = _create_visual_mesh(part, Matrix.Identity(4), scale)
        mesh.materials.append(_create_material(part, images))
        return mesh

    for node in nodes:
        key = node["id"]
        transforms[key] = _matrix(node["local_transform"], scale)
        if key in existing:
            objects[key] = existing[key]
            continue
        if "size" in node:
            obj = bpy.data.objects.new(node["name"], new_mesh(node))
            obj.color = obj.data.materials[0].diffuse_color
            obj["rrb_part_id"] = key
            obj["rrb_geometry_source"] = geometry_source(node)
            obj["rrb_visual_version"] = version(node)
        else:
            obj = bpy.data.objects.new(node["name"], None)
            obj.empty_display_type = "PLAIN_AXES"
        collection.objects.link(obj)
        _tag(obj, scene_id, role, key)
        obj["rrb_roblox_name"] = node["name"]
        obj["rrb_roblox_path"] = node["roblox_path"]
        obj["rrb_class_name"] = node["class_name"]
        obj["rrb_reference_transform"] = json.dumps(node["local_transform"])
        obj.hide_select = role == "ENVIRONMENT"
        objects[key] = obj
    parent_scene = _matrix(group["local_transform"], scale) if "local_transform" in group else Matrix.Identity(4)
    for node in nodes:
        key = node["id"]
        if key in existing and not refresh:
            continue
        # Props use the animated handle directly even when Studio nests Parts.
        parent_id = None if role == "PROP_VISUAL" else node.get("parent_id")
        anchor = objects[parent_id] if parent_id else parent
        reference = transforms[parent_id] if parent_id else parent_scene
        local = reference.inverted() @ transforms[key]
        if key in existing:
            refresh(objects[key], node, anchor, local, version, new_mesh)
        else:
            _set_parent(objects[key], anchor, local)
    return len(objects) - len(existing)


def _import_prop(origin, prop, props):
    handle = bpy.data.objects.new(prop["name"], None)
    props.objects.link(handle)
    handle.empty_display_type = "CUBE"
    _tag(handle, origin["rrb_scene_id"], "PROP", prop["id"])
    _set_parent(handle, origin, _matrix(prop["local_transform"], origin["rrb_stud_scale"]))
    return handle


def repair_prop_parents() -> int:
    """Flatten old Studio prop visuals once, preserving their local bases and keys on the handle."""
    changes = []
    for obj in bpy.data.objects:
        if obj.get("rrb_scene_role") != "PROP_VISUAL" or obj.parent is None:
            continue
        parent = obj.parent
        if parent.get("rrb_scene_role") != "PROP_VISUAL":
            continue
        scene_id = obj.get("rrb_scene_id")
        inverse = obj.matrix_parent_inverse.copy()
        node = obj
        while node and node.get("rrb_scene_role") == "PROP_VISUAL":
            # Leave hand-built, linked, constrained or independently keyed hierarchies alone.
            if (not scene_id or node.get("rrb_scene_id") != scene_id or "rrb_reference_transform" not in node
                    or node.library or node.override_library or node.parent_type != "OBJECT"
                    or node.animation_data or node.constraints):
                break
            if node != obj:
                inverse = node.matrix_parent_inverse @ node.matrix_basis @ inverse
            node = node.parent
        if node and node.get("rrb_scene_role") == "PROP" and node.get("rrb_scene_id") == scene_id:
            changes.append((obj, node, inverse))
    for obj, handle, inverse in changes:
        obj.parent = handle
        obj.matrix_parent_inverse = inverse
    return len(changes)


def missing_camera_ids(origin):
    present = {obj.get("rrb_scene_object_id") for obj in role_objects(origin, "CAMERA")}
    return [identifier for identifier in expected_members(origin)["CAMERA"] if identifier not in present]


def forget_missing_cameras(origin):
    missing = set(missing_camera_ids(origin))
    if missing:
        _forget_member_ids(origin, "CAMERA", missing)
    return len(missing)


def _register_camera(origin, camera, identifier=None, *, replace_id=None):
    if identifier is None and replace_id is None:
        missing = missing_camera_ids(origin)
        replace_id = missing[0] if len(missing) == 1 else None
    if replace_id:
        # A replacement keeps the track ID and its own Blender animation helpers.
        previous = camera.get("rrb_scene_object_id") if camera.get("rrb_scene_role") == "CAMERA" else None
        owner = camera.get("rrb_camera_helper_owner") or previous or str(uuid.uuid4())
        camera["rrb_camera_helper_owner"] = owner
        if previous and previous != replace_id:
            _forget_member_ids(origin, "CAMERA", {previous})
    _tag(camera, origin["rrb_scene_id"], "CAMERA", replace_id or identifier or str(uuid.uuid4()))
    remember_member(origin, camera)
    origin["rrb_export_camera"] = True
    bpy.context.scene.camera = camera


def add_camera(origin: bpy.types.Object, name: str = "CinematicCamera",
               transform: list[float] | None = None, field_of_view: float = 70.0,
               identifier: str | None = None) -> bpy.types.Object:
    collection = scene_collection(origin, "CAMERAS")
    data = bpy.data.cameras.new(name)
    data.type = "PERSP"
    data.sensor_fit = "VERTICAL"
    data.sensor_height = CINEMATIC_SENSOR_HEIGHT
    data.lens = data.sensor_height / (2 * math.tan(math.radians(field_of_view) / 2))
    data.lens_unit = "FOV"
    obj = bpy.data.objects.new(name, data)
    # Keep the driver input on the Object to avoid a camera-data dependency
    # cycle. New cinematic cameras use a fixed vertical 24 mm sensor.
    obj["rrb_cinematic_fov"] = float(field_of_view)
    obj.id_properties_ui("rrb_cinematic_fov").update(
        min=1.0, max=120.0, soft_min=1.0, soft_max=120.0,
        description=tr('Вертикальный угол обзора в градусах. Наведите курсор и нажмите I для ключа'))
    driver = data.driver_add("lens").driver
    driver.type = "SCRIPTED"
    variable = driver.variables.new()
    variable.name, variable.type = "fov", "SINGLE_PROP"
    target = variable.targets[0]
    target.id_type, target.id, target.data_path = "OBJECT", obj, '["rrb_cinematic_fov"]'
    driver.expression = f"{CINEMATIC_SENSOR_HEIGHT} / (2 * tan(min(120, max(1, fov)) * pi / 360))"
    collection.objects.link(obj)
    local = _matrix(transform or IDENTITY_CFRAME, origin["rrb_stud_scale"], camera=True)
    if transform is None:
        local = studio_basis(origin.get("rrb_studio_rotation")).transposed() @ local
    _set_parent(obj, origin, local)
    _register_camera(origin, obj, identifier)
    cinematic_camera.organize_channels(obj, prepare=True)
    for selected in bpy.context.selected_objects:
        selected.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return obj


def adopt_camera(origin: bpy.types.Object, camera: bpy.types.Object, *, replace_id=None) -> bpy.types.Object:
    """Register a native camera without replacing its lens, Action or channels."""
    if camera.type != "CAMERA" or camera.data.type != "PERSP":
        raise ValueError(tr('Выберите перспективную Blender-камеру'))
    if camera.name not in bpy.context.scene.objects:
        raise ValueError(tr('Выберите камеру из текущей сцены Blender'))
    if camera.get("rrb_scene_id") not in {None, origin["rrb_scene_id"]}:
        raise ValueError(tr('Камера принадлежит другой катсцене'))
    if replace_id is not None:
        if replace_id not in missing_camera_ids(origin):
            raise ValueError(tr('Эта запись камеры уже используется'))
        previous = camera.get("rrb_scene_object_id")
        if previous and any(obj != camera and obj.get("rrb_scene_object_id") == previous
                            for obj in role_objects(origin, "CAMERA")):
            raise ValueError(tr('У выбранной камеры общий идентификатор с другой. Выберите камеру с отдельной записью'))
    if camera.get("rrb_scene_role") == "CAMERA":
        cinematic_camera.prepare_fov(camera)
        if replace_id:
            _register_camera(origin, camera, replace_id=replace_id)
        return camera
    cursor = camera.parent
    while cursor and cursor != origin:
        if cursor.animation_data or cursor.constraints:
            raise ValueError(tr('У камеры анимированный родитель вне сцены; создайте новую камеру'))
        cursor = cursor.parent
    basis = camera.matrix_basis.copy()
    old_parent = camera.parent.matrix_world.copy() if camera.parent else Matrix.Identity(4)
    inverse = camera.matrix_parent_inverse.copy() if camera.parent else Matrix.Identity(4)
    camera.parent = origin
    camera.matrix_parent_inverse = origin.matrix_world.inverted() @ old_parent @ inverse
    camera.matrix_basis = basis
    cinematic_camera.prepare_fov(camera)
    camera["rrb_external_member"] = True
    # Keep the user's collection ownership, just as for a foreign player rig.
    # Scene membership is explicit metadata + a coordinate parent, not ownership.
    _register_camera(origin, camera, replace_id=replace_id)
    bpy.context.view_layer.update()
    return camera


def _import_actor_reference(origin, actor, target, log=None):
    armature = import_rig(actor["rig"], stud_scale=origin["rrb_stud_scale"], move_to_origin=False, log=log)
    armature["rrb_actor_role"] = actor["role"]
    armature["rrb_roblox_name"] = actor["name"]
    scene_id = origin["rrb_scene_id"]
    _tag(armature, scene_id, "ACTOR", actor["id"])
    _set_parent(armature, origin, armature.matrix_world.copy())
    rig_collection = armature.users_collection[0]
    target.children.link(rig_collection)
    bpy.context.scene.collection.children.unlink(rig_collection)
    rig_collection["rrb_scene_id"] = scene_id
    rig_collection["rrb_scene_role"] = "ACTOR_VISUALS"
    for mesh in rig_collection.objects:
        if mesh != armature:
            _tag(mesh, scene_id, "ACTOR_VISUAL", f"{actor['id']}:{mesh.get('rrb_part_id')}")
            _set_parent(mesh, armature, Matrix.Identity(4))
    return armature


def _restore_actor_reference(origin, entry):
    scene = bpy.context.scene
    payload = cached_scene(scene, origin["rrb_scene_id"])
    original = next((actor for actor in payload["actors"] if actor["id"] == entry["id"]), None)
    if original is None:
        raise ValueError(tr('В пакете Studio нет этого исходного рига. Импортируйте его заново.'))
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        raise ValueError(tr('Для восстановления исходного рига перейдите в Object Mode'))
    actor = {**original, "role": entry["role"]}
    target = scene_collection(origin, "ANIMATED_PROPS" if entry["role"] == "ANIMATED_PROP" else "ACTORS")
    existing = {
        obj.get("rrb_scene_object_id"): obj for obj in role_objects(origin, "ACTOR_VISUAL")
        if obj.get("rrb_scene_object_id", "").startswith(entry["id"] + ":") and obj.type == "MESH"
    }
    restored = _import_actor_reference(origin, actor, target)
    # An animator may delete only Armature and leave the exact OBJ skin behind.
    # Reconnect those objects and discard only their freshly generated duplicates.
    for generated in list(restored.children):
        previous = existing.get(generated.get("rrb_scene_object_id"))
        if previous is None:
            continue
        modifier = next((item for item in previous.modifiers if item.type == "ARMATURE"), None)
        if modifier is None:
            continue
        modifier.object = restored
        _set_parent(previous, restored, Matrix.Identity(4))
        bpy.data.objects.remove(generated, do_unlink=True)
    bpy.context.view_layer.update()
    return restored


def add_scene_media(origin, payload, *, validated=False, include_vfx_count=False):
    """Merge missing Studio references without re-importing animated geometry."""
    from . import cinematic_sounds as sound
    if not validated:
        validate_scene_payload(payload).require_valid()
    scene = bpy.context.scene
    if origin["rrb_scene_id"] != payload["scene_id"]:
        raise ValueError(tr("Выберите ту же катсцену, что и в Studio."))
    known = {ob["rrb_scene_object_id"] for ob in cinematic_lights._lights(origin)}
    lights = [v for v in payload.get("lights", ()) if v["id"] not in known]
    sky = [v for v in payload.get("atmosphere", ()) if v["id"] not in known]
    known_fx = {obj["rrb_scene_object_id"] for obj in role_objects(origin, "VFX")}
    effects = [item for item in payload.get("effects", ()) if item["id"] not in known_fx]
    if len(known_fx) + len(effects) > cinematic_vfx.MAX_EFFECTS:
        raise ValueError(tr("В катсцене больше 256 эффектов."))
    local = sound.rows(scene, origin)
    used = {row.get("source_id") for row in local if row.get("source_id")}
    pool = [row for row in local if not row.get("source_id")]
    add, matches = [], []
    for cue in payload.get("sounds", ()):
        if cue.get("source_id") in used:
            continue
        # Preserve retimed markers from earlier versions, including repeated IDs.
        hit = next((i for i, row in enumerate(pool) if row["asset_id"] == cue["asset_id"]), None)
        if hit is not None:
            matched = pool.pop(hit)
            if cue.get("source_id") and "_marker" in matched:
                matches.append((matched["_marker"], cue["source_id"]))
            continue
        start = scene.frame_start + round((cue["frame"]-payload["frame_start"])*sound.fps(scene)/payload["fps"])
        end = (scene.frame_end if cue["end_frame"] == payload["frame_end"] else
               min(scene.frame_end, start + round((cue["end_frame"]-cue["frame"])*sound.fps(scene)/payload["fps"])))
        if not scene.frame_start <= start < end <= scene.frame_end:
            raise ValueError(tr("Звук {} вне диапазона катсцены.",cue["name"]))
        add.append(dict(cue, frame=start, length=end-start))
    if len(local)+len(add)>sound.MAX_SOUNDS or len(role_objects(origin,"LIGHT"))+len(lights)>128 or len(role_objects(origin,"ATMOSPHERE"))+len(sky)>32:
        raise ValueError(tr("Превышен лимит источников света или звуков."))
    stores = (bpy.data.objects, bpy.data.lights, bpy.data.collections, bpy.data.actions, bpy.data.images)
    previous = [set(store) for store in stores]
    markers = []
    key = sound._key(origin)
    old = scene[key].to_dict() if key in scene else None
    try:
        cinematic_lights.import_records(origin, lights, source=payload)
        cinematic_lights.import_atmosphere(origin, sky)
        cinematic_vfx.import_records(origin, effects, payload, markers, merge=True)
        for marker, source_id in matches:
            # Preserve the original frame, trim, volume and any animated edits.
            serial = marker.name.rpartition(sound._tag(origin))[2][:-1]
            scene[key][serial]["source_id"] = source_id
        for cue in add:
            markers.append(sound._marker(scene,origin,cue["name"],cue))
        bpy.context.view_layer.update()
    except Exception:
        for marker in markers:
            scene.timeline_markers.remove(marker)
        if old is not None:
            scene[key] = old
        elif key in scene:
            del scene[key]
        for store, keep in zip(stores, previous):
            for obj in list(store):
                if obj not in keep:
                    store.remove(obj,do_unlink=True)
        raise
    counts = len(lights),len(sky),len(add)
    return counts + (len(effects),) if include_vfx_count else counts


def cache_source(scene, payload):
    # Compressed recovery source survives removal of a collection.
    encoded = encode_metadata(payload)
    sources = json.loads(scene.get("rrb_cinematic_sources", "{}"))
    sources[payload["scene_id"]] = encoded
    scene["rrb_last_cinematic_source"] = encoded
    scene["rrb_cinematic_sources"] = json.dumps(sources)


def import_cinematic_scene(payload: dict[str, Any], *, stud_scale: float = 1.0,
                           log=None) -> bpy.types.Object:
    validate_scene_payload(payload).require_valid()
    if not math.isfinite(stud_scale) or stud_scale <= 0:
        raise ValueError(tr('Масштаб stud должен быть конечным положительным числом'))
    scene = bpy.context.scene
    retained = lifecycle.recovery_members(scene, payload)
    if any(abs(obj.get("rrb_stud_scale", stud_scale)-stud_scale) > 1e-8 for obj in retained):
        raise ValueError(tr('Для восстановления сохранённого рига используйте прежний масштаб stud в настройках импорта'))
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        raise ValueError(tr('Перед импортом переключитесь в объектный режим'))
    stores = ("objects", "collections", "meshes", "armatures", "cameras", "lights", "materials", "images", "actions")
    before = {name: set(getattr(bpy.data, name)) for name in stores}
    old_timeline = (scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base)
    old_camera = scene.camera
    old_id = scene.get("rrb_active_cinematic")
    if old_id:
        previous_origin = next((obj for obj in cinematic_origins(scene) if obj.get("rrb_scene_id") == old_id), None)
        if previous_origin:
            remember_timeline(previous_origin, scene)
    old_selected = list(bpy.context.selected_objects)
    old_active = bpy.context.view_layer.objects.active
    old_cache = {key: scene.get(key) for key in ("rrb_last_cinematic_source", "rrb_cinematic_sources")}
    old_visibility = {obj: (obj.hide_get(), obj.get("rrb_switch_hidden")) for obj in scene.objects
                      if obj.name in bpy.context.view_layer.objects}
    undo_reconnect = None
    created_markers = []
    try:
        scene_id = payload["scene_id"]
        root = _collection(scene.collection, payload["name"], scene_id, "SCENE")
        actors = _collection(root, "ACTORS", scene_id, "ACTORS")
        environment = _collection(root, "ENVIRONMENT", scene_id, "ENVIRONMENT")
        props = _collection(root, "ANIMATED_PROPS", scene_id, "ANIMATED_PROPS")
        _collection(root, "CAMERAS", scene_id, "CAMERAS")
        origin = bpy.data.objects.new(payload["origin"].get("name", "SceneOrigin"), None)
        root.objects.link(origin)
        origin.empty_display_type = "ARROWS"
        _tag(origin, scene_id, "ORIGIN", payload["origin"]["id"])
        origin["rrb_stud_scale"] = stud_scale
        if "studio_rotation" in payload:
            orient_scene(origin, payload["studio_rotation"])
            bpy.context.view_layer.update()
        if payload.get("terrain_obj"):
            origin["rrb_terrain_expected"] = True
        origin["rrb_scene_name"] = payload["name"]
        origin["rrb_scene_version"] = SCENE_VERSION
        # Keep only identification/timing metadata, not a second copy of geometry,
        # textures, source world coordinates or rig frames.
        metadata = {key: deepcopy(payload[key]) for key in (
            "scene_id", "scene_version", "name", "fps", "frame_start", "frame_end",
            "duration", "origin", "export_camera")}
        origin["rrb_cinematic_metadata"] = encode_metadata(metadata)
        origin["rrb_export_camera"] = payload["export_camera"]
        origin["rrb_expected_members"] = json.dumps({
            "ACTOR": [entry["id"] for entry in payload["actors"]],
            "PROP": [entry["id"] for entry in payload["animated_props"]],
            "CAMERA": [entry["id"] for entry in payload["cameras"]],
        })
        origin["rrb_member_names"] = json.dumps({entry["id"]: entry["name"]
            for group in ("actors", "animated_props", "cameras") for entry in payload[group]}, ensure_ascii=False)
        origin["rrb_actor_sources"] = json.dumps({
            actor["id"]: _actor_record(actor["name"], actor["role"], actor["rig"])
            for actor in payload["actors"]
        }, ensure_ascii=False)
        for actor in payload["actors"]:
            target = props if actor["role"] == "ANIMATED_PROP" else actors
            _import_actor_reference(origin, actor, target, log)
            if actor["role"] == "PLAYER_PLACEHOLDER":
                origin["rrb_player_actor_id"] = actor["id"]
        _import_visual_group(payload["environment"], environment, origin,
                             scene_id, "ENVIRONMENT", stud_scale, log)
        for prop in payload["animated_props"]:
            handle = _import_prop(origin, prop, props)
            _import_visual_group(prop, props, handle, scene_id, "PROP_VISUAL", stud_scale, log)
        for camera in payload["cameras"]:
            add_camera(origin, camera["name"], camera["local_transform"],
                       camera["field_of_view"], camera["id"])
        bpy.context.view_layer.update()
        cinematic_lights.import_records(origin, payload.get("lights"))
        cinematic_lights.import_atmosphere(origin, payload.get("atmosphere"))
        cinematic_vfx.import_records(origin, payload.get("effects"), payload, created_markers)
        undo_reconnect = lifecycle.reconnect(origin, retained)
        for obj in retained:
            role = obj.get("rrb_scene_role")
            if role in MEMBER_ROLES:
                remember_member(origin, obj)
            if obj.get("rrb_actor_role") == "PLAYER_PLACEHOLDER" and role == "ACTOR":
                origin["rrb_player_actor_id"] = obj["rrb_scene_object_id"]
        origin["rrb_export_camera"] = payload["export_camera"] or any(obj.type == "CAMERA" for obj in retained)
        if not retained:
            scene.frame_start, scene.frame_end = payload["frame_start"], payload["frame_end"]
            scene.render.fps = max(1, int(round(payload["fps"])))
            scene.render.fps_base = scene.render.fps / payload["fps"]
        scene["rrb_active_cinematic"] = scene_id
        remember_timeline(origin, scene)
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        origin.hide_select = True
        editable = next((objects for role in ("ACTOR", "PROP", "CAMERA", "LIGHT", "VFX", "ATMOSPHERE")
                         if (objects := role_objects(origin, role))), [])
        if editable:
            editable[0].select_set(True)
            bpy.context.view_layer.objects.active = editable[0]
        else:
            bpy.context.view_layer.objects.active = None
        bpy.context.view_layer.update()
        if log:
            log("INFO", tr('Импортирована катсцена {} в локальных координатах', f"{payload['name']!r}"), payload["correlation_id"])
        # Kept on the Blender Scene, so deleting the imported hierarchy does not
        # consume the only copy. Compression avoids duplicating raw mesh/texture JSON.
        if payload["actors"] or payload["animated_props"] or payload["environment"]["nodes"] or payload.get("effects") or payload.get("terrain_obj"):
            cache_source(scene, payload)
        activate_scene(origin, scene)
        # Restore event metadata when opening a Studio copy in a fresh project.
        # Existing markers (including local edits) always take precedence.
        if payload.get("events") and not retained:
            from . import cinematic_events
            if not cinematic_events.rows(scene, origin):
                channels = {value: key for key, value in cinematic_events.CHANNELS.items()}
                for event in payload["events"]:
                    name = cinematic_events.marker_name(origin, event["name"], channels[event["channel"]], event["id"])
                    created_markers.append(scene.timeline_markers.new(name, frame=event["frame"]))
                origin["rrb_event_serial"] = max(event["id"] for event in payload["events"])
        if not retained and payload.get("sounds"):
            from . import cinematic_sounds
            cinematic_sounds.restore(scene, origin, payload, created_markers)
        return origin
    except Exception:
        for marker in created_markers:
            scene.timeline_markers.remove(marker)
        if undo_reconnect:
            undo_reconnect()
        if bpy.context.object and bpy.context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for name in stores:
            store = getattr(bpy.data, name)
            for data in list(store):
                if data not in before[name]:
                    store.remove(data, do_unlink=True)
        scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base = old_timeline
        scene.camera = old_camera
        if old_id is None:
            if "rrb_active_cinematic" in scene:
                del scene["rrb_active_cinematic"]
        else:
            scene["rrb_active_cinematic"] = old_id
        from . import cinematic_sounds
        cinematic_sounds.activate(scene, old_id)
        for key, value in old_cache.items():
            if value is None:
                if key in scene:
                    del scene[key]
            else:
                scene[key] = value
        for obj, (hidden, switched) in old_visibility.items():
            obj.hide_set(hidden)
            if switched is None:
                if "rrb_switch_hidden" in obj:
                    del obj["rrb_switch_hidden"]
            else:
                obj["rrb_switch_hidden"] = switched
        for obj in old_selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = old_active
        raise


def _rigid_object(obj: bpy.types.Object, result: ValidationResult, label: str) -> None:
    matrix = obj.matrix_world
    rotation = matrix.to_3x3()
    if any(not math.isfinite(float(v)) for row in matrix for v in row):
        result.errors.append(tr('{}: преобразование содержит некорректные числа', label))
    delta = rotation.transposed() @ rotation - Matrix.Identity(3)
    if max(abs(v) for row in delta for v in row) > 1e-4 or rotation.determinant() < 0:
        result.errors.append(tr('{}: уберите масштаб или скос: экспорт поддерживает только положение и поворот', label))


def _prop_transform(matrix: Matrix, name: str, frame: int):
    """Separate the prop's local dimensions from its rigid scene-space pose."""
    axes = matrix.to_3x3()
    if not all(math.isfinite(v) for row in matrix for v in row) or axes.determinant() <= 0:
        raise ValueError(tr('{} (кадр {}): задайте положительный масштаб предмета без отражения', name, frame))
    lengths = [axis.length for axis in axes.col]
    if min(lengths) <= 0 or not all(math.isfinite(v) for v in lengths):
        raise ValueError(tr('{} (кадр {}): задайте положительный масштаб предмета без отражения', name, frame))
    rotation = axes.normalized()
    error = rotation.transposed() @ rotation - Matrix.Identity(3)
    if max(abs(x) for row in error for x in row) > 1e-4:
        raise ValueError(tr('{} (кадр {}): скос предмета не поддерживается. Задайте одинаковый масштаб по всем осям', name, frame))
    rigid = rotation.to_4x4()
    rigid.translation = matrix.translation
    # Roblox Y points up, Blender Z points up. Size is a ratio, independent of stud scale.
    factors = [1.0 if abs(lengths[i]-1) < 1e-6 else round(lengths[i], 9) for i in (0, 2, 1)]
    return rigid, factors


def validate_blender_scene(origin: bpy.types.Object | None = None) -> ValidationResult:
    result = ValidationResult()
    try:
        origin = origin or scene_origin()
    except ValueError as exc:
        result.errors.append(str(exc))
        return result
    if origin.get("rrb_scene_role") != "ORIGIN" or origin.type != "EMPTY":
        result.errors.append(tr('Внутренняя система координат сцены повреждена'))
        return result
    _rigid_object(origin, result, "SceneOrigin")
    if origin.animation_data or origin.constraints:
        result.errors.append(tr('Анимируйте персонажей и камеру; внутреннее начало сцены должно оставаться неподвижным'))
    fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    if not 0 < fps <= 240:
        result.errors.append(tr('Частота кадров должна быть больше 0 и не выше 240'))
    scale = origin.get("rrb_stud_scale")
    if not isinstance(scale, (int, float)) or not math.isfinite(scale) or scale <= 0:
        result.errors.append(tr('Масштаб сцены должен быть конечным положительным числом'))
    identifiers: set[str] = set()
    rigs: set[str] = set()
    originals = role_objects(origin, "ACTOR")
    original_ids = [obj.get("rrb_scene_object_id") for obj in originals]
    if not all(original_ids) or len(original_ids) != len(set(original_ids)):
        result.errors.append(tr('У участников повторяется или отсутствует идентификатор'))
    try:
        actors = actor_entries(origin)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        result.errors.append(tr('Список участников повреждён: {}', exc))
        actors = []
    if sum(entry["role"] == "PLAYER_PLACEHOLDER" for entry in actors) > 1:
        result.errors.append(tr('Для катсцены можно назначить одного игрока'))
    for entry in actors:
        identifier, obj = entry["id"], entry["source"]
        identifiers.add(identifier)
        name = entry["name"]
        if entry["role"] not in ACTOR_ROLES:
            result.errors.append(tr('{}: неизвестная роль участника', name))
        if entry["error"]:
            result.errors.append(f"{name}: {entry['error']}")
            continue
        metadata = entry["rig"]
        if metadata["rig_id"] in rigs:
            result.errors.append(tr('{}: повторяющийся идентификатор скелета Roblox', name))
        rigs.add(metadata["rig_id"])
        reference = entry["original"]
        if reference and cinematic_props.prop_object(reference):
            try:
                cinematic_props.validate(reference)
            except ValueError as exc:
                result.errors.append(str(exc))
        if entry["foreign"]:
            scales = obj.matrix_world.to_scale()
            if min(scales) <= 0 or max(scales) - min(scales) > 1e-4:
                result.errors.append(tr('{}: сторонний риг требует положительный равномерный масштаб', name))
        else:
            _rigid_object(obj, result, name)
        if not entry["custom"] and isinstance(scale, (int, float)):
            if abs(obj.get("rrb_stud_scale", 1) - scale) > 1e-8:
                result.errors.append(tr('{}: масштаб персонажа отличается от масштаба сцены', name))
            parent = obj.parent
            while parent is not None and parent != origin:
                parent = parent.parent
            if parent != origin:
                result.errors.append(tr('{}: объект отключён от системы координат сцены', name))
    for obj in role_objects(origin, "VFX"):
        identifier = obj.get("rrb_scene_object_id")
        if not identifier or identifier in identifiers:
            result.errors.append(tr('{}: повторяющийся или отсутствующий идентификатор', obj.name))
        identifiers.add(identifier)
        if obj.get("rrb_vfx_kind") not in cinematic_vfx.VFX_FIELDS or any(
                cinematic_vfx.PREFIX + field not in obj for field in cinematic_vfx.fields(obj)):
            result.errors.append(tr("Восстановите параметры эффекта «{}».", obj.name))
    for obj in role_objects(origin, "LIGHT"):
        identifier = obj.get("rrb_scene_object_id")
        if not identifier or identifier in identifiers:
            result.errors.append(tr('{}: повторяющийся или отсутствующий идентификатор', obj.name))
        identifiers.add(identifier)
        try:
            cinematic_lights.validate(origin, obj)
        except ValueError as exc:
            result.errors.append(str(exc))
    for role in ("PROP", "CAMERA"):
        for obj in role_objects(origin, role):
            if cinematic_props.prop_object(obj):
                try:
                    cinematic_props.validate(obj)
                except ValueError as exc:
                    result.errors.append(str(exc))
            identifier = obj.get("rrb_scene_object_id")
            if not identifier or identifier in identifiers:
                result.errors.append(tr('{}: повторяющийся или отсутствующий идентификатор', obj.name))
            identifiers.add(identifier)
            cursor = obj.parent
            while cursor and cursor != origin:
                cursor = cursor.parent
            if cursor != origin:
                result.errors.append(tr('{}: объект отключён от системы координат сцены', obj.name))
            if role == "PROP":
                try:
                    _prop_transform(obj.matrix_world, obj.name, bpy.context.scene.frame_current)
                except ValueError as exc:
                    result.errors.append(str(exc))
            else:
                _rigid_object(obj, result, obj.name)
            if role == "CAMERA" and (obj.type != "CAMERA" or obj.data.type != "PERSP"):
                result.errors.append(tr('{}: Roblox поддерживает перспективную камеру', obj.name))
            elif role == "CAMERA" and "rrb_cinematic_fov" in obj:
                if obj.data.sensor_fit != "VERTICAL" or abs(obj.data.sensor_height-CINEMATIC_SENSOR_HEIGHT) > 1e-6:
                    result.errors.append(tr('{}: Для управления углом обзора верните вертикальный сенсор высотой 24 мм', obj.name))
            if role == "CAMERA" and obj.type == "CAMERA":
                try:
                    cinematic_camera.validate(obj)
                except ValueError as exc:
                    result.errors.append(str(exc))
    try:
        expected = expected_members(origin)
        for role, ids in expected.items():
            if role == "CAMERA" and not origin.get("rrb_export_camera", True):
                continue
            actual = ({entry["id"] for entry in actors} if role == "ACTOR"
                      else {obj.get("rrb_scene_object_id") for obj in role_objects(origin, role)})
            if set(ids) - actual:
                if role == "CAMERA":
                    result.errors.append(tr('Камера катсцены отсутствует. Выберите замену в «Записи сцены» или уберите её запись'))
                else:
                    result.errors.append(tr('{}: объекты сцены пропали. Проверьте «Записи сцены»', role))
    except (ValueError, TypeError, AttributeError):
        result.errors.append(tr('Список объектов катсцены повреждён'))
    if origin.get("rrb_export_camera", True) and not role_objects(origin, "CAMERA"):
        result.errors.append(tr('Экспорт камеры включён: выберите или создайте камеру'))
    for obj in role_objects(origin, "ENVIRONMENT"):
        if obj.type == "ARMATURE" or obj.get("rrb_rig_id"):
            result.errors.append(tr('{}: персонаж случайно добавлен в окружение', obj.name))
        if obj.animation_data:
            result.warnings.append(tr('{}: анимация окружения пропускается; для движения добавьте его как подвижный предмет', obj.name))
    for obj in role_objects(origin, "PROP_VISUAL"):
        if obj.animation_data:
            result.warnings.append(tr('{}: анимируйте Empty предмета; внутренняя анимация меша не экспортируется', obj.name))
    return result


def rebase_scene(origin: bpy.types.Object | None = None) -> None:
    origin = origin or scene_origin()
    validate_blender_scene(origin).require_valid()
    # Reset only user placement. The original Studio horizon is still needed.
    origin.matrix_world = studio_basis(origin.get("rrb_studio_rotation"))
    bpy.context.view_layer.update()


def _vertical_fov(camera: bpy.types.Object, scene: bpy.types.Scene) -> float:
    # Match the actual render projection, including aspect, pixel aspect and
    # sensor fit. angle_y alone is wrong for horizontal/AUTO sensor fitting.
    fov = cinematic_camera.vertical_fov(camera, scene)
    if not 1-1e-4 <= fov <= 120+1e-4:
        raise ValueError(tr('{}: вертикальный угол обзора {} выходит за диапазон Roblox 1–120 градусов', camera.name, f'{fov:.3f}'))
    if abs(camera.data.shift_x) > 1e-6 or abs(camera.data.shift_y) > 1e-6:
        raise ValueError(tr('{}: сдвиг объектива не поддерживается Roblox-камерой', camera.name))
    return max(1.0, min(120.0, fov))


def player_stand_in(actors):
    """Find the single Studio actor already driven by the external player rig."""
    player = next((a for a in actors if a["role"] == "PLAYER_PLACEHOLDER"), None)
    if (not player or player["custom"] or not player["source"]
            or not player["source"].get("rrb_external_member")):
        return None
    matches = [a for a in actors if a["role"] == "ACTOR" and a["custom"]
               and a["source"] == player["source"] and a["original"] != player["source"]]
    if len(matches) == 1:
        return player["id"], matches[0]["id"]
    return None


def _part_bindings(participant):
    rig = participant["rig"]
    skeleton = participant["target"] if participant["ignored"] else rig
    incoming = {j["part1_id"]: j for j in skeleton["motors"]}
    needed = set(rig["bone_name_by_part"])
    # Keep structural parents for mapped descendants, but skip unused leaves.
    pending = list(needed)
    while pending:
        link = incoming.get(pending.pop())
        if link and link["part0_id"] not in needed:
            needed.add(link["part0_id"])
            pending.append(link["part0_id"])
    bindings = []
    for part in skeleton["parts"]:
        if part["id"] not in needed:
            continue
        link = incoming.get(part["id"])
        binding = {"id": part["id"], "name": part["name"], "size": part["size"],
                   "rest_transform": part["cframe"], "parent_id": link["part0_id"] if link else None}
        if link:
            binding.update(joint_c0=link["c0"], joint_c1=link["c1"])
        bindings.append(binding)
    return bindings


def export_cinematic_animation(origin: bpy.types.Object | None = None, *,
                               sample_step: int = 1, loop: bool = False,
                               priority: str = "Action", log=None) -> dict[str, Any]:
    origin = origin or scene_origin()
    cameras = role_objects(origin, "CAMERA") if origin.get("rrb_export_camera", True) else []
    cinematic_camera.prepare_export_bindings(origin, cameras)
    validate_blender_scene(origin).require_valid()
    scene = bpy.context.scene
    scale = origin["rrb_stud_scale"]
    fps = scene.render.fps / scene.render.fps_base
    from .cinematic_events import collect
    events = collect(scene, origin)
    from . import cinematic_sounds
    sounds = cinematic_sounds.collect(scene, origin)
    frames = sample_frames(scene.frame_start, scene.frame_end, sample_step, max_samples=MAX_SCENE_SAMPLES)
    actors = actor_entries(origin)
    stand_in = player_stand_in(actors)
    if stand_in:
        external_id, studio_id = stand_in
        actors = [{**a, "role": "PLAYER_PLACEHOLDER"} if a["id"] == studio_id else a
                  for a in actors if a["id"] != external_id]
    props = role_objects(origin, "PROP")
    lights = role_objects(origin, "LIGHT")
    sky = role_objects(origin, "ATMOSPHERE")
    effects = role_objects(origin, "VFX")
    schedules = cinematic_vfx.groups.plan(scene, effects)
    if not actors and not props and not cameras and not lights and not sky and not sounds and not effects:
        raise ValueError(tr('Нет анимации для экспорта: добавьте персонажа, подвижный предмет или камеру. Окружение обратно не экспортируется.'))
    if scene.camera in cameras:
        cameras = [scene.camera] + [camera for camera in cameras if camera != scene.camera]
    cuts = {obj: cinematic_camera.authored_cuts(obj, scene.frame_start, scene.frame_end) for obj in cameras}
    transitions = set()
    if sample_step > 1:
        bound_props = props + [entry["original"] for entry in actors
                              if entry["role"] == "ANIMATED_PROP" and entry["original"] is not None]
        transitions = (cinematic_camera.transition_frames(
            cameras, scene.frame_start, scene.frame_end) | cinematic_props.transition_frames(
            bound_props, scene.frame_start, scene.frame_end) | cinematic_props.scale_frames(
            props, scene.frame_start, scene.frame_end))
        transitions |= cinematic_lights.transition_frames(lights + sky, scene.frame_start, scene.frame_end)
        transitions.update(f for points in cuts.values() for cut in points for f in (cut - 1, cut))
        fx_frames = cinematic_lights.transition_frames(effects, scene.frame_start, scene.frame_end)
        fx_frames |= cinematic_vfx.groups.boundaries(scene, schedules)
        frames = sorted(set(frames) | transitions | fx_frames)
        if len(frames) > MAX_SCENE_SAMPLES:
            raise ValueError(tr("На таймлайне больше {} отсчётов. Уменьшите диапазон или увеличьте шаг экспорта.", MAX_SCENE_SAMPLES))
    payload: dict[str, Any] = {
        "protocol_version": 1, "scene_version": SCENE_VERSION,
        "kind": "cinematic_animation", "coordinate_space": "SCENE_LOCAL",
        "correlation_id": str(uuid.uuid4()), "scene_id": origin["rrb_scene_id"],
        "name": origin.get("rrb_scene_name") or origin.name,
        "origin": {"id": origin["rrb_scene_object_id"], "name": origin.name, "cframe": IDENTITY_CFRAME.copy()},
        "fps": fps, "frame_start": scene.frame_start, "frame_end": scene.frame_end,
        "duration": (scene.frame_end-scene.frame_start)/fps,
        "export_camera": bool(origin.get("rrb_export_camera", True)),
        "actors": [], "animated_props": [], "cameras": [],
    }
    if events:
        payload.update(scene_version=3, events=events)
    if sounds:
        payload["sounds"] = sounds
    if sky:
        payload["atmosphere"] = [cinematic_lights.track(obj) for obj in sky]
    if lights:
        payload["lights"] = [cinematic_lights.track(obj) for obj in lights]
    if effects:
        payload["effects"] = [cinematic_vfx.track(scene, obj, schedules.get(obj)) for obj in effects]
    prop_warnings = {}
    for participant in actors:
        actor, metadata = participant["source"], participant["rig"]
        # Include exact cut and hand-off samples before reducing holds. Missing
        # output keys are now deliberate, not a reason to evaluate the rig again.
        options = dict(sample_step=sample_step, loop=loop, priority=priority,
                       frame_range=(scene.frame_start, scene.frame_end), cinematic_frames=frames)
        if participant["foreign"]:
            animation = retarget.export_action(actor, metadata, scale=scale, **options)
        elif participant["role"] == "ANIMATED_PROP":
            animation = cinematic_rigid_props.export_action(actor, metadata, warnings=prop_warnings, **options)
        else:
            animation = export_active_action(actor, log=log, metadata=metadata, **options)
        payload["actors"].append({"id": participant["id"], "name": participant["name"],
            "role": participant["role"],
            "rig_type": "SKINNED" if any(p["class_name"] == "Bone" for p in metadata["parts"]) else "MOTOR6D", "animation": animation,
            "part_bindings": _part_bindings(participant),
            "root_motion": {"root_part_id": metadata["root_part_id"],
                "root_part_name": next(p["name"] for p in metadata["parts"] if p["id"] == metadata["root_part_id"]),
                "keyframes": []}})
    for role, objects in (("animated_props", props), ("cameras", cameras)):
        payload[role] = [{"id": obj["rrb_scene_object_id"], "name": obj.name, "keyframes": []} for obj in objects]
    previous_frame, previous_subframe = scene.frame_current, scene.frame_subframe
    player_id = next((entry["id"] for entry in actors if entry["role"] == "PLAYER_PLACEHOLDER"), None)
    player_ids = set(stand_in) if stand_in else {player_id}
    following_actors, following_props, following_lights = {}, {}, {}
    writers = {entry["id"]: TrackWriter(entry["root_motion"]["keyframes"]) for entry in payload["actors"]}
    for group in ("animated_props", "cameras"):
        writers.update({entry["id"]: TrackWriter(entry["keyframes"]) for entry in payload[group]})
    writers.update({entry["id"]: TrackWriter(entry["keyframes"]) for entry in payload.get("lights", ())})
    lamp_tracks = list(zip(lights, payload.get("lights", ())))
    moving_lamps = [(obj, trk) for obj, trk in lamp_tracks if not cinematic_lights.static(obj, origin)]
    sky_tracks = [(obj, TrackWriter(item["keyframes"])) for obj, item in zip(sky, payload.get("atmosphere", ()))]
    fx_tracks = [(obj, TrackWriter(item["keyframes"]), schedules.get(obj, ((), ()))[1])
                 for obj, item in zip(effects, payload.get("effects", ()))]
    animated_fx = [entry for entry in fx_tracks if entry[0].animation_data
                   or (entry[2] and entry[0]["rrb_vfx_kind"] != "ParticleEmitter")]
    camera_styles = {}
    try:
        for frame in frames:
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            graph = bpy.context.evaluated_depsgraph_get()
            inverse = origin.evaluated_get(graph).matrix_world.inverted()
            origin_checks = ValidationResult()
            _rigid_object(origin.evaluated_get(graph), origin_checks, "SceneOrigin")
            origin_checks.require_valid()
            time = round((frame-scene.frame_start)/fps, 9)
            for participant, entry in zip(actors, payload["actors"]):
                actor, metadata = participant["source"], participant["rig"]
                evaluated = actor.evaluated_get(graph)
                checks = ValidationResult()
                if not participant["foreign"]:
                    _rigid_object(evaluated, checks, actor.name)
                    cinematic_rigid_props.validate_bones(evaluated, metadata, frame, checks,
                        rigid_prop=participant["role"] == "ANIMATED_PROP", warnings=prop_warnings)
                checks.require_valid()
                root_world = (retarget.source_parts_at_frame(actor, metadata, scale)[metadata["root_part_id"]]
                              if participant["foreign"] else
                              _part_pose_builder(evaluated, metadata, scale)(metadata["root_part_id"]))
                reference = participant["original"]
                follows = False
                if player_id and participant["role"] == "ANIMATED_PROP" and reference is not None:
                    if cinematic_props.placement_actor_id(reference.evaluated_get(graph)) in player_ids:
                        follows = True
                        following_actors.setdefault(entry["id"], set()).add(frame)
                writers[entry["id"]].append({"time": time, "frame": frame,
                    "cframe": _components(inverse @ root_world, scale)}, follows)
            for role, objects in (("animated_props", props), ("cameras", cameras)):
                for obj, entry in zip(objects, payload[role]):
                    evaluated = obj.evaluated_get(graph)
                    local = inverse @ evaluated.matrix_world
                    key = {"time": time, "frame": frame}
                    follows = False
                    if role == "animated_props":
                        rigid, factors = _prop_transform(local, obj.name, frame)
                        key["cframe"] = _components(rigid, scale)
                        if any(value != 1 for value in factors):
                            key["scale"] = factors
                        if player_id and cinematic_props.placement_actor_id(evaluated) in player_ids:
                            follows = True
                            following_props.setdefault(entry["id"], set()).add(frame)
                    else:
                        checks = ValidationResult()
                        _rigid_object(evaluated, checks, obj.name)
                        checks.require_valid()
                        key["cframe"] = camera_components(local, scale)
                        style = cinematic_camera.check_frame_binding(evaluated, frame)
                        player_binding = cinematic_camera.player_binding(evaluated)
                        if stand_in and style != "FREE":
                            if player_binding in player_ids or cinematic_camera.binding_config(obj).get("actor_id") in player_ids:
                                player_binding = player_id
                        if player_binding:
                            key["player_actor_id"] = player_binding
                        key["field_of_view"] = round(_vertical_fov(evaluated, scene), 6)
                        if frame in cuts[obj] or (obj in camera_styles and camera_styles[obj] != style):
                            key["cut"] = True
                        camera_styles[obj] = style
                    writers[entry["id"]].append(key, follows)
            for obj, writer, times in (fx_tracks if frame == frames[0] else animated_fx):
                writer.append(cinematic_vfx.sample(obj.evaluated_get(graph), frame, time, times))
            for obj, writer in sky_tracks:
                if frame == frames[0] or obj.animation_data:
                    writer.append(cinematic_lights.atmosphere_key(obj.evaluated_get(graph), frame, time))
            for lamp, entry in (lamp_tracks if frame == frames[0] else moving_lamps):
                evaluated = lamp.evaluated_get(graph)
                key = cinematic_lights.sample(evaluated, inverse @ evaluated.matrix_world, scale, frame, time)
                follows = cinematic_lights.follows(evaluated, player_ids, following_actors, frame)
                if follows:
                    following_lights.setdefault(entry["id"], set()).add(frame)
                writers[entry["id"]].append(key, follows)
    finally:
        scene.frame_set(previous_frame, subframe=previous_subframe)
    players = [entry for entry in payload["actors"] if entry["role"] == "PLAYER_PLACEHOLDER"]
    if len(players) > 1:
        raise ValueError(tr('Для одного запуска выберите один риг игрока; остальные персонажи добавляются как NPC'))
    if players:
        start_object = origin.get("rrb_player_start_object")
        start = players[0]["root_motion"]["keyframes"][0]["cframe"]
        if start_object:
            obj = scene.objects.get(start_object)
            if obj is None:
                raise ValueError(tr('Удалена выбранная точка старта игрока; выберите её заново или используйте первый кадр'))
            if object_scene_id(obj) not in {None, origin["rrb_scene_id"]}:
                raise ValueError(tr('Точка старта принадлежит другой катсцене'))
            participant = next(entry for entry in actors if entry["id"] == players[0]["id"])
            # A skin object's origin can be arbitrarily offset/scaled, and an
            # Armature modifier doesn't move that origin with its vertices.
            # Selecting one's own rig part means the authored HRP first frame.
            if not any(lifecycle.is_actor_member(actor, obj)
                       for actor in (participant["source"], participant["original"]) if actor is not None):
                try:
                    scene.frame_set(scene.frame_start)
                    graph = bpy.context.evaluated_depsgraph_get()
                    evaluated = obj.evaluated_get(graph)
                    checks = ValidationResult()
                    _rigid_object(evaluated, checks, tr('Точка старта игрока'))
                    checks.require_valid()
                    start = _components(origin.evaluated_get(graph).matrix_world.inverted() @ evaluated.matrix_world, scale)
                finally:
                    scene.frame_set(previous_frame, subframe=previous_subframe)
        payload["player_start"] = {"actor_id": players[0]["id"], "cframe": start}
        apply_player_start(payload,
            following_actors=following_actors, following_props=following_props, following_lights=following_lights)
    if transitions:
        # Lamp tracks already sample the union of switch frames. Leave static
        # lamps compressed when actor/camera transitions expand the motion grid.
        light_ids = {s["id"] for s in payload.get("lights", ())}
        all_tracks = [writer.keys for uid, writer in writers.items() if uid not in light_ids]
        all_tracks.extend(a["animation"]["keyframes"] for a in payload["actors"])
        sync_transitions(all_tracks, transitions, scene.frame_start, fps)
    for light in (*payload.get("lights", ()), *payload.get("atmosphere", ()), *payload.get("effects", ())):
        keys = light["keyframes"]
        if (len(keys) == 2 and keys[0].keys() == keys[1].keys()
                and all(keys[0][k] == keys[1][k] for k in keys[0] if k not in {"time", "frame"})):
            keys.pop()
    validate_cinematic_animation(payload).require_valid()
    if log:
        for warning in prop_warnings.values():
            log("WARNING", warning, payload["correlation_id"])
        log("INFO", tr('На общем таймлайне: {} персонажей, {} предметов и {} камер', len(actors), len(props), len(cameras)), payload["correlation_id"])
        if lights:
            log("INFO", tr("Источники света · {}", len(lights)), payload["correlation_id"])
    return payload
