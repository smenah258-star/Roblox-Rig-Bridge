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
from .cinematic_archive import distinct_materials, organize_obj
from . import cinematic_terrain
from .rig_import import decode_metadata, _SURFACE_MAPS, _add_decal_uvs, _apply_decals, _apply_surface_maps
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


def _shader(material):
    if material and material.node_tree:
        return next((node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
    return None


def _image_nodes(material):
    if material and material.node_tree:
        return [node for node in material.node_tree.nodes if node.type == "TEX_IMAGE" and node.image]
    return []


def _has_color_image(material):
    shader = _shader(material)
    if not shader:
        return False
    pending = [link.from_node for link in shader.inputs["Base Color"].links]
    seen = set()
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        if node.type == "TEX_IMAGE" and node.image and all(node.image.size):
            return True
        pending.extend(link.from_node for socket in node.inputs for link in socket.links)
    return False


def _pack_images(materials, root, old_images):
    # A standalone .blend must survive moving the OBJ folder or closing a
    # temporary .rrbscene archive. Don't change images of existing projects.
    seen = set()
    for material in materials:
        for node in _image_nodes(material):
            image = node.image
            if image in old_images or image in seen or image.packed_file or image.source != "FILE":
                continue
            seen.add(image)
            file = Path(bpy.path.abspath(image.filepath)).resolve()
            if file.is_relative_to(root) and file.is_file() and all(image.size):
                image.pack()


def _restore_materials(mesh, original, to_part, *, geometry_only=False):
    """Keep valid OBJ slots. Recover missing color, projected decals and PBR from the bridge."""
    if not original:
        return
    if not original.node_tree:
        if geometry_only:
            mesh.materials.clear()
            mesh.materials.append(original)
        return
    images = {node.image.get("rrb_texture_id"): node.image for node in _image_nodes(original)
              if node.image.get("rrb_texture_id") and not node.image.colorspace_settings.is_data}
    surface = {}
    for key, channel in _SURFACE_MAPS:
        node = original.node_tree.nodes.get("Roblox " + channel)
        if node and node.type == "TEX_IMAGE" and node.image:
            surface[key] = key
            images[key] = node.image
    decals = json.loads(original.get("rrb_decals", "{}"))
    if decals:
        # The imported rig stores vertices in armature space. Decal axes are
        # Roblox part-local, including when the armature has moved since import.
        points = [to_part @ v.co for v in mesh.vertices]
        _add_decal_uvs(mesh, [(v.x, v.z, -v.y) for v in points], decals["decals"])
    if geometry_only:
        mesh.materials.clear()
        for poly in mesh.polygons:
            poly.material_index = 0
    if not mesh.materials:
        mesh.materials.append(original)
    fallback = original
    if not mesh.color_attributes.get("Roblox Color") and any(
            node.type == "VERTEX_COLOR" and node.layer_name == "Roblox Color" for node in original.node_tree.nodes):
        # An OBJ without the bridge's vertex colors would otherwise render black.
        fallback = original.copy()
        for node in list(fallback.node_tree.nodes):
            if node.type == "VERTEX_COLOR" and node.layer_name == "Roblox Color":
                for socket in node.outputs:
                    for link in list(socket.links):
                        link.to_socket.default_value = (1, 1, 1, 1) if socket.type == "RGBA" else 1
                fallback.node_tree.nodes.remove(node)
    bridge_color = _has_color_image(original)
    for index, material in enumerate(list(mesh.materials)):
        if (not material or material == original or material.name.startswith("RRB_unresolved_slot")
                or ((bridge_color or _image_nodes(material)) and not _has_color_image(material))):
            mesh.materials[index] = fallback
            continue
        shader = _shader(material)
        if not shader:
            continue
        # Studio can emit RGBA map_Kd without a separate map_d. Respect
        # explicit opacity maps and the non-transparent SurfaceAppearance modes.
        base = shader.inputs["Base Color"]
        source = base.links[0].from_node if base.is_linked else None
        alpha = shader.inputs["Alpha"]
        use_alpha = (source and source.type == "TEX_IMAGE" and source.image
                     and source.image.channels == 4 and not alpha.is_linked
                     and original.get("rrb_alpha_mode", "Transparency") == "Transparency")
        if not (surface or decals or use_alpha):
            continue
        # A single MTL slot can be shared by different parts with different maps.
        local = material.copy()
        mesh.materials[index] = local
        shader = _shader(local)
        if original.get("rrb_alpha_mode"):
            local["rrb_alpha_mode"] = original["rrb_alpha_mode"]
        if use_alpha:
            output = local.node_tree.nodes[source.name].outputs["Alpha"]
            if alpha.default_value < .999:
                factor = local.node_tree.nodes.new("ShaderNodeMath")
                factor.operation = "MULTIPLY"
                factor.inputs[1].default_value = alpha.default_value
                local.node_tree.links.new(output, factor.inputs[0])
                output = factor.outputs[0]
            local.node_tree.links.new(output, shader.inputs["Alpha"])
        _apply_surface_maps(local.node_tree, shader, surface, images)
        if decals:
            local["rrb_decals"] = original["rrb_decals"]
            _apply_decals(decals, local, shader, images)


def _shared_material_conflicts(matched, by_id):
    """Protect distinct Studio colors/maps if a single OBJ material flattened them."""
    owners = {}
    for identifier, obj in matched.items():
        if len(obj.data.materials) != 1 or len(by_id[identifier].data.materials) != 1:
            continue
        slot = obj.data.materials[0]
        original = by_id[identifier].data.materials[0]
        if not slot or not original or not original.node_tree:
            continue
        owners.setdefault(slot, []).append((identifier, original))
    conflicts = set()
    for slot, group in owners.items():
        if len(group) < 2:
            continue
        if not _has_color_image(slot):
            if len({tuple(mat.diffuse_color) for _, mat in group}) > 1:
                conflicts.update(identifier for identifier, _ in group)
            continue
        # Shared atlases are legitimate. Override only where the bridge has
        # direct evidence of different per-part base textures.
        maps = {}
        for identifier, mat in group:
            node = mat.node_tree.nodes.get("Roblox Texture")
            if node and node.type == "TEX_IMAGE" and node.image and node.image.get("rrb_texture_id"):
                maps[identifier] = node.image["rrb_texture_id"]
        if len(set(maps.values())) > 1:
            conflicts.update(maps)
    return conflicts


def replace_geometry(path, scale, by_id, source, reset_weights, aliases=None, *, geometry_only=False, origin=None):
    if geometry_only:
        return _replace_geometry(path, scale, by_id, source, reset_weights, aliases, True, origin)
    with distinct_materials(path) as prepared:
        return _replace_geometry(prepared, scale, by_id, source, reset_weights, aliases, False, origin)


def _replace_geometry(path, scale, by_id, source, reset_weights, aliases, geometry_only, origin=None):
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
    skin_materials = []
    terrain, layers = None, 0
    try:
        if previous_mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        status = bpy.ops.wm.obj_import(filepath=str(path), global_scale=scale,
            forward_axis="NEGATIVE_Z", up_axis="Y", use_split_objects=True,
            use_split_groups=True, import_vertex_groups=False, validate_meshes=True)
        if "FINISHED" not in status:
            raise ValueError(tr('Blender не смог прочитать OBJ. Проверьте, что Studio закончила экспорт.'))
        imported = [obj for obj in bpy.data.objects if obj not in before and obj.type == "MESH" and obj.data.polygons]
        if origin is not None:
            terrain = cinematic_terrain.prepare(imported, origin, geometry_only)
        matched = {}
        for obj in imported:
            identifier = match(obj)
            if identifier:
                matched.setdefault(identifier, []).append(obj)
        if not matched and not terrain:
            if source == "studio_obj":
                raise ValueError(tr('В OBJ нет деталей этого рига. Выберите тот же риг в Studio и нажмите «Точный OBJ».'))
            raise ValueError(tr('OBJ не содержит частей этой сцены с идентификаторами. В Studio выберите «Катсцена» и нажмите «Точный OBJ».'))
        if not geometry_only:
            _pack_images({mat for chunks in matched.values() for obj in chunks for mat in obj.data.materials},
                         Path(path).resolve().parent, before_data["images"])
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
        conflicts = set() if geometry_only else _shared_material_conflicts(matched, by_id)
        # Prepare all mesh copies before changing any existing object.
        for identifier, obj in matched.items():
            proxy = by_id[identifier]
            original = proxy.data.materials[0] if proxy.data.materials else None
            if proxy.get("rrb_geometry_source") == "studio_skin":
                # Never replace the weighted mesh. A single new color map can
                # use the existing UVs without guessing face-to-material IDs.
                if (not geometry_only and len(proxy.data.materials) == len(obj.data.materials) == 1
                        and proxy.data.uv_layers.get("UVMap") and not _has_color_image(original)
                        and _has_color_image(obj.data.materials[0])):
                    # Use a temporary copy only to prepare the material. Keep
                    # the original vertices, UVs, groups and weights untouched.
                    scratch = obj.data.copy()
                    _restore_materials(scratch, original, Matrix.Identity(4))
                    skin_materials.append((proxy.data, original, scratch.materials[0]))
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
            to_part = (rest_inverse @ Matrix(roblox_to_blender_matrix(part["cframe"], scale))).inverted() if actor else Matrix.Identity(4)
            _restore_materials(mesh, original, to_part, geometry_only=geometry_only or identifier in conflicts)
            replacements.append((proxy, mesh, bone, actor, part if actor else None, names if actor else None))
        if not replacements and not skin_materials and not terrain:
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
        for skin, _, material in skin_materials:
            skin.materials[0] = material
        for proxy, *_ in committed:
            if proxy.get("rrb_weight_source") == "estimated" and "rrb_rigid_bone" in proxy:
                del proxy["rrb_rigid_bone"]
        if terrain:
            layers, discarded = cinematic_terrain.commit(origin, terrain, before)
            before_data["materials"].difference_update(discarded)
            selected = [obj for obj in selected if obj in before]
            if active is not None and active not in before:
                active = None
        for old in {record[1] for record in committed}:
            if old.users == 0:
                bpy.data.meshes.remove(old)
        return len(replacements) + len(skin_materials) + layers
    except Exception:
        for skin, original, _ in skin_materials:
            skin.materials[0] = original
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


def draw_obj_options(operator):
    layout = operator.layout
    layout.prop(operator, "geometry_only", text=tr("Сохранить материалы Blender"), translate=False)
    if operator.filepath.lower().endswith(".obj"):
        layout.prop(operator, "organize_files", text=tr("Переместить OBJ и текстуры в папку"), translate=False)
        if operator.organize_files:
            layout.label(text=Path(operator.filepath).stem + "_RRB", translate=False, icon="FILE_FOLDER")


def organized_path(operator):
    path = operator.filepath
    if operator.organize_files and path.lower().endswith(".obj"):
        try:
            protected = {Path(bpy.path.abspath(image.filepath)).resolve() for image in bpy.data.images
                         if image.source == "FILE" and image.filepath and not image.packed_file}
            path = str(organize_obj(path, protected))
        except (OSError, ValueError) as exc:
            operator.report({"WARNING"}, tr("OBJ подключён. Не удалось собрать папку · {}", exc))
    return path


def replace_proxies_from_studio_obj(
    armature_object: bpy.types.Object,
    filepath: str,
    *,
    log: LogFunction | None = None,
    geometry_only=False,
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
    count = replace_geometry(path, float(armature_object.get("rrb_stud_scale", 1.0)), by_id,
                             "studio_obj", _reset_rigid_weights, _unique_name_aliases(parts), geometry_only=geometry_only)
    armature_object["rrb_exact_obj_filepath"] = str(path)
    armature_object["rrb_exact_obj_parts"] = count
    if log:
        log("INFO", tr('OBJ обновил {} из {} деталей рига.', count, len(proxies)), metadata.get("correlation_id"))
    return count
