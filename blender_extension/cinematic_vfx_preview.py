"""Scrubbable viewport-only VFX. Draw callbacks never move the playhead or write scene data."""

from bisect import bisect_right
from functools import lru_cache
import json
import math
import random
import zlib

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, StringProperty
from mathutils import Matrix, Quaternion, Vector

from . import cinematic_props, cinematic_vfx as fx, cinematic_vfx_textures as textures
from .cinematic_vfx_textures import render
from .ui_language import tr


# The budget affects only the viewport. Export always uses the authored counts.
MAX_PARTICLES = 1600
MAX_RIBBON_STEPS = 48
_DIRECTIONS = {"Top": (0, 0, 1), "Bottom": (0, 0, -1), "Right": (1, 0, 0),
               "Left": (-1, 0, 0), "Front": (0, 1, 0), "Back": (0, -1, 0)}
_handle = None
_history = {}
_particle_frame = None
_error = ""


@lru_cache(maxsize=512)
def _decode(raw):
    return json.loads(raw)


def _clamp(value):
    return min(1., max(0., value))


def _sequence(points, t, default, variation=0.):
    if not points:
        return default
    a = b = points[0]
    for b in points[1:]:
        if b[0] >= t:
            break
        a = b
    w = _clamp((t-a[0])/(b[0]-a[0])) if b[0] > a[0] else 0.
    if len(a) == 4:
        return tuple(_clamp(a[i]+(b[i]-a[i])*w) for i in (1, 2, 3))
    return a[1]+(b[1]-a[1])*w + variation*(a[2]+(b[2]-a[2])*w)


def _color(hints, age, default, variation=0.):
    rgb = _sequence(hints.get("color"), age, default)
    if "brightness" in hints:
        # Neutral environment light in the overlay, authored brightness on the unlit portion.
        scale = 1.+(max(0., hints["brightness"])-1.)*(1.-_clamp(hints.get("light_influence", 0.)))
        rgb = tuple(v*scale for v in rgb)
    alpha = 1.-_clamp(_sequence(hints.get("alpha"), age, 0., variation))
    return (*rgb, alpha)


def _cache_key(scene):
    return (scene.as_pointer(), scene.get("rrb_active_cinematic"), scene.frame_start, scene.frame_end,
            scene.render.fps, scene.render.fps_base)


def _needs_history(obj):
    while obj:
        action = obj.animation_data
        if (obj.constraints or obj.parent_type == "BONE"
                or (action and (action.drivers or (action.use_nla and action.nla_tracks)))):
            return True
        obj = obj.parent
    return False


class Motion:
    """Read F-curves at birth time, with an optional evaluated history for IK and constraints."""

    def __init__(self, scene, graph):
        self.frame = scene.frame_current + scene.frame_subframe
        self.graph = graph
        self.fps = scene.render.fps / scene.render.fps_base
        self.start = scene.frame_start
        self.history = _history.get(_cache_key(scene), {})
        self.curves, self.transforms, self.matrices = {}, {}, {}

    def channels(self, obj):
        if obj not in self.curves:
            self.curves[obj] = {(c.data_path, c.array_index): c for c in cinematic_props._curves(obj)
                                if not c.mute and not (c.group and c.group.mute)
                                and (c.keyframe_points or c.sampled_points or c.modifiers)}
        return self.curves[obj]

    def value(self, obj, key, frame):
        curve = self.channels(obj).get((fx._path(key), 0))
        if curve and frame != self.frame:
            return curve.evaluate(obj.animation_data.nla_tweak_strip_time_to_scene(frame, invert=True))
        return obj[fx.PREFIX+key]

    def matrix(self, obj, frame):
        pair = obj, frame
        if pair not in self.matrices:
            self.matrices[pair] = self._matrix(obj, frame)
        return self.matrices[pair]

    def _matrix(self, obj, frame):
        if frame == self.frame:
            return obj.evaluated_get(self.graph).matrix_world.copy()
        history = self.history.get(obj.as_pointer())
        if history:
            frames, poses = history
            i = max(0, bisect_right(frames, frame)-1)
            if i+1 == len(frames) or frames[i] == frame:
                return poses[i]
            return poses[i].lerp(poses[i+1], _clamp((frame-frames[i])/(frames[i+1]-frames[i])))
        if obj not in self.transforms:
            self.transforms[obj] = [c for (path, _), c in self.channels(obj).items()
                                    if path in {"location", "rotation_euler", "rotation_quaternion",
                                                "rotation_axis_angle", "scale"}]
        curves = self.transforms[obj]
        if obj.constraints or obj.parent_type == "BONE":
            return self.matrix(obj, self.frame)
        local = obj.matrix_basis
        if curves:
            rotation = {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
                obj.rotation_mode, "rotation_euler")
            values = {"location": obj.location.copy(), "scale": obj.scale.copy(),
                      rotation: getattr(obj, rotation)[:]}
            if rotation == "rotation_euler":
                values[rotation] = obj.rotation_euler.copy()
            else:
                values[rotation] = list(values[rotation])
            local_time = obj.animation_data.nla_tweak_strip_time_to_scene(frame, invert=True)
            for c in curves:
                if c.data_path in values:
                    values[c.data_path][c.array_index] = c.evaluate(local_time)
            rot = values[rotation]
            if rotation == "rotation_quaternion":
                rot = Quaternion(rot).normalized()
            elif rotation == "rotation_axis_angle":
                rot = Quaternion(rot[1:], rot[0])
            local = Matrix.LocRotScale(values["location"], rot, values["scale"])
        if obj.parent:
            return self.matrix(obj.parent, frame) @ obj.matrix_parent_inverse @ local
        return local.copy()


def _cohorts(motion, obj, bursts, hints):
    """Deterministic samples across the lifetime window, including a stopped emitter's tail."""
    now = motion.frame
    clock = max(0., hints.get("clock", 1.))
    life = hints.get("life", (.4, .9))[1]
    lower = max(motion.start, math.floor(now-min(30., life/clock)*motion.fps)) if clock else motion.start
    cohorts = [(frame, count) for frame, count in bursts.items() if lower <= frame <= now]
    end = math.floor(now)
    animated = motion.channels(obj)
    if (clock and end >= lower
            and (motion.value(obj, "enabled", now) or (fx._path("enabled"), 0) in animated)
            and (motion.value(obj, "rate", now) or (fx._path("rate"), 0) in animated)):
        stride = max(1, math.ceil((end-lower+1)/240))
        for f in range(end, lower-1, -stride):
            if motion.value(obj, "enabled", f) < .5:
                continue
            rate = max(0., motion.value(obj, "rate", f))*clock/motion.fps
            count = math.floor((f-motion.start+1)*rate)-math.floor((f-motion.start+1-stride)*rate)
            if count > 0:
                cohorts.append((f, count))
    return cohorts


def _births(motion, cohorts, hints, cap):
    clock = max(0., hints.get("clock", 1.))
    total = sum(n for _, n in cohorts)
    # Stable subsampling keeps large emitters responsive without changing the file.
    step = max(1, math.ceil(total/cap))
    for birth, count in sorted(cohorts, reverse=True):
        for index in range(0, count, step):
            yield birth, (motion.frame-birth)*clock/motion.fps, index
            cap -= 1
            if cap == 0:
                return


def _particles(output, motion, obj, hints, cohorts, unit, world_rotation, cap):
    image = obj.get("rrb_vfx_image")
    if not textures.fits(image, hints.get("flipbook")):
        image = None
    axis = Vector(_DIRECTIONS.get(hints.get("direction"), (0, 0, 1)))
    basis = Vector((0, 0, 1)).rotation_difference(axis)
    x, y, z = hints.get("acceleration", (0., -2., 0.))
    acceleration = world_rotation @ Vector((x, -z, y))
    angle_x, angle_y = (math.radians(min(360., abs(v)))*.5 for v in hints.get("spread", (115., 115.)))
    speed = hints.get("speed", (2., 8.))
    life = hints.get("life", (.4, .9))
    drag = max(0., hints.get("drag", 0.))*math.log(2.)
    seed = zlib.crc32(obj["rrb_scene_object_id"].encode())
    glow = _clamp(hints.get("glow", .3))
    locked = hints.get("locked", False)
    for birth, seconds, i in _births(motion, cohorts, hints, cap):
        rand = random.Random(seed ^ (birth*0x1f123bb5) ^ (i*0x328f1))
        duration = rand.uniform(*life)
        if duration <= seconds:
            continue
        age = seconds/duration
        variation = rand.uniform(-1., 1.)
        size = _sequence(hints.get("size"), age, .55*(1.-age*.6), variation)
        color = _color(hints, age, (1., 1., 1.) if image else (1., .51, .14), variation)
        if color[3] <= .001 or size <= .001:
            continue
        mat = motion.matrix(obj, motion.frame if locked else birth)
        # Uniform solid angle in a circular cone, stretched for asymmetric spread.
        azimuth = rand.random()*math.tau
        limit = math.hypot(angle_x*math.cos(azimuth), angle_y*math.sin(azimuth))
        cos_t = 1.-rand.random()*(1.-math.cos(limit))
        sin_t = math.sqrt(max(0., 1.-cos_t*cos_t))
        direction = basis @ Vector((sin_t*math.cos(azimuth), sin_t*math.sin(azimuth), cos_t))
        velocity = (mat.to_quaternion() @ direction)*rand.uniform(*speed)
        if not locked and hints.get("inherit") and birth > motion.start:
            prev = motion.matrix(obj, birth-1)
            velocity += (mat.translation-prev.translation)*(motion.fps*hints["inherit"]/unit)
        if drag > 1e-5:
            t = -math.expm1(-drag*seconds)/drag
            a = (seconds-t)/drag
        else:
            t, a = seconds, seconds*seconds*.5
        center = mat.translation + (velocity*t + acceleration*a)*unit
        seed_uv = rand.random()
        squash = _sequence(hints.get("squash"), age, 0., variation)
        current_velocity = velocity*(1.-drag*t)+acceleration*t
        sprite = textures.sprite(image, hints, age, seconds, rand, current_velocity, squash, unit)
        output.append((center, size*unit*.5, color, seed_uv, glow, sprite))


def _ribbon(out, obj, hints, motion, times, unit, view):
    other = obj.get("rrb_vfx_endpoint")
    if not other:
        return
    def enabled(frame):
        return motion.value(obj, "enabled", frame) >= .5 or fx.groups.pulse(obj, times, frame)

    now = motion.frame
    a, b = motion.matrix(obj, now), motion.matrix(other, now)
    image = obj.get("rrb_vfx_image")
    if obj["rrb_vfx_kind"] == "Beam":
        if not enabled(now):
            return
        w0, w1 = (motion.value(obj, k, now) for k in ("width0", "width1"))
        c0, c1 = hints.get("curve", (0., 0.))
        p0, p3 = a.translation, b.translation
        p1 = p0 + a.col[0].xyz.normalized()*(c0*unit)
        p2 = p3 - b.col[0].xyz.normalized()*(c1*unit)
        phase = -(now-motion.start)/motion.fps*hints.get("texture_speed", 0.)
        strip = textures.Ribbon(image, hints, unit, phase % 1.)
        for i in range(25):
            t = i/24
            u = 1.-t
            center = p0*(u**3) + p1*(3*u*u*t) + p2*(3*u*t*t) + p3*(t**3)
            tangent = (p1-p0)*(u*u) + (p2-p1)*(2*u*t) + (p3-p2)*(t*t)
            if tangent.length_squared < 1.e-10:
                tangent = p3-p0
            axis = view.cross(tangent)
            if not hints.get("face_camera", True):
                up = a.col[2].xyz.lerp(b.col[2].xyz, t)
                fixed = tangent.cross(up).cross(tangent)
                if fixed.length_squared > 1.e-10:
                    axis = fixed
            side = axis.normalized()*((u*w0+t*w1)*unit*.5)
            color = _color(hints, t, (1., 1., 1.) if image else (.24, .78, 1.))
            strip.append((center-side, center+side, color))
        out.append(strip)
        return
    life = motion.value(obj, "lifetime", now)*motion.fps
    if life <= 0 or now <= motion.start:
        return
    span = min(life, now-motion.start)
    steps = min(MAX_RIBBON_STEPS, max(1, math.ceil(span)))
    def midpoint(frame):
        return (motion.matrix(obj, frame).translation + motion.matrix(other, frame).translation)*.5

    def finish(strip, head):
        if len(strip) < 2:
            return
        if image and strip.mode == "Static":
            # Anchor UVs along the path already travelled. Bound work for long shots.
            intervals = min(64, max(1, math.ceil(head-motion.start)))
            prev, distance = midpoint(motion.start), 0.
            for k in range(1, intervals+1):
                point = midpoint(motion.start+(head-motion.start)*k/intervals)
                distance += (point-prev).length
                prev = point
            strip.phase = (-distance/(unit*strip.length)) % 1.
        if hints.get("face_camera"):
            centers = [(a+b)*.5 for a, b, _ in strip]
            for k, (a, b, color) in enumerate(strip):
                along = centers[max(0, k-1)]-centers[min(len(strip)-1, k+1)]
                side = along.cross(view).normalized()*((b-a).length*.5)
                if side.length_squared > 1.e-12:
                    strip[k] = (centers[k]-side, centers[k]+side, color)
        out.append(strip)

    strip, head = textures.Ribbon(image, hints, unit), now
    for i in range(steps+1):
        frame = now - i*span/steps
        if not enabled(frame):
            if strip:
                finish(strip, head)
                strip = textures.Ribbon(image, hints, unit)
            continue
        if not strip:
            head = frame
        age = (now-frame)/life
        p, q = motion.matrix(obj, frame).translation, motion.matrix(other, frame).translation
        mid = (p+q)*.5
        delta = (q-p)*(.5*_sequence(hints.get("width"), age, 1.))
        color = _color(hints, age, (1., 1., 1.) if image else (.8, .9, 1.))
        strip.append((mid-delta, mid+delta, color if image else (*color[:3], color[3]*(1.-age**5))))
    finish(strip, head)


def evaluate(scene, objects, origin, graph, view):
    """Purely read the shot at its current frame and return world-space draw data."""
    from .cinematic_scene import studio_frame
    motion = Motion(scene, graph)
    unit = origin["rrb_stud_scale"]
    # Studio's ParticleEmitter.Acceleration is already expressed in world axes.
    world_rotation = studio_frame(origin).to_quaternion()
    particles, ribbons, cues = [], [], {}
    emitters = []
    index = fx.marker_index(scene)
    for obj in objects:
        hints = _decode(obj.get("rrb_vfx_preview", "{}"))
        key = obj.get("rrb_vfx_group")
        times = []
        try:
            if key:
                if key not in cues:
                    cues[key] = sorted(fx.groups.markers(scene, obj, index))
                times = fx.groups.starts(obj, cues[key])
            if obj.get("rrb_vfx_kind") == "ParticleEmitter":
                bursts = {frame: obj["rrb_vfx_group_count"] for frame in times}
                bursts.update({frame: record[1] for frame, record in fx.bursts(scene, obj, index).items()})
                cohorts = _cohorts(motion, obj, bursts, hints)
                if cohorts:
                    emitters.append((sum(n for _, n in cohorts), obj, hints, cohorts))
            else:
                _ribbon(ribbons, obj, hints, motion, times, unit, view)
        except ValueError:
            # A marker may be in the middle of a native move. Export reports collisions.
            continue
    # Idle emitters cost no particles. Reserve space for small, short flashes first.
    remaining = MAX_PARTICLES
    for i, (total, obj, hints, cohorts) in enumerate(sorted(emitters, key=lambda item: item[0])):
        cap = min(total, remaining // (len(emitters)-i))
        if cap:
            _particles(particles, motion, obj, hints, cohorts, unit, world_rotation, cap)
            remaining -= cap
    return particles, ribbons


@persistent
def _invalidate_particles(*_args):
    global _particle_frame
    _particle_frame = None


def _viewport_data(scene, objects, origin, graph, view):
    """Keep just one frame of world-space particles. Rebuild view-facing strips on orbit."""
    global _particle_frame
    emitters, strips = [], []
    for obj in objects:
        if obj.get("rrb_vfx_kind") != "ParticleEmitter":
            strips.append(obj)
            continue
        image = obj.get("rrb_vfx_image")
        emitters.append((obj.as_pointer(), obj.get("rrb_scene_object_id"), obj.get("rrb_vfx_preview"),
                         obj.get("rrb_vfx_enabled"), obj.get("rrb_vfx_rate"), obj.get("rrb_vfx_group"),
                         obj.get("rrb_vfx_include"), obj.get("rrb_vfx_group_count"), obj.get("rrb_vfx_group_delay"),
                         (image.as_pointer(), tuple(image.size)) if image else None))
    if not emitters:
        return evaluate(scene, strips, origin, graph, view)
    # Marker drags and custom properties may change without a depsgraph update.
    cues = tuple((m.name, m.frame) for m in scene.timeline_markers if not m.camera)
    key = (_cache_key(scene), scene.frame_current, scene.frame_subframe, graph.as_pointer(),
           origin.as_pointer(), origin["rrb_stud_scale"], emitters, cues)
    if _particle_frame is not None and _particle_frame[0] == key:
        ribbons = evaluate(scene, strips, origin, graph, view)[1] if strips else []
        return _particle_frame[1], ribbons
    particles, ribbons = evaluate(scene, objects, origin, graph, view)
    _particle_frame = key, particles
    return particles, ribbons


def _preview_sources(scene):
    # The importer only creates a VFX collection for shots with effects.
    # Avoid a full scene query (and a translated error) on every empty redraw.
    active = scene.get("rrb_active_cinematic")
    if not any(c.get("rrb_scene_role") == "VFX" and c.get("rrb_scene_id") == active
               for c in scene.collection.children_recursive):
        return None, None
    from .cinematic_scene import panel_snapshot, scene_origin, scene_collection
    with panel_snapshot():
        origin = scene_origin(scene)
    return origin, scene_collection(origin, "VFX")


def _draw():
    global _error
    context = bpy.context
    scene = context.scene
    if (not scene or not getattr(scene, "rrb_show_vfx", False) or not context.region_data
            or scene.rrb_settings.workflow != "CINEMATIC" or not scene.get("rrb_active_cinematic")):
        return
    try:
        try:
            origin, collection = _preview_sources(scene)
        except ValueError:
            return
        if collection is None:
            return
        objects = [o for o in collection.all_objects if o.get("rrb_scene_role") == "VFX"
                   and o.get("rrb_scene_id") == origin["rrb_scene_id"]
                   and o.visible_get(view_layer=context.view_layer, viewport=context.space_data)]
        if not objects:
            return
        region = context.region_data
        inv = region.view_matrix.inverted().to_3x3()
        data = _viewport_data(scene, objects, origin, context.evaluated_depsgraph_get(), inv.col[2])
        render(data, region.perspective_matrix, inv.col[0], inv.col[1])
        _error = ""
    except Exception as exc:
        message = str(exc)
        if message != _error:
            _error = message
            print("Roblox Rig Bridge VFX:", message)


@persistent
def clear(*_args):
    _invalidate_particles()
    _history.clear()
    _decode.cache_clear()


def sample_motion(context):
    """Explicitly cache evaluated mounts for constrained movement. Never run this in a draw callback."""
    from .cinematic_scene import role_objects, scene_origin
    scene = context.scene
    origin = scene_origin(scene)
    objects = role_objects(origin, "VFX") + role_objects(origin, "VFX_END")
    # Ordinary keyed props stay live when their curves change after an IK bake.
    objects = [obj for obj in objects if _needs_history(obj)]
    if not objects:
        clear()
        return 0
    first, last = scene.frame_start, scene.frame_end
    saved = scene.frame_current, scene.frame_subframe
    stride = max(1, math.ceil((last-first)/min(1800, max(1, 64000//len(objects)))))
    frames = sorted(set(range(first, last+1, stride)) | {last})
    history = {obj.as_pointer(): (frames, []) for obj in objects}
    wm = context.window_manager
    wm.progress_begin(0, len(frames))
    try:
        for i, frame in enumerate(frames):
            scene.frame_set(frame)
            graph = context.evaluated_depsgraph_get()
            for obj in objects:
                history[obj.as_pointer()][1].append(obj.evaluated_get(graph).matrix_world.copy())
            wm.progress_update(i+1)
    finally:
        wm.progress_end()
        scene.frame_set(saved[0], subframe=saved[1])
    clear()
    _history[_cache_key(scene)] = history
    return len(frames)


class RRB_OT_VFXMotion(bpy.types.Operator):
    bl_idname = "rrb.vfx_motion"
    bl_label = "Обновить движение VFX"
    bl_description = "Просчитать положения источников с IK и ограничениями по диапазону сцены"
    command: StringProperty(default="SAMPLE", options={"SKIP_SAVE"})

    def execute(self, context):
        if self.command == "CLEAR":
            clear()
        elif context.screen and context.screen.is_animation_playing:
            self.report({"WARNING"}, tr("Остановите воспроизведение перед расчётом VFX."))
            return {"CANCELLED"}
        else:
            try:
                count = sample_motion(context)
                self.report({"INFO"}, tr("Положений для предпросмотра · {}", count) if count
                            else tr("Движение уже считывается с ключей."))
            except (RuntimeError, ValueError, ReferenceError) as exc:
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
        fx.groups.redraw(context)
        return {"FINISHED"}


def settings(layout, scene):
    if _error:
        layout.label(text=tr("Ошибка предпросмотра VFX. Проверьте консоль."), translate=False, icon="ERROR")
    header, panel = layout.panel("RRB_vfx_preview", default_closed=True)
    header.label(text=tr("Предпросмотр VFX"), icon="HIDE_OFF", translate=False)
    obj = bpy.context.active_object
    cached = _history.get(_cache_key(scene), {})
    if not panel and obj and scene.rrb_show_vfx and obj.get("rrb_vfx_kind") != "Beam":
        sources = (obj, obj.get("rrb_vfx_endpoint"))
        if any(o and _needs_history(o) and o.as_pointer() not in cached for o in sources):
            layout.operator("rrb.vfx_motion", text=tr("Обновить движение VFX"), icon="FILE_REFRESH", translate=False)
    if panel:
        panel.prop(scene, "rrb_show_vfx", text=tr("Показывать в 3D-виде"), translate=False)
        panel.label(text=tr("Для IK и привязок обновите движение."), translate=False)
        row = panel.row(align=True)
        row.operator("rrb.vfx_motion", text=tr("Обновить движение VFX"), icon="FILE_REFRESH", translate=False)
        if cached:
            row.operator("rrb.vfx_motion", text="", icon="X", translate=False).command = "CLEAR"
        if obj:
            hints = _decode(obj.get("rrb_vfx_preview", "{}"))
            image = obj.get("rrb_vfx_image")
            if image:
                atlas = hints.get("flipbook")
                label = tr("Текстура Studio · {} × {}", *image.size)
                if atlas:
                    label += f' · {atlas["columns"]}×{atlas["rows"]} {atlas["mode"]}'
                panel.label(text=label, icon="IMAGE_DATA", translate=False)
            elif hints.get("texture_missing") or hints.get("texture_ref"):
                panel.label(text=tr("Текстура недоступна. Показана имитация."), icon="INFO", translate=False)
        panel.label(text=tr("Итоговый вид проверьте в Studio."), translate=False)


def register():
    global _handle
    bpy.types.Scene.rrb_show_vfx = BoolProperty(default=True, options=set(),
        update=lambda self, context: fx.groups.redraw(context))
    if not bpy.app.background and _handle is None:
        _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_VIEW")
    if _invalidate_particles not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_invalidate_particles)
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        if clear not in handlers:
            handlers.append(clear)


def unregister():
    global _handle, _error
    if _invalidate_particles in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_invalidate_particles)
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
        _handle = None
    _error = ""
    textures.clear()
    clear()
    for handlers in (bpy.app.handlers.load_pre, bpy.app.handlers.undo_pre, bpy.app.handlers.redo_pre):
        if clear in handlers:
            handlers.remove(clear)
    if hasattr(bpy.types.Scene, "rrb_show_vfx"):
        del bpy.types.Scene.rrb_show_vfx
