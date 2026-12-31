"""Scene-local Roblox lamps. Blender's native lights provide the viewport preview."""
import bpy
from bpy.props import BoolProperty, PointerProperty, StringProperty
from mathutils import Matrix

from . import cinematic_camera, cinematic_props
from .camera_export import _components
from .matrix_codec import ROBLOX_TO_BLENDER_BASIS
from .ui_language import EN, tr
from .cinematic_protocol import ATMOSPHERE_FIELDS


KINDS = {"PointLight": "POINT", "SpotLight": "SPOT", "SurfaceLight": "AREA"}
_OLD_FIELDS = {"enabled": "Включён", "color": "Цвет света", "brightness": "Яркость",
          "range": "Дальность (studs)", "angle": "Угол (°)", "shadows": "Тени",
          "width": "Ширина (studs)", "height": "Высота (studs)"}
FIELDS = {key: key.capitalize() for key in _OLD_FIELDS}
PREFIX = "rrb_light_"


def _path(field):
    return f'["{PREFIX}{field}"]'


def editable_fields(obj, *, include_hidden=False):
    if obj.get("rrb_scene_role") == "ATMOSPHERE":
        for key in ATMOSPHERE_FIELDS[obj["rrb_light_kind"]]:
            if PREFIX + key in obj:
                yield key, key
    else:
        for key, label in FIELDS.items():
            hidden = key in {"width", "height"} and obj.get("rrb_light_on_attachment")
            if PREFIX + key in obj and (include_hidden or not hidden):
                yield key, label


def organize_channels(obj, *, prepare=False):
    """Use the camera grouping rules on the object, never its driven lamp data."""
    labels = {_path(key): label for key, label in editable_fields(obj)}
    if obj.get("rrb_scene_role") == "LIGHT":
        labels["location"] = "Location"
        labels[cinematic_camera._rotation_path(obj)] = "Rotation"
        legacy = {*_OLD_FIELDS.values(), "Положение", "Поворот"}
    else:
        legacy = {item[2] for item in ATMOSPHERE_FIELDS[obj["rrb_light_kind"]].values()}
    groups = {"Lighting", "Roblox Light", *labels.values(), *legacy, *(EN.get(name, name) for name in legacy)}
    new_animation = obj.animation_data is None
    cinematic_camera.group_channels(obj, labels, prepare=prepare, labels=labels, known_groups=groups,
                                    title="Свет катсцены")
    if new_animation and obj.animation_data and obj.animation_data.action:
        obj.animation_data.action["rrb_light_channels"] = True


def channels_only(obj):
    """An empty Action prepared by our Channels button must not lock a static lamp."""
    data = obj.animation_data
    if (not data or not data.action or not data.action.get("rrb_light_channels")
            or data.action.library or data.nla_tracks or data.drivers or data.use_tweak_mode):
        return False
    return not any(curve.keyframe_points or curve.sampled_points or curve.modifiers
                   for bag in cinematic_camera._channel_bags(data) for curve in bag.fcurves)


def _preview(obj, scale):
    # Keep Roblox values in studs/degrees on the object. Only the preview
    # converts units. Drivers use simple expressions and need no auto-run.
    data = obj.data
    def drive(path, expression, index=-1, **inputs):
        driver = data.driver_add(path, index).driver
        for name, source in inputs.items():
            var = driver.variables.new()
            var.name, var.type = name, 'SINGLE_PROP'
            var.targets[0].id = obj
            var.targets[0].data_path = source
        driver.expression = expression

    data.use_custom_distance = True
    drive("cutoff_distance", f"d*{scale!r}", d=_path("range"))
    drive("energy", f"b*{20*scale*scale!r} if on and d>0 else 0",
          b=_path("brightness"), on=_path("enabled"), d=_path("range"))
    drive("use_shadow", "s", s=_path("shadows"))
    for i in range(3):
        drive("color", "c/12.92 if c<=0.04045 else ((c+0.055)/1.055)**2.4", i,
              c=f'{_path("color")}[{i}]')
    if data.type == "SPOT":
        drive("spot_size", "a*0.017453292519943295", a=_path("angle"))
    elif data.type == "AREA":
        data.shape = 'RECTANGLE'
        drive("spread", "a*0.017453292519943295", a=_path("angle"))
        drive("size", f"w*{scale!r}", w=_path("width"))
        drive("size_y", f"h*{scale!r}", h=_path("height"))


def _import_lamp(origin, record):
    kind = record["kind"]
    from .cinematic_scene import scene_collection, _collection, _tag, _set_parent, _matrix
    if kind not in KINDS:
        raise ValueError(tr("Неизвестный тип света"))
    try:
        collection = scene_collection(origin, "LIGHTS")
    except ValueError:
        collection = _collection(scene_collection(origin, "SCENE"), "LIGHTS", origin["rrb_scene_id"], "LIGHTS")
    scale = float(origin["rrb_stud_scale"])
    name = record.get("name", kind)
    # Roblox treats a surface emitter on an Attachment as a spotlight.
    socket = bool(record.get("on_attachment"))
    data = bpy.data.lights.new(name, "SPOT" if socket else KINDS[kind])
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    try:
        _tag(obj, origin["rrb_scene_id"], "LIGHT", record["id"])
        obj["rrb_light_kind"] = kind
        if isinstance(record.get("source_path"), str):
            obj["rrb_light_source"] = record["source_path"]
        if record.get("mount") in ("Attachment", "Bone") or socket:
            obj["rrb_light_mount"] = record.get("mount") or "Attachment"
        if socket:
            obj["rrb_light_on_attachment"] = True
        local = _matrix(record["local_transform"], scale, camera=True)
        _set_parent(obj, origin, local)
        for key, default, low, high in (("brightness", 2, 0., 3.4e38), ("range", 16, 0., 120.),
                                        ("angle", 60, 0., 180.), ("width", 4, .001, 2048.),
                                        ("height", 2, .001, 2048.)):
            if key == "angle" and kind == "PointLight":
                continue
            if key in {"width", "height"} and kind != "SurfaceLight":
                continue
            obj[PREFIX+key] = float(record.get(key, default))
            obj.id_properties_ui(PREFIX+key).update(min=low, max=high, soft_max=min(100., high))
        for flag in ("enabled", "shadows"):
            obj[PREFIX+flag] = bool(record.get(flag, flag == "enabled"))
        obj[PREFIX+"color"] = [float(v) for v in record.get("color", (1, 1, 1))]
        obj.id_properties_ui(PREFIX+"color").update(min=0., max=1., subtype='COLOR_GAMMA')
        _preview(obj, scale)
        return obj
    except Exception:
        bpy.data.objects.remove(obj, do_unlink=True)
        if data.users == 0:
            bpy.data.lights.remove(data)
        raise


def import_atmosphere(origin, records):
    if not records:
        return
    from .cinematic_scene import scene_collection, _collection, _tag, _set_parent
    try:
        group = scene_collection(origin, "LIGHTS")
    except ValueError:
        group = _collection(scene_collection(origin, "SCENE"), "LIGHTS", origin["rrb_scene_id"], "LIGHTS")
    for record in records:
        obj = bpy.data.objects.new(record["name"], None)
        group.objects.link(obj)
        _tag(obj, origin["rrb_scene_id"], "ATMOSPHERE", record["id"])
        _set_parent(obj, origin, Matrix.Identity(4))
        obj.empty_display_size = .01
        obj.hide_render = True
        obj["rrb_light_kind"] = record["kind"]
        obj.lock_location = obj.lock_rotation = obj.lock_scale = (True, True, True)
        fields = ATMOSPHERE_FIELDS[record["kind"]]
        for key, value in record["values"].items():
            low, high, _ = fields[key]
            if low == "color":
                obj[PREFIX+key] = [float(v) for v in value]
                obj.id_properties_ui(PREFIX+key).update(min=0., max=1., subtype="COLOR_GAMMA")
            elif low == "flag":
                obj[PREFIX+key] = value
            else:
                obj[PREFIX+key] = float(value)
                obj.id_properties_ui(PREFIX+key).update(min=float(low), max=float(high), soft_max=float(min(1000,high)))


def atmosphere_key(obj, frame, time):
    values = {}
    for key, (low, _, _) in ATMOSPHERE_FIELDS[obj["rrb_light_kind"]].items():
        if PREFIX+key in obj:
            value = obj[PREFIX+key]
            values[key] = list(value) if low == "color" else bool(value) if low == "flag" else value
    return {"frame": frame, "time": time, "values": values}


def _lights(origin):
    from .cinematic_scene import role_objects
    return role_objects(origin, "LIGHT") + role_objects(origin, "ATMOSPHERE")


def _actor_frame(origin, lamp, entry, part_id):
    if entry["error"]:
        raise ValueError(entry["error"])
    if part_id not in entry["rig"]["bone_name_by_part"]:
        if lamp.get("rrb_scene_role") in {"VFX", "VFX_END"}:
            raise ValueError(tr("Для эффекта «{}» нужна кость участника.", lamp.name))
        raise ValueError(tr("Для света «{}» нужна кость участника.", lamp.name))
    return cinematic_props._part_frame(origin, lamp, entry, part_id)


def _parent(lamp, parent, *, snap=False):
    cursor = parent
    while cursor:
        if cursor == lamp:
            raise ValueError(tr("Циклическая привязка света."))
        cursor = cursor.parent
    bpy.context.view_layer.update()
    # Preserve the complete local Action, including existing keyed offsets.
    old = lamp.parent.matrix_world @ lamp.matrix_parent_inverse if lamp.parent else Matrix.Identity(4)
    offset = Matrix.Identity(4) if snap else parent.matrix_world.inverted() @ old
    lamp.parent = parent
    lamp.matrix_parent_inverse = offset
    if snap:
        # Cameras already use -Z as their optical axis. Parts and bone
        # helpers carry the Roblox basis converted on both sides.
        lamp.matrix_basis = Matrix.Identity(4) if parent.type == "CAMERA" else Matrix(ROBLOX_TO_BLENDER_BASIS)
    bpy.context.view_layer.update()


def bind(origin, lamp, target=None, bone="", *, snap=False, entries=None, part_id=None):
    from .cinematic_scene import actor_entries
    sid = origin["rrb_scene_id"]
    if lamp.get("rrb_scene_role") != "LIGHT" or lamp.get("rrb_scene_id") != sid:
        raise ValueError(tr("Выберите источник света этой катсцены."))
    if snap and lamp.animation_data and lamp.animation_data.action and not channels_only(lamp):
        raise ValueError(tr("У света есть ключи. Используйте привязку без перемещения."))
    actor_id = None
    if target is None:
        parent = origin
    elif target.type == "ARMATURE":
        entries = actor_entries(origin) if entries is None else entries
        matches = [e for e in entries if target in (e["source"], e["original"])]
        if len(matches) != 1:
            raise ValueError(tr("Выберите риг одного участника этой катсцены."))
        entry = matches[0]
        if entry["error"]:
            raise ValueError(entry["error"])
        if not part_id:
            from . import cinematic_retarget, control_rig
            bone = control_rig.output_bone(entry["source"], bone)
            matches = cinematic_retarget.parts_for_source_bone(entry["rig"], bone)
            if len(matches) == 1:
                part_id = matches[0]["id"]
            elif len(matches) > 1:
                raise ValueError(tr("Кость соответствует нескольким частям. Укажите целевую часть тела"))
        parent = _actor_frame(origin, lamp, entry, part_id)
        actor_id = entry["id"]
    elif target.get("rrb_scene_id") == sid and target.get("rrb_scene_role") in {"PROP", "CAMERA"}:
        parent = target
    else:
        raise ValueError(tr("Выберите риг, предмет или камеру этой катсцены."))
    _parent(lamp, parent, snap=snap)
    for key, value in (("rrb_light_actor", actor_id), ("rrb_light_part", part_id if actor_id else None)):
        if value:
            lamp[key] = value
        elif key in lamp:
            del lamp[key]
    lamp.update_tag()


def refresh_actor_bindings(origin, actor_id):
    from .cinematic_scene import role_objects, actor_entry
    from . import cinematic_vfx_preview
    for role, prefix in (("LIGHT", "rrb_light_"), ("VFX", "rrb_vfx_"), ("VFX_END", "rrb_vfx_")):
        for obj in role_objects(origin, role):
            if obj.get(prefix+"actor") == actor_id:
                entry = actor_entry(origin, actor_id)
                obj.parent = _actor_frame(origin, obj, entry, obj[prefix+"part"])
                if prefix == "rrb_vfx_":
                    cinematic_vfx_preview.clear()


def import_records(origin, records, *, source=None):
    import_mounted(origin, records, source, _import_lamp)


def import_mounted(origin, records, source, make_object):
    """Resolve each lamp or timing control against the same Studio rest pose."""
    from .cinematic_scene import actor_entries, role_objects, _matrix
    if not records:
        return
    # During a merge the active frame may contain an arbitrary pose. Bind new
    # objects relative to the Studio reference, independent of the playhead.
    rest = {}
    if source:
        rest = {(p["id"], None): p["local_transform"] for p in source["animated_props"]}
        rest.update({(actor["id"], part["id"]): part["cframe"] for actor in source["actors"]
                     for part in actor["rig"]["parts"]})
    entries = actor_entries(origin)
    targets = {entry["id"]: entry["source"] for entry in entries}
    targets.update({obj["rrb_scene_object_id"]: obj for obj in role_objects(origin, "PROP")})
    for record in records:
        obj = make_object(origin, record)
        identifier = record.get("target_id")
        if identifier:
            target = targets.get(identifier)
            is_fx = obj.get("rrb_scene_role") in {"VFX", "VFX_END"}
            if target is None:
                if is_fx:
                    raise ValueError(tr("Не найдена цель эффекта «{}». Сначала дополните сцену.", obj.name))
                raise ValueError(tr("Не найдена цель света «{}».", obj.name))
            part = record.get("part_id")
            if target.type == "ARMATURE":
                entry = next(e for e in entries if e["id"] == identifier)
                target = _actor_frame(origin, obj, entry, part)
                prefix = "rrb_vfx_" if is_fx else "rrb_light_"
                obj[prefix+"actor"], obj[prefix+"part"] = identifier, part
            reference = rest.get((identifier, part))
            if reference is not None:
                obj.parent = target
                obj.matrix_parent_inverse = _matrix(reference, origin["rrb_stud_scale"]).inverted()
            else:
                _parent(obj, target)
        if obj.get("rrb_light_mount"):
            # The authored socket is the local zero for G/R, Alt-G and Alt-R.
            # The original Roblox socket and its siblings never move.
            obj.matrix_parent_inverse = obj.matrix_parent_inverse @ obj.matrix_basis
            obj.matrix_basis = Matrix.Identity(4)


def validate(origin, lamp):
    kind = lamp.get("rrb_light_kind")
    if (lamp.type != "LIGHT" or kind not in KINDS or
            lamp.data.type != ("SPOT" if lamp.get("rrb_light_on_attachment") else KINDS[kind])):
        raise ValueError(tr("Восстановите тип света «{}».", lamp.name))
    if not lamp.parent or lamp.parent.get("rrb_scene_id") != origin["rrb_scene_id"]:
        raise ValueError(tr("Не найдена цель света «{}».", lamp.name))
    if lamp.get("rrb_light_actor") and lamp.parent.get("rrb_binding_owner") != lamp["rrb_scene_object_id"]:
        raise ValueError(tr("Не найдена цель света «{}».", lamp.name))


def track(lamp):
    item = {"id": lamp["rrb_scene_object_id"], "kind": lamp["rrb_light_kind"], "name": lamp.name, "keyframes": []}
    if lamp.get("rrb_light_on_attachment"):
        item["on_attachment"] = True
    return item


def sample(lamp, local, scale, frame, time):
    # Inherited scale affects the emitter position, never the rigid axes.
    pos, rotation, size = local.decompose()
    pose = Matrix.Translation(pos) @ rotation.to_matrix().to_4x4()
    key = {"frame": frame, "time": time, "cframe": _components(pose, scale),
           "color": list(lamp[PREFIX+"color"]), "enabled": bool(lamp[PREFIX+"enabled"]),
           "shadows": bool(lamp[PREFIX+"shadows"]), "brightness": lamp[PREFIX+"brightness"],
           "range": lamp[PREFIX+"range"]}
    if lamp["rrb_light_kind"] != "PointLight":
        key["angle"] = lamp[PREFIX+"angle"]
    if lamp["rrb_light_kind"] == "SurfaceLight":
        key.update(width=lamp[PREFIX+"width"]*abs(size.x), height=lamp[PREFIX+"height"]*abs(size.y))
    return key


def follows(lamp, player_ids, actors, frame):
    if not player_ids or player_ids == {None}:
        return False
    parent = lamp.parent
    if lamp.original.get("rrb_light_actor"):
        actor = lamp.original["rrb_light_actor"]
        return actor in player_ids or frame in actors.get(actor, ())
    if parent.get("rrb_scene_role") == "PROP":
        return cinematic_props.placement_actor_id(parent) in player_ids
    if parent.get("rrb_scene_role") == "CAMERA":
        return cinematic_camera.player_binding(parent) in player_ids
    return False


def static(lamp, origin):
    return (lamp.parent == origin and (not lamp.animation_data or channels_only(lamp)) and not lamp.constraints
            and not origin.animation_data and not origin.constraints)


def transition_frames(lamps, start, end):
    frames = set()
    for obj in lamps:
        for key in cinematic_props.keyed_frames(obj):
            f = round(key)
            frames.update(i for i in (f - 1, f) if start <= i <= end)
    return frames


def key_light(lamp):
    for key, label in editable_fields(lamp, include_hidden=True):
        lamp.keyframe_insert(data_path=_path(key), group=label)
    if lamp.get("rrb_scene_role") == "LIGHT":
        lamp.keyframe_insert(data_path="location", group="Location")
        lamp.keyframe_insert(data_path=cinematic_camera._rotation_path(lamp), group="Rotation")
    organize_channels(lamp)


def _poll_target(scene, obj):
    return obj.type == "ARMATURE" or (obj.get("rrb_scene_role") in {"PROP", "CAMERA"}
        and obj.get("rrb_scene_id") == scene.get("rrb_active_cinematic"))


def register():
    bpy.types.Scene.rrb_lights_open = BoolProperty(default=False)
    bpy.types.Scene.rrb_light_target = PointerProperty(type=bpy.types.Object, poll=_poll_target,
        update=lambda scene, context: setattr(scene, "rrb_light_bone", ""))
    bpy.types.Scene.rrb_light_bone = StringProperty()


def unregister():
    for name in ("rrb_lights_open", "rrb_light_target", "rrb_light_bone"):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)


class RRB_OT_Light(bpy.types.Operator):
    bl_idname = "rrb.cinematic_light"
    bl_label = "Свет катсцены"
    bl_options = {"REGISTER", "UNDO"}
    command: StringProperty(options={"SKIP_SAVE"})
    name_key: StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        if properties.command == "CHANNELS":
            return tr("Подготовить именованные каналы в Dope Sheet и Graph Editor без записи ключей")
        if properties.command == "KEY":
            return tr("Записать все параметры. Для ключа одного параметра нажмите I над полем")
        return tr(cls._rrb_label)

    def execute(self, context):
        from .cinematic_scene import scene_origin
        try:
            origin, scene = scene_origin(), context.scene
            obj = context.active_object
            if self.command == "SELECT":
                if context.mode != "OBJECT":
                    bpy.ops.object.mode_set(mode='OBJECT')
                obj = scene.objects.get(self.name_key)
                if not obj or obj not in _lights(origin):
                    raise ValueError(tr("Выберите источник света этой катсцены."))
                for other in context.selected_objects:
                    other.select_set(False)
                obj.hide_set(False)
                obj.select_set(True)
                context.view_layer.objects.active = obj
                scene.rrb_lights_open = True
            else:
                if not obj or obj not in _lights(origin):
                    raise ValueError(tr("Выберите источник света этой катсцены."))
                if self.command == "CHANNELS":
                    if not obj.select_get():
                        obj.select_set(True)
                    organize_channels(obj, prepare=True)
                elif self.command == "KEY":
                    key_light(obj)
                elif obj.get("rrb_scene_role") == "ATMOSPHERE":
                    return {"CANCELLED"}
                elif self.command == "DETACH":
                    bind(origin, obj)
                elif self.command in {"BIND", "SNAP"} and scene.rrb_light_target:
                    bind(origin, obj, scene.rrb_light_target, scene.rrb_light_bone, snap=self.command == "SNAP")
                else:
                    raise ValueError(tr("Выберите риг, предмет или камеру этой катсцены."))
            return {'FINISHED'}
        except (KeyError, RuntimeError, TypeError, ValueError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}


def icon(obj):
    return {"SurfaceLight": "LIGHT_AREA", "SpotLight": "LIGHT_SPOT", "PointLight": "LIGHT_POINT",
            "Lighting": "WORLD", "Atmosphere": "WORLD_DATA"}.get(obj.get("rrb_light_kind"), "LIGHT")


def display_name(obj):
    path = obj.get("rrb_light_source", "")
    source = " / ".join(path.split(".")[-2:]) if path else ""
    if not source and obj.parent and obj.parent.get("rrb_scene_role") in {"PROP", "CAMERA"}:
        source = obj.parent.name
    return f"{obj.name} · {source}" if source else obj.name


def draw(layout, context, origin):
    scene = context.scene
    obj = context.active_object
    header, box = layout.panel("RRB_selected_light", default_closed=False)
    header.label(text=obj.name, translate=False, icon=icon(obj))
    if not box:
        return
    def button(row, label, action, icon="NONE"):
        row.operator("rrb.cinematic_light", text=tr(label), translate=False, icon=icon).command = action
    atmosphere = obj.get("rrb_scene_role") == "ATMOSPHERE"
    button(box, "Каналы атмосферы" if obj.get("rrb_light_kind") == "Atmosphere" else "Каналы света",
           "CHANNELS", "ACTION")
    box.label(text=tr("I над полем — ключ параметра"), translate=False)
    fields = box.column(align=True)
    fields.use_property_split = True
    fields.use_property_decorate = True
    for key, label in editable_fields(obj):
        fields.prop(obj, _path(key), text=label, translate=False)
    if atmosphere:
        button(box, "Ключ атмосферы", "KEY", "KEY_HLT")
        return
    button(box, "Ключ света и позы", "KEY", "KEY_HLT")
    if obj.get("rrb_light_mount"):
        box.label(text=tr("{} · G / R — смещение", obj["rrb_light_mount"]), translate=False, icon="EMPTY_AXIS")
    parent = obj.parent
    if parent and parent != origin:
        if obj.get("rrb_light_actor"):
            from .cinematic_scene import actor_entries
            entry = next((e for e in actor_entries(origin) if e["id"] == obj["rrb_light_actor"]), None)
            label = (entry["name"] + " / " + entry["rig"]["bone_name_by_part"].get(obj["rrb_light_part"], "?")
                     if entry and entry["rig"] else "?")
        else:
            label = parent.name
        box.label(text=tr("Привязано к {}", label), translate=False, icon="LINKED")
        button(box, "Отвязать свет", "DETACH", "UNLINKED")
    box.prop(scene, "rrb_light_target", text="Target", translate=False)
    target = scene.rrb_light_target
    if target:
        if target.type == "ARMATURE":
            box.prop_search(scene, "rrb_light_bone", target.data, "bones", text="Bone", translate=False)
        row = box.row(align=True)
        button(row, "Сохранить позицию", "BIND")
        button(row, "К цели", "SNAP")


CLASSES = (RRB_OT_Light,)
