"""Reassemble Exact OBJ terrain in the cutscene's local coordinate system."""

from array import array
import re

import bpy

from .ui_language import tr

_HEADER = re.compile(r"rrbt([0-9a-f]{8})(\d{4})(\d{4})(\d{5})([0-9a-f]{8})([a-z]+?)zt")


def _signature(scene_id):
    key = 0
    for byte in scene_id.encode("utf-8"):
        key = (key * 33 + byte) % 2**32
    return f"{key:08x}"


def _chunks(objects, scene_id):
    signature = _signature(scene_id)
    pieces, totals = {}, set()
    for obj in objects:
        for name in (obj.name, obj.data.name):
            token = _HEADER.search(name.casefold())
            if token:
                break
        if not token:
            continue
        key, index, total, triangles, rgba, material = token.groups()
        if key != signature:
            raise ValueError(tr("Terrain из другого проекта. Выберите OBJ этой катсцены."))
        totals.add(int(total))
        info, chunks = pieces.setdefault(int(index), (token.groups(), []))
        if info != token.groups():
            totals.add(-1)
        chunks.append(obj)
    if pieces:
        if (totals != {len(pieces)} or min(pieces) != 1 or max(pieces) != len(pieces)
                or any(sum(len(obj.data.loop_triangles) for obj in chunks) != int(info[3])
                       for info, chunks in pieces.values())):
            raise ValueError(tr("В OBJ потеряна часть Terrain. Повторите «Точный OBJ» и дождитесь сохранения."))
    return [pieces[k] for k in sorted(pieces)]


def _linear(value):
    value /= 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _material(name, rgba):
    mat = bpy.data.materials.new("Terrain · " + name.title())
    mat["rrb_terrain_material"] = name
    red, green, blue, alpha = bytes.fromhex(rgba)
    color = (_linear(red), _linear(green), _linear(blue), alpha / 255)
    mat.diffuse_color = color
    mat.use_nodes = True
    shader = next(node for node in mat.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
    shader.inputs["Base Color"].default_value = (*color[:3], 1.0)
    shader.inputs["Alpha"].default_value = color[3]
    shader.inputs["Roughness"].default_value = 0.2 if name == "water" else 0.85
    if name == "water":
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
        elif hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
    return mat


def _mesh(kind, pieces, scale, previous):
    mesh = bpy.data.meshes.new("Terrain" if kind == "land" else "Terrain · Water")
    vertices, faces, indices, slots = [], [], {}, {}
    face_materials = array("i")
    # Studio may split a shared edge across OBJ groups or materials. Quantize
    # only the lookup key, so welding does not smooth away terrain detail.
    precision = 10000 / scale
    for info, chunks in pieces:
        rgba, name = info[4:]
        if name not in slots:
            slots[name] = len(slots)
            mesh.materials.append(previous.get(name) or _material(name, rgba))
        for chunk in chunks:
            remap = []
            matrix = chunk.matrix_world.copy()
            for vertex in chunk.data.vertices:
                point = matrix @ vertex.co
                key = tuple(round(x * precision) for x in point)
                index = indices.setdefault(key, len(vertices))
                if index == len(vertices):
                    vertices.append(tuple(point))
                remap.append(index)
            for triangle in chunk.data.loop_triangles:
                a, b, c = triangle.vertices
                face = remap[a], remap[b], remap[c]
                if len(set(face)) == 3:
                    faces.append(face)
                    face_materials.append(slots[name])
    if not faces:
        raise ValueError(tr("В OBJ потеряна часть Terrain. Повторите «Точный OBJ» и дождитесь сохранения."))
    mesh.from_pydata(vertices, [], faces)
    mesh.polygons.foreach_set("material_index", face_materials)
    mesh.polygons.foreach_set("use_smooth", array("b", [1]) * len(faces))
    mesh["rrb_terrain_slots"] = list(slots)
    mesh.update()
    return mesh


def prepare(objects, origin, geometry_only):
    from . import cinematic_scene as shot
    pieces = _chunks(objects, origin["rrb_scene_id"])
    if not pieces:
        return None
    collection = shot.scene_collection(origin, "ENVIRONMENT")
    old = {}
    for obj in collection.objects:
        kind = obj.get("rrb_terrain_kind")
        if (obj.type == "MESH" and obj.parent == origin and kind in {"land", "water"}
                and obj.get("rrb_scene_role") == "TERRAIN" and obj.get("rrb_scene_id") == origin["rrb_scene_id"]):
            if kind in old:
                raise ValueError(tr("В окружении есть копии Terrain. Уберите дубликаты перед обновлением OBJ."))
            old[kind] = obj
    meshes = {}
    for kind in ("land", "water"):
        subset = [(info, chunks) for info, chunks in pieces if (info[-1] == "water") == (kind == "water")]
        if subset:
            keep = {}
            if geometry_only and kind in old:
                data = old[kind].data
                keep = dict(zip(data.get("rrb_terrain_slots", []), data.materials))
            meshes[kind] = _mesh(kind, subset, origin["rrb_stud_scale"], keep)
    return collection, old, meshes


def commit(origin, prepared, before):
    """Commit last. Reuse handles so visibility and references survive a refresh."""
    from . import cinematic_scene as shot
    collection, old, meshes = prepared
    created, replaced = [], []
    try:
        for kind, mesh in meshes.items():
            if kind in old:
                obj = old[kind]
                replaced.append((obj, obj.data))
                obj.data = mesh
            else:
                obj = bpy.data.objects.new(mesh.name, mesh)
                created.append(obj)
                shot._tag(obj, origin["rrb_scene_id"], "TERRAIN", "terrain-" + kind)
                obj["rrb_terrain_kind"] = kind
                obj["rrb_geometry_source"] = "studio_scene_obj"
                obj.parent = origin
                obj.hide_select = True
                collection.objects.link(obj)
    except Exception:
        for obj, original in replaced:
            obj.data = original
        raise
    before.update(created)
    unused = {data for _, data in replaced}
    for kind, obj in old.items():
        if kind not in meshes:
            unused.add(obj.data)
            before.discard(obj)  # common OBJ cleanup removes obsolete generated layers
    materials = {mat for data in unused for mat in data.materials if mat and mat.get("rrb_terrain_material")}
    for data in unused:
        if data.users == 0:
            bpy.data.meshes.remove(data)
    return len(meshes), materials
