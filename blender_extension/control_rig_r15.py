"""R15 limb controls built exclusively from the imported Motor6D pivots."""
import math

import bpy
from mathutils import Matrix, Vector

from . import control_rig as base
from .control_rig import ROOT, MASTER, BODY, HEAD, TAG15, IK_NAME, _name, _local, _close
from .ui_language import tr

CHEST = "RRB.Chest"
ARM_SPACE = "RRB.ArmSpace"
CHEST_SPACE = "RRB.ChestSpace"
FOLLOW = "RRB • Follow Torso"
CORE = {ROOT: None, "LowerTorso": ROOT, "UpperTorso": "LowerTorso", "Head": "UpperTorso"}
HANDLES = {MASTER: ROOT, BODY: "LowerTorso", CHEST: "UpperTorso", HEAD: "Head"}
CHAINS = {limb: (side + "Upper" + kind, side + "Lower" + kind,
                 side + ("Hand" if kind == "Arm" else "Foot"))
          for limb in base.LIMBS for side, kind in [limb.split()]}


def _fk(part):
    return "RRB.FK." + part


def output_bone(actor, name):
    names = actor[TAG15]
    if name in HANDLES:
        return names[HANDLES[name]]
    for limb, parts in CHAINS.items():
        for part in parts:
            if name == _fk(part):
                return names[part]
        if name == _name("IK", limb):
            return names[parts[2]]
        if name == _name("IKTop", limb):
            return names[parts[0]]
    return name


def _check(actor):
    error = tr("Нужен стандартный R15 из 16 костей, импортированный через мост.")
    if not actor or actor.type != 'ARMATURE' or not actor.get("rrb_rig_id") or base.generated(actor):
        raise ValueError(error)
    data = actor.data
    if (actor.library or data.library or data.users != 1 or actor.override_library
            or not actor.visible_get() or actor.hide_select or data.pose_position != 'POSE'
            or bpy.context.mode not in {'OBJECT', 'POSE'}
            or any(g in data.collections_all for g in (base.GROUP, base.POLES, base.INTERNAL))):
        raise ValueError(error)
    parents = dict(CORE)
    for limb, (upper, lower, end) in CHAINS.items():
        parents[upper] = "UpperTorso" if limb.endswith("Arm") else "LowerTorso"
        parents[lower], parents[end] = upper, lower
    meta = base.decode_metadata(actor)
    ids = meta["bone_name_by_part"]
    parts = {p["name"]: p for p in meta["parts"] if p["id"] in ids}
    if (set(parts) != set(parents) or len(ids) != len(parents) or len(data.bones) != len(parents)
            or parts[ROOT]["id"] != meta["root_part_id"]):
        raise ValueError(error)
    names = {part: ids[p["id"]] for part, p in parts.items()}
    for part, name in names.items():
        b = data.bones.get(name)
        if (not b or (b.parent.name if b.parent else None) != names.get(parents[part])
                or b.get("rrb_part_id") != parts[part]["id"] or b.get("rrb_is_bone")
                or name.startswith("RRB.")):
            raise ValueError(error)
    for owner in (actor, data):
        anim = owner.animation_data
        if anim and (anim.action or anim.drivers or anim.nla_tracks):
            raise ValueError(tr("Создайте контроллеры на чистом R15 до анимации и привязок."))
    if any(p.constraints or p.custom_shape or not _close(p.matrix_basis, Matrix.Identity(4))
           for p in actor.pose.bones):
        raise ValueError(tr("Создайте контроллеры на чистом R15 до анимации и привязок."))
    scale = float(actor["rrb_stud_scale"])
    local = Matrix(base.roblox_to_blender_matrix(parts[ROOT]["cframe"], scale)).inverted()
    feet = [parts[side + "Foot"] for side in ("Left", "Right")]
    soles = [(local @ Matrix(base.roblox_to_blender_matrix(p["cframe"], scale))
              @ Vector((0, 0, -.5 * p["size"][1] * scale))) for p in feet]
    return names, scale, (soles[0] + soles[1]) * .5


def _plane(a, b, c, limb):
    """Separate the hinge direction from the lateral offset of R15 sockets."""
    axis = c - a
    if axis.length < 1e-6 or min((b - a).length, (c - b).length) < 1e-6:
        raise ValueError(tr("Совпадают суставы R15 у конечности {}.", limb))
    axis.normalize()
    # R15 bends around the local left/right axis. The sockets are not
    # necessarily on the centre line of the block (especially the shoulders).
    lateral = Vector((-1 if limb.endswith("Leg") else 1, 0, 0))
    for fallback in (Vector((0, 0, 1)), Vector((0, 1, 0))):
        if all(abs(lateral.dot(v.normalized())) < .9999 for v in (axis, b-a, c-b)):
            break
        lateral = fallback
    bend = axis.cross(lateral).normalized()
    side = ((b - a).dot(lateral), (c - b).dot(lateral))
    if max(map(abs, side)) < 1e-5 * (c - a).length:
        side = None
    return axis, bend, side


def _hinge_geometry(u, v, side):
    """Lengths projected perpendicular to the hinge give the real flexion range."""
    h, k = side
    first = math.sqrt(max(0., u*u - h*h))
    second = math.sqrt(max(0., v*v - k*k))
    lo = (first - second)**2 + (h + k)**2
    hi = (first + second)**2 + (h + k)**2
    return lo, hi, (h + k) * (u*u - v*v), k - h


def _pole_point(a, b, c, limb, side):
    # Invert the same angular correction when snapping from an arbitrary FK pose.
    axis, bend, _ = _plane(a, b, c, limb)
    centre = a + axis * (b - a).dot(axis)
    radial = b - centre
    span = (c - a).length
    if radial.length > 1e-5 * span:
        bend = radial.normalized()
        if side:
            lo, hi, offset, slope = _hinge_geometry((b-a).length, (c-b).length, side)
            t = min(hi, max(lo, span*span))
            along = span * math.sqrt(max(0., (hi - t) * (t - lo)))
            angle = math.atan2(offset + slope*t, along)
            bend = bend * math.cos(angle) + bend.cross(axis) * math.sin(angle)
    return centre + bend * span


def _arm_space(bones):
    chest = bones[CHEST]
    for name, parent in ((ARM_SPACE, MASTER), (CHEST_SPACE, CHEST)):
        bone = bones.new(name)
        bone.use_deform = False
        bone.head, bone.tail, bone.roll = chest.head, chest.tail, chest.roll
        bone.parent = bones[parent]
    for limb in CHAINS:
        if limb.endswith("Arm"):
            for kind in ("IK", "Pole"):
                bones[_name(kind, limb)].parent = bones[ARM_SPACE]


def _offset_links(bones, limb, a, b, c, side):
    """Solve the two links in their hinge plane, keeping the real pivot offsets."""
    guide = bones[_name("Plane", limb)]
    socket = bones.new(_name("Socket", limb))
    socket.use_deform = False
    socket.head, socket.tail, socket.roll = a, c, guide.roll
    socket.parent = guide
    socket["rrb_lateral"] = side
    h, k = side
    axis = (c - a).normalized()
    tilt = (h+k)/(c-a).length
    normal = guide.matrix.to_3x3().col[2] * math.sqrt(max(0., 1 - tilt*tilt)) + axis * tilt
    down = (c - a - normal * (h+k)).normalized()
    start = a + normal*h
    mid = start + down * (b - start).length
    tip = mid + down * (c - b - normal*k).length
    upper, lower = (bones[_name(kind, limb)] for kind in ("Upper", "Lower"))
    upper.parent = socket
    upper.head, upper.tail = start, mid
    lower.tail = tip
    for bone in (upper, lower):
        bone.align_roll(normal)
    for part, origin in zip(CHAINS[limb], (a, mid, tip + normal*k)):
        solve = bones["RRB.Solve." + part]
        solve.translate(origin - solve.head)


def _build(actor, names, scale, floor):
    bones = actor.data.edit_bones
    controls = {}

    def make(name, point, parent=None, tail=None, shape=None, size=1, palette="THEME09"):
        bone = bones.new(name)
        bone.head = point
        bone.tail = tail if tail is not None else point + base.AXIS * scale * .32
        bone.use_deform = False
        bone.use_connect = False
        bone.parent = bones[parent] if parent else None
        if shape:
            controls[name] = (shape, size * scale, palette)
        return bone

    def copy(name, part, parent, shape=None, size=1):
        source = bones[names[part]]
        out = make(name, source.head, parent, source.tail, shape, size, 'THEME04')
        out.roll = source.roll
        return out

    for name in names.values():
        # The original rest matrices and parent links stay intact. A connected
        # root would prevent independent hip/shoulder translation in pose mode.
        bones[name].use_connect = False
    make(MASTER, floor, shape="Master", size=1.8)
    make(BODY, bones[names["LowerTorso"]].head, MASTER, shape="Body")
    make(CHEST, bones[names["UpperTorso"]].head, BODY, shape="Body", size=.93, palette='THEME04')
    make(HEAD, bones[names["Head"]].head, CHEST, shape="Head")
    for handle, part in HANDLES.items():
        copy("RRB.Follow." + part, part, handle)
    for limb, parts in CHAINS.items():
        a, b, c = (bones[names[part]].head.copy() for part in parts)
        axis, bend, side = _plane(a, b, c, limb)
        parent = CHEST if limb.endswith("Arm") else BODY
        for i, part in enumerate(parts):
            copy(_fk(part), part, parent if not i else _fk(parts[i - 1]), "FK", (.4, .34, .27)[i])
        top = make(_name("IKTop", limb), a, parent, shape="IKTop", size=.82)
        goal = make(_name("IK", limb), c, MASTER, shape="IK", size=.92)
        make(_name("Pole", limb), _pole_point(a, b, c, limb, side), MASTER, shape="Pole",
             size=.22, palette='THEME02')
        normal = bend.cross(axis).normalized()
        # The measured links stay rigid even for a perfectly straight bind
        # pose, where a numerical IK solver can fail to start bending.
        guide = make(_name("Plane", limb), a, top.name, c)
        guide.align_roll(normal)
        make(_name("Reach", limb), a, guide.name, c)
        mid = a + axis * (b - a).length
        tip = mid + axis * (c - b).length
        first = make(_name("Upper", limb), a, guide.name, mid)
        second = make(_name("Lower", limb), mid, first.name, tip)
        second.use_connect = True
        for bone in (first, second):
            bone.align_roll(normal)
        copy("RRB.Solve." + parts[0], parts[0], first.name)
        lower = copy("RRB.Solve." + parts[1], parts[1], second.name)
        lower.translate(mid - b)
        copy("RRB.Solve." + parts[2], parts[2], second.name).translate(tip - c)
        copy("RRB.Tip." + parts[2], parts[2], goal.name)
        if side:
            _offset_links(bones, limb, a, b, c, side)
    _arm_space(bones)
    return controls


def _reach_driver(actor, limb, bone, index, expr, channel="rotation_euler"):
    bone.rotation_mode = 'XYZ'
    driver = bone.driver_add(channel, index).driver
    var = driver.variables.new()
    var.name = "d"
    var.type = 'TRANSFORMS'
    target = var.targets[0]
    target.id, target.bone_target = actor, _name("Reach", limb)
    target.transform_space, target.transform_type = 'LOCAL_SPACE', 'LOC_Y'
    driver.expression = expr


def _bend_drivers(actor, limb):
    # Read distance along the aim bone in armature space (independent of
    # object scale and parenting). Simple expressions work with autoexec off.
    pose = actor.pose.bones
    upper, lower = (pose[_name(k, limb)] for k in ("Upper", "Lower"))
    a, b = upper.bone.length, lower.bone.length
    socket = pose.get(_name("Socket", limb))
    squared, distance, full = "d*d", "max(d,1e-9)", a+b
    if socket:
        h, k = socket.bone["rrb_lateral"]
        lateral = h+k
        full = math.hypot(a+b, lateral)
        folded = max(1e-9, math.hypot(a-b, lateral))
        squared = f"max({(a-b)**2},d*d-{lateral*lateral})"
        distance = f"sqrt(max(1e-18,{squared}))"
        # Incline the entire hinge plane, never the lower link on its own.
        tilt = math.asin(max(-1., min(1., lateral / socket.bone.length)))
        expr = f"{tilt}-asin(max(-1,min(1,{lateral}/min({full},max(d,{folded})))))"
        _reach_driver(actor, limb, socket, 0, expr)
        # Preserve the old wrist reach at full extension with a bounded socket
        # shift instead of letting the elbow buckle sideways past straight.
        reach = math.hypot(a, h) + math.hypot(b, k)
        _reach_driver(actor, limb, socket, 1, f"max(0,min(d,{reach})-{full})", "location")
    for p, expr in ((upper, f"-acos(min(1,max(-1,({squared}+({a*a-b*b}))/({2*a}*{distance}))))"),
                    (lower, f"acos(min(1,max(-1,({squared}-{a*a+b*b})/{2*a*b})))")):
        _reach_driver(actor, limb, p, 2, f"0 if d>={.999999*full} else " + expr)


def _follow(actor, owner, target, kind="COPY_TRANSFORMS"):
    constraint = actor.pose.bones[owner].constraints.new(kind)
    constraint.target, constraint.subtarget = actor, target
    constraint.owner_space = constraint.target_space = 'POSE'
    return constraint


def _wire_spaces(actor):
    switch = _follow(actor, ARM_SPACE, CHEST_SPACE)
    switch.name = FOLLOW
    switch.influence = 0


def _wire(actor, names, controls, widgets):
    base._display(actor, controls, widgets, articulated=True)
    pose = actor.pose.bones

    _wire_spaces(actor)
    for part in CORE:
        _follow(actor, names[part], "RRB.Follow." + part)
    for limb, parts in CHAINS.items():
        guide, goal = _name("Plane", limb), _name("IK", limb)
        _follow(actor, guide, goal, "DAMPED_TRACK").track_axis = 'TRACK_Y'
        pole = _follow(actor, guide, _name("Pole", limb), "LOCKED_TRACK")
        pole.track_axis, pole.lock_axis = 'TRACK_X', 'LOCK_Y'
        _follow(actor, _name("Reach", limb), goal, "COPY_LOCATION")
        _bend_drivers(actor, limb)
        # The wrist/ankle follows the reached endpoint. Its rotation is
        # independent, so rotating a hand never swings the elbow.
        _follow(actor, "RRB.Solve." + parts[2], "RRB.Tip." + parts[2], "COPY_ROTATION")
        for i, part in enumerate(parts):
            fk = pose[_fk(part)]
            if i:
                fk.lock_location = (True,) * 3
            _follow(actor, names[part], fk.name)
            alt = _follow(actor, names[part], "RRB.Solve." + part)
            alt.name = IK_NAME
            if not i:
                switch = alt
                switch.influence = 0
            else:
                base._drive(alt, "influence", switch)
            base._drive(base._pose_visibility(fk), "hide", switch)
        for kind in ("IK", "IKTop", "Pole"):
            base._drive(base._pose_visibility(pose[_name(kind, limb)]), "hide", switch, inverse=True)
    actor.show_in_front = True
    actor.data.show_names = False
    actor.data.show_bone_custom_shapes = True


def _switch(actor, limb):
    if actor and actor.get(TAG15) and limb in CHAINS:
        try:
            return actor.pose.bones[actor[TAG15][CHAINS[limb][0]]].constraints[IK_NAME]
        except KeyError:
            pass
    raise ValueError(tr("Не найдены контроллеры R15. Проверьте имена костей."))


def _set_rotation(p, local):
    q = local.to_quaternion()
    if p.rotation_mode == 'QUATERNION':
        if q.dot(p.rotation_quaternion) < 0:
            q.negate()
        p.rotation_quaternion = q
    elif p.rotation_mode == 'AXIS_ANGLE':
        p.rotation_axis_angle = (q.angle, *q.axis)
    else:
        p.rotation_euler = q.to_euler(p.rotation_mode, p.rotation_euler)


def _match(actor, names, limb, switch, use_ik, keyed):
    """Match joint positions and preserve FK twist independently of the pole."""
    pose, parts = actor.pose.bones, CHAINS[limb]
    update = bpy.context.view_layer.update
    update()
    current = [pose[names[part]].matrix.copy() for part in parts]
    saved, changed = {}, []
    previous = switch.influence

    def move(p, matrix, position=True, rotation=True):
        local = _local(p, matrix)
        rot = base._rotation_channel(p)
        saved[p.name] = {prop: tuple(getattr(p, prop)) for prop in ("location", rot)}
        if position:
            p.location = local.translation
            changed.append((p, "location"))
        if rotation:
            _set_rotation(p, local)
            changed.append((p, rot))

    try:
        if use_ik:
            top, goal, pole = (pose[_name(k, limb)] for k in ("IKTop", "IK", "Pole"))
            a, b, c = (m.translation for m in current)
            socket = pose.get(_name("Socket", limb))
            guide = pose[_name("Plane", limb)]
            match = all(_close(pose["RRB.Solve." + part].matrix, m) for part, m in zip(parts, current))
            if match:
                for p in (top, goal, pole):
                    move(p, p.matrix.copy(), rotation=p == goal)
                if socket and keyed:
                    move(guide, guide.matrix.copy(), rotation=False)
            else:
                move(top, current[0], rotation=False)
                move(goal, current[2] @ pose[names[parts[2]]].bone.matrix_local.inverted()
                     @ goal.bone.matrix_local)
                side = socket.bone["rrb_lateral"] if socket else None
                origin = a
                if socket:
                    lo, hi, _, _ = _hinge_geometry((b-a).length, (c-b).length, side)
                    # FK may intentionally bend across the hinge, beyond its
                    # physical reach. Align the virtual socket to that forearm,
                    # then match the real shoulder inside the upper link.
                    if not lo * .999999 <= (c-a).length_squared <= hi * 1.000001:
                        delta = current[1] @ pose[names[parts[1]]].bone.matrix_local.inverted()
                        origin = delta @ top.bone.head_local
                    update()
                    move(guide, Matrix.Translation(origin), rotation=False)
                point = _pole_point(origin, b, c, limb, side)
                move(pole, Matrix.Translation(point), rotation=False)
                update()
            for part, matrix in zip(parts[:2], current):
                move(pose["RRB.Solve." + part], matrix, position=bool(socket and part == parts[0]))
        else:
            for i, (part, matrix) in enumerate(zip(parts, current)):
                move(pose[_fk(part)], matrix, position=not i)
                update()
        switch.influence = float(use_ik)
        update()
        for part, matrix in zip(parts, current):
            if not _close(pose[names[part]].matrix, matrix, .001 * max(1, actor["rrb_stud_scale"])):
                raise ValueError(tr("Не удалось сохранить позу при переключении IK/FK.") + " " + part)
    except Exception:
        switch.influence = previous
        for name, state in saved.items():
            for channel, value in state.items():
                setattr(pose[name], channel, value)
        update()
        raise
    if keyed:
        base._key_switch(actor, switch, previous, changed, saved)


def switch_mode(actor, limb, use_ik):
    switch = _switch(actor, limb)
    if (switch.influence >= .5) != use_ik:
        scene, anim = bpy.context.scene, actor.animation_data
        keyed = scene.tool_settings.use_keyframe_insert_auto or bool(anim and anim.action)
        if keyed and (scene.frame_subframe or (anim and (anim.use_tweak_mode or anim.nla_tracks))):
            raise ValueError(tr("Для смены IK/FK выберите целый кадр вне NLA."))
        _match(actor, actor[TAG15], limb, switch, use_ik, keyed)
    if actor != bpy.context.active_object:
        base._activate(actor)
    base.select_control(actor, _name("IK", limb) if use_ik else _fk(CHAINS[limb][0]))


def switch_follow(actor, follow):
    """Switch both IK hands and their poles without editing any of their keys."""
    if not actor or not actor.get(TAG15) or ARM_SPACE not in actor.pose.bones:
        raise ValueError(tr("Не найдены контроллеры R15. Проверьте имена костей."))
    pose = actor.pose.bones
    space = pose[ARM_SPACE]
    switch = space.constraints[FOLLOW]
    scene, anim = bpy.context.scene, actor.animation_data
    update = bpy.context.view_layer.update
    update()
    previous = switch.influence
    if (previous >= .5) == follow:
        return
    keyed = scene.tool_settings.use_keyframe_insert_auto or bool(anim and anim.action)
    if keyed and (scene.frame_subframe or (anim and (anim.use_tweak_mode or anim.nla_tracks))):
        raise ValueError(tr("Для смены привязки рук выберите целый кадр вне NLA."))
    # Only write the inactive parent. Both parents share the same rest frame.
    target = pose[CHEST_SPACE] if follow else space
    current = space.matrix.copy()
    local = _local(target, current)
    channels = ("location", base._rotation_channel(target))
    saved = {target.name: {prop: tuple(getattr(target, prop)) for prop in channels}}
    target.location = local.translation
    _set_rotation(target, local)
    switch.influence = float(follow)
    update()
    if not _close(space.matrix, current, .0001 * max(1., actor["rrb_stud_scale"])):
        switch.influence = previous
        for prop, value in saved[target.name].items():
            setattr(target, prop, value)
        update()
        raise ValueError(tr("Не удалось сохранить положение кистей."))
    if keyed:
        base._key_switch(actor, switch, previous, [(target, prop) for prop in channels], saved)
        paths = {target.path_from_id(prop) for prop in channels}
        for curve in base._curves(actor):
            if curve.data_path in paths:
                for key in curve.keyframe_points:
                    key.interpolation = 'CONSTANT'
                curve.update()


def generate(actor):
    names, scale, floor = _check(actor)
    ctx = bpy.context
    selected, active, mode = list(ctx.selected_objects), ctx.active_object, ctx.mode
    data = actor.data
    display = (actor.show_in_front, data.show_names, data.show_bone_custom_shapes,
               {p.name: base._pose_visibility(p).hide for p in actor.pose.bones})
    connected = {b.name: b.use_connect for b in data.bones}
    widgets = {}
    base._activate(actor)
    try:
        bpy.ops.object.mode_set(mode='EDIT')
        controls = _build(actor, names, scale, floor)
        bpy.ops.object.mode_set(mode='OBJECT')
        for kind, loops in base._shapes().items():
            widgets[kind] = base._widget(kind, loops)
        _wire(actor, names, controls, widgets)
        ctx.view_layer.update()
        for limb, parts in CHAINS.items():
            switch = actor.pose.bones[names[parts[0]]].constraints[IK_NAME]
            _match(actor, names, limb, switch, True, False)
        for name in names.values():
            if not _close(actor.pose.bones[name].matrix, data.bones[name].matrix_local, .001 * max(1, scale)):
                raise ValueError(tr("Изменилась исходная поза ({}) — создание отменено.", name))
        base.select_control(actor, BODY)
        actor[TAG15] = names
    except Exception:
        base._rollback(actor, names, widgets, display, connected)
        actor.select_set(False)
        for obj in selected:
            obj.select_set(True)
        ctx.view_layer.objects.active = active
        if mode == 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        raise
    return actor


class RRB_OT_GenerateR15(bpy.types.Operator):
    bl_idname = "rrb.generate_r15"
    bl_label = "Создать контроллеры R15"
    bl_description = "Создать контроллеры корпуса, кистей, стоп, локтей и коленей"
    bl_options = {'REGISTER', 'UNDO'}
    actor: bpy.props.StringProperty(options={'HIDDEN'})

    def execute(self, context):
        try:
            generate(context.scene.objects.get(self.actor) if self.actor else context.active_object)
        except (ValueError, RuntimeError, KeyError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class RRB_OT_SwitchR15(bpy.types.Operator):
    bl_idname = "rrb.switch_r15"
    bl_label = "Переключить IK/FK"
    bl_description = "Выбрать контроллер. При смене режима в анимации добавляются ключи"
    bl_options = {'UNDO'}
    actor: bpy.props.StringProperty()
    limb: bpy.props.StringProperty()
    use_ik: bpy.props.BoolProperty()

    def execute(self, context):
        try:
            switch_mode(context.scene.objects.get(self.actor), self.limb, self.use_ik)
        except (ValueError, RuntimeError, KeyError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class RRB_OT_ArmFollowR15(bpy.types.Operator):
    bl_idname = "rrb.arm_follow_r15"
    bl_label = "Привязка рук IK"
    bl_description = "Оставить кисти и полюса IK на месте или двигать их с торсом. При смене в анимации ставится ключ"
    bl_options = {'UNDO'}
    actor: bpy.props.StringProperty()
    follow: bpy.props.BoolProperty()

    def execute(self, context):
        try:
            switch_follow(context.scene.objects.get(self.actor), self.follow)
        except (ValueError, RuntimeError, KeyError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


CLASSES = (RRB_OT_GenerateR15, RRB_OT_SwitchR15, RRB_OT_ArmFollowR15)


def draw(layout, actor):
    box = layout.box()
    box.label(text="Automatic Control Rig  ·  R15", translate=False)
    if not actor.get(TAG15):
        box.operator("rrb.generate_r15", text=tr("Создать контроллеры R15"), translate=False).actor = actor.name
        return
    labels = (tr("Левая рука"), tr("Правая рука"), tr("Левая нога"), tr("Правая нога"))
    for limb, label in zip(CHAINS, labels):
        try:
            active = _switch(actor, limb).influence >= .5
        except ValueError as exc:
            box.label(text=str(exc), translate=False)
            return
        row = box.row(align=True)
        row.label(text=label, translate=False)
        for use_ik in (False, True):
            op = row.operator("rrb.switch_r15", text="IK" if use_ik else "FK",
                              translate=False, depress=active == use_ik)
            op.actor, op.limb, op.use_ik = actor.name, limb, use_ik
    space = actor.pose.bones.get(ARM_SPACE)
    if space and FOLLOW in space.constraints:
        following = space.constraints[FOLLOW].influence >= .5
        row = box.row(align=True)
        row.label(text=tr("Кисти IK"), translate=False)
        for state, title in ((False, tr("На месте")), (True, tr("За торсом"))):
            op = row.operator(RRB_OT_ArmFollowR15.bl_idname, text=title,
                              translate=False, depress=following == state)
            op.actor, op.follow = actor.name, state
    poles = actor.data.collections_all.get(base.POLES)
    if poles:
        box.prop(poles, "is_visible", text=tr("Показать полюса IK"), translate=False)
    box.label(text=tr("Кисти и стопы · G двигать, R вращать"), translate=False)
    box.label(text=tr("Ромб · направление локтя или колена"), translate=False)
    if actor.animation_data and actor.animation_data.action:
        box.label(text=tr("Смена IK/FK ставит ключи"), translate=False)
