"""Native Blender controls for a clean R6 or R15. Only the original joints export."""
import math

import bpy
from mathutils import Matrix, Vector

from .cinematic_props import _curves
from .matrix_codec import roblox_to_blender_matrix
from .rig_import import decode_metadata
from .ui_language import tr


TAG = "rrb_controls_r6"
TAG15 = "rrb_controls_r15"
ROOT = "HumanoidRootPart"
LIMBS = ("Left Arm", "Right Arm", "Left Leg", "Right Leg")
PARTS = (ROOT, "Torso", "Head", *LIMBS)
MASTER, BODY, HEAD = "RRB.Master", "RRB.Body", "RRB.Head"
GROUP = "RRB Controls"
POLES = "RRB Poles"
PAIRS = "RRB Pair Rotation"
INTERNAL = "RRB Mechanism"
TORSO_SPACE = "RRB.TorsoSpace"
ARM_SPACE = "RRB.ArmSpace"
CHEST_SPACE = "RRB.ChestSpace"
FOLLOW = "RRB • Follow Torso"
LIMB_CONTROLS = ("FK", "IKTop", "IK", "Pole")
IK_NAME = "RRB • IK"
AXIS = Vector((0, 1, 0))


def _name(kind, limb):
    return f"RRB.{kind}.{limb.split()[1]}.{limb[0]}"


def generated(actor):
    return actor.get(TAG) or actor.get(TAG15)


def output_bone(actor, name):
    """Attachments follow the exported part across IK/FK switches."""
    if actor.get(TAG15):
        from .control_rig_r15 import output_bone as output_r15
        return output_r15(actor, name)
    names = actor.get(TAG)
    if not names:
        return name
    if name in {MASTER, BODY, HEAD}:
        return names[{MASTER: ROOT, BODY: "Torso", HEAD: "Head"}[name]]
    for limb in LIMBS:
        if name in {_name(kind, limb) for kind in ("IKTop", "IK", "FK")}:
            return names[limb]
    return name


def _close(a, b, eps=0.0001):
    return all(abs(x - y) <= eps for ra, rb in zip(a, b) for x, y in zip(ra, rb))


def _check(actor):
    if not actor or actor.type != "ARMATURE" or not actor.get("rrb_rig_id"):
        raise ValueError(tr("Выберите импортированный R6."))
    if actor.get(TAG):
        raise ValueError(tr("У этого R6 уже есть контроллеры."))
    data = actor.data
    if (actor.library or data.library or data.users != 1 or actor.override_library
            or not actor.visible_get() or actor.hide_select or data.pose_position != 'POSE'
            or bpy.context.mode not in {'OBJECT', 'POSE'}):
        raise ValueError(tr("Нужен локальный R6 в Object Mode или Pose Mode."))
    meta = decode_metadata(actor)
    ids = meta["bone_name_by_part"]
    parts = {p["name"]: p for p in meta["parts"] if p["id"] in ids}
    if (set(parts) != set(PARTS) or len(ids) != len(PARTS) or len(data.bones) != len(PARTS)
            or parts[ROOT]["id"] != meta["root_part_id"]
            or any(g in data.collections_all for g in (GROUP, POLES, PAIRS, INTERNAL))):
        raise ValueError(tr("Подходит только стандартный R6 из семи костей."))
    names = {part: ids[p["id"]] for part, p in parts.items()}
    for part, name in names.items():
        bone = data.bones.get(name)
        parent = None if part == ROOT else names[ROOT if part == "Torso" else "Torso"]
        if (not bone or (bone.parent.name if bone.parent else None) != parent
                or bone.get("rrb_part_id") != parts[part]["id"] or bone.get("rrb_is_bone")
                or name.startswith("RRB.")):
            raise ValueError(tr("Подходит только стандартный R6 из семи костей."))
    for owner in (actor, data):
        anim = owner.animation_data
        if anim and (anim.action or anim.drivers or anim.nla_tracks):
            raise ValueError(tr("Создавайте контроллеры до анимации. Импортируйте чистый R6."))
    if any(p.constraints or p.custom_shape or not _close(p.matrix_basis, Matrix.Identity(4))
           for p in actor.pose.bones):
        raise ValueError(tr("Сначала выберите R6 без позы и привязок."))
    scale = float(actor["rrb_stud_scale"])
    def frame(part):
        return Matrix(roblox_to_blender_matrix(parts[part]["cframe"], scale))
    local = frame(ROOT).inverted()
    # R6 shoulder and hip joints lie on the edge of the part. Put IK handles
    # at the face centres, keeping the original Motor6D pivot for FK/export.
    ends = {}
    for limb in LIMBS:
        part = local @ frame(limb)
        half = Vector((0, 0, .5 * scale * parts[limb]["size"][1]))
        ends[limb] = part @ half, part @ -half
    # Previously imported rigs can have a Torso head snapped to the end of
    # HumanoidRootPart. Place the handle on the actual Roblox pivot instead.
    root_motor = next(m for m in meta["motors"] if m["part1_id"] == parts["Torso"]["id"])
    pivot = local @ frame("Torso") @ Matrix(roblox_to_blender_matrix(root_motor["c1"], scale))
    torso = local @ frame("Torso")
    return names, ends, scale, pivot.translation, torso


def _shapes():
    def ring(z, radius=1):
        return [(radius * math.cos(i * math.tau / 32), radius * math.sin(i * math.tau / 32), z)
                for i in range(32)]
    def box(x, y, z):
        return [(x, y, z), (-x, y, z), (-x, -y, z), (x, -y, z)]
    around = ring(0)
    return {
        "Master": [around, [(-.17, .98, 0), (0, 1.22, 0), (.17, .98, 0)]],
        "Body": [box(1.15, .67, 0)],
        "Head": [ring(.62, 1.25), [(-.18, 1.24, .62), (0, 1.55, .62), (.18, 1.24, .62)]],
        "FK": [around, [(x, 0, y) for x, y, _ in around]],
        "IKTop": [box(.46, .57, -.07), [(-.14, .57, -.07), (0, .74, -.07), (.14, .57, -.07)]],
        "IK": [box(.47, .61, 0), box(.47, .61, .15),
               [(-.14, .61, .08), (0, .81, .08), (.14, .61, .08)]] +
              [[a, b] for a, b in zip(box(.47, .61, 0), box(.47, .61, .15))],
        "Pole": [[(1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0)],
                 [(1, 0, 0), (0, 0, 1), (-1, 0, 0), (0, 0, -1)]],
    }


def _widget(kind, loops):
    # Referenced only by pose bones. No renderable objects, scene links or export payload.
    vertices, edges = [], []
    for loop in loops:
        first = len(vertices)
        vertices.extend(loop)
        edges.extend((i - 1, i) for i in range(first + 1, len(vertices)))
        if len(loop) > 2:
            edges.append((len(vertices) - 1, first))
    mesh = bpy.data.meshes.new("RRB Shape " + kind)
    mesh.from_pydata(vertices, edges, [])
    mesh.update()
    return bpy.data.objects.new(mesh.name, mesh)


def _arm_space(bones, torso, pole):
    chest = bones[torso]
    for name, parent in ((ARM_SPACE, MASTER), (CHEST_SPACE, torso)):
        bone = bones.new(name)
        bone.use_deform = False
        bone.head, bone.tail, bone.roll = chest.head, chest.tail, chest.roll
        bone.parent = bones[parent]
    for limb in LIMBS:
        if limb.endswith("Arm"):
            for kind in ("IK", pole):
                bones[_name(kind, limb)].parent = bones[ARM_SPACE]
        if pole == "PoleSpace":
            # R6 has two targets and a separate axial twist. Keep rotations
            # of the whole pair in the bend frame, independently of twist.
            guide = bones[_name(pole, limb)]
            pair = bones.new(_name("Pair", limb))
            pair.use_deform = False
            pair.head = (guide.head + guide.tail) * .5
            pair.tail = pair.head + AXIS * guide.length * .1
            pair.parent = guide.parent
            guide.parent = pair


def _wire_spaces(actor):
    switch = actor.pose.bones[ARM_SPACE].constraints.new("COPY_TRANSFORMS")
    switch.target, switch.subtarget = actor, CHEST_SPACE
    switch.owner_space = switch.target_space = 'POSE'
    switch.name = FOLLOW
    switch.influence = 0
    pose = actor.pose.bones
    if _name("Pair", LIMBS[0]) not in pose:
        return
    group = actor.data.collections.new(PAIRS, parent=actor.data.collections_all[GROUP])
    for limb in LIMBS:
        pair = pose[_name("Pair", limb)]
        group.assign(pair.bone)
        for other in list(pair.bone.collections):
            if other != group:
                other.unassign(pair.bone)
        pair.lock_location = pair.lock_scale = (True,) * 3
        pair.custom_shape = pose[_name("FK", limb)].custom_shape
        pair.use_custom_shape_bone_size = False
        pair.custom_shape_scale_xyz = (.00001,) * 3
        _pose_visibility(pair).hide = True
        # A third selected bone must not shift Blender's median pivot.
        for kind, weight in (("IKTop", 1.), ("IK", .5)):
            pos = pair.constraints.new('COPY_LOCATION')
            pos.target, pos.subtarget = actor, _name(kind, limb)
            pos.owner_space = pos.target_space = 'POSE'
            pos.influence = weight


def sync_pairs(actor, *, clear=False):
    """Include the bend frame in native transforms and keys only for a pair."""
    if (not actor or actor.type != 'ARMATURE' or not actor.get(TAG) or actor.library
            or actor.data.library or actor.override_library or actor.mode == 'EDIT'):
        return
    group = actor.data.collections_all.get(PAIRS)
    if not group:
        return
    enabled = not clear and actor.mode == 'POSE' and getattr(group, "is_visible_effectively", group.is_visible)
    pose = actor.pose.bones
    for limb in LIMBS:
        pair = pose.get(_name("Pair", limb))
        if pair is None:
            continue
        top, bottom = (pose.get(_name(kind, limb)) for kind in ("IKTop", "IK"))
        if not top or not bottom:
            continue
        selected = enabled and all(_selection(p).select and not _pose_visibility(p).hide for p in (top, bottom))
        visibility, selection = _pose_visibility(pair), _selection(pair)
        hidden = not selected
        if visibility.hide != hidden or selection.select != selected:
            if visibility.hide != hidden:
                visibility.hide = hidden
            if selection.select != selected:
                selection.select = selected
            bottom.lock_rotation[2] = selected


def sync_active_pairs():
    screen = getattr(bpy.context, "screen", None)
    if screen and not screen.is_animation_playing:
        sync_pairs(getattr(bpy.context, "active_object", None))


def _build_bones(actor, names, ends, scale, body_pivot, torso):
    bones = actor.data.edit_bones
    controls = {}

    def make(name, start, parent=None, end=None, shape=None, size=1, color='THEME09'):
        b = bones.new(name)
        b.head = start
        b.tail = end if end is not None else start + AXIS * scale * .35
        b.use_deform = False
        b.use_connect = False
        b.parent = bones[parent] if parent else None
        if shape:
            controls[name] = (shape, size * scale, color)
        return b

    def link(kind, part, parent):
        source = bones[names[part]]
        b = make(f"RRB.{kind}.{part}", source.head, parent, source.tail)
        b.roll = source.roll

    floor = (ends["Left Leg"][1] + ends["Right Leg"][1]) * .5
    make(MASTER, floor, shape="Master", size=1.85)
    # Connected pose bones cannot translate independently of their parent.
    # Keep the parent, original rest matrix and skinning on old imports.
    bones[names["Torso"]].use_connect = False
    make(BODY, body_pivot, MASTER, shape="Body")
    centre = torso.translation
    frame = make(TORSO_SPACE, centre, BODY, centre + torso.to_3x3().col[1] * scale)
    frame.align_roll(torso.to_3x3().col[2])
    make(HEAD, bones[names["Head"]].head, BODY, shape="Head")
    for part, parent in zip(PARTS, (MASTER, BODY, HEAD)):
        link("Follow", part, parent)
    for limb in LIMBS:
        start, end = ends[limb]
        axis = end - start
        # Knees clear the torso in front. Elbows move outwards on their own
        # side, including when a hand is raised close to the chest.
        leg = limb.endswith("Leg")
        bend = AXIS if leg else Vector((-1 if limb.startswith("Left") else 1, -.25, 0))
        normal = bend.cross(axis)
        if normal.length < scale * .001:
            raise ValueError(tr("Не удалось определить направление конечности R6."))
        # The leg block follows the lower link. A shorter upper link lets it
        # fold forward under compression and straighten when the hip is lifted.
        # Scale both lengths and the initial pole bend with the imported limb.
        offset = axis.cross(normal).normalized() * axis.length
        split, bend_ratio = (.37, .0063) if leg else (.5, .01)
        middle = start + axis * split + offset * bend_ratio
        fk = _name("FK", limb)
        make(fk, bones[names[limb]].head, BODY, shape="FK", size=.46, color='THEME04')
        top = make(_name("IKTop", limb), start, TORSO_SPACE, start + torso.to_3x3().col[1] * scale * .35, shape="IKTop")
        top.align_roll(torso.to_3x3().col[2])
        make(_name("IK", limb), end, MASTER, shape="IK", color='THEME03')
        guide = make(_name("PoleSpace", limb), start, MASTER, end)
        make(_name("Pole", limb), (start + end) * .5 + offset, guide.name,
             shape="Pole", size=.24, color='THEME02')
        upper = make(_name("Upper", limb), start, top.name, middle)
        upper.use_inherit_rotation = False
        lower = make(_name("Lower", limb), middle, upper.name, end)
        lower.use_connect = True
        upper.align_roll(normal.normalized())
        lower.align_roll(normal.normalized())
        link("Follow", limb, fk)
        # Keep the hand/foot planted and let the bent chain move the top of
        # the rigid block out of the torso instead of cancelling the bend.
        if not leg:
            make(_name("Swing", limb), end, upper.name)
        tip = make(_name("Tip", limb), end, lower.name)
        # Twist is applied last, around the line joining both face centres.
        # Neither endpoint nor the pole can move as a result of a twist.
        up = -axis.normalized()
        forward = (AXIS - up * AXIS.dot(up)).normalized()
        foot = make(_name("RotateEnd", limb), end, tip.name, end + forward * scale * .35)
        foot.align_roll(up)
        link("Solve", limb, foot.name)
    _arm_space(bones, BODY, "PoleSpace")
    return controls


def _pose_visibility(p):
    # Recent Blender versions store pose visibility on the pose channel.
    # Bone.hide alone then affects Edit Mode only.
    return p if hasattr(p, "hide") else p.bone


def _selection(p):
    return p if hasattr(p, "select") else p.bone


def _drive(p, prop, switch, inverse=False):
    curve = p.driver_add(prop)
    curve.driver.type = 'AVERAGE'
    var = curve.driver.variables.new()
    var.type = 'SINGLE_PROP'
    var.targets[0].id = switch.id_data
    var.targets[0].data_path = switch.path_from_id("influence")
    if inverse:
        modifier = curve.modifiers.new('GENERATOR')
        modifier.coefficients = (1, -1)


def _visibility(actor, limb, switch):
    # Native single-property drivers survive timeline scrubbing, undo and
    # playback without the add-on. The inverse mapping uses a linear modifier.
    for kind in LIMB_CONTROLS:
        b = _pose_visibility(actor.pose.bones[_name(kind, limb)])
        _drive(b, "hide", switch, inverse=kind != "FK")


def _display(actor, controls, widgets, *, articulated=False):
    group = actor.data.collections.new(GROUP)
    poles = actor.data.collections.new(POLES, parent=group)
    poles.is_visible = articulated
    internal = actor.data.collections.new(INTERNAL)
    internal.is_visible = False
    pose = actor.pose.bones
    for name, (kind, size, color) in controls.items():
        p = pose[name]
        collection = poles if kind == "Pole" else group
        collection.assign(p.bone)
        for other in list(p.bone.collections):
            if other != collection:
                other.unassign(p.bone)
        p.custom_shape = widgets[kind]
        p.use_custom_shape_bone_size = False
        p.custom_shape_scale_xyz = (size,) * 3
        p.bone.color.palette = color
        p.lock_scale = (True,) * 3
        if kind in {"IK", "IKTop"}:
            p.bone.color.palette = 'CUSTOM'
            colors = p.bone.color.custom
            colors.normal = (.20, .94, .47) if kind == "IK" else (.20, .82, 1.0)
            colors.select = (1.0, .68, .15)
            colors.active = (1.0, .93, .32)
            if hasattr(p, "custom_shape_wire_width"):
                p.custom_shape_wire_width = 1.7
        if kind == "IK" and not articulated:
            p.rotation_mode = 'XYZ'
            p.lock_rotation = (True, True, False)
        if kind in {"IKTop", "Pole"}:
            p.lock_rotation = (True,) * 3
            p.lock_rotation_w = True
            p.lock_rotations_4d = True
    for p in pose:
        if p.name not in controls:
            internal.assign(p.bone)
        _pose_visibility(p).hide = p.name not in controls


def _wire(actor, names, controls, widgets):
    _display(actor, controls, widgets)
    _wire_spaces(actor)
    pose = actor.pose.bones

    def follow(part, kind):
        c = pose[names[part]].constraints.new("COPY_TRANSFORMS")
        c.name = "RRB • " + kind
        c.target = actor
        c.subtarget = f"RRB.{kind}.{part}"
        c.owner_space = c.target_space = 'POSE'
        return c

    for part in PARTS:
        follow(part, "Follow")
    for limb in LIMBS:
        # Keep the pole in the frame defined by the two target positions.
        # Translating both targets must not change roll. Neither target's
        # rotation may affect the pole, even when a key bypasses the UI locks.
        guide = pose[_name("PoleSpace", limb)]
        origin = guide.constraints.new("COPY_LOCATION")
        origin.target = actor
        origin.subtarget = _name("IKTop", limb)
        origin.owner_space = origin.target_space = 'POSE'
        aim = guide.constraints.new("DAMPED_TRACK")
        aim.target = actor
        aim.subtarget = _name("IK", limb)
        aim.track_axis = 'TRACK_Y'
        aim.owner_space = aim.target_space = 'POSE'
        lower = pose[_name("Lower", limb)]
        lower.ik_stretch = pose[_name("Upper", limb)].ik_stretch = 0
        ik = lower.constraints.new("IK")
        ik.target = ik.pole_target = actor
        ik.subtarget = _name("IK", limb)
        ik.pole_subtarget = _name("Pole", limb)
        ik.chain_count = 2
        ik.use_stretch = False
        ik.use_rotation = False
        if limb.endswith("Arm"):
            swing = pose[_name("Tip", limb)].constraints.new("COPY_ROTATION")
            swing.target = actor
            swing.subtarget = _name("Swing", limb)
            swing.owner_space = swing.target_space = 'POSE'
            swing.influence = .44
        # Only the lower handle adds twist. With both selected, Blender
        # already rotates the two locations about the chosen pivot.
        solved = pose[_name("RotateEnd", limb)]
        rotate = solved.constraints.new("COPY_ROTATION")
        rotate.target = actor
        rotate.subtarget = _name("IK", limb)
        rotate.owner_space = rotate.target_space = 'LOCAL'
        rotate.use_x = rotate.use_y = False
        rotate.euler_order = 'XYZ'
        c = follow(limb, "Solve")
        c.name = IK_NAME
        c.influence = float(limb.endswith("Leg"))
        _visibility(actor, limb, c)
    actor.show_in_front = True
    actor.data.show_names = False
    actor.data.show_bone_custom_shapes = True

def _activate(actor):
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    actor.select_set(True)
    bpy.context.view_layer.objects.active = actor


def select_control(actor, name):
    if bpy.context.mode != 'POSE':
        bpy.ops.object.mode_set(mode='POSE')
    group = actor.data.collections_all.get(GROUP)
    if group:
        group.is_visible = True
    bpy.ops.pose.select_all(action='DESELECT')
    p = actor.pose.bones[name]
    actor.data.bones.active = p.bone
    _selection(p).select = True
    sync_pairs(actor)


def _rollback(actor, names, widgets, display, connected):
    data = actor.data
    if actor.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    # Both generators reject pre-existing animation and drivers before building.
    for owner in (actor, data):
        if owner.animation_data:
            for curve in list(owner.animation_data.drivers):
                owner.animation_data.drivers.remove(curve)
    for name in names.values():
        p = actor.pose.bones[name]
        for c in list(p.constraints):
            p.constraints.remove(c)
    groups = (POLES, GROUP, INTERNAL)
    if "Torso" in names:
        groups = (PAIRS, *groups)
    for group in groups:
        if group in data.collections_all:
            data.collections.remove(data.collections_all[group])
    bpy.ops.object.mode_set(mode='EDIT')
    for b in list(data.edit_bones):
        if b.name.startswith("RRB."):
            data.edit_bones.remove(b)
    if isinstance(connected, dict):
        for name, value in connected.items():
            data.edit_bones[name].use_connect = value
    else:
        data.edit_bones[names["Torso"]].use_connect = connected
    bpy.ops.object.mode_set(mode='OBJECT')
    actor.show_in_front, data.show_names, data.show_bone_custom_shapes, hidden = display
    for name, value in hidden.items():
        _pose_visibility(actor.pose.bones[name]).hide = value
    for obj in widgets.values():
        if not obj.users:
            mesh = obj.data
            bpy.data.objects.remove(obj)
            if not mesh.users:
                bpy.data.meshes.remove(mesh)


def generate(actor):
    """Build in armature space. Never edit part metadata, rest joints or source meshes."""
    names, ends, scale, body_pivot, torso = _check(actor)
    ctx = bpy.context
    selected, active, mode = list(ctx.selected_objects), ctx.active_object, ctx.mode
    data = actor.data
    display = (actor.show_in_front, data.show_names, data.show_bone_custom_shapes,
               {p.name: _pose_visibility(p).hide for p in actor.pose.bones})
    connected = data.bones[names["Torso"]].use_connect
    widgets = {}
    _activate(actor)
    try:
        bpy.ops.object.mode_set(mode='EDIT')
        controls = _build_bones(actor, names, ends, scale, body_pivot, torso)
        bpy.ops.object.mode_set(mode='OBJECT')
        for kind, loops in _shapes().items():
            widgets[kind] = _widget(kind, loops)
        _wire(actor, names, controls, widgets)
        ctx.view_layer.update()
        for part, name in names.items():
            rest = data.bones[name].matrix_local
            for p in (name, f"RRB.Solve.{part}") if part in LIMBS else (name,):
                if not _close(actor.pose.bones[p].matrix, rest, .0005 * max(1, scale)):
                    raise ValueError(tr("Изменилась исходная поза ({}) — создание отменено.", p))
        select_control(actor, BODY)
        actor[TAG] = names
    except Exception:
        _rollback(actor, names, widgets, display, connected)
        actor.select_set(False)
        for obj in selected:
            obj.select_set(True)
        ctx.view_layer.objects.active = active
        if mode == 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        raise
    return actor


def _switch_constraint(actor, limb):
    if limb not in LIMBS or not actor or not actor.get(TAG):
        raise ValueError(tr("Выберите R6 с контроллерами."))
    try:
        return actor.pose.bones[actor[TAG][limb]].constraints[IK_NAME]
    except KeyError:
        raise ValueError(tr("Не найдены контроллеры R6. Проверьте имена костей.")) from None


def _local(p, pose):
    return p.id_data.convert_space(pose_bone=p, matrix=pose, from_space='POSE', to_space='LOCAL')


def _rotation_channel(p):
    return {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(
        p.rotation_mode, "rotation_euler")


def _ik_controls(bones, limb):
    # Preserve switching on control rigs saved by older prototypes.
    return ("IKTop" if _name("IKTop", limb) in bones else "Upper", "IK", "Pole")


def _snap(actor, limb, use_ik, current):
    """Reconstruct the active output transform in the other control space."""
    bones = actor.pose.bones
    joint = bones[actor[TAG][limb]]
    delta = current @ joint.bone.matrix_local.inverted()
    if not use_ik:
        fk = bones[_name("FK", limb)]
        local = _local(fk, delta @ fk.bone.matrix_local)
        q = local.to_quaternion()
        if fk.rotation_mode == 'QUATERNION':
            if q.dot(fk.rotation_quaternion) < 0:
                q.negate()
            fk.rotation_quaternion = q
        elif fk.rotation_mode == 'AXIS_ANGLE':
            fk.rotation_axis_angle = (q.angle, *q.axis)
        else:
            fk.rotation_euler = q.to_euler(fk.rotation_mode, fk.rotation_euler)
        fk.location = local.translation
        return [(fk, "location"), (fk, _rotation_channel(fk))]

    # Keep a previous bend on a direct IK -> FK -> IK round trip. Otherwise
    # reconstruct the (rigid) block from its pivot, tip and pole in the same space.
    changed = []
    match = _close(bones[f"RRB.Solve.{limb}"].matrix, current)
    handles = _ik_controls(bones, limb)
    guided = _name("PoleSpace", limb) in bones
    for kind in handles:
        p = bones[_name(kind, limb)]
        if not match:
            if guided and kind == "Pole":
                # Convert against the guide after both targets have moved.
                bpy.context.view_layer.update()
            p.location = _local(p, delta @ p.bone.matrix_local).translation
        changed.append((p, "location"))
        # Older saved rigs still use the upper rotation in their solver.
        if "IKTop" in handles and (kind == "IK" or (kind == "IKTop" and not guided)):
            if not match:
                # The positions and pole already reproduce the entire FK pose.
                # Leaving an old manual rotation here would rotate it twice.
                p.matrix_basis = Matrix.Translation(p.location)
            changed.append((p, _rotation_channel(p)))
    return changed


def _key_switch(actor, switch, previous, changed, saved):
    scene = bpy.context.scene
    frame = scene.frame_current
    path = switch.path_from_id("influence")
    curves = {(c.data_path, c.array_index): c for c in _curves(actor)}
    curve = curves.get((path, 0))
    earlier = [k for k in curve.keyframe_points if k.co.x < frame] if curve else []
    if frame > scene.frame_start and not earlier:
        new_value = switch.influence
        switch.influence = previous
        switch.keyframe_insert("influence", frame=scene.frame_start, group="RRB IK / FK")
        switch.influence = new_value
    switch.keyframe_insert("influence", frame=frame, group="RRB IK / FK")
    for p, prop in changed:
        # A first location key extrapolates backwards, even if the animator only
        # keyed rotation. Keep the old channels intact when returning to a mode.
        if earlier:
            old = saved[p.name][prop]
            current = tuple(getattr(p, prop))
            data_path = p.path_from_id(prop)
            for i, value in enumerate(old):
                channel = curves.get((data_path, i))
                if channel and any(k.co.x == frame - 1 for k in channel.keyframe_points):
                    continue
                getattr(p, prop)[i] = channel.evaluate(frame - 1) if channel else value
                p.keyframe_insert(prop, index=i, frame=frame - 1, group=p.name)
            setattr(p, prop, current)
        p.keyframe_insert(prop, frame=frame, group=p.name)
    for curve in _curves(actor):
        if curve.data_path == path:
            for key in curve.keyframe_points:
                key.interpolation = 'CONSTANT'
            curve.update()


def switch_mode(actor, limb, use_ik):
    switch = _switch_constraint(actor, limb)
    previous = switch.influence
    selected = _name("IK" if use_ik else "FK", limb)
    if selected not in actor.pose.bones:
        raise ValueError(tr("Не найдены контроллеры R6. Проверьте имена костей."))
    if bool(previous >= .5) != use_ik:
        scene = bpy.context.scene
        anim = actor.animation_data
        key = scene.tool_settings.use_keyframe_insert_auto or bool(anim and anim.action)
        if key and (scene.frame_subframe or (anim and (anim.use_tweak_mode or anim.nla_tracks))):
            raise ValueError(tr("Для смены IK/FK выберите целый кадр вне NLA."))
        bpy.context.view_layer.update()
        joint = actor.pose.bones[actor[TAG][limb]]
        current = joint.matrix.copy()
        saved = {}
        for kind in (*_ik_controls(actor.pose.bones, limb), "FK"):
            p = actor.pose.bones[_name(kind, limb)]
            saved[p.name] = {prop: tuple(getattr(p, prop)) for prop in ("location", _rotation_channel(p))}
        try:
            changed = _snap(actor, limb, use_ik, current)
            switch.influence = float(use_ik)
            bpy.context.view_layer.update()
            if not _close(current, joint.matrix, .001):
                raise ValueError(tr("Не удалось сохранить позу при переключении IK/FK."))
        except Exception:
            for name, values in saved.items():
                for prop, value in values.items():
                    setattr(actor.pose.bones[name], prop, value)
            switch.influence = previous
            bpy.context.view_layer.update()
            raise
        if key:
            _key_switch(actor, switch, previous, changed, saved)
    if actor != bpy.context.active_object:
        _activate(actor)
    select_control(actor, selected)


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


def switch_follow(actor, follow):
    """Switch both IK hands and their poles without editing any of their keys."""
    if not actor or not generated(actor) or ARM_SPACE not in actor.pose.bones:
        raise ValueError(tr("Не найдены контроллеры R15. Проверьте имена костей.") if actor and actor.get(TAG15)
                         else tr("Не найдены контроллеры R6. Проверьте имена костей."))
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
    channels = ("location", _rotation_channel(target))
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
        _key_switch(actor, switch, previous, [(target, prop) for prop in channels], saved)
        paths = {target.path_from_id(prop) for prop in channels}
        for curve in _curves(actor):
            if curve.data_path in paths:
                for key in curve.keyframe_points:
                    key.interpolation = 'CONSTANT'
                curve.update()


class RRB_OT_GenerateR6(bpy.types.Operator):
    bl_idname = "rrb.generate_r6"
    bl_label = "Создать контроллеры R6"
    bl_description = "Добавить контроллеры тела, головы и конечностей к чистому R6"
    bl_options = {'REGISTER', 'UNDO'}
    actor: bpy.props.StringProperty(options={'HIDDEN'})

    def execute(self, context):
        try:
            generate(context.scene.objects.get(self.actor) if self.actor else context.active_object)
        except (ValueError, RuntimeError, KeyError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class RRB_OT_SwitchR6(bpy.types.Operator):
    bl_idname = "rrb.switch_r6"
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


def upgrade_r6(actor):
    """Opt in to new hand spaces on a 1.5 R6. Keep the resting frames and existing F-curves."""
    if (not actor or not actor.get(TAG) or actor != bpy.context.active_object
            or bpy.context.mode not in {'OBJECT', 'POSE'} or actor.library or actor.override_library
            or actor.data.library or actor.data.users != 1 or not actor.visible_get()
            or (actor.mode == 'POSE' and len(bpy.context.objects_in_mode) > 1)):
        raise ValueError(tr("Нужен локальный R6 в Object Mode или Pose Mode."))
    data, pose = actor.data, actor.pose.bones
    parents = [_name(k, limb) for limb in LIMBS for k in ("IK", "PoleSpace")]
    pairs = [_name("Pair", limb) for limb in LIMBS]
    if (ARM_SPACE in pose or CHEST_SPACE in pose or BODY not in pose or MASTER not in pose
            or PAIRS in data.collections_all or any(name in pose for name in pairs)
            or any(g not in data.collections_all for g in (GROUP, INTERNAL))
            or any(_name(k, limb) not in pose for limb in LIMBS for k in ("FK", "IKTop"))
            or any(name not in pose or pose[name].parent != pose[MASTER] for name in parents)):
        raise ValueError(tr("Не найдены контроллеры R6. Проверьте имена костей."))
    mode = actor.mode
    active = data.bones.active.name if data.bones.active else None
    try:
        bpy.ops.object.mode_set(mode='EDIT')
        _arm_space(data.edit_bones, BODY, "PoleSpace")
        bpy.ops.object.mode_set(mode='OBJECT')
        for name in (ARM_SPACE, CHEST_SPACE):
            p = actor.pose.bones[name]
            data.collections_all[INTERNAL].assign(p.bone)
            _pose_visibility(p).hide = True
        _wire_spaces(actor)
        for limb in LIMBS[:2]:
            target = actor.pose.bones[_name("IK", limb)]
            if target.custom_shape_transform == actor.pose.bones.get(_name("RotateEnd", limb)):
                target.custom_shape_transform = None
    except Exception:
        if actor.mode != 'EDIT':
            bpy.ops.object.mode_set(mode='EDIT')
        for name in parents:
            data.edit_bones[name].parent = data.edit_bones[MASTER]
        for name in (*pairs, ARM_SPACE, CHEST_SPACE):
            if name in data.edit_bones:
                data.edit_bones.remove(data.edit_bones[name])
        if PAIRS in data.collections_all:
            data.collections.remove(data.collections_all[PAIRS])
        raise
    finally:
        if actor.mode != mode:
            bpy.ops.object.mode_set(mode=mode)
        if active:
            data.bones.active = data.bones[active]


class RRB_OT_UpgradeR6(bpy.types.Operator):
    bl_idname = "rrb.upgrade_r6"
    bl_label = "Обновить контроллеры R6"
    bl_description = "Добавить переключатель кистей IK к ригу 1.5 с сохранением ключей"
    bl_options = {'UNDO'}

    def execute(self, context):
        try:
            upgrade_r6(context.active_object)
        except (ValueError, RuntimeError, KeyError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class RRB_OT_ArmFollowR6(bpy.types.Operator):
    bl_idname = "rrb.arm_follow_r6"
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


CLASSES = (RRB_OT_GenerateR6, RRB_OT_SwitchR6, RRB_OT_ArmFollowR6, RRB_OT_UpgradeR6)


def _draw_follow(box, actor, operator):
    space = actor.pose.bones.get(ARM_SPACE)
    if space and FOLLOW in space.constraints:
        following = space.constraints[FOLLOW].influence >= .5
        row = box.row(align=True)
        row.label(text=tr("Кисти IK"), translate=False)
        for state, title in ((False, tr("На месте")), (True, tr("За торсом"))):
            op = row.operator(operator, text=title,
                              translate=False, depress=following == state)
            op.actor, op.follow = actor.name, state


def draw(layout, actor):
    if not actor or not actor.get("rrb_rig_id"):
        return
    if actor.get(TAG15) or (len(actor.data.bones) == 16 and "UpperTorso" in actor.data.bones):
        from .control_rig_r15 import draw as draw_r15
        draw_r15(layout, actor)
        return
    if not actor.get(TAG) and (len(actor.data.bones) != 7 or "Torso" not in actor.data.bones):
        return
    box = layout.box()
    box.label(text="Automatic Control Rig  ·  R6", translate=False)
    if not actor.get(TAG):
        box.operator("rrb.generate_r6", text=tr("Создать контроллеры R6"), translate=False).actor = actor.name
        return
    labels = (tr("Левая рука"), tr("Правая рука"), tr("Левая нога"), tr("Правая нога"))
    for limb, label in zip(LIMBS, labels):
        try:
            active = _switch_constraint(actor, limb).influence >= .5
        except ValueError as exc:
            box.label(text=str(exc), translate=False)
            return
        row = box.row(align=True)
        row.label(text=label, translate=False)
        for use_ik in (False, True):
            op = row.operator("rrb.switch_r6", text="IK" if use_ik else "FK",
                              translate=False, depress=active == use_ik)
            op.actor, op.limb, op.use_ik = actor.name, limb, use_ik
    if ARM_SPACE not in actor.pose.bones and _name("PoleSpace", LIMBS[0]) in actor.pose.bones:
        row = box.row()
        row.enabled = actor == bpy.context.active_object
        row.operator(RRB_OT_UpgradeR6.bl_idname, text=tr("Обновить контроллеры R6"), translate=False)
    else:
        _draw_follow(box, actor, RRB_OT_ArmFollowR6.bl_idname)
    poles = actor.data.collections_all.get(POLES)
    if poles:
        box.prop(poles, "is_visible", text=tr("Показать полюса IK"), translate=False)
        active_bone = actor.data.bones.active
        bones = actor.pose.bones
        name = active_bone.name if active_bone and actor.mode == 'POSE' else ""
        lower = name.startswith("RRB.IK.")
        upper = name.startswith("RRB.IKTop.")
        guided = _name("PoleSpace", LIMBS[0]) in bones
        pair = False
        if guided and (upper or lower):
            other = bones.get(name.replace("IKTop.", "IK.") if upper else name.replace("IK.", "IKTop."))
            pair = other and all(p.select if hasattr(p, "select") else p.bone.select
                                 for p in (bones[name], other))
        if pair:
            box.label(text=tr("Обе рамки · G двигать, R вращать"), translate=False)
        elif guided and upper:
            box.label(text=tr("Верхняя рамка · только перемещение G"), translate=False)
            box.label(text=tr("Shift + клик по нижней для поворота"), translate=False)
        elif TORSO_SPACE in bones and lower:
            box.label(text=tr("G — двигать, R Z — разворачивать"), translate=False)
        elif guided:
            box.label(text=tr("Верхняя · G     Нижняя · G и R Z"), translate=False)
        else:
            box.label(text=tr("Рамки IK · G двигать, R вращать"), translate=False)
        if TORSO_SPACE in bones and lower:
            box.prop(bones[name], "rotation_euler", index=2, text=tr("Разворот вдоль оси"), translate=False)
    if actor.animation_data and actor.animation_data.action:
        box.label(text=tr("Смена IK/FK ставит ключи"), translate=False)
    elif not poles:
        box.label(text=tr("IK — двигать G, FK — вращать R"), translate=False)
