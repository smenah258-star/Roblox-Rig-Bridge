"""Replace scene reference/actor proxies using an origin-local Studio OBJ."""

from .ui_language import tr
from pathlib import Path

import bpy

from .cinematic_scene import scene_origin
from .studio_obj_import import replace_geometry, _reset_rigid_weights



def replace_scene_geometry(filepath: str, origin=None) -> int:
    origin = origin or scene_origin()
    path = Path(filepath)
    if not path.is_file() or path.suffix.lower() != ".obj":
        raise ValueError(tr('Выберите файл .obj из экспорта точной сцены Studio. Файл .mtl содержит только материалы и загружается автоматически рядом с OBJ.'))
    scale = origin["rrb_stud_scale"]
    proxies = [obj for obj in bpy.context.scene.objects
               if obj.type == "MESH" and obj.get("rrb_scene_id") == origin["rrb_scene_id"]
               and obj.get("rrb_part_id")]
    if not proxies:
        raise ValueError(tr('В сцене нет мешей для замены. Сначала отправьте объекты из Studio и нажмите «Импортировать сцену». OBJ дополняет полученную сцену.'))
    by_id = {obj["rrb_part_id"]: obj for obj in proxies}
    if len(by_id) != len(proxies):
        raise ValueError(tr('В сцене повторяются идентификаторы частей; удалите случайные копии мешей перед подключением OBJ'))
    # World-space OBJ names cannot safely identify scene-local references.
    return replace_geometry(path, scale, by_id, "studio_scene_obj", _reset_rigid_weights)
