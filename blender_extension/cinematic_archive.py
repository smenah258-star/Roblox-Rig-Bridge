"""One portable file for an optional Studio OBJ, its materials and scene metadata."""

from .ui_language import tr
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import json
import os
import shlex
import stat
import tempfile
import zipfile

from .cinematic_protocol import validate_scene_payload
from .protocol import MAX_GEOMETRY_JSON_BYTES

MAX_FILE = 128 * 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024
MAX_ENTRIES = 1024
MANIFEST = "_rrb/manifest.json"


def _relative(value):
    value = value.replace("\\", "/")
    path = PurePosixPath(value)
    if (not value or path.is_absolute() or ":" in value or ".." in path.parts or "\0" in value
            or any(component.rstrip(" .") != component for component in path.parts)):
        raise ValueError(tr('В пакете геометрии недопустимый путь: ') + value)
    return path


def _asset(root, folder, value):
    path = (folder / Path(*_relative(value).parts)).resolve()
    if not path.is_relative_to(root):
        raise ValueError(tr('Материалы и текстуры должны лежать рядом с OBJ или в его подпапках'))
    if not path.is_file():
        raise ValueError(tr('Не найден сопутствующий файл: ') + value + tr('. Оставьте MTL и текстуры рядом с OBJ.'))
    return path


def _texture(rest):
    # MTL permits names with spaces and optional numeric texture arguments.
    tokens = shlex.split(rest.replace("\\", "/"), comments=True)
    index = 0
    while index < len(tokens) and tokens[index].startswith("-"):
        option = tokens[index]
        index += 1
        if option in {"-o", "-s", "-t"}:
            count = 0
            while index < len(tokens) and count < 3:
                try:
                    float(tokens[index])
                except ValueError:
                    break
                index += 1
                count += 1
        else:
            index += 2 if option == "-mm" else 1
    return " ".join(tokens[index:])


def obj_assets(filepath):
    obj = Path(filepath).resolve()
    if obj.suffix.lower() != ".obj" or not obj.is_file():
        raise ValueError(tr('Выберите файл .obj, а не .mtl'))
    root, files = obj.parent, {obj}
    for line in obj.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        words = line.strip().split(None, 1)
        if len(words) != 2 or words[0].casefold() != "mtllib":
            continue
        rest = words[1].strip().strip('"')
        libraries = [rest] if (root / rest).is_file() else shlex.split(words[1].replace("\\", "/"), comments=True)
        for value in libraries:
            material = _asset(root, root, value)
            if material.suffix.casefold() != ".mtl":
                raise ValueError(tr('OBJ должен ссылаться на материалы .mtl'))
            files.add(material)
            for entry in material.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                field = entry.strip().split(None, 1)
                if len(field) == 2 and (field[0].casefold().startswith("map_") or field[0].casefold() in {"bump", "disp", "decal", "norm", "refl"}):
                    texture = _asset(root, material.parent, _texture(field[1]))
                    if texture.suffix.casefold() not in {".png", ".jpg", ".jpeg", ".bmp", ".tga", ".dds", ".tif", ".tiff", ".exr", ".webp", ".hdr"}:
                        raise ValueError(tr('MTL содержит неподдерживаемый файл текстуры: ') + texture.name)
                    files.add(texture)
    if len(files) > MAX_ENTRIES or any(file.stat().st_size > MAX_FILE for file in files) or sum(file.stat().st_size for file in files) > MAX_TOTAL:
        raise ValueError(tr('Геометрия слишком велика для одного пакета (256 MiB)'))
    return obj, files


def pack_geometry(filepath, destination, scene=None):
    obj, files = obj_assets(filepath)
    if scene is not None:
        validate_scene_payload(scene).require_valid()
    manifest = {"version": 1, "obj": "geometry/" + obj.name}
    if scene is not None:
        manifest["scene"] = "_rrb/scene.json"
    encoded = json.dumps(scene, ensure_ascii=False, allow_nan=False).encode("utf-8") if scene is not None else b""
    if len(encoded) > MAX_GEOMETRY_JSON_BYTES or sum(file.stat().st_size for file in files) + len(encoded) + 4096 > MAX_TOTAL or len(files) + 2 > MAX_ENTRIES:
        raise ValueError(tr('Пакет превышает допустимый размер'))
    destination = Path(destination)
    if destination.resolve() in files:
        raise ValueError(tr('Пакет не должен заменять исходный OBJ, материал или текстуру'))
    descriptor, temporary = tempfile.mkstemp(prefix=".rrb-", suffix=".tmp", dir=destination.parent)
    os.close(descriptor)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(MANIFEST, json.dumps(manifest))
            if scene is not None:
                archive.writestr(manifest["scene"], encoded)
            for file in sorted(files):
                archive.write(file, "geometry/" + file.relative_to(obj.parent).as_posix())
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return destination


@contextmanager
def open_geometry(filepath):
    path = Path(filepath)
    if path.suffix.lower() == ".obj":
        yield path, None
        return
    if path.suffix.lower() not in {".rrbscene", ".zip"}:
        raise ValueError(tr('Выберите OBJ или пакет .rrbscene; материалы отдельно открывать не нужно'))
    with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory(prefix="rrb-geometry-") as directory:
        entries = archive.infolist()
        if len(entries) > MAX_ENTRIES or sum(entry.file_size for entry in entries) > MAX_TOTAL:
            raise ValueError(tr('Пакет геометрии слишком велик'))
        names = set()
        for entry in entries:
            normalized = _relative(entry.filename).as_posix()
            if normalized.casefold() in names or entry.file_size > MAX_FILE or entry.flag_bits & 1 or stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError(tr('Повреждённый пакет геометрии: ') + entry.filename)
            names.add(normalized.casefold())
        if MANIFEST not in archive.namelist():
            raise ValueError(tr('Этот ZIP не является пакетом геометрии Rig Bridge'))
        manifest = json.loads(archive.read(MANIFEST))
        if manifest.get("version") != 1:
            raise ValueError(tr('Неподдерживаемая версия пакета геометрии'))
        obj_name = _relative(manifest.get("obj", "")).as_posix()
        if not obj_name.lower().endswith(".obj") or obj_name not in archive.namelist():
            raise ValueError(tr('В пакете нет OBJ'))
        payload = None
        if manifest.get("scene"):
            metadata = _relative(manifest["scene"]).as_posix()
            if archive.getinfo(metadata).file_size > MAX_GEOMETRY_JSON_BYTES:
                raise ValueError(tr('Metadata превышает лимит {} MiB', MAX_GEOMETRY_JSON_BYTES // 1048576))
            payload = json.loads(archive.read(metadata))
            validate_scene_payload(payload).require_valid()
        archive.extractall(directory)
        obj = Path(directory) / obj_name
        obj_assets(obj)  # Validate material/texture references before Blender loads them.
        yield obj, payload
