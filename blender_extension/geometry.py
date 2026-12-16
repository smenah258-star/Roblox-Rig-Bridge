"""Generate Blender-ready source geometry in Roblox local coordinates.

The functions in this module are Blender-independent and are covered by normal
Python tests. Exact EditableMesh data always wins; primitive generation is the
safe fallback for Roblox built-in shapes and SpecialMesh types.
"""

from __future__ import annotations

import math
from typing import Any

from .builtin_assets import standard_head_mesh


Vertices = list[list[float]]
Faces = list[list[int]]
UVFaces = list[list[list[float]]]
GeometryResult = tuple[Vertices, Faces, UVFaces | None, bool]


def cube_geometry(size: list[float]) -> tuple[Vertices, Faces]:
    x, y, z = (float(component) * 0.5 for component in size)
    vertices = [
        [-x, -y, -z],
        [x, -y, -z],
        [x, y, -z],
        [-x, y, -z],
        [-x, -y, z],
        [x, -y, z],
        [x, y, z],
        [-x, y, z],
    ]
    faces = [
        [0, 2, 1], [0, 3, 2],
        [4, 5, 6], [4, 6, 7],
        [0, 1, 5], [0, 5, 4],
        [1, 2, 6], [1, 6, 5],
        [2, 3, 7], [2, 7, 6],
        [3, 0, 4], [3, 4, 7],
    ]
    return vertices, faces


def sphere_geometry(
    size: list[float], segments: int = 24, rings: int = 12
) -> tuple[Vertices, Faces]:
    if segments < 8 or rings < 4:
        raise ValueError("Sphere resolution is too low")
    rx, ry, rz = (float(component) * 0.5 for component in size)
    vertices: Vertices = [[0.0, ry, 0.0]]
    for ring in range(1, rings):
        phi = math.pi * ring / rings
        sin_phi = math.sin(phi)
        cos_phi = math.cos(phi)
        for segment in range(segments):
            theta = 2.0 * math.pi * segment / segments
            vertices.append(
                [
                    rx * sin_phi * math.cos(theta),
                    ry * cos_phi,
                    rz * sin_phi * math.sin(theta),
                ]
            )
    bottom_index = len(vertices)
    vertices.append([0.0, -ry, 0.0])

    faces: Faces = []
    first_ring = 1
    for segment in range(segments):
        next_segment = (segment + 1) % segments
        faces.append([0, first_ring + next_segment, first_ring + segment])

    for ring in range(rings - 2):
        current = 1 + ring * segments
        following = current + segments
        for segment in range(segments):
            next_segment = (segment + 1) % segments
            a = current + segment
            b = current + next_segment
            c = following + segment
            d = following + next_segment
            faces.append([a, b, d])
            faces.append([a, d, c])

    last_ring = 1 + (rings - 2) * segments
    for segment in range(segments):
        next_segment = (segment + 1) % segments
        faces.append(
            [last_ring + segment, last_ring + next_segment, bottom_index]
        )
    return vertices, faces


def rounded_box_geometry(
    size: list[float],
    segments: int = 24,
    rings: int = 12,
    power: float = 0.35,
) -> tuple[Vertices, Faces]:
    """Generate a boxy superellipsoid for an unreadable MeshPart fallback."""
    if segments < 8 or rings < 4:
        raise ValueError("Rounded box resolution is too low")
    if not 0.0 < power <= 1.0:
        raise ValueError("Rounded box power must be in the range (0, 1]")

    def signed_power(value: float) -> float:
        if abs(value) < 1e-12:
            return 0.0
        return math.copysign(abs(value) ** power, value)

    rx, ry, rz = (float(component) * 0.5 for component in size)
    vertices: Vertices = [[0.0, ry, 0.0]]
    for ring in range(1, rings):
        latitude = math.pi * 0.5 - math.pi * ring / rings
        latitude_radius = signed_power(math.cos(latitude))
        y = ry * signed_power(math.sin(latitude))
        for segment in range(segments):
            theta = 2.0 * math.pi * segment / segments
            vertices.append(
                [
                    rx * latitude_radius * signed_power(math.cos(theta)),
                    y,
                    rz * latitude_radius * signed_power(math.sin(theta)),
                ]
            )
    bottom_index = len(vertices)
    vertices.append([0.0, -ry, 0.0])

    faces: Faces = []
    for segment in range(segments):
        next_segment = (segment + 1) % segments
        faces.append([0, 1 + next_segment, 1 + segment])
    for ring in range(rings - 2):
        current = 1 + ring * segments
        following = current + segments
        for segment in range(segments):
            next_segment = (segment + 1) % segments
            a = current + segment
            b = current + next_segment
            c = following + segment
            d = following + next_segment
            faces.append([a, b, d])
            faces.append([a, d, c])
    last_ring = 1 + (rings - 2) * segments
    for segment in range(segments):
        next_segment = (segment + 1) % segments
        faces.append(
            [last_ring + segment, last_ring + next_segment, bottom_index]
        )
    return vertices, faces


def cylinder_geometry(
    size: list[float], segments: int = 24
) -> tuple[Vertices, Faces]:
    """Generate a Roblox cylinder whose long axis is local X."""
    if segments < 8:
        raise ValueError("Cylinder resolution is too low")
    hx, ry, rz = (float(component) * 0.5 for component in size)
    vertices: Vertices = []
    for x in (-hx, hx):
        for segment in range(segments):
            theta = 2.0 * math.pi * segment / segments
            vertices.append(
                [x, ry * math.cos(theta), rz * math.sin(theta)]
            )
    left_center = len(vertices)
    vertices.append([-hx, 0.0, 0.0])
    right_center = len(vertices)
    vertices.append([hx, 0.0, 0.0])

    faces: Faces = []
    for segment in range(segments):
        next_segment = (segment + 1) % segments
        left_a = segment
        left_b = next_segment
        right_a = segments + segment
        right_b = segments + next_segment
        faces.append([left_a, right_b, right_a])
        faces.append([left_a, left_b, right_b])
        faces.append([left_center, left_b, left_a])
        faces.append([right_center, right_a, right_b])
    return vertices, faces


def wedge_geometry(size: list[float]) -> tuple[Vertices, Faces]:
    x, y, z = (float(component) * 0.5 for component in size)
    vertices = [
        [-x, -y, -z],
        [x, -y, -z],
        [-x, -y, z],
        [x, -y, z],
        [-x, y, z],
        [x, y, z],
    ]
    faces = [
        [0, 1, 2], [1, 3, 2],
        [2, 3, 4], [3, 5, 4],
        [0, 5, 1], [0, 4, 5],
        [0, 2, 4],
        [1, 5, 3],
    ]
    return vertices, faces


def corner_wedge_geometry(size: list[float]) -> tuple[Vertices, Faces]:
    """The single high corner is right/front in Roblox object coordinates."""
    x, y, z = (float(component) * 0.5 for component in size)
    vertices = [[-x, -y, -z], [x, -y, -z], [x, -y, z], [-x, -y, z], [x, y, -z]]
    faces = [[0, 1, 2], [0, 2, 3], [0, 4, 1], [1, 4, 2], [2, 4, 3], [3, 4, 0]]
    return vertices, faces


def torso_geometry(size: list[float]) -> tuple[Vertices, Faces]:
    """Approximate the legacy sloped-side Roblox Torso SpecialMesh."""
    x, y, z = (float(component) * 0.5 for component in size)
    top_x = x * 0.82
    vertices = [
        [-x, -y, -z],
        [x, -y, -z],
        [x, -y, z],
        [-x, -y, z],
        [-top_x, y, -z],
        [top_x, y, -z],
        [top_x, y, z],
        [-top_x, y, z],
    ]
    faces = [
        [0, 1, 2], [0, 2, 3],
        [4, 6, 5], [4, 7, 6],
        [0, 5, 1], [0, 4, 5],
        [1, 6, 2], [1, 5, 6],
        [2, 7, 3], [2, 6, 7],
        [3, 4, 0], [3, 7, 4],
    ]
    return vertices, faces


def _rounded_head_geometry() -> tuple[Vertices, Faces]:
    """Portable fallback for the classic round-sided, flat-topped head."""
    segments = 32
    radius, half_height, bevel = 0.6, 0.6, 0.17
    profile = []
    for side, steps in ((-1, range(4, -1, -1)), (1, range(5))):
        for step in steps:
            angle = math.pi * step / 8
            profile.append((radius - bevel + bevel * math.cos(angle),
                            side * (half_height - bevel + bevel * math.sin(angle))))
    vertices = [[ring * math.cos(theta), y, ring * math.sin(theta)]
                for ring, y in profile
                for theta in (math.tau * index / segments for index in range(segments))]
    faces = []
    for row in range(len(profile) - 1):
        for index in range(segments):
            a, b = row * segments + index, row * segments + (index + 1) % segments
            faces.append([a, a + segments, b + segments, b])
    faces.append(list(range(segments)))
    faces.append(list(reversed(range(len(vertices) - segments, len(vertices)))))
    return vertices, faces


def _scaled_size(size: list[float], scale: list[float]) -> list[float]:
    return [
        float(size[index]) * abs(float(scale[index])) for index in range(3)
    ]


def _offset_vertices(vertices: Vertices, offset: list[float]) -> Vertices:
    return [
        [
            float(vertex[index]) + float(offset[index])
            for index in range(3)
        ]
        for vertex in vertices
    ]


def geometry_source(part: dict[str, Any]) -> str:
    exact = part.get("geometry")
    if exact and exact.get("vertices") and exact.get("faces"):
        return "studio_skin" if exact.get("skin") else "editable_mesh"
    visual = part.get("visual") or {}
    if (part.get("class_name") in {"MeshPart", "UnionOperation", "IntersectOperation", "NegateOperation", "TrussPart"}
            or visual.get("mesh_type") == "FileMesh"):
        return "bounds"
    return "builtin"


def geometry_for_part(part: dict[str, Any]) -> GeometryResult:
    exact = part.get("geometry")
    if (
        isinstance(exact, dict)
        and exact.get("vertices")
        and exact.get("faces")
    ):
        return (
            exact["vertices"],
            exact["faces"],
            exact.get("uvs"),
            bool(exact.get("smooth", False)),
        )

    size = [float(value) for value in part["size"]]
    head_unit = min(size)
    mesh_scale = [1.0, 1.0, 1.0]
    shape = str(part.get("shape", "Block"))
    offset = [0.0, 0.0, 0.0]
    visual = part.get("visual")
    if isinstance(visual, dict):
        visual_type = visual.get("mesh_type")
        if isinstance(visual_type, str) and visual_type:
            shape = visual_type
        scale = visual.get("scale")
        if isinstance(scale, list) and len(scale) == 3:
            mesh_scale = scale
            size = _scaled_size(size, scale)
        visual_offset = visual.get("offset")
        if isinstance(visual_offset, list) and len(visual_offset) == 3:
            offset = [float(value) for value in visual_offset]

    class_name = str(part.get("class_name", "Part"))
    if class_name in {"WedgePart", "CornerWedgePart"} and (visual or {}).get("kind") != "special_mesh":
        shape = class_name

    normalized = shape.casefold()
    smooth = False
    uvs = None
    if normalized == "head":
        native = standard_head_mesh()
        if native:
            vertices, faces, uvs = native.vertices, native.faces, native.uvs
        else:
            vertices, faces = _rounded_head_geometry()
        vertices = [[coord * head_unit * abs(float(mesh_scale[axis]))
                     for axis, coord in enumerate(vertex)] for vertex in vertices]
        smooth = True
    elif normalized in {"ball", "sphere"}:
        vertices, faces = sphere_geometry(size)
        smooth = True
    elif normalized == "filemesh" or class_name == "MeshPart":
        # An oval implies geometry that the bridge never received. Keep the
        # exact bounds as an honest box proxy; protected Toolbox meshes can be
        # replaced through the official Studio OBJ export workflow.
        vertices, faces = cube_geometry(part["size"])
        offset = [0.0, 0.0, 0.0]
    elif normalized in {"cylinder", "cylindermesh"}:
        vertices, faces = cylinder_geometry(size)
        smooth = True
    elif normalized in {"cornerwedge", "cornerwedgepart"}:
        vertices, faces = corner_wedge_geometry(size)
    elif normalized in {"wedge", "wedgepart"}:
        vertices, faces = wedge_geometry(size)
    elif normalized == "torso":
        vertices, faces = torso_geometry(size)
    else:
        vertices, faces = cube_geometry(size)

    if any(abs(value) > 1e-12 for value in offset):
        vertices = _offset_vertices(vertices, offset)
    return vertices, faces, uvs, smooth
