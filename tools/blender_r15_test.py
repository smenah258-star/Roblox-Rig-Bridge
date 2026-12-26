"""Run with Blender --background --factory-startup. Only uses synthetic R15 data."""
from math import atan2, degrees
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
package = ROOT
if "--rrb-zip" in sys.argv:
    import tempfile
    import zipfile
    package = Path(tempfile.mkdtemp(prefix="rrb-r15-"))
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
from sample_r15 import sample_r15
from blender_extension import control_rig_r15 as r15

def verify(animation):
    joints = {m["part1_id"] for m in sample_r15()["motors"]}
    for k in animation["keyframes"]:
        assert len(k["poses"]) == 15 and {p["part_id"] for p in k["poses"]} == joints
    assert animation["keyframes"][0]["poses"] != animation["keyframes"][-1]["poses"]


def test(scale, straight, offset):
    actor = import_rig(sample_r15(straight, offset), stud_scale=scale, move_to_origin=False)
    pose = actor.pose.bones
    meta = actor["rrb_metadata_zlib_b64"]
    before = {p.name: p.matrix.copy() for p in pose}
    assert bpy.ops.rrb.generate_r15(actor=actor.name) == {"FINISHED"}
    assert actor["rrb_metadata_zlib_b64"] == meta
    assert all(r6._close(pose[n].matrix, mat, .001) for n, mat in before.items())
    assert sum(b.use_deform for b in actor.data.bones) == 16
    assert all(c.driver.is_valid and (c.driver.type != 'SCRIPTED' or c.driver.is_simple_expression)
               for c in actor.animation_data.drivers)
    assert len(bpy.context.visible_pose_bones) == 16
    actor.scale = (.83,) * 3
    actor.rotation_euler.z = -.43
    feet = [pose[s+"Foot"].head.copy() for s in ("Left","Right")]
    pose[r6.BODY].location.z -= .17 * scale
    update()
    for side, original in zip(("Left", "Right"), feet):
        assert (pose[side+"Foot"].head - original).length < .001 * scale
        assert pose[side+"LowerLeg"].head.y > .12*scale
    for limb, parts in r15.CHAINS.items():
        top, target, pole = (pose[r6._name(k, limb)] for k in ("IKTop", "IK", "Pole"))
        assert r6.output_bone(actor, target.name) == parts[2]
        assert r6.output_bone(actor, top.name) == parts[0]
        target.location += Vector((.06, .12, .26)) * scale
        top.location.y += .07 * scale
        update()
        assert (pose[parts[2]].head - target.head).length < .001 * scale, limb
        mid = pose[parts[1]].head.copy()
        pole.location.x += .7*scale
        pole.location.y += .9*scale
        update()
        assert (pose[parts[1]].head - mid).length > .001*scale
        links = [pose[n].matrix.copy() for n in parts]
        target.rotation_quaternion = Matrix.Rotation(.6, 4, 'Y').to_quaternion()
        update()
        assert all(r6._close(pose[part].matrix, m) for part, m in zip(parts[:2], links))
        assert not r6._close(pose[parts[2]].matrix, links[2])
        assert (pose[parts[2]].head - target.head).length < .001 * scale
        r15.switch_mode(actor, limb, False)
        assert pose[r15._fk(parts[1])] in bpy.context.visible_pose_bones
        assert target not in bpy.context.visible_pose_bones
        for i, part in enumerate(parts):
            fk = pose[r15._fk(part)]
            fk.rotation_quaternion = Matrix.Rotation(.24+i*.12,4,'XYZ'[i]).to_quaternion()
        update()
        r15.switch_mode(actor, limb, True)
        r15.switch_mode(actor, limb, False)
        r15.switch_mode(actor, limb, True)
        target.location.z += 6 * scale
        update()
        for i in range(2):
            dist = (pose[parts[i]].head - pose[parts[i+1]].head).length
            rest = (before[parts[i]].translation - before[parts[i+1]].translation).length
            assert abs(dist - rest) < .001*scale
    scene.frame_start, scene.frame_end = 1, 20
    scene.frame_set(1)
    hand = pose["RRB.IK.Arm.R"]
    hand.location = (0, 0, .24*scale)
    hand.keyframe_insert("location")
    scene.frame_set(8)
    hand.location.y += .18*scale
    hand.keyframe_insert("location")
    update()
    snap = pose["RightHand"].matrix.copy()
    r15.switch_mode(actor, "Right Arm", False)
    scene.frame_set(17)
    bend = pose["RRB.FK.RightLowerArm"]
    bend.rotation_quaternion = Matrix.Rotation(.38, 4, "X").to_quaternion()
    bend.keyframe_insert("rotation_quaternion")
    update()
    r15.switch_mode(actor, "Right Arm", True)
    scene.frame_set(8)
    assert r6._close(pose["RightHand"].matrix, snap, .001)
    assert r15._switch(actor,"Right Arm").influence == 0
    verify(export_active_action(actor))
    bpy.ops.object.mode_set(mode='OBJECT')
    print("R15 all limbs: rest, IK, reach, twist, FK, keyed switch and export", scale, straight, offset)


def check_follow(actor, scale):
    pose = actor.pose.bones
    controls = [pose[r6._name(k, s+" Arm")] for s in ("Left", "Right") for k in ("IK", "Pole")]
    hands = [pose[s+"Hand"] for s in ("Left", "Right")]
    all_bones = controls + hands
    chest = pose[r15.CHEST]
    space = pose[r15.ARM_SPACE].constraints[r15.FOLLOW]
    assert not space.influence
    for hand in controls[::2]:
        hand.location.z += .38 * scale
    update()

    def snapshot():
        return [p.matrix.copy() for p in all_bones]

    def compare(previous, motion):
        for p, m in zip(all_bones, previous):
            assert r6._close(p.matrix, motion @ m, .0001), (p.name, p.matrix, motion @ m)

    def switch(on):
        before = snapshot()
        assert bpy.ops.rrb.arm_follow_r15(actor=actor.name, follow=on) == {"FINISHED"}
        update()
        assert space.influence == float(on)
        compare(before, Matrix.Identity(4))

    master = pose[r6.MASTER]
    master.rotation_quaternion = Matrix.Rotation(.21,4,'Z').to_quaternion()
    master.location.x += .1*scale
    update()
    for i, follow in enumerate((False, True, False, True)):
        if i:
            switch(follow)
        start = snapshot()
        pivot = chest.matrix.copy()
        chest.rotation_quaternion = Matrix.Rotation(.09*(i+1),4,'Z').to_quaternion()
        update()
        compare(start, chest.matrix @ pivot.inverted() if follow else Matrix.Identity(4))
    switch(False)
    scene.frame_start, scene.frame_end = 1, 26
    for frame, angle in ((1,.12),(20,.37)):
        scene.frame_set(frame)
        chest.rotation_quaternion = Matrix.Rotation(angle, 4,'Z').to_quaternion()
        chest.keyframe_insert("rotation_quaternion")
    snaps = {}
    for frame, follow in ((1,False),(6,True),(13,False),(18,True),(22,False)):
        scene.frame_set(frame)
        if frame != 1:
            switch(follow)
        snaps[frame] = (follow, snapshot())
    for frame, (follow, previous) in reversed(list(snaps.items())):
        scene.frame_set(frame)
        assert space.influence == float(follow)
        compare(previous, Matrix.Identity(4))
    assert not any("RRB.IK.Arm" in c.data_path for c in r6._curves(actor))
    print("R15 IK hand space: fixed, follow, master rotation and 4 keyed changes OK")


def hinges():
    actor = import_rig(sample_r15(True,True), stud_scale=1, move_to_origin=False)
    r15.generate(actor)
    pose = actor.pose.bones
    actor.scale = (.87,) * 3
    actor.rotation_euler.z = .62
    for limb, (upper, lower, end) in r15.CHAINS.items():
        goal = pose[r6._name("IK",limb)]
        middle = pose[lower].head.copy()
        initial = goal.location.copy()
        for move in ((0,0,.002),(0,0,.12),(.05,.14,.2),(.11,.15,.25),(.7,.3,-.5)):
            goal.location = initial + Vector(move)
            update()
            axes = [(pose[n].matrix @ pose[n].bone.matrix_local.inverted()).to_3x3().col[0].copy()
                    for n in (upper, lower)]
            assert (axes[0]-axes[1]).length < .001, (limb,move,axes)
            if move[0] == 0:
                delta = pose[lower].head-middle
                assert abs(delta.x) < .02 * abs(delta.y), (limb, move, delta)
                assert delta.y * (1 if limb.endswith("Leg") else -1) > 0, (limb, move, delta)
                assert (pose[end].head-goal.head).length < .001
        goal.location = initial
        update()
    check_follow(actor, 1)
    for side, angle in (("Left", .3), ("Right", -.3)):
        limb = side+" Arm"
        r15.switch_mode(actor, limb, False)
        for part in r15.CHAINS[limb]:
            pose[r15._fk(part)].matrix_basis = Matrix.Identity(4)
        fk = pose[r15._fk(side+"LowerArm")]
        fk.rotation_quaternion = Matrix.Rotation(angle, 4, 'Z').to_quaternion()
        update()
        before = [pose[n].matrix.copy() for n in r15.CHAINS[limb]]
        r15.switch_mode(actor, limb, True)
        assert all(r6._close(pose[n].matrix, m, .001) for n, m in zip(r15.CHAINS[limb], before))
    bpy.ops.object.mode_set(mode="OBJECT")
    print("R15 hinge axes aligned for both elbows and knees")


def rollback():
    actor = import_rig(sample_r15(), stud_scale=.28)
    connections = [(b.name,b.use_connect) for b in actor.data.bones]
    original = r15._match
    def fail(*args):
        raise ValueError('forced')
    r15._match = fail
    try:
        r15.generate(actor)
        raise AssertionError("expected failure")
    except ValueError as exc:
        assert str(exc) == 'forced'
    finally:
        r15._match = original
    assert not actor.get(r6.TAG15) and connections == [(b.name,b.use_connect) for b in actor.data.bones]
    assert not actor.animation_data.drivers and not any(p.constraints for p in actor.pose.bones)
    actor.pose.bones["Head"].location.x += .06
    try:
        r15.generate(actor)
        raise AssertionError("posed import accepted")
    except ValueError:
        assert len(actor.data.bones) == 16
    print("R15 rollback, posed avatar rejection OK")


def cinematic():
    payload = valid_scene()
    payload["actors"][0]["rig"] = player_placeholder_payload()
    payload["actors"][1]["rig"] = sample_r15()
    origin = import_cinematic_scene(payload, stud_scale=.28)
    actor = next(o for o in role_objects(origin,'ACTOR') if o["rrb_actor_role"] == "ACTOR")
    r15.generate(actor)
    scene.rrb_settings.workflow = 'CINEMATIC'
    scene.frame_start, scene.frame_end = 1, 21
    scene.frame_set(1)
    prop, = role_objects(origin, "PROP")
    hand = actor.pose.bones["RRB.IK.Arm.R"]
    assert bpy.ops.rrb.prop_attachment(action="OPEN", object_name=prop.name) == {"FINISHED"}
    prop.rrb_prop_bone = hand.name
    assert bpy.ops.rrb.prop_attachment(action="ATTACH") == {"FINISHED"}
    assert prop.rrb_prop_bone == "RightHand"
    hand.keyframe_insert("location")
    scene.frame_set(15)
    hand.location.z += .14
    hand.keyframe_insert("location")
    update()
    moved = prop.matrix_world.copy()
    r15.switch_mode(actor, "Right Arm", False)
    assert r6._close(moved, prop.matrix_world, .001)
    result = export_cinematic_animation(origin)
    verify(next(a for a in result["actors"] if a["role"] == "ACTOR")["animation"])
    assert len(result["actors"]) == 2 and result["cameras"] and result["animated_props"]
    print("RRB_R15_OK: mixed R6/R15, prop on wrist, camera and actor export")


try:
    rollback()
    hinges()
    for args in ((.28, False, True), (1, True, False), (1, False, True), (.28, True, True)):
        test(*args)
    cinematic()
finally:
    blender_extension.unregister()
