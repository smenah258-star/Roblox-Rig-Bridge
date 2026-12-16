"""Replace bridge proxy meshes with an exact OBJ exported by Roblox Studio."""

from __future__ import annotations

from .ui_language import tr
import json
from pathlib import Path
import re
from typing import Callable

import bpy
from mathutils import Matrix

from .matrix_codec import roblox_to_blender_matrix
from .rig_import import decode_metadata
from .skin_weights import bind_estimated


LogFunction = Callable[[str, str, str | None], None]
_TOKEN_CLEANUP = re.compile(r"[^A-Za-z0-9]+")
_BLENDER_NUMBER_SUFFIX = re.compile(r"\.\d{3}$")


def studio_object_token(part_id: str) -> str:
    """Return the stable name used while Studio exports a rig to OBJ."""
    cleaned = _TOKEN_CLEANUP.sub("_", str(part_id)).strip("_")
    return f"RRBID_{cleaned or 'part'}"


def _matrix(rows: list[list[float]]) -> Matrix:
    return Matrix(tuple(tuple(value for value in row) for row in rows))


def _source_names(obj: bpy.types.Object) -> tuple[str, ...]:
    data_name = getattr(obj.data, "name", "")
    return (obj.name.casefold(), str(data_name).casefold())


def _normalized_object_name(value: str) -> str:
    without_blender_suffix = _BLENDER_NUMBER_SUFFIX.sub("", value.strip())
    return "".join(
        character
        for character in without_blender_suffix.casefold()
        if character.isalnum()
    )


def _unique_name_aliases(
    parts: list[dict],
) -> dict[str, str]:
    """Map unique Studio OBJ names back to part IDs.

    Studio's OBJ writer commonly appends ``1`` to every object/group name,
    for example ``Segment`` becomes ``Segment1``.
    """
    candidates: dict[str, set[str]] = {}
    for part in parts:
        part_id = str(part["id"])
        normalized = _normalized_object_name(str(part.get("name", "")))
        if not normalized:
            continue
        for alias in {normalized, normalized + "1"}:
            candidates.setdefault(alias, set()).add(part_id)
    return {
        alias: next(iter(part_ids))
        for alias, part_ids in candidates.items()
        if len(part_ids) == 1
    }


def _matched_part_id(
    obj: bpy.types.Object,
    tokens_by_part: dict[str, str],
    unique_name_aliases: dict[str, str],
) -> tuple[str | None, str | None]:
    names = _source_names(obj)
    token_matches = [
        part_id
        for part_id, token in tokens_by_part.items()
        if any(token.casefold() in name for name in names)
    ]
    if len(token_matches) == 1:
        return token_matches[0], "stable_id"

    name_matches = {
        unique_name_aliases[normalized]
        for name in names
        if (
            (normalized := _normalized_object_name(name))
            in unique_name_aliases
        )
    }
    if len(name_matches) == 1:
        return next(iter(name_matches)), "part_name"
    return None, None


def _reset_rigid_weights(
    proxy: bpy.types.Object,
    bone_name: str,
) -> None:
    proxy.vertex_groups.clear()
    group = proxy.vertex_groups.new(name=bone_name)
    if len(proxy.data.vertices):
        group.add(
            list(range(len(proxy.data.vertices))),
            1.0,
            "REPLACE",
        )


def _obj_matcher(identifiers, aliases):
    """Index names once, including Studio's trailing number and split groups."""
    exact, compact = {}, {}
    for identifier in identifiers:
        token = studio_object_token(identifier).casefold()
        for table, key in ((exact, token), (compact, _normalized_object_name(token))):
            table[key] = identifier if key not in table else None

    def match(obj):
        matched = set()
        tagged = False
        for name in _source_names(obj):
            start = name.find("rrbid")
            if start < 0:
                continue
            tagged = True
            value = _BLENDER_NUMBER_SUFFIX.sub("", name[start:]).split("_material_", 1)[0]
            for table, key in ((exact, value), (compact, _normalized_object_name(value))):
                candidates = (key, key.removesuffix("1"), re.sub(r"_\d+$", "", key))
                hit = next((table[c] for c in candidates if c in table), None)
                if hit:
                    matched.add(hit)
                    break
        if not tagged and aliases:
            return _matched_part_id(obj, {}, aliases)[0]
        return next(iter(matched)) if len(matched) == 1 else None

    return match


def replace_geometry(path, scale, by_id, source, reset_weights, aliases=None):
    """Import all OBJ fragments as a single transaction for both workflows."""
    match = _obj_matcher(by_id, aliases)
    rigs = {}
    before = set(bpy.data.objects)
    stores = ("meshes", "materials", "images", "collections")
    before_data = {name: set(getattr(bpy.data, name)) for name in stores}
    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    previous_mode = active.mode if active else "OBJECT"
    replacements = []
    committed = []
    try:
        if previous_mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        status = bpy.ops.wm.obj_import(filepath=str(path), global_scale=scale,
            forward_axis="NEGATIVE_Z", up_axis="Y", use_split_objects=True,
            use_split_groups=True, import_vertex_groups=False, validate_meshes=True)
        if "FINISHED" not in status:
            raise ValueError(tr('Blender не смог прочитать OBJ. Проверьте, что Studio закончила экспорт.'))
        imported = [obj for obj in bpy.data.objects if obj not in before and obj.type == "MESH" and obj.data.polygons]
        matched = {}
        for obj in imported:
            identifier = match(obj)
            if identifier:
                matched.setdefault(identifier, []).append(obj)
        if not matched:
            if source == "studio_obj":
                raise ValueError(tr('В OBJ нет деталей этого рига. Выберите тот же риг в Studio и нажмите «Точный OBJ».'))
            raise ValueError(tr('OBJ не содержит частей этой сцены с идентификаторами. В Studio выберите «Катсцена» и нажмите «Точный OBJ».'))
        # Studio can split one part across multiple material objects. Merge the
        # temporary chunks, preserving UVs, material slots and relative matrices.
        for identifier, chunks in list(matched.items()):
            obj = chunks[0]
            if len(chunks) > 1:
                with bpy.context.temp_override(active_object=obj, object=obj,
                        selected_objects=chunks, selected_editable_objects=chunks):
                    if "FINISHED" not in bpy.ops.object.join():
                        raise ValueError(tr('Не удалось объединить фрагменты OBJ для {}', identifier))
            matched[identifier] = obj
        # Prepare all mesh copies before changing any existing object.
        for identifier, obj in matched.items():
            proxy = by_id[identifier]
            if proxy.get("rrb_geometry_source") == "studio_skin":
                continue
            actor = next((mod.object for mod in proxy.modifiers if mod.type == "ARMATURE"
                          and mod.object and mod.object.get("rrb_metadata_zlib_b64")), None)
            if actor:
                if actor not in rigs:
                    metadata = decode_metadata(actor)
                    root = next(p for p in metadata["parts"] if p["id"] == metadata["root_part_id"])
                    rigs[actor] = (metadata, Matrix(roblox_to_blender_matrix(root["cframe"], scale)).inverted())
                metadata, rest_inverse = rigs[actor]
                names = metadata["bone_name_by_part"]
                part = next(p for p in metadata["parts"] if p["id"] == identifier)
                bone = names.get(identifier, proxy.get("rrb_rigid_bone") or names[metadata["root_part_id"]])
            else:
                rest_inverse = Matrix(roblox_to_blender_matrix(json.loads(proxy["rrb_reference_transform"]), scale)).inverted()
                bone = None
            mesh = obj.data.copy()
            mesh.transform(rest_inverse @ obj.matrix_world)
            if not mesh.materials:
                for material in proxy.data.materials:
                    mesh.materials.append(material)
            replacements.append((proxy, mesh, bone, actor, part if actor else None, names if actor else None))
        if not replacements:
            raise ValueError(tr('Точная геометрия и веса уже получены по мосту. В OBJ нет весов костей.'))
        for proxy, mesh, bone, actor, part, names in replacements:
            old = proxy.data
            groups = [(g.name, g.lock_weight) for g in proxy.vertex_groups]
            committed.append((proxy, old, groups, proxy.get("rrb_geometry_source"), proxy.get("rrb_weight_source")))
            proxy.data = mesh
            if part and part.get("skinned"):
                bind_estimated(proxy, actor, part, names)
            elif bone:
                reset_weights(proxy, bone)
            proxy["rrb_geometry_source"] = source
        for proxy, *_ in committed:
            if proxy.get("rrb_weight_source") == "estimated" and "rrb_rigid_bone" in proxy:
                del proxy["rrb_rigid_bone"]
        for old in {record[1] for record in committed}:
            if old.users == 0:
                bpy.data.meshes.remove(old)
        return len(replacements)
    except Exception:
        # Keep old meshes until every replacement succeeds. Vertex weights live
        # on those meshes; restoring the group names/order restores their meaning.
        for proxy, old, groups, previous_source, previous_weights in reversed(committed):
            proxy.vertex_groups.clear()
            for name, locked in groups:
                group = proxy.vertex_groups.new(name=name)
                group.lock_weight = locked
            proxy.data = old
            if previous_weights is not None:
                proxy["rrb_weight_source"] = previous_weights
            elif "rrb_weight_source" in proxy:
                del proxy["rrb_weight_source"]
            if previous_source is None:
                if "rrb_geometry_source" in proxy:
                    del proxy["rrb_geometry_source"]
            else:
                proxy["rrb_geometry_source"] = previous_source
        raise
    finally:
        for obj in list(bpy.data.objects):
            if obj not in before:
                mesh = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                if isinstance(mesh, bpy.types.Mesh) and mesh.users == 0:
                    bpy.data.meshes.remove(mesh)
        # Also discard unused MTL materials and texture images after failure.
        for name in stores:
            store = getattr(bpy.data, name)
            for data in list(store):
                if data not in before_data[name] and data.users == 0:
                    store.remove(data)
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active
        if previous_mode != "OBJECT" and active is not None:
            bpy.ops.object.mode_set(mode=previous_mode)


def replace_proxies_from_studio_obj(
    armature_object: bpy.types.Object,
    filepath: str,
    *,
    log: LogFunction | None = None,
) -> int:
    """Bind Studio objects to the original bones, even after a move to zero."""
    if armature_object is None or armature_object.type != "ARMATURE":
        raise ValueError("Select an Armature imported by Roblox Rig Bridge")
    path = Path(filepath)
    if path.suffix.casefold() != ".obj" or not path.is_file():
        raise ValueError("Choose the .obj file exported by Roblox Studio")
    metadata = decode_metadata(armature_object)
    parts = [part for part in metadata["parts"] if part["class_name"] != "Bone"]
    proxies = [obj for obj in bpy.context.scene.objects if obj.type == "MESH" and obj.get("rrb_part_id")
               and any(mod.type == "ARMATURE" and mod.object == armature_object for mod in obj.modifiers)]
    by_id = {obj["rrb_part_id"]: obj for obj in proxies}
    if not by_id or len(by_id) != len(proxies):
        raise ValueError(tr('Проверьте меши рига. Нужна одна деталь на каждый идентификатор.'))
    if all(obj.get("rrb_geometry_source") == "studio_skin" for obj in proxies):
        raise ValueError(tr('Точная геометрия и веса уже получены по мосту. В OBJ нет весов костей.'))
    count = replace_geometry(path, float(armature_object.get("rrb_stud_scale", 1.0)), by_id,
                             "studio_obj", _reset_rigid_weights, _unique_name_aliases(parts))
    armature_object["rrb_exact_obj_filepath"] = str(path)
    armature_object["rrb_exact_obj_parts"] = count
    if log:
        log("INFO", tr('OBJ обновил {} из {} деталей рига.', count, len(proxies)), metadata.get("correlation_id"))
    return count
