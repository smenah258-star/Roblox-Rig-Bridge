"""Studio VFX timing on native Blender Actions and Timeline markers."""

import json
import re
import uuid

import bpy
from bpy.props import StringProperty

from . import cinematic_camera, cinematic_events, cinematic_lights, cinematic_props
from . import cinematic_vfx_groups as groups
from . import cinematic_vfx_textures as textures
from .cinematic_protocol import VFX_FIELDS, MAX_EFFECTS, MAX_BURSTS, MAX_BURST_SIZE
from .ui_language import EN, tr

PREFIX = "rrb_vfx_"
_OLD_LABELS = {"enabled": "Включён", "rate": "Частиц в секунду", "width0": "Ширина в начале",
          "width1": "Ширина в конце", "lifetime": "Время жизни, с"}
LABELS = {key: key.capitalize() for key in _OLD_LABELS}
ICONS = {"ParticleEmitter": "PARTICLES", "Beam": "LIGHT_SUN", "Trail": "CURVE_DATA"}


def fields(obj):
    return ("enabled", *VFX_FIELDS[obj[PREFIX+"kind"]])


def display_name(obj):
    name = obj.name
    path = obj.get(PREFIX+"source", "").rsplit(".", 2)
    if len(path) > 1 and name.split(".")[0] == obj.get(PREFIX+"kind"):
        return f"{path[-2]} · {name}"
    return name


def _path(field):
    return f'["{PREFIX}{field}"]'


def _tag(obj):
    # TimelineMarker has no ID properties. Keep a short immutable reference
    # in its name, so native G, Shift-D, delete and undo all work.
    uid = obj["rrb_scene_id"] + "/" + obj["rrb_scene_object_id"]
    return " [FX:" + uuid.uuid5(uuid.NAMESPACE_URL, uid).hex[:14] + "]"


def marker_index(scene):
    """Index group and individual cues together once per redraw."""
    index = {}
    for marker in scene.timeline_markers:
        if not marker.camera:
            for suffix in re.findall(r" \[(?:VG|FX):[0-9a-f]{14}\]", marker.name):
                index.setdefault(suffix, []).append(marker)
    return index


def bursts(scene, obj, index=None):
    tag = _tag(obj)
    result = {}
    for marker in scene.timeline_markers if index is None else index.get(tag, ()):
        if marker.camera or tag not in marker.name:
            continue
        match = re.search(r"×([0-9]{1,4})$", marker.name.partition(tag)[0])
        if not match or not 1 <= int(match[1]) <= MAX_BURST_SIZE:
            raise ValueError(tr("Повреждён маркер выброса {}.", marker.name))
        if marker.frame in result:
            raise ValueError(tr("Два выброса «{}» на кадре {}. Разнесите маркеры.", obj.name, marker.frame))
        result[marker.frame] = (marker, int(match[1]))
    return result


def _mark(scene, obj, frame, count, existing=None):
    suffix = f" ×{count}" + _tag(obj)
    label = obj.name.encode("utf-8")[:60-len(suffix.encode("utf-8"))].decode("utf-8", "ignore")
    name = label + suffix
    if existing:
        existing.name = name
        return existing
    return scene.timeline_markers.new(name, frame=frame)


def _key(obj, field, frame):
    obj.keyframe_insert(data_path=_path(field), frame=frame, group=LABELS[field])


def _channels(obj):
    labels = {_path(k): label for k, label in LABELS.items() if k in fields(obj)}
    legacy = set(_OLD_LABELS.values())
    groups = {*labels.values(), *legacy, *(EN.get(name, name) for name in legacy)}
    cinematic_camera.group_channels(obj, labels, prepare=True, labels=labels, known_groups=groups, title="VFX")


def _preview_data(obj, item, images):
    preview = dict(item.get("preview", {}))
    preview.pop("endpoint", None)
    image = images.get(preview.get("texture_ref"))
    if image is not None and textures.fits(image, preview.get("flipbook")):
        obj[PREFIX+"image"] = image
    elif PREFIX+"image" in obj:
        del obj[PREFIX+"image"]
    obj[PREFIX+"preview"] = json.dumps(preview, separators=(",", ":"))


def _endpoints(origin, items, source, controls, undo=None):
    from .cinematic_scene import _tag as tag_object, _matrix, _set_parent
    records = [dict(item["preview"]["endpoint"], owner=item["id"]) for item in items
               if "endpoint" in item.get("preview", {})]

    def create(owner, record):
        obj = controls[record["owner"]]
        end = obj.get(PREFIX+"endpoint")
        if end is None:
            end = bpy.data.objects.new("VFX · " + obj.name + " · B", None)
            obj.users_collection[0].objects.link(end)
            tag_object(end, owner["rrb_scene_id"], "VFX_END", "vfx-end-" + record["owner"])
            end.hide_render = end.hide_select = True
            end.empty_display_size = .001
            obj[PREFIX+"endpoint"] = end
        elif undo is not None:
            _remember_pose(undo, end)
        _set_parent(end, owner, _matrix(record["local_transform"], owner["rrb_stud_scale"]))
        return end

    cinematic_lights.import_mounted(origin, records, source, create)


def _remember_pose(undo, obj):
    from .cinematic_update import _watch
    _watch(undo, obj, PREFIX+"actor", PREFIX+"part")
    undo.callback(setattr, obj, "matrix_basis", obj.matrix_basis.copy())
    undo.callback(setattr, obj, "matrix_parent_inverse", obj.matrix_parent_inverse.copy())
    undo.callback(setattr, obj, "parent", obj.parent)
    for key in (PREFIX+"actor", PREFIX+"part"):
        if key in obj:
            del obj[key]


def refresh(origin, source, undo, counts, retired):
    from .cinematic_scene import _set_parent, _matrix, role_objects
    from .cinematic_update import _watch
    from . import cinematic_vfx_preview
    controls = {obj["rrb_scene_object_id"]: obj for obj in role_objects(origin, "VFX")}
    records = [item for item in source.get("effects", ()) if item["id"] in controls
               and controls[item["id"]].get(PREFIX+"kind") == item["kind"]]
    images = textures.load_images(source, records)

    def update(owner, item):
        obj = controls[item["id"]]
        _watch(undo, obj, PREFIX+"source", PREFIX+"endpoint", PREFIX+"preview", PREFIX+"image")
        if "source_path" in item and isinstance(item["source_path"], str):
            obj[PREFIX+"source"] = item["source_path"]
        old_image = obj.get(PREFIX+"image")
        _preview_data(obj, item, images)
        if old_image and old_image != obj.get(PREFIX+"image"):
            retired.append(old_image)
        if item.get("group") and not obj.get(PREFIX+"group"):
            _watch(undo, obj, *(PREFIX+k for k in ("group", "group_name", "include", "group_count",
                                                  "group_delay", "group_duration")))
            groups.configure(obj, item["group"])
        _remember_pose(undo, obj)
        _set_parent(obj, owner, _matrix(item["local_transform"], owner["rrb_stud_scale"]))
        counts["updated"] += 1
        return obj

    cinematic_lights.import_mounted(origin, records, source, update)
    _endpoints(origin, records, source, controls, undo)
    if records:
        cinematic_vfx_preview.clear()


def import_records(origin, records, source, created_markers, *, merge=False):
    if not records:
        return
    from .cinematic_scene import _collection, _tag as tag_object, _matrix, _set_parent, scene_collection
    scene = bpy.context.scene
    controls = {}
    images = textures.load_images(source, records)
    ratio = (scene.render.fps / scene.render.fps_base / source["fps"]) if merge else 1.
    try:
        group = scene_collection(origin, "VFX")
    except ValueError:
        group = _collection(scene_collection(origin, "SCENE"), "VFX", origin["rrb_scene_id"], "VFX")

    def remap(frame):
        if not merge:
            return frame
        fps = scene.render.fps / scene.render.fps_base
        return scene.frame_start + round((frame-source["frame_start"])*fps/source["fps"])

    def create(owner, item):
        obj = bpy.data.objects.new(item["name"], None)
        group.objects.link(obj)
        controls[item["id"]] = obj
        _preview_data(obj, item, images)
        tag_object(obj, owner["rrb_scene_id"], "VFX", item["id"])
        obj[PREFIX+"kind"] = item["kind"]
        if isinstance(item.get("source_path"), str):
            obj[PREFIX+"source"] = item["source_path"]
        scale = owner["rrb_stud_scale"]
        _set_parent(obj, owner, _matrix(item["local_transform"], scale))
        obj.empty_display_type = "CIRCLE"
        obj.empty_display_size = .16*scale
        obj.hide_render = True
        # This object controls timing. Geometry is authored on the Roblox mount.
        obj.lock_location = obj.lock_rotation = obj.lock_scale = (True, True, True)
        take = [dict(key, enabled=key.get("base_enabled", key["enabled"])) for key in item.get("keyframes", ())]
        for field in fields(obj):
            value = (take[0] if take else item)[field]
            obj[PREFIX+field] = bool(value) if field == "enabled" else float(value)
            if field != "enabled":
                obj.id_properties_ui(PREFIX+field).update(min=0., max=1e6, soft_max=max(10., float(value)*2))
        if "group" in item:
            groups.restore(scene, obj, item["group"], remap, created_markers, ratio)
        if item["kind"] == "ParticleEmitter":
            obj[PREFIX+"count"] = item.get("emit_count", 10)
            obj.id_properties_ui(PREFIX+"count").update(min=1, max=MAX_BURST_SIZE, soft_max=100)
            if not bursts(scene, obj):
                for burst in item.get("bursts", ()):
                    if burst.get("grouped") and item.get("group", {}).get("frames"):
                        continue
                    frame = remap(burst["frame"])
                    if merge and frame > scene.frame_end:
                        raise ValueError(tr("Выброс «{}» вне диапазона сцены.", obj.name))
                    created_markers.append(_mark(scene, obj, frame, burst["count"]))
                bursts(scene, obj)  # Reject collisions after FPS conversion.
        if len(take) > 1:
            for field in fields(obj):
                if all(k[field] == take[0][field] for k in take):
                    continue
                for key in take:
                    obj[PREFIX+field] = bool(key[field]) if field == "enabled" else float(key[field])
                    _key(obj, field, remap(key["frame"]))
            for curve in cinematic_props._curves(obj):
                for point in curve.keyframe_points:
                    point.interpolation = "CONSTANT" if curve.data_path == _path("enabled") else "LINEAR"
                curve.update()
        return obj

    cinematic_lights.import_mounted(origin, records, source, create)
    _endpoints(origin, records, source, controls)
    scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)


def track(scene, obj, schedule=None):
    kind = obj[PREFIX+"kind"]
    item = {"id": obj["rrb_scene_object_id"], "name": obj.name, "kind": kind, "keyframes": []}
    if kind == "ParticleEmitter":
        markers = bursts(scene, obj)
        if len(markers) > MAX_BURSTS:
            raise ValueError(tr("Слишком много выбросов у «{}».", obj.name))
        if markers:
            item["bursts"] = []
            for frame, (_, count) in sorted(markers.items()):
                if not scene.frame_start <= frame <= scene.frame_end:
                    raise ValueError(tr("Выброс «{}» вне диапазона сцены.", obj.name))
                item["bursts"].append({"frame": frame, "count": count})
    groups.apply(item, obj, schedule)
    return item


def sample(obj, frame, time, times=()):
    values = {field: obj[PREFIX+field] for field in fields(obj)}
    values["enabled"] = bool(values["enabled"])
    if obj[PREFIX+"kind"] != "ParticleEmitter" and groups.pulse(obj, times, frame):
        values["base_enabled"] = values["enabled"]
        values["enabled"] = True
    return dict(values, frame=frame, time=time)


class RRB_OT_VFX(bpy.types.Operator):
    bl_idname = "rrb.cinematic_vfx"
    bl_label = "Эффекты катсцены"
    bl_options = {"UNDO"}
    command: StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        if properties.command in {"ON", "OFF"}:
            return tr("Поставить ключ на этом кадре и сохранить состояние до первого переключения")
        if properties.command == "BURST":
            return tr("Один выброс на текущем кадре. Работает и при выключенном эмиттере")
        if properties.command == "DELETE":
            return tr("Удалить выброс с текущего кадра")
        return tr("Подготовить именованные каналы в Dope Sheet и Graph Editor без записи ключей")

    def execute(self, context):
        scene, obj = context.scene, context.active_object
        if (not obj or obj.get("rrb_scene_role") != "VFX"
                or obj.get("rrb_scene_id") != scene.get("rrb_active_cinematic")):
            return {"CANCELLED"}
        frame = scene.frame_current
        try:
            if self.command == "CHANNELS":
                _channels(obj)
            elif self.command in {"ON", "OFF"}:
                path = _path("enabled")
                if frame > scene.frame_start and not cinematic_props.keyed_frames(obj, paths={path}):
                    _key(obj, "enabled", scene.frame_start)
                obj[PREFIX+"enabled"] = self.command == "ON"
                _key(obj, "enabled", frame)
                cinematic_props._constant(obj, {path})
                obj.update_tag()
            elif obj[PREFIX+"kind"] == "ParticleEmitter" and self.command in {"BURST", "DELETE"}:
                markers = bursts(scene, obj)
                current = markers.get(frame)
                if self.command == "DELETE":
                    if not current:
                        return {"CANCELLED"}
                    scene.timeline_markers.remove(current[0])
                else:
                    if not current and len(markers) >= MAX_BURSTS:
                        raise ValueError(tr("Слишком много выбросов у «{}».", obj.name))
                    marker = _mark(scene, obj, frame, obj[PREFIX+"count"], current[0] if current else None)
                    cinematic_events.focus_marker(context, marker)
            else:
                return {"CANCELLED"}
        except (ValueError, RuntimeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


def draw(layout, scene, obj):
    def button(row, command, label, icon):
        row.operator("rrb.cinematic_vfx", text=tr(label), translate=False, icon=icon).command = command

    groups.draw(layout, scene, obj)
    box = layout.box()
    kind = obj[PREFIX+"kind"]
    header = box.row(align=True)
    header.label(text=f"{kind} · {obj.name}", translate=False, icon=ICONS[kind])
    button(header, "CHANNELS", "", "ACTION")
    props = box.column(align=True)
    props.use_property_split = props.use_property_decorate = True
    for field in fields(obj):
        props.prop(obj, _path(field), text=LABELS[field], translate=False)
    row = box.row(align=True)
    button(row, "ON", "Включить", "KEY_HLT")
    button(row, "OFF", "Выключить", "KEY_HLT")
    if kind == "ParticleEmitter":
        try:
            current = bursts(scene, obj).get(scene.frame_current)
        except ValueError as exc:
            box.label(text=str(exc), translate=False, icon="ERROR")
            return
        row = box.row(align=True)
        row.prop(obj, _path("count"), text="EmitCount", translate=False)
        button(row, "BURST", "Заменить" if current else "Выброс", "MARKER_HLT")
        if current:
            button(row, "DELETE", "", "X")
            box.label(text=tr("Выброс ×{} · G — сдвинуть маркер", current[1]), translate=False)
