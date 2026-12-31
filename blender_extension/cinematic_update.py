"""Apply Studio additions to an open shot without rebuilding its animation."""
from collections import defaultdict
from contextlib import ExitStack
import json

import bpy
from mathutils import Matrix

from . import cinematic_scene as shot, cinematic_lights as lights, control_rig
from .cinematic_protocol import validate_scene_payload
from .geometry import geometry_source
from .ui_language import tr


def _restore_key(owner, key, value):
    if value is not None:
        owner[key] = value
    elif key in owner:
        del owner[key]


def _watch(undo, owner, *keys):
    for key in keys:
        value = owner.get(key)
        if hasattr(value, "to_list"):
            value = value.to_list()
        undo.callback(_restore_key, owner, key, value)


def _index(objects):
    result = {}
    for obj in objects:
        identifier = obj.get("rrb_scene_object_id")
        if not identifier or identifier in result:
            raise ValueError(tr("Повторяется или отсутствует ID объекта «{}». Проверьте копии.", obj.name))
        result[identifier] = obj
    return result


def _legacy_key(path, kind, frame):
    return path, kind, tuple(round(v, 4) for v in frame)


def _match(nodes, objects, undo):
    # Before persistent vis- IDs, a Studio restart assigned fresh GUIDs.
    # Migrate one-to-one matches only. Never choose an arbitrary namesake.
    found = {n["id"]: objects[n["id"]] for n in nodes if n["id"] in objects}
    old = [obj for key, obj in objects.items() if key not in found and not key.startswith("vis-")]
    pending = [n for n in nodes if n["id"] not in found and n["id"].startswith("vis-")]
    ambiguous = set()
    if not old or not pending:
        return found, ambiguous
    for exact in (True, False):
        by_path, incoming = defaultdict(list), defaultdict(list)
        for obj in old:
            frame = json.loads(obj["rrb_reference_transform"]) if exact else ()
            by_path[_legacy_key(obj.get("rrb_roblox_path"), obj.get("rrb_class_name"), frame)].append(obj)
        for node in pending:
            frame = node["local_transform"] if exact else ()
            incoming[_legacy_key(node["roblox_path"], node["class_name"], frame)].append(node)
        used = set()
        for path, candidates in incoming.items():
            matches = by_path.get(path)
            if not matches:
                continue
            if len(matches) != 1 or len(candidates) != 1:
                if exact:
                    continue
                ambiguous.update(n["id"] for n in candidates)
                continue
            obj, key = matches[0], candidates[0]["id"]
            _watch(undo, obj, "rrb_scene_object_id", "rrb_part_id")
            obj["rrb_scene_object_id"] = key
            if obj.type == "MESH":
                obj["rrb_part_id"] = key
            found[key] = obj
            used.add(obj)
        old = [obj for obj in old if obj not in used]
        pending = [n for n in pending if n["id"] not in found]
    if ambiguous:
        children = defaultdict(list)
        for node in nodes:
            children[node.get("parent_id")].append(node["id"])
        stack = list(ambiguous)
        while stack:
            for key in children[stack.pop()]:
                if key not in ambiguous:
                    ambiguous.add(key)
                    stack.append(key)
    return found, ambiguous


def _free(obj, parent):
    return (obj.parent == parent and obj.matrix_parent_inverse == Matrix.Identity(4)
            and not obj.library and not obj.constraints
            and (not obj.animation_data or (obj.get("rrb_scene_role") in {"LIGHT", "ATMOSPHERE"}
                                            and lights.channels_only(obj))))


def _move(undo, obj, matrix):
    if obj.matrix_basis == matrix:
        return False
    undo.callback(setattr, obj, "matrix_basis", obj.matrix_basis.copy())
    obj.matrix_basis = matrix
    return True


def _can_replace_mesh(obj):
    mesh = obj.data
    return (not obj.modifiers and not mesh.shape_keys and not mesh.animation_data
            and not mesh.library and mesh.users == 1 and not obj.vertex_groups
            and obj.get("rrb_geometry_source") not in {"studio_scene_obj", "studio_obj", "studio_skin"}
            and all(not m or not (m.animation_data or (m.node_tree and m.node_tree.animation_data))
                    for m in mesh.materials))


def _refresh_visual(undo, counts, retired):
    def refresh(obj, node, parent, local, version, new_mesh):
        if not _free(obj, parent) or (obj.type == "MESH") != ("size" in node):
            counts["kept"] += 1
            return
        changed = _move(undo, obj, local)
        if obj.type == "MESH":
            stamp = version(node)
            if obj.get("rrb_visual_version") != stamp:
                if _can_replace_mesh(obj):
                    mesh = new_mesh(node)
                    retired.append(obj.data)
                    undo.callback(setattr, obj, "data", obj.data)
                    undo.callback(setattr, obj, "color", tuple(obj.color))
                    _watch(undo, obj, "rrb_visual_version", "rrb_geometry_source")
                    obj.data = mesh
                    obj.color = mesh.materials[0].diffuse_color
                    obj["rrb_visual_version"] = stamp
                    obj["rrb_geometry_source"] = geometry_source(node)
                    changed = True
                else:
                    counts["kept"] += 1
        for key, value in (("rrb_roblox_name", node["name"]), ("rrb_roblox_path", node["roblox_path"]),
                           ("rrb_reference_transform", json.dumps(node["local_transform"]))):
            if obj.get(key) != value:
                _watch(undo, obj, key)
                obj[key] = value
                changed = True
        counts["updated"] += int(changed)
    return refresh


def _refresh_rig(origin, obj, item, record, undo, counts):
    # Never rebuild an existing armature or change rest bones. A free imported
    # actor can track its Studio root until the animator starts posing it.
    if (not obj or record.get("custom") or not _free(obj, origin) or obj.type != "ARMATURE"
            or obj.get("rrb_external_member") or control_rig.generated(obj)
            or obj.data.animation_data or any(b.constraints or b.matrix_basis != Matrix.Identity(4)
                                               for b in obj.pose.bones)):
        counts["kept"] += 1
        return
    rig = item["rig"]
    root = next(p for p in rig["parts"] if p["id"] == rig["root_part_id"])
    if obj.get("rrb_root_part_id") != root["id"]:
        counts["kept"] += 1
        return
    counts["updated"] += int(_move(undo, obj, shot._matrix(root["cframe"], origin["rrb_stud_scale"])))


def _refresh_lights(origin, source, undo, counts):
    by_id = _index(lights._lights(origin))
    for item in (*source.get("lights", ()), *source.get("atmosphere", ())):
        obj = by_id.get(item["id"])
        if obj is None:
            continue
        if isinstance(item.get("source_path"), str) and item["source_path"] != obj.get("rrb_light_source"):
            _watch(undo, obj, "rrb_light_source")
            obj["rrb_light_source"] = item["source_path"]
        if (item.get("target_id") or not _free(obj, origin) or item["kind"] != obj.get("rrb_light_kind")
                or bool(item.get("on_attachment")) != bool(obj.get("rrb_light_on_attachment"))):
            counts["kept"] += 1
            continue
        changed = False
        if "local_transform" in item:
            changed = _move(undo, obj, shot._matrix(item["local_transform"], origin["rrb_stud_scale"], camera=True))
        values = item["values"] if "values" in item else {k: item[k] for k in lights.FIELDS if k in item}
        for field, value in values.items():
            key = lights.PREFIX + field
            if key not in obj:
                continue
            old = obj[key]
            if (list(old) if isinstance(value, list) else old) != value:
                _watch(undo, obj, key)
                obj[key] = value
                changed = True
        counts["updated"] += int(changed)


def _discard_new(before):
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for name, original in before.items():
        store = getattr(bpy.data, name)
        for item in list(store):
            if item not in original:
                store.remove(item, do_unlink=True)


def _dispose_replaced(retired):
    # Remove only unshared data released by these replacements.
    materials, images = set(), set()
    for mesh in retired:
        if isinstance(mesh, bpy.types.Image):
            if mesh.get("rrb_vfx_digest") and not mesh.is_dirty:
                images.add(mesh)
            continue
        if not mesh.users:
            materials.update(m for m in mesh.materials if m)
            bpy.data.meshes.remove(mesh)
    for material in materials:
        if not material.users:
            if material.node_tree:
                images.update(n.image for n in material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image)
            bpy.data.materials.remove(material)
    for image in images:
        if not image.users and image.packed_file:
            bpy.data.images.remove(image)


def _merge(origin, payload, refresh, undo, counts, retired, log):
    sid, scale = origin["rrb_scene_id"], origin["rrb_stud_scale"]
    expected = shot.expected_members(origin)
    records = shot._actor_records(origin)
    current = {role: _index(shot.role_objects(origin, role)) for role in shot.MEMBER_ROLES}
    reserved = {role: set(expected[role]) | set(objects) for role, objects in current.items()}
    reserved["ACTOR"].update(records)
    missing = {}
    for role, group in (("ACTOR", "actors"), ("PROP", "animated_props"), ("CAMERA", "cameras")):
        missing[role] = []
        for item in payload[group]:
            identifier = item["id"]
            if any(identifier in ids for other, ids in reserved.items() if other != role):
                raise ValueError(tr("Изменилась категория «{}». Существующая анимация сохранена.", item["name"]))
            if identifier not in reserved[role]:
                missing[role].append(item)
            elif role == "ACTOR" and identifier in records:
                if (records[identifier].get("target") or {}).get("rig_id") not in (None, item["rig"]["rig_id"]):
                    raise ValueError(tr("У «{}» изменился ID рига. Проверьте привязку.", item["name"]))
                if refresh:
                    _refresh_rig(origin, current[role].get(identifier), item, records[identifier], undo, counts)
        if len(reserved[role]) + len(missing[role]) > 64:
            raise ValueError(tr("Слишком много участников в одной категории."))
    existing_player = origin.get("rrb_player_actor_id")
    actors = shot.scene_collection(origin, "ACTORS")
    props = shot.scene_collection(origin, "ANIMATED_PROPS")
    scenery = shot.scene_collection(origin, "ENVIRONMENT")
    for item in missing["ACTOR"]:
        if item["role"] == "PLAYER_PLACEHOLDER":
            if existing_player:
                raise ValueError(tr("В сцене уже есть риг игрока."))
            existing_player = origin["rrb_player_actor_id"] = item["id"]
        target = props if item["role"] == "ANIMATED_PROP" else actors
        obj = shot._import_actor_reference(origin, item, target, log)
        records[item["id"]] = shot._actor_record(item["name"], item["role"], item["rig"])
        shot.remember_member(origin, obj)
        counts["added"] += 1
    if missing["ACTOR"]:
        origin["rrb_actor_sources"] = json.dumps(records, ensure_ascii=False)
    for item in missing["CAMERA"]:
        shot.add_camera(origin, item["name"], item["local_transform"], item["field_of_view"], item["id"])
        counts["added"] += 1

    env = _index(shot.role_objects(origin, "ENVIRONMENT"))
    visuals = _index(shot.role_objects(origin, "PROP_VISUAL"))
    groups = defaultdict(dict)
    for key, obj in visuals.items():
        groups[obj.parent][key] = obj
    apply = _refresh_visual(undo, counts, retired) if refresh else None

    def merge_visuals(group, collection, parent, role, objects):
        for node in group["nodes"]:
            key = node["id"]
            if key not in objects and (key in visuals or key in env):
                raise ValueError(tr("Изменилась категория «{}». Существующая анимация сохранена.", node["name"]))
        known, skipped = _match(group["nodes"], objects, undo)
        if skipped:
            counts["ambiguous"] += len(skipped)
            # Retain shared mesh data even when the geometry provider is skipped.
            nodes = [n for n in shot.resolved_geometry(group["nodes"]) if n["id"] not in skipped]
            group = dict(group, nodes=nodes)
            known = {k: v for k, v in known.items() if k not in skipped}
        counts["added"] += shot._import_visual_group(group, collection, parent, sid, role, scale, log,
                                                      existing=known, refresh=apply)

    merge_visuals(payload["environment"], scenery, origin, "ENVIRONMENT", env)
    for item in payload["animated_props"]:
        obj = current["PROP"].get(item["id"])
        if obj is None:
            if item["id"] in reserved["PROP"]:
                counts["kept"] += 1
                continue  # Explicitly missing membership is managed in Scene entries.
            obj = shot._import_prop(origin, item, props)
            shot.remember_member(origin, obj)
            counts["added"] += 1
        elif refresh:
            if _free(obj, origin):
                counts["updated"] += int(_move(undo, obj, shot._matrix(item["local_transform"], scale)))
            else:
                counts["kept"] += 1
        merge_visuals(item, props, obj, "PROP_VISUAL", groups[obj])
    if refresh:
        _refresh_lights(origin, payload, undo, counts)
        if payload.get("effects"):
            shot.cinematic_vfx.refresh(origin, payload, undo, counts, retired)


def _same_axes(a, b):
    return all(abs(a[i][j] - b[i][j]) < 1e-5 for i in range(3) for j in range(3))


def _refresh_orientation(undo, origin, payload):
    """Follow Studio's axes only while the original orientation is untouched."""
    rotation = payload.get("studio_rotation")
    if rotation is None or not _free(origin, None) or any(origin.lock_rotation):
        return False
    previous = shot.studio_basis(origin.get("rrb_studio_rotation"))
    if (not _same_axes(origin.matrix_basis, previous) or _same_axes(previous, shot.studio_basis(rotation))
            or any(abs(s - 1.) >= 1e-6 for s in origin.matrix_basis.to_scale())):
        return False
    undo.callback(setattr, origin, "matrix_basis", origin.matrix_basis.copy())
    _watch(undo, origin, "rrb_studio_rotation")
    shot.orient_scene(origin, rotation)
    bpy.context.view_layer.update()
    return True


def update_scene(origin, payload, *, refresh=False, log=None):
    """Merge only into the active scene with this Studio ID. Never delete missing sources."""
    scene = bpy.context.scene
    if origin != shot.scene_origin(scene) or origin["rrb_scene_id"] != payload.get("scene_id"):
        raise ValueError(tr("Выберите ту же катсцену, что и в Studio."))
    if bpy.context.mode != "OBJECT":
        raise ValueError(tr("Перед импортом переключитесь в объектный режим"))
    validate_scene_payload(payload).require_valid()
    stores = ("objects", "collections", "meshes", "armatures", "cameras", "lights", "materials", "images", "actions")
    before = {name: set(getattr(bpy.data, name)) for name in stores}
    selected, active, camera = list(bpy.context.selected_objects), bpy.context.view_layer.objects.active, scene.camera
    counts = dict(added=0, updated=0, kept=0, ambiguous=0)
    retired = []
    try:
        with ExitStack() as undo:
            undo.callback(_discard_new, before)
            _watch(undo, origin, "rrb_expected_members", "rrb_member_names", "rrb_actor_sources",
                   "rrb_player_actor_id", "rrb_export_camera", "rrb_terrain_expected")
            _watch(undo, scene, "rrb_cinematic_sources", "rrb_last_cinematic_source")
            if refresh and _refresh_orientation(undo, origin, payload):
                counts["updated"] += 1
            _merge(origin, payload, refresh, undo, counts, retired, log)
            origin["rrb_terrain_expected"] = bool(payload.get("terrain_obj"))
            bpy.context.view_layer.update()
            shot.cache_source(scene, payload)
            # Media has its own marker rollback. Keep it as the final operation.
            if any(payload.get(k) for k in ("lights", "atmosphere", "sounds", "effects")):
                counts["added"] += sum(shot.add_scene_media(origin, payload, validated=True, include_vfx_count=True))
            undo.pop_all()
    finally:
        if camera:
            scene.camera = camera
        for obj in bpy.context.selected_objects:
            if obj not in selected:
                obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active
        shot.clear_panel_cache()
    _dispose_replaced(retired)
    return counts
