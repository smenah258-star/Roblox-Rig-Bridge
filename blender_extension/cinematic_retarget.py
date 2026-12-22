"""Explicit rest-calibrated foreign rig binding; never edits source pose/IK."""

from .ui_language import tr
from copy import deepcopy
import json
import re
import uuid

import bpy
from mathutils import Matrix, Vector

from .animation_export import TARGET_PART_PROPERTY, _components
from .cinematic_protocol import local_cframe, placed_cframe, sample_frames
from .cinematic_sampling import TrackWriter
from .matrix_codec import roblox_to_blender_matrix
from .player_placeholder import player_placeholder_payload
from .rig_import import decode_metadata
from .protocol import validate_rig_payload

KEY = "rrb_cinematic_retarget"


def skin_root_bone(rig):
    """First real Bone under a single-mesh host, whose pivot belongs to the Armature object."""
    root = rig["root_part_id"]
    if any(p["class_name"] != "Bone" for p in rig["parts"] if p["id"] != root):
        return None
    return next((j["part1_id"] for j in rig["motors"] if j["part0_id"] == root), None)


def parts_for_source_bone(rig, bone):
    # A foreign skinned mesh has its own object pivot. Only a real Bone
    # should match an explicit bone choice, even when the pivot borrows its name.
    mapping = rig["bone_name_by_part"]
    pivot = rig["root_part_id"] if "skin_origin" in rig else None
    return [part for part in rig["parts"] if part["id"] != pivot and mapping.get(part["id"]) == bone]


def _skin_basis(actor, rig, mapping, anchor):
    parts = {p["id"]: Matrix(roblox_to_blender_matrix(p["cframe"], 1)) for p in rig["parts"]}
    source = {key: actor.data.bones[name].matrix_local for key, name in mapping.items()}
    target_base, source_base = parts[anchor], source[anchor]
    spans = [(parts[key].translation - target_base.translation, mat.translation - source_base.translation)
             for key, mat in source.items()]
    spans = [(a, b) for a, b in spans if min(a.length, b.length) > 1e-7]
    basis = source_base.to_quaternion() @ target_base.to_quaternion().inverted()
    ratio = 1.0
    if spans:
        a, b = max(spans, key=lambda pair: pair[1].length)
        ratio = b.length / a.length
        a, b = a.normalized(), b.normalized()
        def spread(pair):
            return min(a.cross(pair[0]).length, b.cross(pair[1]).length / ratio)
        u, v = max(spans, key=spread)
        if spread((u, v)) < 1e-6:
            axes = [Vector(axis) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
            u, v = max(((target_base.to_quaternion() @ axis, source_base.to_quaternion() @ axis) for axis in axes),
                       key=lambda pair: min(a.cross(pair[0]).length, b.cross(pair[1]).length))
        def frame(axis, side):
            normal = axis.cross(side).normalized()
            return Matrix((axis, normal.cross(axis), normal)).transposed().to_quaternion()
        basis = frame(b, v) @ frame(a, u).inverted()
    origin = source_base.translation - basis @ (target_base.translation * ratio)
    return basis.to_matrix().to_4x4(), origin


def actor_template(raw):
    """Store only the Motor6D rest skeleton independently of its Blender preview."""
    root = next(p for p in raw["parts"] if p["id"] == raw["root_part_id"])
    controlled = {raw["root_part_id"]} | {motor["part1_id"] for motor in raw["motors"]}
    return {
        **{key: raw[key] for key in ("protocol_version", "kind", "correlation_id", "rig_id", "name", "root_part_id")},
        "coordinate_space": "SCENE_LOCAL",
        "parts": [
            {**{key: part[key] for key in ("id", "name", "class_name", "size")},
             "cframe": local_cframe(root["cframe"], part["cframe"])}
            for part in raw["parts"] if part["id"] in controlled
        ],
        "motors": deepcopy(raw["motors"]),
    }


def guess_actor_bones(rig, actor):
    """Match anatomical aliases deterministically, with ambiguous ties left for the user."""
    aliases = {
        "humanoidrootpart": ("rootmotion", "root"),
        "lowertorso": ("lowerbody", "hips", "pelvis", "lowtorso"),
        "uppertorso": ("chest", "upperbody", "uptorso", "spine2", "spine02", "spine1", "spine001", "spine"),
        "torso": ("chest", "spine2", "spine", "body"),
        "head": ("cranium", "голова"),
    }
    for side in ("left", "right"):
        for part, terms in {
            "upperarm": ("upperarm", "arm"), "lowerarm": ("lowerarm", "forearm"),
            "hand": ("hand", "wrist"), "upperleg": ("upperleg", "thigh", "upleg"),
            "lowerleg": ("lowerleg", "leg", "shin", "calf"), "foot": ("foot", "ankle"),
            "arm": ("arm", "upperarm"), "leg": ("leg", "upperleg", "thigh", "upleg"),
        }.items():
            aliases[side + part] = tuple(term + side[0] for term in terms) + tuple(
                side + term for term in terms) + tuple(side[0] + term for term in terms)
    result, used = {}, set()
    mesh_root = rig["root_part_id"] if skin_root_bone(rig) else None
    for part in rig["parts"]:
        if part["id"] == mesh_root:
            continue
        name = _name(part["name"])
        candidates = tuple(dict.fromkeys((name, *aliases.get(name, ()))))
        matches = []
        for bone in actor.data.bones:
            override = bone.get(TARGET_PART_PROPERTY)
            short = re.split(r"[:|]", bone.name)[-1]
            normalized = _name(short)
            if override:
                if override != part["name"]:
                    continue
                rank = 0
            elif bone.name == part["name"]:
                rank = 2
            elif normalized in candidates:
                if re.match(r"^(mch|ctrl|control|ik|fk|pole|vis)[_. -]", short, re.I):
                    continue
                rank = 4 + 2 * candidates.index(normalized)
            else:
                continue
            matches.append((rank + int(not bone.use_deform), bone.name))
        matches.sort()
        if matches and (len(matches) == 1 or matches[0][0] < matches[1][0]) and matches[0][1] not in used:
            result[part["id"]] = matches[0][1]
            used.add(matches[0][1])
    return result


def animation_skeleton(target, ignored):
    """Sample only mapped joints. An omitted joint holds its local rest pose."""
    if not ignored:
        return target
    ignored = set(ignored)
    incoming = {joint["part1_id"]: joint for joint in target["motors"]}
    if target["root_part_id"] in ignored:
        raise ValueError(tr('Корень рига нужен для движения персонажа'))
    if not ignored.issubset(incoming):
        raise ValueError(tr('Скелет изменился. Проверьте список пропущенных костей'))
    # For a mapped descendant, fold the skipped C0 * inverse(C1) into its
    # rest attachment. Studio still gets the original parent chain below.
    links = []
    for joint in target["motors"]:
        if joint["part1_id"] in ignored:
            continue
        parent, c0 = joint["part0_id"], joint["c0"]
        visited = set()
        while parent in ignored:
            if parent in visited:
                raise ValueError(tr('В скелете обнаружен цикл'))
            visited.add(parent)
            step = incoming[parent]
            c0 = placed_cframe(step["c0"], local_cframe(step["c1"], c0))
            parent = step["part0_id"]
        links.append({**joint, "part0_id": parent, "c0": c0})
    result = {**target, "motors": links,
              "parts": [part for part in target["parts"] if part["id"] not in ignored]}
    if "bone_name_by_part" in target:
        result["bone_name_by_part"] = {k: v for k, v in target["bone_name_by_part"].items() if k not in ignored}
    return result


def calibrated_actor(source, target, bones, *, ignored=()):
    target = animation_skeleton(target, ignored)
    anchor = skin_root_bone(target)
    parts = [p for p in target["parts"] if not anchor or p["id"] != target["root_part_id"]]
    names = [bones.get(part["id"], "") for part in parts]
    missing = [part["name"] for part, name in zip(parts, names) if name not in source.data.bones]
    if missing:
        raise ValueError(tr('Укажите кости для частей Roblox: ') + ", ".join(missing))
    if len(set(names)) != len(names):
        raise ValueError(tr('Для каждой части Roblox нужна своя кость Blender'))
    mapping = {part["id"]: name for part, name in zip(parts, names)}
    rig = {**target, "bone_name_by_part": mapping}
    if anchor:
        basis, pivot = _skin_basis(source, rig, mapping, anchor)
        rig["skin_origin"] = list(pivot)
        mapping[target["root_part_id"]] = mapping[anchor]
    else:
        basis = character_basis(source, rig)
    rig["source_basis"] = [list(row) for row in basis]
    return rig


def is_foreign(actor):
    return KEY in actor


def metadata(actor):
    if is_foreign(actor):
        binding = json.loads(actor[KEY])
        result = deepcopy(binding["rig"])
        result["bone_name_by_part"] = binding["bones"]
        # Stored in Armature space, independent of any frame/scene placement.
        # Older .blend bindings are calibrated lazily without touching IK or
        # their Actions. An FBX-style corrective object rotation is not motion.
        result["source_basis"] = binding.get("source_basis") or [
            list(row) for row in character_basis(actor, result)]
        return result
    return decode_metadata(actor)


def template(reference=None):
    source = decode_metadata(reference) if reference else player_placeholder_payload()
    validate_rig_payload(source).require_valid()
    root = next(p for p in source["parts"] if p["id"] == source["root_part_id"])
    controlled = {source["root_part_id"]} | {m["part1_id"] for m in source["motors"]}
    return {
        "protocol_version": 1, "kind": "rig", "coordinate_space": "SCENE_LOCAL",
        "correlation_id": str(uuid.uuid4()), "rig_id": source["rig_id"],
        "name": source["name"], "root_part_id": source["root_part_id"],
        "parts": [{"id": p["id"], "name": p["name"], "class_name": "Part",
                   "size": p["size"], "cframe": local_cframe(root["cframe"], p["cframe"])}
                  for p in source["parts"] if p["id"] in controlled],
        "motors": deepcopy(source["motors"]),
    }


def _name(value):
    value = re.sub(r"^(def|org|mixamorig|bip001|bip01)[_.: -]*", "", value.casefold())
    return re.sub(r"[^a-zа-я0-9]", "", value)


def guess_bones(rig, actor):
    aliases = {
        "humanoidrootpart": ("humanoidrootpart", "hips", "pelvis", "torso", "root"),
        "torso": ("torso", "spine2", "chest", "spine", "spine001", "hips"),
        "head": ("head", "голова"),
        "leftarm": ("leftarm", "upperarml", "armleft", "larm"),
        "rightarm": ("rightarm", "upperarmr", "armright", "rarm"),
        "leftleg": ("leftleg", "thighl", "uplegl", "leftupleg", "lleg"),
        "rightleg": ("rightleg", "thighr", "uplegr", "rightupleg", "rleg"),
    }
    by_name = {}
    for bone in sorted(actor.data.bones, key=lambda b: not b.use_deform):
        by_name.setdefault(_name(bone.name), bone.name)
    result = {}
    for part in rig["parts"]:
        for candidate in aliases.get(_name(part["name"]), (_name(part["name"]),)):
            if candidate in by_name:
                result[part["id"]] = by_name[candidate]
                break
    return result


def rig_dependencies(actor, *, for_placement=False):
    """Include separate controls and skin. Placement leaves external surfaces in place."""
    result, pending = {actor}, [actor]
    candidates = {obj for obj in bpy.context.scene.objects if obj.type != "CAMERA"
                  and obj.get("rrb_scene_role") not in {"ORIGIN", "CAMERA_HELPER", "CAMERA_FRAME", "RIG_BINDING_HELPER", "ENVIRONMENT", "PROP", "PROP_VISUAL"}
                  and obj.get("rrb_actor_role") != "ANIMATED_PROP"}
    while pending:
        obj = pending.pop()
        related = set()

        def add_target(target):
            if isinstance(target, bpy.types.Object) and target in candidates and (
                not for_placement or target.type in {"ARMATURE", "EMPTY"}
            ):
                related.add(target)

        groups = [obj.constraints, obj.modifiers]
        if obj.type == "ARMATURE":
            groups.extend(bone.constraints for bone in obj.pose.bones)
        for group in groups:
            for item in group:
                if for_placement and item.type in {"FLOOR", "SHRINKWRAP"}:
                    continue
                for field in ("target", "pole_target", "object"):
                    add_target(getattr(item, field, None))
                if for_placement and item.type == "ARMATURE":
                    for target in getattr(item, "targets", ()):
                        add_target(target.target)
        for owner in (obj, obj.data):
            animation = getattr(owner, "animation_data", None)
            if animation:
                for curve in animation.drivers:
                    for variable in curve.driver.variables:
                        if not for_placement or variable.type in {"TRANSFORMS", "ROTATION_DIFF", "LOC_DIFF"}:
                            for target in variable.targets:
                                add_target(target.id)
        visual_types = {"MESH", "CURVE", "CURVES", "SURFACE", "META"} if for_placement else {"MESH"}
        related.update(visual for visual in candidates if visual.type in visual_types and (
            any(mod.type == "ARMATURE" and mod.object == obj for mod in visual.modifiers)
            or any(getattr(constraint, "target", None) == obj and (
                not for_placement or constraint.type in {"CHILD_OF", "COPY_LOCATION", "COPY_TRANSFORMS"}
            ) for constraint in visual.constraints)))
        for target in related - result:
            result.add(target)
            pending.append(target)
    return result


def connect_hierarchy(actor, origin):
    # Reparent the existing rig's outer group, retaining its Actions and its
    # controls/meshes hierarchy. The original Armature and IK are not rebuilt.
    root = actor
    while root.parent and root.parent != origin:
        if root.parent.get("rrb_scene_role") == "ORIGIN":
            raise ValueError(tr('Риг уже принадлежит другой катсцене'))
        root = root.parent
    if root.parent == origin:
        return
    basis = root.matrix_basis.copy()
    root.parent = origin
    root.matrix_parent_inverse = origin.matrix_world.inverted()
    root.matrix_basis = basis
    root["rrb_attachment_scene"] = origin["rrb_scene_id"]


def character_basis(actor, rig):
    """Align humanoid rest axes, rather than assuming Armature-local Z is up.

    Bone roll and the direction of a control bone are arbitrary in third-party
    rigs. The head/torso and left/right rest positions provide stable axes.
    Non-humanoid templates retain their existing frame if there is no such
    semantic information; no corrective transform is guessed from animation.
    """
    parts = {_name(p["name"]): p for p in rig["parts"]}
    names = rig["bone_name_by_part"]

    def axes(source):
        def point(part):
            if source:
                return actor.data.bones[names[part["id"]]].head_local
            return Matrix(roblox_to_blender_matrix(part["cframe"], 1)).translation

        head = next((parts[n] for n in ("head", "голова") if n in parts), None)
        center = next((parts[n] for n in ("humanoidrootpart", "torso", "lowertorso", "hips", "pelvis") if n in parts), None)
        if head is None or center is None:
            return None
        up = point(head) - point(center)
        if up.length < 1e-6:
            return None
        up.normalize()
        right = None
        for left_name, right_name in (("leftarm", "rightarm"), ("leftupperarm", "rightupperarm"),
                                     ("leftleg", "rightleg"), ("leftupperleg", "rightupperleg")):
            if left_name in parts and right_name in parts:
                candidate = point(parts[right_name]) - point(parts[left_name])
                candidate -= up * candidate.dot(up)
                if candidate.length > 1e-6:
                    right = candidate.normalized()
                    break
        if right is None:
            return None  # A head/root pair alone cannot disambiguate facing.
        forward = up.cross(right).normalized()
        return Matrix((right, forward, up)).transposed()

    source, target = axes(True), axes(False)
    return (source @ target.transposed()).to_4x4() if source is not None and target is not None else Matrix.Identity(4)


def bind(origin, actor, rig, bones):
    from .cinematic_scene import remember_member

    if actor.type != "ARMATURE":
        raise ValueError(tr('Выберите Armature вашего игрока'))
    if actor.get("rrb_scene_id") not in {None, origin["rrb_scene_id"]}:
        raise ValueError(tr('Риг уже принадлежит другой катсцене'))
    missing = [p["name"] for p in rig["parts"] if not isinstance(bones.get(p["id"]), str)
               or bones[p["id"]] not in actor.data.bones]
    if missing:
        raise ValueError(tr('Укажите кости для частей: ') + ", ".join(missing))
    validate_rig_payload(rig).require_valid()
    dependencies = rig_dependencies(actor)
    # Validate all attachments before touching the first parent. A control
    # from another cutscene must not leave half of this rig reparented.
    for obj in dependencies:
        cursor = obj
        while cursor.parent and cursor.parent != origin:
            if cursor.parent.get("rrb_scene_role") == "ORIGIN":
                raise ValueError(tr('{}: зависимость рига принадлежит другой катсцене', obj.name))
            cursor = cursor.parent
    connect_hierarchy(actor, origin)
    # Third-party rigs may keep skin meshes and IK/pole target objects outside
    # the Armature's parent group. They must follow the same placement frame.
    for obj in dependencies - {actor}:
        connect_hierarchy(obj, origin)
    calibrated = {**rig, "bone_name_by_part": bones}
    actor[KEY] = json.dumps({"version": 3, "rig": rig, "bones": bones,
                            "source_basis": [list(row) for row in character_basis(actor, calibrated)]}, ensure_ascii=False)
    actor["rrb_scene_id"], actor["rrb_scene_role"] = origin["rrb_scene_id"], "ACTOR"
    actor["rrb_scene_object_id"] = actor.get("rrb_scene_object_id") or str(uuid.uuid4())
    actor["rrb_actor_role"] = "PLAYER_PLACEHOLDER"
    actor["rrb_external_member"] = True
    actor["rrb_stud_scale"] = origin["rrb_stud_scale"]
    remember_member(origin, actor)
    bpy.context.view_layer.update()


def parts_at_frame(actor, rig, scale):
    """Target rest joints plus evaluated source rotation/translation deltas."""
    evaluated = actor.evaluated_get(bpy.context.evaluated_depsgraph_get())
    names = rig["bone_name_by_part"]
    world_rotation = evaluated.matrix_world.to_quaternion().normalized()
    source_basis = Matrix(rig["source_basis"]).to_quaternion().normalized()
    source_size = evaluated.matrix_world.to_scale()
    if min(source_size) <= 0 or max(source_size)-min(source_size) > 1e-4:
        raise ValueError(tr('{}, кадр {}: риг должен иметь положительный равномерный масштаб', actor.name, bpy.context.scene.frame_current))
    source_scale = source_size[0]
    rotations = {}
    for part in rig["parts"]:
        name = names[part["id"]]
        pose = evaluated.pose.bones.get(name)
        rest = evaluated.data.bones.get(name)
        if pose is None or rest is None:
            raise ValueError(tr('У рига {} отсутствует кость {}', actor.name, name))
        delta = pose.matrix.to_quaternion().normalized() @ rest.matrix_local.to_quaternion().normalized().inverted()
        target_rest = Matrix(roblox_to_blender_matrix(part["cframe"], scale)).to_quaternion()
        rotations[part["id"]] = world_rotation @ delta @ source_basis @ target_rest
    root_id = rig["root_part_id"]
    root = rotations[root_id].to_matrix().to_4x4()
    root.translation = (evaluated.matrix_world @ evaluated.pose.bones[names[root_id]].matrix).translation
    result = {root_id: root}
    pending = list(rig["motors"])
    while pending:
        progressed = False
        for motor in pending[:]:
            if motor["part0_id"] not in result:
                continue
            parent = result[motor["part0_id"]]
            c0, c1 = (Matrix(roblox_to_blender_matrix(motor[k], scale)) for k in ("c0", "c1"))
            child = rotations[motor["part1_id"]].to_matrix().to_4x4()
            child.translation = (parent @ c0).translation - child.to_3x3() @ c1.translation
            # Third-party output rigs often move Torso/Head with Child Of or
            # Copy Location from a separate control Armature. Retain this
            # displacement rather than reconstructing a stationary skeleton.
            source_parent = evaluated.pose.bones[names[motor["part0_id"]]]
            source_child = evaluated.pose.bones[names[motor["part1_id"]]]
            parent_point = (evaluated.matrix_world @ source_parent.matrix).translation
            child_point = (evaluated.matrix_world @ source_child.matrix).translation
            parent_delta = (world_rotation @ source_parent.matrix.to_quaternion().normalized()
                            @ source_parent.bone.matrix_local.to_quaternion().normalized().inverted())
            rest_spacing = source_child.bone.head_local - source_parent.bone.head_local
            child.translation += child_point - parent_point - parent_delta @ (rest_spacing * source_scale)
            result[motor["part1_id"]] = child
            pending.remove(motor)
            progressed = True
        if not progressed:
            raise ValueError(tr('Целевой Motor6D-скелет содержит цикл или отсоединённые части'))
    return result


def source_parts_at_frame(actor, rig, scale):
    if "skin_origin" not in rig:
        return parts_at_frame(actor, rig, scale)
    evaluated = actor.evaluated_get(bpy.context.evaluated_depsgraph_get())
    world = evaluated.matrix_world
    basis = Matrix(rig["source_basis"]).to_quaternion()
    root_id = rig["root_part_id"]
    mesh = (world.to_quaternion() @ basis).to_matrix().to_4x4()
    mesh.translation = world @ Vector(rig["skin_origin"])
    result = {root_id: mesh}
    rest = {p["id"]: Matrix(roblox_to_blender_matrix(p["cframe"], scale)) for p in rig["parts"]}
    names = rig["bone_name_by_part"]
    children = {}
    for link in rig["motors"]:
        children.setdefault(link["part0_id"], []).append(link["part1_id"])
    queue = [root_id]
    for parent in queue:
        for child in children.get(parent, ()):
            bone = evaluated.pose.bones[names[child]]
            delta = bone.matrix.to_quaternion() @ bone.bone.matrix_local.to_quaternion().inverted()
            frame = (world.to_quaternion() @ delta @ basis @ rest[child].to_quaternion()).to_matrix().to_4x4()
            residual = bone.head - bone.bone.head_local
            if parent != root_id:
                parent_bone = evaluated.pose.bones[names[parent]]
                parent_delta = parent_bone.matrix.to_quaternion() @ parent_bone.bone.matrix_local.to_quaternion().inverted()
                residual = bone.head - parent_bone.head - parent_delta @ (bone.bone.head_local - parent_bone.bone.head_local)
            frame.translation = result[parent] @ (rest[parent].inverted() @ rest[child]).translation + world.to_3x3() @ residual
            result[child] = frame
            queue.append(child)
    return result


def export_action(actor, rig, *, sample_step, loop, priority, frame_range, scale=None, cinematic_frames=None):
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    start, end = frame_range
    scale = actor["rrb_stud_scale"] if scale is None else scale
    result = {"protocol_version": 1, "kind": "animation", "correlation_id": str(uuid.uuid4()),
              "rig_id": rig["rig_id"], "name": actor.name, "root_part_id": rig["root_part_id"],
              "fps": fps, "loop": loop, "priority": priority, "keyframes": []}
    writer = TrackWriter(result["keyframes"]) if cinematic_frames is not None else result["keyframes"]
    frames = cinematic_frames if cinematic_frames is not None else sample_frames(start, end, sample_step)
    joints = [(motor, Matrix(roblox_to_blender_matrix(motor["c0"], scale)).inverted(),
               Matrix(roblox_to_blender_matrix(motor["c1"], scale))) for motor in rig["motors"]]
    previous = scene.frame_current, scene.frame_subframe
    try:
        for frame in frames:
            scene.frame_set(frame)
            parts = source_parts_at_frame(actor, rig, scale)
            poses = []
            for motor, c0_inverse, c1 in joints:
                transform = c0_inverse @ parts[motor["part0_id"]].inverted() @ parts[motor["part1_id"]] @ c1
                poses.append({"part_id": motor["part1_id"], "transform": _components(transform, scale)})
            writer.append({"frame": frame, "time": round((frame-start)/fps, 9), "poses": poses})
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
    return result


def camera_bones(actor):
    names = {_name(b.name): b.name for b in actor.data.bones}
    if is_foreign(actor) or actor.get("rrb_metadata_zlib_b64"):
        rig = metadata(actor)
        head = next((p["id"] for p in rig["parts"] if _name(p["name"]) in {"head", "голова"}), None)
        return rig["bone_name_by_part"].get(head, "") or names.get("head", ""), rig["bone_name_by_part"].get(rig["root_part_id"], "")
    # Match names rather than the fresh preset's IDs.
    head = names.get("head", "")
    root = next((names[n] for n in ("humanoidrootpart", "hips", "pelvis", "root") if n in names), "")
    return head, root
