"""Mouse look writes the rig in first person, native camera channels otherwise."""
import math
import bpy
from .ui_language import tr, message as ui_message
from mathutils import Euler, Matrix, Quaternion, Vector

from . import cinematic_camera as camera_tools

_active = set()


def _rotation_path(owner):
    return {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
        owner.rotation_mode, "rotation_euler")


class LookSession:
    """Pure authoring state; no frame handlers, new constraints or root writes."""
    def __init__(self, origin, camera, actor=None, head_bone="", control=None, control_bone="",
                 *, target_kind=None, part_id="", rig=None):
        self.origin, self.camera = origin, camera
        self.frame = bpy.context.scene.frame_current
        self.style = camera.rrb_cinematic_camera_style
        self.owner, self.path, self.jacobian = None, None, None
        self.direct = False
        self.saved_location = camera.location.copy()
        if self.style == "FIRST_PERSON":
            if actor is None or not head_bone or head_bone not in actor.pose.bones:
                raise ValueError(tr('Для управления взглядом выберите участника и существующую кость'))
            if control:
                from .cinematic_retarget import rig_dependencies
                if control not in rig_dependencies(actor):
                    raise ValueError(tr('Контроллер взгляда должен принадлежать выбранной цели камеры'))
            if target_kind == "PART":
                from .cinematic_retarget import metadata
                rig = rig or metadata(actor)
                bone = rig["bone_name_by_part"].get(part_id, head_bone if part_id in {"", "NONE"} else "")
                candidates = self._controllers(actor, bone)
            elif target_kind == "BONE":
                obj, bone = control or actor, control_bone or head_bone
                if obj.type != "ARMATURE" or bone not in obj.pose.bones:
                    raise ValueError(tr('Выберите риг и существующую кость взгляда'))
                # An explicit choice must never silently edit a different bone
                # or a skin mesh. Constrained output bones can be read-only.
                candidates = (obj.pose.bones[bone],)
            else:
                # Compatibility for callers and legacy authoring tools.
                candidates = self._controllers(control or actor, control_bone or head_bone)
            for owner in candidates:
                if all(owner.lock_rotation):
                    continue
                self.owner, self.path = owner, _rotation_path(owner)
                self.saved = tuple(getattr(owner, self.path))
                self.jacobian = self._probe()
                if self._usable(self.jacobian):
                    break
            else:
                raise ValueError(tr('Выбранная кость не управляет взглядом или её поворот заблокирован. Выберите кость контроллера головы в разделе «Управление взглядом»'))
        elif self.style == "FOLLOW":
            self.owner, self.path = camera, camera_tools.OFFSETS["FOLLOW"][1]
            self.saved = Vector(getattr(camera, self.path))
            self.saved_position = Vector(getattr(camera, camera_tools.OFFSETS["FOLLOW"][0]))
            self.jacobian = self._probe()
        else:
            self.owner, self.path = camera, _rotation_path(camera)
            self.saved = tuple(getattr(camera, self.path))
            if self._direct_free_camera():
                self.direct = True
                return
            self.jacobian = self._probe()
        if not self._usable(self.jacobian):
            raise ValueError(tr('Камера не реагирует на поворот: проверьте её constraints и контроллер взгляда'))

    def _direct_free_camera(self):
        # With a plain object parent, world = parent @ parent_inverse @ basis.
        # Keep the evaluated solver for constraints, drivers and unusual spaces.
        camera = self.camera
        if (self.style != "FREE" or camera.constraints or camera.parent_type != "OBJECT"
                or any(camera.lock_rotation) or camera.lock_rotation_w
                or self.path == "rotation_axis_angle" or any(camera.delta_rotation_euler)
                or tuple(camera.delta_rotation_quaternion) != (1, 0, 0, 0)
                or min(camera.scale) <= 0 or min(camera.delta_scale) <= 0
                or (camera.animation_data and (camera.animation_data.drivers or camera.animation_data.nla_tracks))):
            return False
        parent = (camera.parent.matrix_world @ camera.matrix_parent_inverse
                  if camera.parent else Matrix.Identity(4))
        axes = parent.to_3x3()
        lengths = [axis.length for axis in axes.col]
        if (axes.determinant() <= 0 or min(lengths) <= 1e-7
                or max(lengths) - min(lengths) > min(lengths) * 1e-5
                or not axes.is_orthogonal_axis_vectors):
            return False
        self.parent_rotation = axes.to_quaternion()
        self.to_parent = axes.inverted()
        return True

    @staticmethod
    def _controllers(actor, bone):
        if actor.type != "ARMATURE" or bone not in actor.pose.bones:
            raise ValueError(tr('Укажите существующую кость контроллера взгляда'))
        from .control_rig import HEAD, generated
        if generated(actor) and generated(actor).get("Head") == bone and HEAD in actor.pose.bones:
            yield actor.pose.bones[HEAD]
            return
        pending, visited = [(actor, bone)], set()
        while pending:
            obj, name = pending.pop(0)
            if (obj, name) in visited:
                continue
            visited.add((obj, name))
            owner = obj.pose.bones[name]
            if not all(owner.lock_rotation):
                yield owner
            for constraint in reversed(owner.constraints):
                if constraint.mute or constraint.influence < .5:
                    continue
                target = getattr(constraint, "target", None)
                subtarget = getattr(constraint, "subtarget", "")
                if target and target.type == "ARMATURE" and subtarget in target.pose.bones:
                    if constraint.type in {"COPY_ROTATION", "COPY_TRANSFORMS", "CHILD_OF"}:
                        pending.append((target, subtarget))

    def _update(self):
        obj = self.owner.id_data if isinstance(self.owner, bpy.types.PoseBone) else self.owner
        obj.update_tag()
        self.camera.update_tag()
        bpy.context.view_layer.update()

    def orientation(self):
        if self.direct:
            return self.parent_rotation @ self._quaternion()
        return self.camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.to_quaternion()

    def _quaternion(self):
        value = getattr(self.owner, self.path)
        if self.path == "rotation_quaternion":
            return value.copy().normalized()
        if self.path == "rotation_axis_angle":
            return Quaternion(Vector(value[1:]), value[0])
        return Euler(value, self.owner.rotation_mode if self.path == "rotation_euler" else "XYZ").to_quaternion()

    def _write(self, value):
        if self.path == "rotation_quaternion":
            if value.dot(self._quaternion()) < 0:
                value.negate()
            setattr(self.owner, self.path, value)
        elif self.path == "rotation_axis_angle":
            axis, angle = value.to_axis_angle()
            setattr(self.owner, self.path, (angle, *axis))
        else:
            previous = Euler(getattr(self.owner, self.path),
                             self.owner.rotation_mode if self.path == "rotation_euler" else "XYZ")
            result = value.to_euler(previous.order, previous)
            if self.path == "rotation_euler":
                for index, locked in enumerate(self.owner.lock_rotation):
                    if locked:
                        result[index] = previous[index]
            setattr(self.owner, self.path, result)
        if not self.direct:
            self._update()

    @staticmethod
    def _angular_delta(before, after):
        delta = (after @ before.inverted()).normalized()
        if delta.w < 0:
            delta.negate()
        vector = Vector((delta.x, delta.y, delta.z))
        return vector * (2 * math.atan2(vector.length, delta.w) / vector.length) if vector.length > 1e-10 else Vector((0, 0, 0))

    @staticmethod
    def _usable(matrix):
        columns = matrix.transposed()
        return max(columns[a].cross(columns[b]).length for a, b in ((0, 1), (0, 2), (1, 2))) > 1e-4

    def _probe(self):
        # Measure the real rig response. This also handles external controls,
        # Copy Rotation spaces and arbitrary bone roll without guessing axes.
        raw, base, view = tuple(getattr(self.owner, self.path)), self._quaternion(), self.orientation()
        columns, step = [], .002
        try:
            for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
                self._write(base @ Quaternion(axis, step))
                columns.append(self._angular_delta(view, self.orientation()) / step)
                setattr(self.owner, self.path, raw)
                self._update()
        finally:
            setattr(self.owner, self.path, raw)
            self._update()
        return Matrix(columns).transposed()

    def rotate(self, yaw, pitch):
        from .cinematic_scene import studio_frame
        view = self.orientation()
        up = studio_frame(self.origin).to_quaternion() @ Vector((0, 0, 1))
        right = view @ Vector((1, 0, 0))
        goal = Quaternion(up, yaw) @ Quaternion(right, pitch) @ view
        if self.direct:
            self._write((self.parent_rotation.inverted() @ goal).normalized())
            return
        for attempt in range(3):
            error = self._angular_delta(self.orientation(), goal)
            if error.length < 2e-5:
                break
            if attempt:
                self.jacobian = self._probe()
            if not self._usable(self.jacobian):
                raise ValueError(tr('Контроллер перестал управлять камерой; изменение отменено'))
            transposed = self.jacobian.transposed()
            regularized = self.jacobian @ transposed + Matrix.Identity(3) * 1e-7
            delta = transposed @ regularized.inverted() @ error
            if delta.length > .4:
                delta *= .4 / delta.length
            if delta.length > 1e-8:
                self._write(self._quaternion() @ Quaternion(delta.normalized(), delta.length))
        if self._angular_delta(self.orientation(), goal).length > .004:
            raise ValueError(tr('Кость не позволяет этот поворот. Выберите другую кость в разделе «Управление взглядом»'))

    def move(self, direction, distance):
        if self.style == "FIRST_PERSON":
            return
        shift = self.orientation() @ Vector(direction) * distance
        if self.direct:
            # Assigning matrix_world decomposes rotation even on a pure move.
            # Moving must not switch Euler branches or the quaternion sign.
            self.camera.location += self.to_parent @ shift
            return
        if self.style == "FOLLOW":
            eye = self.camera.constraints[camera_tools.PREFIX + "FOLLOWTransform"].target
            axes = eye.parent.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.to_quaternion()
            path = camera_tools.OFFSETS["FOLLOW"][0]
            setattr(self.camera, path, Vector(getattr(self.camera, path)) + axes.inverted() @ shift / self.origin["rrb_stud_scale"])
        else:
            world = self.camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()
            world.translation += shift
            rotation = tuple(getattr(self.owner, self.path))
            self.camera.matrix_world = world
            setattr(self.owner, self.path, rotation)
        self._update()

    def confirm(self):
        if self.style == "FIRST_PERSON":
            from .cinematic_props import _curves
            path = self.owner.path_from_id(self.path)
            if self.frame > bpy.context.scene.frame_start and not any(
                    c.data_path == path and any(k.co.x < self.frame for k in c.keyframe_points)
                    for c in _curves(self.owner.id_data)):
                current = tuple(getattr(self.owner, self.path))
                setattr(self.owner, self.path, self.saved)
                self.owner.keyframe_insert(self.path, frame=bpy.context.scene.frame_start, group=tr('Взгляд — Shift+ё'))
                setattr(self.owner, self.path, current)
            self.owner.keyframe_insert(self.path, frame=self.frame, group=tr('Взгляд — Shift+ё'))
        else:
            camera_tools.key_pose(self.camera)
        self._update()

    def cancel(self):
        try:
            if self.style == "FREE":
                self.camera.location = self.saved_location
            elif self.style == "FOLLOW":
                setattr(self.camera, camera_tools.OFFSETS["FOLLOW"][0], self.saved_position)
            setattr(self.owner, self.path, self.saved)
            self._update()
        except (ReferenceError, AttributeError):
            pass


class RRB_OT_CinematicLook(bpy.types.Operator):
    bl_idname = "rrb.cinematic_look"
    bl_label = "Управлять взглядом — Shift+ё"
    bl_description = "Мышь: взгляд. От первого лица вращается кость головы; иначе камера. WASD/QE: движение камеры. ЛКМ/Enter: ключ, Esc/ПКМ: отмена"
    bl_options = {"REGISTER", "UNDO", "BLOCKING", "GRAB_CURSOR"}

    @classmethod
    def poll(cls, context):
        return camera_view_active(context)

    def invoke(self, context, event):
        self.session, self.timer, self.area, self.window = None, None, context.area, context.window
        self.scene = context.scene
        self.keys, self.mouse, self.speed = set(), Vector((0, 0)), 2.0
        if not camera_view_active(context):
            return {"PASS_THROUGH"}
        try:
            from .cinematic_scene import scene_origin
            settings = context.scene.rrb_cinematic_settings
            camera = settings.camera
            if not camera or camera.get("rrb_scene_id") != scene_origin()["rrb_scene_id"]:
                raise ValueError(tr("Выберите камеру текущей катсцены"))
            if context.screen.is_animation_playing:
                bpy.ops.screen.animation_cancel(restore_frame=False)
            origin = scene_origin()
            entry = camera_tools.target_entry(origin, camera) if camera.rrb_cinematic_camera_style == "FIRST_PERSON" else None
            actor, head, rig = None, "", None
            control, look_bone = settings.look_control, settings.look_bone
            if entry:
                actor, rig = entry["source"], entry["rig"]
                config = camera_tools.binding_config(camera)
                (unused_part, head), _ = camera_tools.camera_parts(rig, actor, head_part=config.get("head_part"),
                    head_bone=config.get("head", ""), follow_part=config.get("follow_part"), root_bone=config.get("root", ""))
                if control:
                    from .cinematic_retarget import rig_dependencies
                    if control not in rig_dependencies(actor):
                        control = None
                if look_bone not in (control or actor).data.bones:
                    look_bone = head
            self.session = LookSession(origin, camera, actor, head, control, look_bone,
                                       target_kind=settings.look_kind, part_id=settings.look_part, rig=rig)
            self.space = context.space_data
            self.old_camera, self.old_lock = context.scene.camera, self.space.lock_camera
            view = self.view = getattr(context, "region_data", None) or self.space.region_3d
            self.old_view = view.view_perspective, view.view_rotation.copy(), view.view_location.copy(), view.view_distance
            self.space.lock_camera = False
            self.region = region = next(r for r in self.area.regions if r.type == "WINDOW")
            self.center = (region.x + region.width // 2, region.y + region.height // 2)
            self.window.cursor_modal_set("NONE")
            self.window.cursor_warp(*self.center)
            self.timer = context.window_manager.event_timer_add(1 / 60, window=self.window)
            self.area.header_text_set(tr("Мышь — взгляд · WASD/QE — камера · ЛКМ / Enter — записать ключ · Esc — отменить"))
            context.window_manager.modal_handler_add(self)
            _active.add(self)
        except Exception as exc:
            self.finish(context, cancel=True)
            self.report({"ERROR"}, ui_message(exc))
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def finish(self, context, *, cancel):
        if cancel and self.session:
            self.session.cancel()
        if self.timer:
            context.window_manager.event_timer_remove(self.timer)
            self.timer = None
        try:
            self.window.cursor_modal_restore()
            self.area.header_text_set(None)
            if hasattr(self, "space"):
                self.space.lock_camera = self.old_lock
                if cancel:
                    self.scene.camera = self.old_camera
                    view = self.view
                    view.view_perspective, view.view_rotation, view.view_location, view.view_distance = self.old_view
        except (ReferenceError, AttributeError, RuntimeError):
            pass
        _active.discard(self)

    def modal(self, context, event):
        try:
            if context.scene.frame_current != self.session.frame:
                self.finish(context, cancel=True)
                context.scene.frame_set(context.scene.frame_current)
                self.report({"INFO"}, tr("Кадр изменился: управление взглядом завершено без записи ключа"))
                return {"CANCELLED"}
            if not camera_view_active(context):
                self.finish(context, cancel=True)
                return {"CANCELLED"}
            if event.type in {"ESC", "RIGHTMOUSE", "WINDOW_DEACTIVATE"}:
                self.finish(context, cancel=True)
                return {"CANCELLED"}
            if event.type in {"LEFTMOUSE", "RET", "NUMPAD_ENTER"} and event.value == "PRESS":
                self.apply_motion()
                self.session.confirm()
                self.finish(context, cancel=False)
                return {"FINISHED"}
            if event.type == "MOUSEMOVE":
                dx, dy = event.mouse_x - self.center[0], event.mouse_y - self.center[1]
                if abs(dx) + abs(dy) > 0:
                    self.mouse += Vector((dx, dy))
                    self.window.cursor_warp(*self.center)
            elif event.type in {"W", "A", "S", "D", "Q", "E"}:
                if event.value == "PRESS":
                    self.keys.add(event.type)
                else:
                    self.keys.discard(event.type)
            elif event.type in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
                self.speed = max(.1, min(20, self.speed * (1.25 if event.type == "WHEELUPMOUSE" else .8)))
            elif event.type == "TIMER" and (self.keys or self.mouse.length):
                self.apply_motion()
                self.region.tag_redraw()
        except Exception as exc:
            self.finish(context, cancel=True)
            self.report({"ERROR"}, tr('Управление взглядом отменено: {}', ui_message(exc)))
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def apply_motion(self):
        if self.mouse.length:
            self.session.rotate(max(-.2, min(.2, -self.mouse.x * .002)),
                                max(-.2, min(.2, self.mouse.y * .002)))
            self.mouse = Vector((0, 0))
        direction = Vector((int("D" in self.keys) - int("A" in self.keys),
                            int("E" in self.keys) - int("Q" in self.keys),
                            int("S" in self.keys) - int("W" in self.keys)))
        if direction.length:
            self.session.move(direction.normalized(), self.speed * self.session.origin["rrb_stud_scale"] / 60)


class RRB_OT_CinematicCameraView(bpy.types.Operator):
    bl_idname = "rrb.cinematic_camera_view"
    bl_label = "Смотреть через камеру"
    bl_description = "Открыть вид из выбранной камеры. Только в этом виде Shift+ё управляет взглядом катсцены"

    @classmethod
    def poll(cls, context):
        settings = getattr(getattr(context, "scene", None), "rrb_cinematic_settings", None)
        return bool(context.area and context.area.type == "VIEW_3D" and settings and settings.camera)

    def execute(self, context):
        camera = context.scene.rrb_cinematic_settings.camera
        if camera.get("rrb_scene_id") != context.scene.get("rrb_active_cinematic"):
            self.report({"ERROR"}, tr("Сначала подключите камеру к текущей катсцене"))
            return {"CANCELLED"}
        context.scene.camera = camera
        if context.space_data.use_local_camera:
            context.space_data.camera = camera
        context.space_data.region_3d.view_perspective = "CAMERA"
        return {"FINISHED"}


def camera_view_active(context):
    """Let Blender's normal keymap handle the shortcut outside camera view."""
    area, space = getattr(context, "area", None), getattr(context, "space_data", None)
    scene = getattr(context, "scene", None)
    if not area or area.type != "VIEW_3D" or not space or not scene:
        return False
    view = getattr(context, "region_data", None) or getattr(space, "region_3d", None)
    settings, bridge = getattr(scene, "rrb_cinematic_settings", None), getattr(scene, "rrb_settings", None)
    if not view or view.view_perspective != "CAMERA" or not settings or not bridge or bridge.workflow != "CINEMATIC":
        return False
    camera = space.camera if space.use_local_camera else scene.camera
    return bool(camera and camera == settings.camera and camera.get("rrb_scene_id") == scene.get("rrb_active_cinematic"))


def register_shortcut(context):
    config = context.window_manager.keyconfigs.addon
    if config:
        keymap = config.keymaps.get("3D View") or config.keymaps.new(name="3D View", space_type="VIEW_3D")
        if not any(item.idname == "rrb.cinematic_look" for item in keymap.keymap_items):
            keymap.keymap_items.new("rrb.cinematic_look", "ACCENT_GRAVE", "PRESS", shift=True)


def unregister():
    for operator in list(_active):
        operator.finish(bpy.context, cancel=True)
    manager = getattr(bpy.context, "window_manager", None)
    config = manager.keyconfigs.addon if manager else None
    if config:
        for keymap in config.keymaps:
            for item in list(keymap.keymap_items):
                if item.idname == "rrb.cinematic_look":
                    keymap.keymap_items.remove(item)
