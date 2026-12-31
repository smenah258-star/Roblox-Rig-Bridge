"""Build a Blender Armature with rigid parts and weighted MeshPart geometry."""

from __future__ import annotations

import base64
import binascii
import json
import math
import re
from typing import Any, Callable
import zlib

import bpy
from mathutils import Color, Matrix, Vector

from .builtin_assets import DEFAULT_FACE_URI, content_file, standard_head_mesh
from .geometry import geometry_for_part, geometry_source
from .matrix_codec import cframe_to_matrix, roblox_to_blender_matrix
from .protocol import resolved_geometry, validate_rig_payload
from .ui_language import tr


LogFunction = Callable[[str, str, str | None], None]
_SAFE_NAME = re.compile(r"[\x00-\x1f]")


def _matrix(rows: list[list[float]]) -> Matrix:
    return Matrix(tuple(tuple(value for value in row) for row in rows))


def _cframe_blender(components: list[float], stud_scale: float) -> Matrix:
    return _matrix(roblox_to_blender_matrix(components, stud_scale))


def _unique_name(raw_name: str, used: set[str], fallback: str) -> str:
    base = _SAFE_NAME.sub("_", raw_name).strip() or fallback
    base = base.encode("utf-8")[:54].decode("utf-8", "ignore")
    candidate = base
    suffix = 1
    while candidate.casefold() in used:
        suffix_text = f"_{suffix:03d}"
        candidate = base[: 63 - len(suffix_text)] + suffix_text
        suffix += 1
    used.add(candidate.casefold())
    return candidate


def _rb_vector_to_blender(vector: list[float], stud_scale: float) -> Vector:
    return Vector(
        (
            float(vector[0]) * stud_scale,
            -float(vector[2]) * stud_scale,
            float(vector[1]) * stud_scale,
        )
    )


def encode_metadata(metadata: dict[str, Any]) -> str:
    raw = json.dumps(
        metadata, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return base64.b64encode(zlib.compress(raw, level=9)).decode("ascii")


def decode_metadata(armature_object: bpy.types.Object) -> dict[str, Any]:
    return decode_rig_data(armature_object.get("rrb_metadata_zlib_b64"))


def decode_rig_data(encoded: str) -> dict[str, Any]:
    if not isinstance(encoded, str) or not encoded:
        raise ValueError("Active Armature does not contain Roblox bridge metadata")
    try:
        raw = zlib.decompress(base64.b64decode(encoded.encode("ascii")))
        metadata = json.loads(raw.decode("utf-8"))
    except (ValueError, zlib.error, json.JSONDecodeError) as exc:
        raise ValueError(f"Roblox bridge metadata is damaged: {exc}") from exc
    validation = validate_rig_payload(metadata)
    validation.require_valid()
    return metadata


_MATERIAL_SURFACE = {
    "Metal": (0.8, 0.28),
    "CorrodedMetal": (0.65, 0.48),
    "DiamondPlate": (0.7, 0.34),
    "Glass": (0.0, 0.08),
    "Neon": (0.0, 0.2),
    "SmoothPlastic": (0.0, 0.34),
    "Plastic": (0.0, 0.48),
    "Wood": (0.0, 0.62),
    "WoodPlanks": (0.0, 0.68),
    "Concrete": (0.0, 0.78),
    "Brick": (0.0, 0.72),
    "Fabric": (0.0, 0.9),
}


_SURFACE_MAPS = (("normal_ref", "Normal"), ("roughness_ref", "Roughness"), ("metalness_ref", "Metallic"))


def _layers(part):
    return [*part.get("classic_clothing", ()), *part.get("decals", ())]


def _create_embedded_images(
    payload: dict[str, Any],
    log: LogFunction | None,
    correlation_id: str | None,
    *, raw_channels: bool = False,
) -> dict[str | tuple[str, str], bpy.types.Image]:
    result = {}
    parts = payload.get("parts", payload.get("nodes", []))
    colors = {p.get("texture_ref") for p in parts}
    colors.update(d["texture_ref"] for p in parts for d in _layers(p))
    maps = {(p.get("surface_appearance") or {}).get(key) for p in parts for key, _ in _SURFACE_MAPS}
    for index, texture in enumerate(payload.get("textures", [])):
        try:
            if not isinstance(texture, dict):
                raise ValueError("texture entry is not an object")
            texture_id = str(texture["id"])
            width = int(texture["width"])
            height = int(texture["height"])
            if width < 1 or height < 1 or width > 1024 or height > 1024:
                raise ValueError(f"invalid texture dimensions {width}x{height}")
            raw = base64.b64decode(
                str(texture["rgba_base64"]).encode("ascii"), validate=True
            )
            expected = width * height * 4
            if len(raw) != expected:
                raise ValueError(
                    f"pixel buffer has {len(raw)} bytes; expected {expected}"
                )

            # Blender ships NumPy. Flip once and share the packed pixels across
            # materials. A color and a data map require distinct color spaces.
            import numpy as np
            pixels = np.frombuffer(raw, dtype=np.uint8).reshape(height, -1)
            values = pixels[::-1].astype(np.float32).ravel()
            values *= 1.0 / 255.0
            uses = [False, True] if texture_id in colors and texture_id in maps else [raw_channels or texture_id in maps]
            for data_map in uses:
                image = bpy.data.images.new(f"RRB_Texture_{index + 1}", width=width, height=height,
                                            alpha=True, is_data=data_map)
                image.alpha_mode = "CHANNEL_PACKED" if data_map else "STRAIGHT"
                image.pixels.foreach_set(values)
                image.update()
                image.pack()
                image["rrb_texture_id"] = texture_id
                key = ("data", texture_id) if data_map and texture_id in colors else texture_id
                result[key] = image
        except (KeyError, TypeError, ValueError, binascii.Error) as exc:
            if log:
                log(
                    "WARNING",
                    f"Embedded texture {index + 1} was skipped: {exc}",
                    correlation_id,
                )
    for part in parts:
        for decal in part.get("decals", []):
            ref = decal["texture_ref"]
            if ref in result or decal.get("texture_id") != DEFAULT_FACE_URI:
                continue
            file = content_file("textures/face.png")
            if file is not None:
                try:
                    image = bpy.data.images.load(str(file), check_existing=False)
                    image.pack()
                    image["rrb_texture_id"] = ref
                    result[ref] = image
                except RuntimeError as exc:
                    if log:
                        log("WARNING", tr('Не удалось загрузить стандартное лицо Roblox: {}', exc), correlation_id)
    return result


# Roblox-local normal, horizontal and vertical axes of the projected image.
_DECAL_AXES = {
    "Front": (2, -1, 0, -1, 1, 1), "Back": (2, 1, 0, 1, 1, 1),
    "Left": (0, -1, 2, 1, 1, 1), "Right": (0, 1, 2, -1, 1, 1),
    "Top": (1, 1, 0, 1, 2, -1), "Bottom": (1, -1, 0, 1, 2, 1),
}


def _decal_uv_name(face: str) -> str:
    return f"RRB_Decal_{face}"


def _apply_decals(part, material, principled, texture_images):
    base_color = principled.inputs["Base Color"]
    tree = material.node_tree
    color_output = base_color.links[0].from_socket if base_color.is_linked else None
    for decal in sorted(part.get("decals", []), key=lambda item: item.get("z_index", 1)):
        image = texture_images.get(decal["texture_ref"])
        face = decal["face"]
        if image is None or face not in _DECAL_AXES:
            continue
        uv = tree.nodes.new("ShaderNodeUVMap")
        uv.uv_map = "RRB_Classic" if decal.get("classic_region") else _decal_uv_name(face)
        texture = tree.nodes.new("ShaderNodeTexImage")
        texture.label = "Roblox Classic" if decal.get("classic_region") else f"Roblox Decal · {face}"
        texture.image, texture.extension = image, "CLIP"
        coordinates = uv.outputs["UV"]
        mask = None
        if "tile" in decal:
            tile_u, tile_v, offset_u, offset_v = decal["tile"]
            _, _, horizontal, _, vertical, _ = _DECAL_AXES[face]
            width, height = part["size"][horizontal], part["size"][vertical]
            mapping = tree.nodes.new("ShaderNodeVectorMath")
            mapping.operation = "MULTIPLY_ADD"
            mapping.inputs[1].default_value = (width / tile_u, height / tile_v, 1)
            # Roblox starts at the top of the face, Blender UVs at the bottom.
            mapping.inputs[2].default_value = (-offset_u / tile_u, 1 + (offset_v - height) / tile_v, 0)
            tree.links.new(coordinates, mapping.inputs[0])
            texture.extension = "REPEAT"
            # The hidden faces have UV (-1,-1). Exclude them before repeating.
            split = tree.nodes.new("ShaderNodeSeparateXYZ")
            tree.links.new(coordinates, split.inputs[0])
            mask = tree.nodes.new("ShaderNodeMath")
            mask.operation = "GREATER_THAN"
            mask.inputs[1].default_value = -0.5
            tree.links.new(split.outputs["X"], mask.inputs[0])
            coordinates = mapping.outputs["Vector"]
        tree.links.new(coordinates, texture.inputs["Vector"])

        tint = tree.nodes.new("ShaderNodeMixRGB")
        tint.blend_type = "MULTIPLY"
        tint.inputs[0].default_value = 1.0
        decal_color = Color(decal.get("color", [1, 1, 1]))
        decal_color = decal_color.from_srgb_to_scene_linear()
        tint.inputs[2].default_value = (*decal_color, 1)
        tree.links.new(texture.outputs["Color"], tint.inputs[1])
        opacity = tree.nodes.new("ShaderNodeMath")
        opacity.operation = "MULTIPLY"
        opacity.inputs[1].default_value = 1.0 - decal.get("transparency", 0.0)
        alpha = texture.outputs["Alpha"]
        if mask is not None:
            masked = tree.nodes.new("ShaderNodeMath")
            masked.operation = "MULTIPLY"
            tree.links.new(alpha, masked.inputs[0])
            tree.links.new(mask.outputs[0], masked.inputs[1])
            alpha = masked.outputs[0]
        tree.links.new(alpha, opacity.inputs[0])

        mix = tree.nodes.new("ShaderNodeMixRGB")
        mix.inputs[1].default_value = material.diffuse_color
        if color_output is not None:
            tree.links.new(color_output, mix.inputs[1])
        tree.links.new(opacity.outputs[0], mix.inputs[0])
        tree.links.new(tint.outputs[0], mix.inputs[2])
        color_output = mix.outputs[0]
    if color_output is not None:
        tree.links.new(color_output, base_color)


def _classic_rect(region, face):
    # 585 x 559 classic clothing template, two-pixel gutters. Coordinates
    # start at the top left. Both arms and legs use the same side layouts.
    if region == "Torso":
        if face in {"Top", "Bottom"}:
            return 231, 8 if face == "Top" else 204, 128, 64
        return ({"Right": 165, "Front": 231, "Left": 361, "Back": 427}[face],
                74, 128 if face in {"Front", "Back"} else 64, 128)
    if face in {"Top", "Bottom"}:
        return 217 if region == "Right" else 308, 289 if face == "Top" else 485, 64, 64
    start, order = (19, ("Left", "Back", "Right", "Front")) if region == "Right" else (
        308, ("Front", "Left", "Back", "Right"))
    return start + 66 * order.index(face), 355, 64, 128


def _add_decal_uvs(mesh, source_vertices, layers):
    if not source_vertices or not layers:
        return
    region = next((d["classic_region"] for d in layers if d.get("classic_region")), None)
    decal_faces = {d["face"] for d in layers if not d.get("classic_region")}
    vertices = [Vector(vertex) for vertex in source_vertices]
    minimum = [min(vertex[axis] for vertex in vertices) for axis in range(3)]
    spans = [max(1e-8, max(vertex[axis] for vertex in vertices) - minimum[axis]) for axis in range(3)]
    def project(index, face):
        _, _, horizontal, sx, vertical, sy = _DECAL_AXES[face]
        point = vertices[index]
        u = (point[horizontal] - minimum[horizontal]) / spans[horizontal]
        v = (point[vertical] - minimum[vertical]) / spans[vertical]
        return u if sx > 0 else 1 - u, v if sy > 0 else 1 - v

    if region and "RRB_Classic" not in mesh.uv_layers and len(mesh.uv_layers) < 8:
        layer = mesh.uv_layers.new(name="RRB_Classic")
        for polygon in mesh.polygons:
            a, b, c = (vertices[i] for i in polygon.vertices[:3])
            normal = (b - a).cross(c - a)
            face = max(_DECAL_AXES, key=lambda f: normal[_DECAL_AXES[f][0]] * _DECAL_AXES[f][1])
            x, y, width, height = _classic_rect(region, face)
            for loop, index in zip(polygon.loop_indices, polygon.vertices):
                u, v = project(index, face)
                # Stay half a texel inside each rectangle to avoid seams.
                layer.data[loop].uv = ((x + .5 + u * (width - 1)) / 585,
                                       1 - (y + .5 + (1 - v) * (height - 1)) / 559)
    for face in decal_faces & _DECAL_AXES.keys():
        if len(mesh.uv_layers) >= 8:
            break
        if _decal_uv_name(face) in mesh.uv_layers:
            continue
        normal_axis, normal_sign = _DECAL_AXES[face][:2]
        layer = mesh.uv_layers.new(name=_decal_uv_name(face))
        for polygon in mesh.polygons:
            first, second, third = (vertices[index] for index in polygon.vertices[:3])
            normal = (second - first).cross(third - first)
            visible = normal[normal_axis] * normal_sign > 0.0
            for loop, vertex_index in zip(polygon.loop_indices, polygon.vertices):
                if not visible:
                    layer.data[loop].uv = (-1.0, -1.0)
                    continue
                layer.data[loop].uv = project(vertex_index, face)


def _apply_surface_maps(node_tree, principled, surface, texture_images):
    for row, (key, channel) in enumerate(_SURFACE_MAPS):
        ref = surface.get(key)
        data_image = texture_images.get(("data", ref), texture_images.get(ref))
        if not data_image or channel not in principled.inputs or principled.inputs[channel].is_linked:
            continue
        tex = node_tree.nodes.new("ShaderNodeTexImage")
        tex.name = tex.label = "Roblox " + channel
        tex.location = (-840, -340 - row * 330)
        tex.image = data_image
        output = tex.outputs["Color"]
        if channel == "Normal":
            normal = node_tree.nodes.new("ShaderNodeNormalMap")
            normal.location = (-480, -340)
            node_tree.links.new(output, normal.inputs["Color"])
            output = normal.outputs["Normal"]
        node_tree.links.new(output, principled.inputs[channel])


def _create_material(
    part: dict[str, Any],
    texture_images: dict[str | tuple[str, str], bpy.types.Image],
) -> bpy.types.Material:
    material = bpy.data.materials.new(name=f"RRB_{part['name']}_Material")
    color = part.get("color", [0.64, 0.64, 0.64])
    alpha = 1.0 - float(part.get("transparency", 0.0))
    linear_color = Color(
        (float(color[0]), float(color[1]), float(color[2]))
    )
    linear_color = linear_color.from_srgb_to_scene_linear()
    material.diffuse_color = (
        linear_color.r,
        linear_color.g,
        linear_color.b,
        alpha,
    )
    material.use_nodes = True
    node_tree = material.node_tree
    principled = next(
        (
            node
            for node in node_tree.nodes
            if node.type == "BSDF_PRINCIPLED"
        ),
        None,
    ) if node_tree else None
    if principled is not None:
        base_color = principled.inputs.get("Base Color")
        alpha_input = principled.inputs.get("Alpha")
        metallic_input = principled.inputs.get("Metallic")
        roughness_input = principled.inputs.get("Roughness")
        if base_color is not None:
            base_color.default_value = material.diffuse_color
        if alpha_input is not None:
            alpha_input.default_value = alpha

        material_name = str(part.get("material", "Plastic"))
        metallic, roughness = _MATERIAL_SURFACE.get(
            material_name, (0.0, 0.5)
        )
        reflectance = max(0.0, min(1.0, float(part.get("reflectance", 0.0))))
        roughness = min(roughness, max(0.04, 0.5 - reflectance * 0.42))
        if metallic_input is not None:
            metallic_input.default_value = metallic
        if roughness_input is not None:
            roughness_input.default_value = roughness
        material.metallic = metallic
        material.roughness = roughness

        surface = part.get("surface_appearance") or {}
        if "alpha_mode" in surface:
            material["rrb_alpha_mode"] = surface["alpha_mode"]
        _apply_surface_maps(node_tree, principled, surface, texture_images)
        texture_ref = part.get("texture_ref")
        image = texture_images.get(texture_ref)
        if image is not None and node_tree is not None:
            texture_node = node_tree.nodes.new("ShaderNodeTexImage")
            texture_node.name = "Roblox Texture"
            texture_node.label = str(part.get("texture_id") or "Embedded Texture")
            texture_node.image = image
            texture_node.location = (-840, 90)
            texture_node.interpolation = "Linear"
            for node in node_tree.nodes:
                node.select = False
            texture_node.select = True
            node_tree.nodes.active = texture_node
            if base_color is not None:
                tint_node = node_tree.nodes.new("ShaderNodeMixRGB")
                tint_node.name = "Roblox Body Color"
                tint_node.blend_type = "MULTIPLY"
                tint_node.inputs["Fac"].default_value = 1.0
                tint_node.location = (-510, 90)
                tint = surface.get("color")
                tint_node.inputs["Color2"].default_value = (
                    (*Color(tint).from_srgb_to_scene_linear(), 1) if tint else material.diffuse_color
                )
                node_tree.links.new(
                    texture_node.outputs["Color"], tint_node.inputs["Color1"]
                )
                output = tint_node.outputs["Color"]
                if surface.get("alpha_mode") in ("Overlay", "TintMask"):
                    blend = node_tree.nodes.new("ShaderNodeMixRGB")
                    blend.name = "Roblox " + surface["alpha_mode"]
                    blend.location = (-300, 90)
                    node_tree.links.new(texture_node.outputs["Alpha"], blend.inputs[0])
                    if surface["alpha_mode"] == "TintMask":
                        node_tree.links.new(texture_node.outputs["Color"], blend.inputs[1])
                    else:
                        blend.inputs[1].default_value = material.diffuse_color
                    node_tree.links.new(output, blend.inputs[2])
                    output = blend.outputs[0]
                node_tree.links.new(output, base_color)
            if alpha_input is not None and surface.get("alpha_mode", "Transparency") == "Transparency":
                if alpha < 0.999:
                    alpha_node = node_tree.nodes.new("ShaderNodeMath")
                    alpha_node.name = "Roblox Transparency"
                    alpha_node.operation = "MULTIPLY"
                    alpha_node.inputs[1].default_value = alpha
                    node_tree.links.new(
                        texture_node.outputs["Alpha"], alpha_node.inputs[0]
                    )
                    node_tree.links.new(alpha_node.outputs[0], alpha_input)
                else:
                    node_tree.links.new(
                        texture_node.outputs["Alpha"], alpha_input
                    )

    if principled is not None and (part.get("geometry") or {}).get("colors"):
        vertex_color = node_tree.nodes.new("ShaderNodeVertexColor")
        vertex_color.layer_name = "Roblox Color"
        tint = node_tree.nodes.new("ShaderNodeMixRGB")
        tint.blend_type = "MULTIPLY"
        tint.inputs[0].default_value = 1.0
        tint.inputs[1].default_value = material.diffuse_color
        if base_color.is_linked:
            node_tree.links.new(base_color.links[0].from_socket, tint.inputs[1])
        node_tree.links.new(vertex_color.outputs["Color"], tint.inputs[2])
        node_tree.links.new(tint.outputs[0], base_color)
        opacity = node_tree.nodes.new("ShaderNodeMath")
        opacity.operation = "MULTIPLY"
        opacity.inputs[0].default_value = alpha
        if alpha_input.is_linked:
            node_tree.links.new(alpha_input.links[0].from_socket, opacity.inputs[0])
        node_tree.links.new(vertex_color.outputs["Alpha"], opacity.inputs[1])
        node_tree.links.new(opacity.outputs[0], alpha_input)
    if principled is not None and (part.get("decals") or part.get("classic_clothing")):
        projected = {"size": part["size"], "decals": _layers(part)}
        material["rrb_decals"] = json.dumps(projected)
        _apply_decals(projected, material, principled, texture_images)
    if alpha < 0.999:
        material.surface_render_method = "DITHERED"
    return material


def _create_visual_mesh(
    part: dict[str, Any],
    part_local_matrix: Matrix,
    stud_scale: float,
) -> bpy.types.Mesh:
    """Shared visual builder for rigid actors and static scene references."""
    source_vertices, faces, uvs, smooth = geometry_for_part(part)

    vertices: list[tuple[float, float, float]] = []
    for source_vertex in source_vertices:
        local_vertex = _rb_vector_to_blender(source_vertex, stud_scale)
        transformed = part_local_matrix @ local_vertex
        vertices.append(tuple(float(value) for value in transformed))

    mesh = bpy.data.meshes.new(name=f"RRB_{part['name']}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update(calc_edges=True)
    visual = part.get("visual") or {}
    mesh_type = str(visual.get("mesh_type") or part.get("shape", "")).casefold()
    if smooth:
        cylinder = not part.get("geometry") and mesh_type in {"cylinder", "cylindermesh"}
        for polygon in mesh.polygons:
            # Use source coordinates so rotated rig parts retain flat caps.
            polygon.use_smooth = not cylinder or len({source_vertices[i][0] for i in polygon.vertices}) > 1
    exact = part.get("geometry") or {}
    if layer := exact.get("normals"):
        normal_matrix = part_local_matrix.to_3x3().inverted_safe().transposed()
        normals = [(normal_matrix @ _rb_vector_to_blender(v, 1)).normalized() for v in layer["values"]]
        mesh.normals_split_custom_set([normals[i] if i >= 0 else (0, 0, 0)
                                       for face in layer["corners"] for i in face])
    if layer := exact.get("colors"):
        attribute = mesh.color_attributes.new(name="Roblox Color", type="FLOAT_COLOR", domain="CORNER")
        values = layer["values"]
        for polygon, face in zip(mesh.polygons, layer["corners"]):
            for loop, i in zip(polygon.loop_indices, face):
                attribute.data[loop].color_srgb = values[i] if i >= 0 else (1, 1, 1, 1)
    if not part.get("geometry") and mesh_type == "head":
        native = standard_head_mesh()
        axis_scale = [abs(value) for value in visual.get("scale", [1, 1, 1])]
        if native and min(axis_scale) > 1e-6:
            normal_matrix = part_local_matrix.to_3x3().inverted_safe().transposed()
            normals = []
            for normal in native.normals:
                corrected = [component / scale for component, scale in zip(normal, axis_scale)]
                normals.append((normal_matrix @ _rb_vector_to_blender(corrected, 1.0)).normalized())
            mesh.normals_split_custom_set_from_vertices(normals)

    if isinstance(uvs, list) and len(uvs) == len(mesh.polygons):
        uv_layer = mesh.uv_layers.new(name="UVMap")
        for polygon, face_uvs in zip(mesh.polygons, uvs):
            if not isinstance(face_uvs, list) or len(face_uvs) != len(
                polygon.loop_indices
            ):
                continue
            for loop_index, uv in zip(polygon.loop_indices, face_uvs):
                uv_layer.data[loop_index].uv = (
                    float(uv[0]),
                    1.0 - float(uv[1]),
                )

    _add_decal_uvs(mesh, source_vertices, _layers(part))
    return mesh


def _create_part_object(
    collection: bpy.types.Collection,
    armature_object: bpy.types.Object,
    part: dict[str, Any],
    part_local_matrix: Matrix,
    bone_name: str,
    stud_scale: float,
    texture_images: dict[str | tuple[str, str], bpy.types.Image],
    bone_names: dict[str, str],
) -> bpy.types.Object:
    mesh = _create_visual_mesh(part, part_local_matrix, stud_scale)

    part_object = bpy.data.objects.new(part["name"], mesh)
    collection.objects.link(part_object)
    part_object.parent = armature_object
    part_object.matrix_parent_inverse = Matrix.Identity(4)
    part_object.matrix_basis = Matrix.Identity(4)
    part_object["rrb_part_id"] = part["id"]
    part_object["rrb_class_name"] = part["class_name"]
    part_object["rrb_geometry_source"] = geometry_source(part)
    material = _create_material(part, texture_images)
    part_object.color = material.diffuse_color
    mesh.materials.append(material)

    skin = (part.get("geometry") or {}).get("skin")
    if skin:
        part_object["rrb_weight_source"] = "studio"
        # An influence on a welded section's own pivot follows its rigid
        # parent. Only articulated parts have a separate armature bone.
        groups = [part_object.vertex_groups.new(name=bone_name if key == part["id"] else bone_names[key])
                  for key in skin["bones"]]
        unweighted = []
        for index, weights in enumerate(skin["weights"]):
            for group, weight in weights:
                groups[group].add([index], weight, "REPLACE")
            if not weights:
                unweighted.append(index)
        if unweighted:
            host = part_object.vertex_groups.get(bone_name) or part_object.vertex_groups.new(name=bone_name)
            host.add(unweighted, 1.0, "REPLACE")
    elif part.get("skinned") and part.get("geometry"):
        from .skin_weights import bind_estimated
        bind_estimated(part_object, armature_object, part, bone_names)
    elif mesh.vertices:
        part_object["rrb_rigid_bone"] = bone_name
        part_object.vertex_groups.new(name=bone_name).add(list(range(len(mesh.vertices))), 1.0, "REPLACE")
    modifier = part_object.modifiers.new(name="Roblox Rig", type="ARMATURE")
    modifier.object = armature_object
    modifier.use_deform_preserve_volume = False
    return part_object


def repair_legacy_mesh_parents() -> int:
    repaired = 0
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.library or obj.parent or not obj.get("rrb_part_id"):
            continue
        rig = next((modifier.object for modifier in obj.modifiers
                    if modifier.type == "ARMATURE" and modifier.name == "Roblox Rig"
                    and modifier.object and modifier.object.get("rrb_metadata_zlib_b64")), None)
        if rig:
            world = obj.matrix_world.copy()
            obj.parent = rig
            obj.matrix_parent_inverse = Matrix.Identity(4)
            obj.matrix_basis = rig.matrix_world.inverted_safe() @ world
            repaired += 1
    return repaired


def _cleanup_collection(collection: bpy.types.Collection | None) -> None:
    if collection is None:
        return
    for obj in list(collection.objects):
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and getattr(data, "users", 1) == 0:
            if isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
            elif isinstance(data, bpy.types.Armature):
                bpy.data.armatures.remove(data)
    if collection.users == 0:
        bpy.data.collections.remove(collection)
    else:
        for scene in bpy.data.scenes:
            if collection in scene.collection.children[:]:
                scene.collection.children.unlink(collection)
        bpy.data.collections.remove(collection)


def import_rig(
    payload: dict[str, Any],
    stud_scale: float = 1.0,
    move_to_origin: bool = False,
    log: LogFunction | None = None,
) -> bpy.types.Object:
    validation = validate_rig_payload(payload)
    validation.require_valid()
    if stud_scale <= 0 or not math.isfinite(stud_scale):
        raise ValueError("Stud scale must be a finite number greater than zero")

    correlation_id = payload.get("correlation_id")
    if log:
        for warning in validation.warnings:
            log("WARNING", warning, correlation_id)
        for warning in payload.get("warnings") or []:
            if isinstance(warning, str):
                log("WARNING", warning, correlation_id)
        for part in payload["parts"]:
            if part.get("skinned") and not (part.get("geometry") or {}).get("skin"):
                log("WARNING", tr("{}: исходные веса недоступны. Веса для предпросмотра будут рассчитаны по поверхности.", part["name"]), correlation_id)

    texture_images = _create_embedded_images(payload, log, correlation_id)
    collection: bpy.types.Collection | None = None
    previous_active = bpy.context.view_layer.objects.active
    previous_mode = previous_active.mode if previous_active else "OBJECT"
    selected_before = list(bpy.context.selected_objects)

    try:
        collection = bpy.data.collections.new(name=f"RRB_{payload['name']}")
        bpy.context.scene.collection.children.link(collection)

        armature_data = bpy.data.armatures.new(name=f"{payload['name']}_Rig")
        armature_object = bpy.data.objects.new(payload["name"], armature_data)
        collection.objects.link(armature_object)
        armature_object.show_in_front = True
        armature_data.display_type = "OCTAHEDRAL"
        armature_data.show_names = len(payload["parts"]) <= 40

        parts = resolved_geometry(payload["parts"])
        motors = payload["motors"]
        part_by_id = {part["id"]: part for part in parts}
        motor_by_child = {motor["part1_id"]: motor for motor in motors}
        root_id = payload["root_part_id"]

        part_world = {
            part_id: _cframe_blender(part["cframe"], stud_scale)
            for part_id, part in part_by_id.items()
        }
        root_world = part_world[root_id]
        root_world_inverse = root_world.inverted_safe()
        part_local = {
            part_id: root_world_inverse @ world_matrix
            for part_id, world_matrix in part_world.items()
        }
        armature_world = root_world.copy()
        if move_to_origin:
            armature_world.translation = Vector((0.0, 0.0, 0.0))
        armature_object.matrix_world = armature_world

        controlled_part_ids = {root_id}
        for motor in motors:
            controlled_part_ids.add(motor["part0_id"])
            controlled_part_ids.add(motor["part1_id"])

        joint_rest: dict[str, Matrix] = {root_id: Matrix.Identity(4)}
        parent_part: dict[str, str] = {}
        child_parts: dict[str, list[str]] = {}
        for motor in motors:
            child_id = motor["part1_id"]
            parent_id = motor["part0_id"]
            joint_rest[child_id] = (
                part_local[child_id]
                @ _cframe_blender(motor["c1"], stud_scale)
            )
            parent_part[child_id] = parent_id
            child_parts.setdefault(parent_id, []).append(child_id)

        used_names: set[str] = set()
        bone_name_by_part: dict[str, str] = {}
        for part in parts:
            if part["id"] in controlled_part_ids:
                bone_name_by_part[part["id"]] = _unique_name(
                    part["name"], used_names, "Part"
                )

        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        armature_object.select_set(True)
        bpy.context.view_layer.objects.active = armature_object
        bpy.ops.object.mode_set(mode="EDIT")

        edit_bones: dict[str, bpy.types.EditBone] = {}
        primary_child: dict[str, str] = {
            part_id: children[0]
            for part_id, children in child_parts.items()
            if len(children) == 1
        }
        for part in parts:
            part_id = part["id"]
            if part_id not in bone_name_by_part:
                continue
            edit_bone = armature_data.edit_bones.new(bone_name_by_part[part_id])
            matrix = joint_rest.get(part_id, part_local[part_id])
            head = matrix.to_translation()
            orientation = matrix.to_3x3()
            size_hint = max(float(value) for value in part["size"]) * stud_scale
            tail: Vector | None = None
            next_part_id = primary_child.get(part_id)
            if next_part_id is not None:
                next_matrix = joint_rest.get(
                    next_part_id, part_local[next_part_id]
                )
                next_head = next_matrix.to_translation()
                if (next_head - head).length_squared >= 1e-8:
                    tail = next_head
            if tail is None and not child_parts.get(part_id):
                center_direction = part_local[part_id].to_translation() - head
                if center_direction.length_squared >= 1e-8:
                    tail = head + center_direction * 2.0
            if tail is None:
                direction = orientation @ Vector((0.0, 1.0, 0.0))
                if direction.length_squared < 1e-12:
                    direction = Vector((0.0, 1.0, 0.0))
                bone_length = max(0.1, min(2.0, size_hint * 0.5))
                tail = head + direction.normalized() * bone_length
            edit_bone.head = head
            edit_bone.tail = tail
            roll_axis = orientation @ Vector((0.0, 0.0, 1.0))
            if roll_axis.length_squared >= 1e-12:
                edit_bone.align_roll(roll_axis)
            edit_bone.use_connect = False
            edit_bone.use_deform = True
            edit_bone.use_inherit_rotation = True
            edit_bone.inherit_scale = "NONE"
            edit_bones[part_id] = edit_bone

        for child_id, parent_id in parent_part.items():
            if child_id in edit_bones and parent_id in edit_bones:
                edit_bones[child_id].parent = edit_bones[parent_id]
                # A coincident pivot (e.g. R6 RootJoint) gets a display-only
                # parent tail. Connecting to that tail moves and pins the child.
                if (primary_child.get(parent_id) == child_id
                        and part_by_id[child_id]["class_name"] != "Bone"
                        and (edit_bones[parent_id].tail - edit_bones[child_id].head).length_squared < 1e-12):
                    edit_bones[child_id].use_connect = True

        bpy.ops.object.mode_set(mode="OBJECT")

        for part_id, bone_name in bone_name_by_part.items():
            bone = armature_data.bones.get(bone_name)
            if bone:
                bone["rrb_part_id"] = part_id
                bone["rrb_part_name"] = part_by_id[part_id]["name"]
                bone["rrb_is_bone"] = part_by_id[part_id]["class_name"] == "Bone"

        for part in parts:
            if part["class_name"] == "Bone":
                continue
            bone_name = bone_name_by_part.get(part.get("rigid_parent_id", part["id"]), bone_name_by_part[root_id])
            _create_part_object(
                collection,
                armature_object,
                part,
                part_local[part["id"]],
                bone_name,
                stud_scale,
                texture_images,
                bone_name_by_part,
            )

        # The actual pixels live on packed images. Decode only the rig and
        # references when evaluating a grip or preparing an animation export.
        metadata = {
            key: value
            for key, value in payload.items()
            if key not in {"parts", "textures"}
        }
        metadata["parts"] = [
            {key: value for key, value in part.items() if key not in {"geometry", "geometry_ref", "texture_ref"}}
            for part in parts
        ]
        metadata["bone_name_by_part"] = bone_name_by_part
        armature_object["rrb_protocol_version"] = int(
            payload["protocol_version"]
        )
        armature_object["rrb_rig_id"] = payload["rig_id"]
        armature_object["rrb_root_part_id"] = root_id
        armature_object["rrb_stud_scale"] = float(stud_scale)
        armature_object["rrb_moved_to_origin"] = bool(move_to_origin)
        armature_object["rrb_metadata_zlib_b64"] = encode_metadata(metadata)

        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        armature_object.select_set(True)
        bpy.context.view_layer.objects.active = armature_object

        if log:
            log(
                "INFO",
                (
                    f"Imported {len(parts)} part(s) and {len(motors)} "
                    f"Motor6D joint(s) as {armature_object.name!r}"
                ),
                correlation_id,
            )
        return armature_object
    except Exception:
        try:
            if bpy.context.object and bpy.context.object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
        _cleanup_collection(collection)
        for image in texture_images.values():
            if bpy.data.images.get(image.name) is image and image.users == 0:
                bpy.data.images.remove(image)
        for obj in selected_before:
            if obj.name in bpy.data.objects:
                obj.select_set(True)
        if previous_active and previous_active.name in bpy.data.objects:
            bpy.context.view_layer.objects.active = previous_active
            if previous_mode != "OBJECT":
                try:
                    bpy.ops.object.mode_set(mode=previous_mode)
                except Exception:
                    pass
        raise
