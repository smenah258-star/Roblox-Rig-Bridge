"""Read the standard head and face from an existing Roblox installation."""

from functools import lru_cache
import math
import os
from pathlib import Path
import struct
import sys
from typing import NamedTuple


DEFAULT_FACE_URI = "rbxasset://textures/face.png"


class HeadMesh(NamedTuple):
    vertices: list[list[float]]
    faces: list[list[int]]
    uvs: list[list[list[float]]]
    normals: list[list[float]]


@lru_cache(maxsize=2)
def content_file(relative: str) -> Path | None:
    if sys.platform == "win32":
        locations = [Path.home() / "AppData" / "Local"]
        if os.environ.get("LOCALAPPDATA"):
            locations.insert(0, Path(os.environ["LOCALAPPDATA"]))
        roots = [folder / "content" for location in locations
                 for folder in (location / "Roblox" / "Versions").glob("version-*")]
    elif sys.platform == "darwin":
        roots = [applications / f"{app}.app" / "Contents" / folder / "content"
                 for applications in (Path("/Applications"), Path.home() / "Applications")
                 for app in ("RobloxStudio", "Roblox")
                 for folder in ("Resources", "MacOS")]
    else:
        return None
    return next((root / relative for root in roots if (root / relative).is_file()), None)


@lru_cache(maxsize=1)
def standard_head_mesh() -> HeadMesh | None:
    file = content_file("avatar/heads/head.mesh")
    if file is None:
        return None
    try:
        with file.open("rb") as source:
            if source.readline(32).strip() != b"version 2.00":
                return None
            header = source.read(12)
            header_size, vertex_size, face_size, vertex_count, face_count = struct.unpack("<HBBII", header)
            if (header_size, vertex_size, face_size) != (12, 36, 12):
                return None
            if not 1 <= vertex_count <= 10_000 or not 1 <= face_count <= 10_000:
                return None
            data = source.read(vertex_count * vertex_size + face_count * face_size)
        vertices = [list(struct.unpack_from("<3f", data, index * vertex_size))
                    for index in range(vertex_count)]
        normals = [list(struct.unpack_from("<3f", data, index * vertex_size + 12))
                   for index in range(vertex_count)]
        uv_coords = [list(struct.unpack_from("<2f", data, index * vertex_size + 24))
                     for index in range(vertex_count)]
        face_start = vertex_count * vertex_size
        faces = [list(struct.unpack_from("<3I", data, face_start + index * face_size))
                 for index in range(face_count)]
        if (any(index >= vertex_count for face in faces for index in face)
                or not all(math.isfinite(value) for row in vertices + normals + uv_coords for value in row)):
            return None
        return HeadMesh(vertices, faces, [[uv_coords[index] for index in face] for face in faces], normals)
    except (OSError, struct.error):
        return None
