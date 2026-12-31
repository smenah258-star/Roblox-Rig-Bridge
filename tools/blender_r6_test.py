"""Run with Blender --background --factory-startup. Only uses synthetic R6 data."""
from math import atan2, degrees
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
package = ROOT
if "--rrb-zip" in sys.argv:
    import tempfile
    import zipfile
    package = Path(tempfile.mkdtemp(prefix="rrb-r6-"))
    with zipfile.ZipFile(sys.argv[sys.argv.index("--rrb-zip") + 1]) as archive:
        archive.extractall(package / "blender_extension")
    print("Testing packaged Blender extension")
sys.path[:0] = [str(package), str(ROOT / 'tests')]

import bpy
from mathutils import Matrix, Vector
from blender_extension import control_rig as r6
from blender_extension import cinematic_props
from blender_extension.rig_import import import_rig
from blender_extension.player_placeholder import player_placeholder_payload
from blender_extension.matrix_codec import roblox_to_blender_matrix
from blender_extension.animation_export import export_active_action

bpy.ops.wm.read_factory_settings(use_empty=True)

import blender_extension
assert Path(blender_extension.__file__).resolve().parents[1] == package.resolve()
from blender_extension import addon
from blender_extension.cinematic_navigation import LookSession
from blender_extension.cinematic_scene import import_cinematic_scene, role_objects, export_cinematic_animation
from cinematic_samples import valid_scene

# Never contact Studio or claim a port used by another Blender.
addon._start = lambda port: None
blender_extension.register()
scene = bpy.context.scene
update = bpy.context.view_layer.update


def check_poses(anim, payload):
    ids = {motor["part1_id"] for motor in payload["motors"]}
    assert len(ids) == 6
    for key in anim["keyframes"]:
        assert len(key["poses"]) == 6
        assert {p["part_id"] for p in key["poses"]} == ids


def visible_controls(actor):
    visible = {p.name for p in bpy.context.visible_pose_bones if p.id_data == actor}
    groups = actor.data.collections_all
    assert visible <= {b.name for g in (r6.GROUP, r6.POLES) for b in groups[g].bones}, visible
    return visible


def check_import(actor):
    update()
    before = {p.name: p.matrix.copy() for p in actor.pose.bones}
    part_data = actor["rrb_metadata_zlib_b64"]
    assert bpy.ops.rrb.generate_r6(actor=actor.name) == {'FINISHED'}
    assert actor.mode == 'POSE' and actor.data.bones.active.name == r6.BODY
    assert part_data == actor["rrb_metadata_zlib_b64"]
    assert len([b for b in actor.data.bones if b.use_deform]) == 7
    for name, m in before.items():
        assert r6._close(m, actor.pose.bones[name].matrix), name
    assert len(list(actor.data.collections_all[r6.GROUP].bones)) == 15
    assert len(visible_controls(actor)) == 9
    poles = actor.data.collections_all[r6.POLES]
    assert not poles.is_visible
    poles.is_visible = True
    update()
    assert len(visible_controls(actor)) == 11
    poles.is_visible = False
    update()
    assert not actor.data.bones["Torso"].use_connect
    assert actor.pose.bones[r6.BODY].head.length < .0001
    assert next(LookSession._controllers(actor, "Head")).name == r6.HEAD
    try:
        r6.generate(actor)
        raise AssertionError("Duplicate generation")
    except ValueError:
        pass


def check_limb(actor, limb):
    pose = actor.pose.bones
    joint = pose[limb]
    fk, ik, top, pole = (pose[r6._name(kind, limb)] for kind in ("FK", "IK", "IKTop", "Pole"))
    unit = actor["rrb_stud_scale"]

    def switch(use_ik):
        update()
        old = joint.matrix.copy()
        assert bpy.ops.rrb.switch_r6(actor=actor.name, limb=limb, use_ik=use_ik) == {'FINISHED'}
        update()
        assert r6._close(old, joint.matrix, .0004), limb
        assert actor.data.bones.active.name == (ik.name if use_ik else fk.name)
        shown = visible_controls(actor)
        assert (fk.name in shown) != use_ik and (ik.name in shown) == (top.name in shown) == use_ik
        assert pole.name not in shown

    switch(False)
    fk.rotation_quaternion = Matrix.Rotation(.75, 4, 'X').to_quaternion() @ Matrix.Rotation(-.3, 4, 'Y').to_quaternion()
    update()
    assert not r6._close(joint.matrix, joint.bone.matrix_local)
    switch(True)
    start = pose[r6._name("Upper", limb)].head.copy()
    ik.location += (start - ik.head) * .12
    update()
    tip = joint.matrix @ joint.bone.matrix_local.inverted() @ ik.bone.head_local
    assert (tip - ik.head).length < .001 * unit, (limb, tip, ik.head)
    old = joint.matrix.copy()
    pole.location.x += unit * .6
    update()
    assert not r6._close(old, joint.matrix)
    old = joint.matrix.copy()
    top.location.y += unit * .14
    update()
    assert not r6._close(old, joint.matrix)
    assert (pose[r6._name("Upper", limb)].head - top.head).length < .001 * unit
    before_turn = joint.matrix.copy()
    # A scripted rotation can bypass Blender's edit locks. It must not
    # affect either the chain or its pole, including in a compressed pose.
    top.rotation_quaternion = Matrix.Rotation(.26, 4, 'Z').to_quaternion()
    update()
    assert r6._close(before_turn, joint.matrix)
    top.rotation_quaternion.identity()
    update()
    before_twist = joint.matrix @ joint.bone.matrix_local.inverted()
    ik.rotation_euler.z = -.32
    update()
    visual = next(o for o in actor.children if o.get("rrb_rigid_bone") == limb)
    evaluated = visual.evaluated_get(bpy.context.evaluated_depsgraph_get())
    delta = joint.matrix @ joint.bone.matrix_local.inverted()
    for handle in (top, ik):
        pos = handle.bone.head_local
        assert (delta @ pos - before_twist @ pos).length < .00005 * unit
    assert abs((delta @ before_twist.inverted()).to_quaternion().angle - .32) < .0001
    end = pose[r6._name("RotateEnd", limb)]
    assert (end.head - delta @ ik.bone.head_local).length < .0001
    assert r6._close(end.matrix, delta @ ik.bone.matrix_local, .0005)
    assert top.custom_shape_transform is None
    assert ik.custom_shape_transform is None
    for v in visual.data.vertices:
        assert (delta @ v.co - evaluated.data.vertices[v.index].co).length < .001 * unit
    switch(False)
    switch(True)
    assert top.rotation_quaternion.angle < .001
    assert abs(ik.rotation_euler.z + .32) < .001
    switch(False)
    fk.location.x += unit * .25
    fk.rotation_quaternion = Matrix.Rotation(-1.2, 4, 'Y').to_quaternion()
    switch(True)
    assert actor.animation_data is None or not actor.animation_data.action


def check_pivots(actor):
    pose = actor.pose.bones
    master = pose[r6.MASTER]
    master.location = (.2, -.02, .5)
    master.rotation_quaternion = Matrix.Rotation(.57, 4, 'Z').to_quaternion()
    update()
    world = master.matrix @ master.bone.matrix_local.inverted()
    for limb in r6.LIMBS:
        joint = pose[limb]
        r6.switch_mode(actor, limb, True)
        for kind in ("IKTop", "IK"):
            handle = pose[r6._name(kind, limb)]
            assert tuple(handle.lock_rotation) == (True, True, kind == "IKTop")
            if kind == "IKTop":
                assert handle.lock_rotations_4d and handle.lock_rotation_w
            pivot = Matrix.Translation(handle.bone.head_local)
            for axis in ("Z" if kind == "IK" else "XYZ"):
                rotation = Matrix.Rotation(.54, 4, axis)
                handle.matrix_basis = rotation
                update()
                expected = world @ pivot @ rotation @ pivot.inverted() if kind == "IK" else world
                actual = joint.matrix @ joint.bone.matrix_local.inverted()
                assert r6._close(expected, actual, .0005), (limb, kind, axis, expected, actual)
                assert (actual @ handle.bone.head_local - handle.head).length < .0005
                handle.matrix_basis = Matrix.Identity(4)
                update()
        r6.switch_mode(actor, limb, limb.endswith("Leg"))
    master.matrix_basis = Matrix.Identity(4)
    update()
    print("All four limbs: upper rotation ignored, lower twist and rotated master OK")


def check_clearance(actor):
    pose = actor.pose.bones
    body, master = pose[r6.BODY], pose[r6.MASTER]
    unit = actor["rrb_stud_scale"]
    master.rotation_quaternion = Matrix.Rotation(.46, 4, 'X').to_quaternion()
    master.location = (.21, .36, -.43)
    update()
    for limb in r6.LIMBS:
        leg = limb.endswith("Leg")
        r6.switch_mode(actor, limb, True)
        top, target, upper = (pose[r6._name(k, limb)] for k in ("IKTop", "IK", "Upper"))
        side = -1 if limb.startswith("Left") else 1
        # Direct manipulation may put the chain origin inside the torso.
        top.location = Vector((0, 0, .4) if leg else (-side * .8, 0, -.25)) * unit
        update()
        local = pose[r6.TORSO_SPACE].matrix.inverted()
        point = (local @ upper.head) / unit
        assert (point.z > -.7 if leg else point.x * side < .85), (limb, point)
        assert (upper.head - top.head).length < .001 * unit
        top.location.zero()
        # Body movement alone must still fold the limb away from the torso.
        if leg:
            body.location.z = -.396 * unit
        else:
            target.location.z = .4 * unit
        update()
        local = pose[r6.TORSO_SPACE].matrix.inverted()
        joint = pose[limb]
        base = joint.matrix @ joint.bone.matrix_local.inverted()
        point = (local @ base @ top.bone.head_local) / unit
        assert (point.y > .5 if leg else point.x * side > 1.5), (limb, point)
        assert (pose[r6._name("RotateEnd", limb)].head - target.head).length < .001 * unit
        for angle in (.67, -1.3, 3.3, 0):
            target.rotation_euler.z = angle
            update()
            moved = joint.matrix @ joint.bone.matrix_local.inverted()
            for handle in (top, target):
                pos = handle.bone.head_local
                assert (moved @ pos - base @ pos).length < .0001 * unit
            expected = base @ Matrix.Translation(target.bone.head_local) @ Matrix.Rotation(angle, 4, 'Z')
            assert r6._close(moved @ Matrix.Translation(target.bone.head_local), expected, .0005)
        body.location.zero()
        target.location.zero()
        update()
        r6.switch_mode(actor, limb, leg)
    master.matrix_basis = Matrix.Identity(4)
    update()
    print("Free upper targets, crouch, raised hands and stationary twist endpoints OK")


def check_two_legs(actor):
    # Normalize the reference pose to a stock two-stud R6 leg. Sample the
    # exported blocks, since the two foot targets alone never show a miss.
    pose = actor.pose.bones
    unit = actor["rrb_stud_scale"]
    m = 2 * unit / 1.90526
    body = pose[r6.BODY]
    body.location.z = -.39630 * m

    def block(limb):
        leg = pose[limb]
        delta = leg.matrix @ leg.bone.matrix_local.inverted()
        hip, foot = (pose[r6._name(kind, limb)] for kind in ("IKTop", "IK"))
        assert (foot.head - foot.bone.head_local).length < .0001 * unit
        top = delta @ hip.bone.head_local
        end = delta @ foot.bone.head_local
        assert abs((top - end).length / unit - 2) < .0001
        return top, degrees(atan2(top.y - end.y, top.z - end.z)), (end - foot.head).length / m

    for raised, moving in (("Left Leg", "Right Leg"), ("Right Leg", "Left Leg")):
        fixed, active = (pose[r6._name("IKTop", s)] for s in (raised, moving))
        fixed.location.z = .75206 * m
        active.location.z = .26733 * m
        previous = None
        for y, angle, gap in ((-.6907, -21.7, 0), (0, 15.4, 0), (.43317, 25.6, 0), (1.0428, 30, .154)):
            active.location.y = y * m
            update()
            top, tilt, height = block(raised)
            assert (top - fixed.head).length < .02 * m and abs(tilt) < 1
            assert abs(height - .356) < .005
            if previous is not None:
                assert r6._close(previous, pose[raised].matrix, .00001)
            previous = pose[raised].matrix.copy()
            _, tilt, height = block(moving)
            assert abs(tilt - angle) < 1 and abs(height - gap) < .002, (moving, y, tilt, height)
        fixed.location.zero()
        active.location.zero()
    body.location.zero()
    update()
    print("Independent hips, planted feet and overreach on both sides OK", unit)


def check_switch_keys(actor):
    scene.frame_start, scene.frame_end = 1, 35
    scene.frame_set(1)
    pose = actor.pose.bones
    limb = "Left Arm"
    fk = pose[r6._name("FK", limb)]
    ik = pose[r6._name("IK", limb)]
    top = pose[r6._name("IKTop", limb)]
    fk.keyframe_insert("rotation_quaternion")
    scene.frame_set(10)
    fk.rotation_quaternion = Matrix.Rotation(.9, 4, 'X').to_quaternion()
    fk.keyframe_insert("rotation_quaternion")
    update()
    original = pose[limb].matrix.copy()
    history = []
    for frame in range(1, 11):
        scene.frame_set(frame)
        history.append(pose[limb].matrix.copy())
    scene.frame_set(11)
    r6.switch_mode(actor, limb, True)
    scene.frame_set(20)
    ik.location.z += .09
    ik.keyframe_insert("location")
    top.location.x += .045
    top.keyframe_insert("location")
    ik.rotation_euler.z = .33
    ik.keyframe_insert("rotation_euler")
    assert not any(c.data_path == top.path_from_id(r6._rotation_channel(top)) for c in r6._curves(actor))
    update()
    moved = pose[limb].matrix.copy()
    assert not r6._close(original, moved)
    scene.frame_set(21)
    r6.switch_mode(actor, limb, False)
    for frame, active, expected in ((21, 0, moved), (20, 1, moved), (11, 1, original), (10, 0, original)):
        scene.frame_set(frame)
        assert r6._switch_constraint(actor, limb).influence == active
        shown = visible_controls(actor)
        assert (fk.name in shown) != bool(active) and (ik.name in shown) == bool(active)
        assert r6._close(expected, pose[limb].matrix, .0004), (limb, frame, expected, pose[limb].matrix)
    for frame, matrix in enumerate(history, 1):
        scene.frame_set(frame)
        assert r6._close(pose[limb].matrix, matrix), (frame, pose[limb].matrix, matrix)


def check_ik_export(actor, rig):
    scale = actor["rrb_stud_scale"]
    cf = lambda value: Matrix(roblox_to_blender_matrix(value, scale))
    parts = {p["name"]: p for p in rig["parts"]}
    expected = {}
    for limb, axis in (("Left Leg", "X"), ("Right Leg", "Z")):
        top, end = (actor.pose.bones[r6._name(k, limb)] for k in ("IKTop", "IK"))
        origin = Matrix.Translation((top.bone.head_local + end.bone.head_local) * .5)
        move = Matrix.Translation(Vector((.1, -.17, .22)) * scale)
        expected[limb] = move @ origin @ Matrix.Rotation(.42, 4, axis) @ origin.inverted()
        for handle in (top, end):
            handle.keyframe_insert("location", frame=1)
            start = handle.bone.head_local
            handle.location = expected[limb] @ start - start
            handle.keyframe_insert("location", frame=21)
        if axis == "Z":
            end.keyframe_insert("rotation_euler", index=2, frame=1)
            end.rotation_euler.z = .42
            end.keyframe_insert("rotation_euler", index=2, frame=21)
    animation = export_active_action(actor)
    final = {p["part_id"]: cf(p["transform"]) for p in animation["keyframes"][-1]["poses"]}
    for limb, transform in expected.items():
        part = parts[limb]
        motor = next(m for m in rig["motors"] if m["part1_id"] == part["id"])
        joint = cf(parts[r6.ROOT]["cframe"]).inverted() @ cf(part["cframe"]) @ cf(motor["c1"])
        assert r6._close(joint @ final[part["id"]] @ joint.inverted(), transform, .0005)
    print("Paired IK transforms reconstructed from Motor6D tracks")
    return animation


def check_twist_export():
    rig = player_placeholder_payload()
    unit = .28
    actor = import_rig(rig, stud_scale=unit)
    check_import(actor)
    scene.frame_set(1)
    limb = "Right Arm"
    r6.switch_mode(actor, limb, True)
    ctrl = actor.pose.bones[r6._name("IK", limb)]
    ctrl.location = Vector((-.25, .35, .41)) * unit
    ctrl.keyframe_insert("rotation_euler", index=2, frame=1)
    ctrl.rotation_euler.z = 1.28
    ctrl.keyframe_insert("rotation_euler", index=2, frame=12)
    animation = export_active_action(actor)
    parts = {part["name"]: part for part in rig["parts"]}
    arm = parts[limb]
    cf = lambda value: Matrix(roblox_to_blender_matrix(value, unit))
    motor = next(m for m in rig["motors"] if m["part1_id"] == arm["id"])
    joint = cf(parts[r6.ROOT]["cframe"]).inverted() @ cf(arm["cframe"]) @ cf(motor["c1"])
    endpoints = [actor.pose.bones[r6._name(k, limb)].bone.head_local for k in ("IK", "IKTop")]
    frames = []
    for key in animation["keyframes"]:
        entry = next(p for p in key["poses"] if p["part_id"] == arm["id"])
        frames.append(joint @ cf(entry["transform"]) @ joint.inverted())
    assert len(frames) >= 3
    assert abs((frames[-1] @ frames[0].inverted()).to_quaternion().angle - 1.28) < .0001
    drift = max((f @ pos - frames[0] @ pos).length / unit for pos in endpoints for f in frames)
    assert drift < .0001, drift
    print("Motor6D wrist twist:", len(frames), "samples, max endpoint drift in studs:", drift)
    bpy.ops.object.mode_set(mode='OBJECT')


def safety():
    actor = import_rig(player_placeholder_payload())
    original = tuple(actor.data.bones.keys())
    prev = actor["rrb_metadata_zlib_b64"]
    def refused():
        try:
            r6.generate(actor)
            raise AssertionError("Should refuse")
        except ValueError:
            assert tuple(actor.data.bones.keys()) == original
            assert actor["rrb_metadata_zlib_b64"] == prev
            assert actor.get(r6.TAG) is None

    p = actor.pose.bones["Left Arm"]
    c = p.constraints.new("COPY_ROTATION")
    refused()
    assert len(p.constraints) == 1
    p.constraints.remove(c)
    p.location.x = .2
    refused()
    p.location.x = 0
    orig_wire = r6._wire
    def fail(*args):
        orig_wire(*args)
        raise ValueError("Simulated failure")

    r6._wire = fail
    count = len(bpy.data.objects)
    try:
        refused()
    finally:
        r6._wire = orig_wire
    assert actor.mode == 'OBJECT'
    assert not any(b.constraints or b.bone.hide or getattr(b, "hide", False) for b in actor.pose.bones)
    assert not actor.animation_data or not actor.animation_data.drivers
    assert not actor.data.bones["Torso"].use_connect
    assert not actor.data.animation_data or not actor.data.animation_data.drivers
    assert count == len(bpy.data.objects), (count, len(bpy.data.objects))
    actor.pose.bones["Head"].keyframe_insert("location")
    action = actor.animation_data.action
    refused()
    assert actor.animation_data.action == action
    print("Existing pose, constraints, keyframes and failure rollback OK")


def check_body(actor):
    pose = actor.pose.bones
    body = pose[r6.BODY]
    for offset, tilt in (((2, 0, .1), 0), ((-.4, .15, -.25), .35)):
        body.location = Vector(offset) * actor["rrb_stud_scale"]
        body.rotation_quaternion = Matrix.Rotation(tilt, 4, 'X').to_quaternion()
        update()
        expected = Matrix.Translation(body.location) @ Matrix.Rotation(tilt, 4, 'X')
        dg = bpy.context.evaluated_depsgraph_get()
        assert r6._close(pose[r6.ROOT].matrix, pose[r6.ROOT].bone.matrix_local)
        for part in ("Torso", "Head", "Left Arm", "Right Arm"):
            output = pose[part]
            assert r6._close(output.matrix @ output.bone.matrix_local.inverted(), expected), part
            mesh = next(o for o in actor.children if o.get("rrb_rigid_bone") == part)
            moved = mesh.evaluated_get(dg).data.vertices
            for v in mesh.data.vertices:
                assert (expected @ v.co - moved[v.index].co).length < .0001, part
    body.matrix_basis = Matrix.Identity(4)
    update()


def legacy_import():
    actor = import_rig(player_placeholder_payload())
    bpy.ops.object.mode_set(mode="EDIT")
    actor.data.edit_bones["Torso"].use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    assert actor.pose.bones["Torso"].bone.head_local.length > .5
    check_import(actor)
    check_body(actor)
    bpy.ops.object.mode_set(mode="OBJECT")
    print("Previously connected R6 torso now follows Body")


def check_arm_follow(actor, unit):
    pose = actor.pose.bones
    for side in ("Left Arm", "Right Arm"):
        r6.switch_mode(actor, side, True)
        pose[r6._name("IK", side)].location.z += .45 * unit
    hands = [pose[r6._name(k, s)] for s in ("Left Arm", "Right Arm") for k in ("IK", "Pole", "IKTop")]
    legs = [pose[r6._name("IK", s)] for s in ("Left Leg", "Right Leg")]
    outputs = [pose[s] for s in ("Left Arm", "Right Arm")]
    body = pose[r6.BODY]
    master=pose[r6.MASTER]
    master.rotation_quaternion = Matrix.Rotation(.54,4,'Y').to_quaternion()
    master.location.x += .2 * unit
    update()
    def snap(objects):
        return [(p,p.matrix.copy()) for p in objects]
    def verify(old, motion=Matrix.Identity(4)):
        for p,mat in old:
            assert r6._close(p.matrix, motion@mat, .0008), (p.name,p.matrix, motion@mat)
    switch = pose[r6.ARM_SPACE].constraints[r6.FOLLOW]
    assert switch.influence == 0
    for i, follow in enumerate((False, True, False, True)):
        prior = snap(hands + outputs + legs)
        assert bpy.ops.rrb.arm_follow_r6(actor=actor.name, follow=follow)=={'FINISHED'}
        update()
        verify(prior)
        assert switch.influence == float(follow)
        old = snap(hands + outputs if follow else hands[::3])
        feet=snap(legs)
        pivot = body.matrix.copy()
        body.rotation_quaternion = (Matrix.Rotation(.25*(i+1),4,'Z') @ Matrix.Rotation(.12*(i+1),4,'X')).to_quaternion()
        body.location.y += unit * .1
        update()
        verify(feet)
        verify(old,body.matrix @ pivot.inverted() if follow else Matrix.Identity(4))
    r6.switch_follow(actor,False)
    scene.frame_start,scene.frame_end=1,26
    for frame,angle in ((1,.12),(20,.49)):
        scene.frame_set(frame)
        body.rotation_quaternion=Matrix.Rotation(angle,4,'Z').to_quaternion()
        body.keyframe_insert("rotation_quaternion")
    samples = {}
    for frame,follow in ((1,False),(6,True),(13,False),(18,True),(22,False)):
        scene.frame_set(frame)
        before = snap(hands+outputs+legs)
        r6.switch_follow(actor,follow)
        update()
        verify(before)
        samples[frame]=(follow,before)
    for frame,(follow,values) in reversed(list(samples.items())):
        scene.frame_set(frame)
        assert switch.influence==float(follow)
        verify(values)
    print("R6 hand follow, toggle keys and scrub OK", unit)


def check_pair_moves(actor, unit):
    # Exercise Blender's own G/R commands on both ends, including a rotated
    # character and targets outside reach. Check the displayed controller too.
    scene.tool_settings.transform_pivot_point = 'MEDIAN_POINT'
    pose = actor.pose.bones
    master, body = pose[r6.MASTER], pose[r6.BODY]
    master.rotation_quaternion = Matrix.Rotation(.72, 4, 'Z').to_quaternion()
    body.rotation_quaternion = Matrix.Rotation(.48, 4, 'X').to_quaternion()
    actor.matrix_world = Matrix.Translation((4, 7, .25)) @ Matrix.Rotation(1.2, 4, 'Z')
    update()
    for limb in r6.LIMBS:
        r6.switch_mode(actor, limb, True)
        top, bottom, pole = [pose[r6._name(kind, limb)] for kind in ("IKTop", "IK", "Pole")]
        for follow in (False, True):
            r6.switch_follow(actor, follow)
            for reach in (.57, -1.5):
                top.location.zero()
                bottom.location = Vector((.08, .04, reach)) * unit
                bottom.rotation_euler.z = .65
                update()
                bpy.ops.pose.select_all(action='DESELECT')
                for control in (top, bottom):
                    r6._selection(control).select = True
                    assert control.custom_shape_transform is None
                actor.data.bones.active = bottom.bone if reach > 0 else top.bone
                addon._process_import_queue()
                update()
                before = [(p, actor.matrix_world @ p.matrix) for p in (top, bottom, pole, pose[limb])]
                move = Vector((.29, -.55, .39)) * unit
                assert bpy.ops.transform.translate(value=move, orient_type='GLOBAL') == {'FINISHED'}
                update()
                for p, prior in before:
                    assert r6._close(actor.matrix_world @ p.matrix, Matrix.Translation(move) @ prior, .0006), (limb, follow, p.name)
                for axis in "XYZ":
                    before = [actor.matrix_world @ p.matrix for p in (top, bottom, pole, pose[limb])]
                    pivot = Matrix.Translation((before[0].translation + before[1].translation) * .5)
                    assert bpy.ops.transform.rotate(value=.43, orient_axis=axis, orient_type='GLOBAL') == {'FINISHED'}
                    update()
                    after = [actor.matrix_world @ p.matrix for p in (top, bottom, pole, pose[limb])]
                    rotations = [pivot @ Matrix.Rotation(a, 4, axis) @ pivot.inverted() for a in (.43, -.43)]
                    def errors(rot):
                        return [(rot @ a.translation - b.translation).length for a,b in zip(before, after)]
                    rotation = min(rotations, key=lambda r: sum(errors(r)[:2]))
                    assert max(errors(rotation)) < .001, (limb, follow, reach, axis, errors(rotation))
                    assert r6._close(rotation @ before[-1], after[-1], .001), (limb, follow, reach, axis)
                r6.select_control(actor, bottom.name)
                assert not bottom.lock_rotation[2] and r6._pose_visibility(pose[r6._name("Pair", limb)]).hide
    print("R6 paired G/R, both sides, rotated body, twist, reach and both hand spaces OK", unit)


def check_pair_keys():
    scene.frame_set(1)
    actor = import_rig(player_placeholder_payload(), stud_scale=1., move_to_origin=True)
    r6.generate(actor)
    r6.switch_mode(actor, "Left Arm", True)
    pose = actor.pose.bones
    top, bottom, pair = [pose[r6._name(k, "Left Arm")] for k in ("IKTop", "IK", "Pair")]
    bottom.location.z = .55
    bottom.rotation_euler.z = .73
    r6._selection(top).select = True
    update()
    assert actor.data.bones.active == bottom.bone
    assert r6._selection(pair).select and bottom.lock_rotation[2]
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(area=area, region=region):
        initial = pose["Left Arm"].matrix.copy()
        assert bpy.ops.anim.keyframe_insert() == {'FINISHED'}
        scene.frame_set(12)
        bpy.ops.transform.rotate(value=.77, orient_axis='Y', orient_type='GLOBAL')
        update()
        final = pose["Left Arm"].matrix.copy()
        assert not r6._close(initial, final)
        assert bpy.ops.anim.keyframe_insert() == {'FINISHED'}
    r6._selection(top).select = False
    update()
    assert r6._pose_visibility(pair).hide and not bottom.lock_rotation[2]
    for frame, expected in ((1, initial), (12, final)):
        scene.frame_set(frame)
        assert r6._close(pose["Left Arm"].matrix, expected, .0005)
        assert abs(bottom.rotation_euler.z - .73) < .0001
    bpy.ops.object.mode_set(mode='OBJECT')
    print("R6 pair selection, native pose keys, independent twist and playback OK")


def check_upgrade():
    actor = import_rig(player_placeholder_payload(), stud_scale=.28, move_to_origin=True)
    create, wire = r6._arm_space, r6._wire_spaces
    try:
        r6._arm_space = lambda *args: None
        r6._wire_spaces = lambda *args: None
        r6.generate(actor)
    finally:
        r6._arm_space, r6._wire_spaces = create, wire
    pose = actor.pose.bones
    target = pose["RRB.IK.Arm.L"]
    target.custom_shape_transform = pose["RRB.RotateEnd.Arm.L"]
    r6.switch_mode(actor, "Left Arm", True)
    target.keyframe_insert("location", frame=1)
    target.location.y += .14
    target.keyframe_insert("location", frame=18)
    pose[r6.BODY].rotation_quaternion = Matrix.Rotation(.45, 4, 'Z').to_quaternion()
    pose[r6.BODY].keyframe_insert("rotation_quaternion", frame=1)
    def samples():
        result = []
        for frame in (1, 9, 18):
            scene.frame_set(frame)
            result.extend(actor.pose.bones[key].matrix.copy() for key in (r6.BODY, "RRB.IK.Arm.L", *r6.LIMBS))
        return result
    action = actor.animation_data.action
    before = samples()
    assert bpy.ops.rrb.upgrade_r6() == {'FINISHED'}
    assert actor.mode == 'POSE' and actor.animation_data.action == action
    assert actor.pose.bones["RRB.IK.Arm.L"].custom_shape_transform is None
    assert all(r6._close(a,b) for a,b in zip(before, samples()))
    r6.switch_follow(actor, True)
    bpy.ops.object.mode_set(mode='OBJECT')
    print("R6 1.5 upgrade preserves hand and output keyframes")


def paired_and_follow():
    check_upgrade()
    check_pair_keys()
    for scale in (.28, 1.0):
        for check in (check_pair_moves, check_arm_follow):
            scene.frame_set(1)
            actor = import_rig(player_placeholder_payload(), stud_scale=scale, move_to_origin=True)
            r6.generate(actor)
            check(actor, scale)
            bpy.ops.object.mode_set(mode='OBJECT')


def solo():
    for scale in (.28, 1.0):
        rig = player_placeholder_payload()
        actor = import_rig(rig, stud_scale=scale, move_to_origin=True)
        assert actor.data.bones["Torso"].head_local.length < .0001
        assert not actor.data.bones["Torso"].use_connect
        actor.matrix_world = Matrix.Translation((4, 7, .25)) @ Matrix.Rotation(1.2, 4, 'Z')
        check_import(actor)
        check_pivots(actor)
        check_clearance(actor)
        check_two_legs(actor)
        check_body(actor)
        pose = actor.pose.bones
        pose[r6.BODY].location.z -= scale * .4
        update()
        leg = pose["Left Leg"]
        assert leg.head.y - leg.bone.head_local.y > .5 * scale
        foot = pose[r6._name("IK", "Left Leg")]
        assert (leg.matrix @ leg.bone.matrix_local.inverted() @ foot.bone.head_local - foot.head).length < .001 * scale
        pose[r6.BODY].location.z = 0
        pose[r6.BODY].location.z -= scale * .13
        pose[r6.BODY].rotation_quaternion = Matrix.Rotation(.18, 4, 'X').to_quaternion()
        pose[r6.HEAD].rotation_quaternion = Matrix.Rotation(.4, 4, 'Z').to_quaternion()
        update()
        for limb in r6.LIMBS:
            check_limb(actor, limb)
        bpy.ops.object.mode_set(mode="OBJECT")
        print("Rest, placement and all four IK/FK pairs OK", scale)

    rig = player_placeholder_payload()
    actor = import_rig(rig, stud_scale=.28)
    check_import(actor)
    check_switch_keys(actor)
    result = check_ik_export(actor, rig)
    check_poses(result, rig)
    assert len(result["keyframes"]) >= 3
    assert result["keyframes"][0]["poses"] != result["keyframes"][-1]["poses"]
    assert bpy.ops.rrb.validate_active_rig() == {'FINISHED'}
    assert bpy.ops.rrb.prepare_animation() == {'FINISHED'}
    print("Keyed switching and single-rig export OK")
    bpy.ops.object.mode_set(mode='OBJECT')


def cinematic():
    payload = valid_scene()
    rig = player_placeholder_payload()
    payload["actors"][0]["rig"] = player_placeholder_payload()
    payload["actors"][1]["rig"] = rig
    origin = import_cinematic_scene(payload, stud_scale=.28)
    actors = {o["rrb_actor_role"]: o for o in role_objects(origin, 'ACTOR')}
    actor, player = actors["ACTOR"], actors["PLAYER_PLACEHOLDER"]
    check_import(player)
    check_import(actor)
    group = actor.data.collections_all[r6.GROUP]
    for visible in (False, True):
        assert bpy.ops.rrb.cinematic_tool(tool="CONTROLS") == {'FINISHED'}
        assert group.is_visible == visible
        assert len(visible_controls(actor)) == (9 if visible else 0)
    master = actor.pose.bones[r6.MASTER]
    body = actor.pose.bones[r6.BODY]
    head = actor.pose.bones[r6.HEAD]
    scene.frame_start, scene.frame_end = 0, 30
    scene.frame_set(0)
    master.keyframe_insert("location")
    body.keyframe_insert("location")
    head.keyframe_insert("rotation_quaternion")
    scene.frame_set(30)
    master.location.x += .56
    master.keyframe_insert("location")
    body.location.x += .42
    body.keyframe_insert("location")
    head.rotation_quaternion = Matrix.Rotation(.6, 4, 'Z').to_quaternion()
    head.keyframe_insert("rotation_quaternion")
    result = export_cinematic_animation(origin)
    assert len(result["actors"]) == 2
    entry = next(t for t in result["actors"] if t["role"] == 'ACTOR')
    for p in r6.PARTS:
        bone = player.pose.bones[p]
        assert r6._close(bone.matrix, bone.bone.matrix_local)
    check_poses(entry["animation"], rig)
    root = entry["root_motion"]["keyframes"]
    assert abs(root[-1]["cframe"][0] - root[0]["cframe"][0] - 2) < .001
    # Body's shift belongs to RootJoint. Child joints must not apply it again.
    final = {p["part_id"]: p["transform"] for p in entry["animation"]["keyframes"][-1]["poses"]}
    translations = {p["name"]: Vector(final[p["id"]][:3]) for p in rig["parts"] if p["id"] in final}
    assert abs(translations["Torso"].length - 1.5) < .001, translations
    assert all(translations[part].length < .001 for part in ("Head", "Left Arm", "Right Arm"))
    assert entry["animation"]["keyframes"][-1]["poses"] != entry["animation"]["keyframes"][0]["poses"]
    assert result["cameras"] and result["animated_props"]
    print("Independent R6 actor and player, root motion, camera and prop export OK")
    prop, = role_objects(origin, "PROP")
    scene.frame_set(0)
    scene.rrb_settings.workflow = "CINEMATIC"
    r6.switch_mode(actor, "Right Arm", True)
    goal = actor.pose.bones["RRB.IK.Arm.R"]
    assert bpy.ops.rrb.prop_attachment(action="OPEN", object_name=prop.name) == {"FINISHED"}
    prop.rrb_prop_bone = goal.name
    before = prop.matrix_world.copy()
    assert bpy.ops.rrb.prop_attachment(action="ATTACH") == {"FINISHED"}
    assert prop.rrb_prop_bone == "Right Arm"
    assert cinematic_props.binding_actor_id(prop) == actor["rrb_scene_object_id"]
    assert bpy.context.active_object == cinematic_props.animation_control(prop)
    update()
    assert r6._close(before, prop.matrix_world)
    goal.location.y += .15
    update()
    moved = prop.matrix_world.copy()
    assert not r6._close(before, moved)
    r6.switch_mode(actor, "Right Arm", False)
    update()
    assert r6._close(moved, prop.matrix_world, .001)
    assert bpy.ops.rrb.prop_attachment(action="RELEASE") == {"FINISHED"}
    assert bpy.context.active_object == cinematic_props.animation_control(prop)
    assert r6._close(moved, prop.matrix_world, .001)
    print("R6 control to exported arm, automatic grip/release and IK/FK handoff OK")


try:
    safety()
    legacy_import()
    solo()
    check_twist_export()
    cinematic()
    paired_and_follow()
    print("RRB_R6_OK: IK/FK, controls, props and Motor6D export")
finally:
    blender_extension.unregister()
