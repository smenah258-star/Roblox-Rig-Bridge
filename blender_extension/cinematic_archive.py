"""One portable file for an optional Studio OBJ, its materials and scene metadata."""

from .ui_language import tr
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import json
import os
import re
import shlex
import shutil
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


def _asset(root, folder, value, *, flat=False):
    raw = folder / Path(*_relative(value).parts)
    path = raw.resolve()
    if flat and (raw.parent != root or raw != path or raw.is_symlink()):
        raise ValueError(tr("Для перемещения все файлы должны лежать рядом с OBJ."))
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


def _libraries(obj):
    # The OBJ can contain millions of vertex rows. Only keep mtllib directives.
    with obj.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            if line.lstrip()[:6].casefold() == "mtllib":
                yield line


def obj_assets(filepath, *, flat=False):
    obj = Path(filepath).resolve()
    if obj.suffix.lower() != ".obj" or not obj.is_file():
        raise ValueError(tr('Выберите файл .obj, а не .mtl'))
    root, files = obj.parent, {obj}
    for line in _libraries(obj):
        words = line.strip().split(None, 1)
        if len(words) != 2 or words[0].casefold() != "mtllib":
            continue
        rest = words[1].strip().strip('"')
        libraries = [rest] if (root / rest).is_file() else shlex.split(words[1].replace("\\", "/"), comments=True)
        for value in libraries:
            material = _asset(root, root, value, flat=flat)
            if material.suffix.casefold() != ".mtl":
                raise ValueError(tr('OBJ должен ссылаться на материалы .mtl'))
            files.add(material)
            for entry in material.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                field = entry.strip().split(None, 1)
                if len(field) == 2 and (field[0].casefold().startswith("map_") or field[0].casefold() in {"bump", "disp", "decal", "norm", "refl"}):
                    texture = _asset(root, material.parent, _texture(field[1]), flat=flat)
                    if texture.suffix.casefold() not in {".png", ".jpg", ".jpeg", ".bmp", ".tga", ".dds", ".tif", ".tiff", ".exr", ".webp", ".hdr"}:
                        raise ValueError(tr('MTL содержит неподдерживаемый файл текстуры: ') + texture.name)
                    files.add(texture)
    if len(files) > MAX_ENTRIES or any(file.stat().st_size > MAX_FILE for file in files) or sum(file.stat().st_size for file in files) > MAX_TOTAL:
        raise ValueError(tr('Геометрия слишком велика для одного пакета (256 MiB)'))
    return obj, files


def organize_obj(filepath, protected=()):
    """Move a selected flat Studio export only on explicit request, preserving relative paths."""
    if Path(filepath).is_symlink():
        raise ValueError(tr("Для перемещения все файлы должны лежать рядом с OBJ."))
    obj, files = obj_assets(filepath, flat=True)
    root = obj.parent
    target = root / (obj.stem + "_RRB")
    if len(files) == 1 or root.name.casefold() == target.name.casefold():
        return obj
    if target.exists() or target.is_symlink():
        raise ValueError(tr("Папка {} уже существует.", target.name))
    # Keep assets referenced by other adjacent exports and unpacked Blender images.
    shared = set(protected)
    names = {p.name.casefold(): p for p in files if p != obj}
    for sibling in root.iterdir():
        if sibling in files or sibling.suffix.lower() not in {".mtl", ".obj"} or not sibling.is_file():
            continue
        if sibling.is_symlink() or sibling.stat().st_size > MAX_FILE:
            shared.update(names.values())
            break
        with sibling.open(encoding="utf-8-sig", errors="replace") as lines:
            for line in lines:
                field = line.strip().split(None, 1)
                if len(field) != 2:
                    continue
                key = field[0].casefold()
                if key == "mtllib" or key.startswith("map_") or key in {"bump", "disp", "decal", "norm", "refl"}:
                    value = field[1].casefold()
                    shared.update(p for name, p in names.items() if name in value)
    if any(p in shared and p.suffix.lower() == ".mtl" for p in files):
        shared.update(files - {obj})
    target.mkdir()
    moved, copied = [], []
    try:
        for src in sorted(files, key=lambda p: p == obj):
            dst = target / src.name
            if src in shared:
                with src.open("rb") as source, dst.open("xb") as output:
                    copied.append(dst)
                    shutil.copyfileobj(source, output)
            else:
                src.rename(dst)
                moved.append((src, dst))
        obj_assets(target / obj.name, flat=True)
    except Exception:
        for src, dst in reversed(moved):
            if not src.exists() and not src.is_symlink():
                dst.rename(src)
        for dst in copied:
            dst.unlink()
        if not any(target.iterdir()):
            target.rmdir()
        raise
    return target / obj.name


@contextmanager
def distinct_materials(filepath):
    """Disambiguate repeated newmtl names using RRB IDs in Studio's texture filenames."""
    try:
        obj, files = obj_assets(filepath, flat=True)
    except (OSError, ValueError):
        # Older exports and incomplete MTLs still use the normal OBJ fallback.
        yield filepath
        return
    definitions, edited = {}, {}
    for path in sorted(files):
        if path.suffix.lower() != ".mtl":
            continue
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        edited[path] = lines
        current = None
        for i, line in enumerate(lines):
            field = line.strip().split(None, 1)
            if len(field) < 2:
                continue
            if field[0].lower() == "newmtl":
                current = (lines, i, [])
                definitions.setdefault(field[1], []).append(current)
            elif current and field[0].lower().startswith("map_"):
                current[2].append(re.sub("[^a-z0-9]", "", field[1].casefold()))
    conflicts = {name: items for name, items in definitions.items() if len(items) > 1}
    if not conflicts:
        yield filepath
        return
    aliases = {}
    for index, (name, items) in enumerate(conflicts.items()):
        aliases[name] = []
        for number, (lines, line, maps) in enumerate(items):
            alias = f"RRB_slot_{index}_{number}"
            lines[line] = "newmtl " + alias
            aliases[name].append((alias, maps))
    # Give ambiguous references a real empty slot so Blender won't reuse
    # the preceding face's material. The importer restores the bridge color.
    next(iter(edited.values())).append("newmtl RRB_unresolved_slot")
    # Never rewrite the artist's OBJ or MTL in place.
    with tempfile.TemporaryDirectory(prefix="rrb-slots-") as temp:
        folder = Path(temp)
        for file in files - {obj}:
            if file in edited:
                (folder / file.name).write_text("\n".join(edited[file]) + "\n", encoding="utf-8")
            else:
                shutil.copyfile(file, folder / file.name)
        output = folder / obj.name
        token = ""
        with obj.open(encoding="utf-8-sig", errors="replace") as source, output.open("w", encoding="utf-8") as dest:
            for line in source:
                parts = line.strip().split(None, 1)
                if len(parts) == 2:
                    field, name = parts
                    if field == "o" or (field == "g" and "rrbid" in name.casefold()):
                        token = re.sub("[^a-z0-9]", "", name.casefold().split("_material_", 1)[0])
                    elif field == "usemtl" and name in aliases:
                        matches = [slot for slot, maps in aliases[name] if token.startswith("rrbid")
                                   and any(token in path for path in maps)]
                        slot = matches[0] if len(matches) == 1 else "RRB_unresolved_slot"
                        line = "usemtl " + slot + "\n"
                dest.write(line)
        yield output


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
