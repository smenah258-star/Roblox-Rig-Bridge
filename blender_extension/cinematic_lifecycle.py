"""Keep user-authored rigs and cameras independent from imported scene ownership."""
from .ui_language import tr
import bpy
import uuid
from mathutils import Matrix
from . import cinematic_retarget as retarget


def dependencies(actor):
    if actor.type == "ARMATURE":
        return retarget.rig_dependencies(actor)
    result = {actor}
    result.update(obj for obj in bpy.context.scene.objects if any(
        mod.type == "ARMATURE" and mod.object == actor for mod in obj.modifiers))
    constraints = [actor.constraints]
    if actor.type == "ARMATURE":
        constraints += [bone.constraints for bone in actor.pose.bones]
    for group in constraints:
        for constraint in group:
            for attribute in ("target", "pole_target"):
                target = getattr(constraint, attribute, None)
                if isinstance(target, bpy.types.Object):
                    result.add(target)
    return result


def is_actor_member(actor, obj):
    """Skin / bone children / controls are references, never external anchors."""
    if obj.get("rrb_scene_role") in {"ENVIRONMENT", "PROP", "PROP_VISUAL", "ORIGIN"}:
        return False
    cursor = obj
    while cursor and cursor.get("rrb_scene_role") != "ORIGIN":
        if cursor == actor:
            return True
        cursor = cursor.parent
    if any(mod.type == "ARMATURE" and mod.object == actor for mod in obj.modifiers):
        return True
    for member in dependencies(actor):
        root = member
        while root.parent and root.parent.get("rrb_scene_role") != "ORIGIN":
            root = root.parent
        if obj == root or obj in root.children_recursive:
            return True
    return False


def copy_actor(origin, actor, collection, *, placement_objects=None):
    """Give another cutscene its own rig, skin, controls and editable Actions."""
    members = set(placement_objects or ())
    if placement_objects is None:
        for obj in dependencies(actor):
            root = obj
            while root.parent and root.parent.get("rrb_scene_role") != "ORIGIN":
                root = root.parent
            members.add(root)
            members.update(root.children_recursive)
    copies, actions = {}, {}
    try:
        for obj in members:
            clone = obj.copy()
            copies[obj] = clone
            if obj.data:
                clone.data = obj.data.copy()
            collection.objects.link(clone)
            clone["rrb_attachment_scene"] = origin["rrb_scene_id"]
            if clone.get("rrb_ui_ref_id"):
                clone["rrb_ui_ref_id"] = str(uuid.uuid4())
            if placement_objects is not None:
                for key in ("rrb_scene_id", "rrb_scene_role", "rrb_scene_object_id", "rrb_actor_role", "rrb_before_player_role"):
                    if key in clone:
                        del clone[key]
            elif obj.get("rrb_scene_id"):
                clone["rrb_scene_id"] = origin["rrb_scene_id"]
            clone.hide_set(False)
            for owner in (clone, clone.data):
                animation = getattr(owner, "animation_data", None)
                if not animation:
                    continue
                holders = [animation] + [strip for track in animation.nla_tracks for strip in track.strips]
                for holder in holders:
                    action = holder.action
                    if action:
                        if action not in actions:
                            actions[action] = action.copy()
                        slot = getattr(holder, "action_slot", None)
                        holder.action = actions[action]
                        if slot:
                            copied_slot = next((item for item in holder.action.slots if item.identifier == slot.identifier), None)
                            if copied_slot is not None:
                                holder.action_slot = copied_slot
        ids = dict(copies)
        ids.update({source.data: copied.data for source, copied in copies.items() if source.data})
        for obj, clone in copies.items():
            inverse, basis = obj.matrix_parent_inverse.copy(), obj.matrix_basis.copy()
            clone.parent = copies.get(obj.parent, obj.parent if placement_objects is not None else origin)
            clone.matrix_parent_inverse = inverse if obj.parent else Matrix.Identity(4)
            clone.matrix_basis = basis
            groups = [clone.constraints, clone.modifiers]
            if clone.type == "ARMATURE":
                groups += [bone.constraints for bone in clone.pose.bones]
            for group in groups:
                for item in group:
                    for field in ("target", "pole_target", "object"):
                        target = getattr(item, field, None)
                        if target in copies:
                            setattr(item, field, copies[target])
                    if item.type == "ARMATURE":
                        for constraint_target in getattr(item, "targets", ()):
                            if constraint_target.target in copies:
                                constraint_target.target = copies[constraint_target.target]
            for owner in (clone, clone.data):
                animation = getattr(owner, "animation_data", None)
                if animation:
                    for driver in animation.drivers:
                        for variable in driver.driver.variables:
                            for target in variable.targets:
                                if target.id in ids:
                                    target.id = ids[target.id]
        bpy.context.view_layer.update()
        return copies[actor]
    except Exception:
        for clone in copies.values():
            data = clone.data
            bpy.data.objects.remove(clone, do_unlink=True)
            if data and data.users == 0:
                bpy.data.batch_remove(ids=(data,))
        for action in actions.values():
            if action.users == 0:
                bpy.data.actions.remove(action)
        raise


def recovery_members(scene, payload):
    """A surviving external rig is a member to reconnect, not a duplicate import."""
    tagged = [obj for obj in scene.objects if obj.get("rrb_scene_id") == payload["scene_id"]]
    incoming = {entry["id"] for role in ("actors", "animated_props", "cameras") for entry in payload[role]}
    members = [obj for obj in tagged if (
        obj.type == "ARMATURE" and (retarget.is_foreign(obj) or obj.get("rrb_external_member")
            or (obj.get("rrb_actor_role") == "PLAYER_PLACEHOLDER" and obj.get("rrb_scene_object_id") not in incoming)))
        or (obj.type == "CAMERA" and obj.get("rrb_scene_object_id") not in incoming)]
    protected = set(members)
    for member in members:
        for obj in dependencies(member):
            root = obj
            while root.parent and root.parent.get("rrb_scene_role") != "ORIGIN":
                root = root.parent
            protected.add(root)
            protected.update(root.children_recursive)
    blockers = [obj for obj in tagged if obj not in protected
                and obj.get("rrb_scene_role") not in {"CAMERA_HELPER", "CAMERA_FRAME", "RIG_BINDING_HELPER"}]
    if blockers:
        names = ", ".join(obj.name for obj in blockers[:3])
        raise ValueError(tr('Сцена уже содержит импортированные объекты: {}. Удалите прежнюю коллекцию катсцены для импорта заново. Риг игрока удалять не нужно.', names))
    for obj in members:
        if obj.get("rrb_scene_object_id") in incoming:
            raise ValueError(tr('{}: сохранённый пользовательский риг совпадает с объектом входящего пакета', obj.name))
    return members


def reconnect(origin, members):
    """Reparent only outer attachments; retain basis, Actions, IK and skin data.

    The undo closure restores pre-existing objects if a later import step fails.
    """
    scene_id = origin["rrb_scene_id"]
    candidates = set(members)
    for member in members:
        candidates.update(dependencies(member))
    candidates.update(obj for obj in bpy.context.scene.objects
                      if obj.get("rrb_attachment_scene") == scene_id or (
                          obj.get("rrb_scene_id") == scene_id
                          and obj.get("rrb_scene_role") in {"CAMERA_HELPER", "CAMERA_FRAME"}))
    roots = set()
    for obj in candidates:
        root = obj
        while root.parent and root.parent != origin and root.parent.get("rrb_scene_role") != "ORIGIN":
            root = root.parent
        if root.parent != origin:
            roots.add(root)
    snapshots = [(obj, obj.parent, obj.matrix_parent_inverse.copy(), obj.matrix_basis.copy()) for obj in roots]

    def undo():
        for obj, parent, inverse, basis in snapshots:
            obj.parent, obj.matrix_parent_inverse, obj.matrix_basis = parent, inverse, basis
        bpy.context.view_layer.update()

    try:
        for obj, parent, inverse, basis in snapshots:
            # Reconstruct the same scene-local channels. Preserving the old
            # origin's world placement here would rotate/offset the player away
            # from the newly imported room. Blender retains parent_inverse even
            # when its parent object is removed.
            if parent and parent.get("rrb_scene_role") == "ORIGIN" and parent.get("rrb_scene_id") != scene_id:
                raise ValueError(tr('{}: родитель принадлежит другой катсцене', obj.name))
            obj.parent = origin
            obj.matrix_parent_inverse = inverse
            obj.matrix_basis = basis
        bpy.context.view_layer.update()
    except Exception:
        undo()
        raise
    return undo
