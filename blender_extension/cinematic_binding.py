"""Rigid Roblox part frames shared by camera and prop attachments."""
from .ui_language import tr
from mathutils import Matrix, Vector
from .matrix_codec import roblox_to_blender_matrix


def part_frames(origin, actor, rig, identifiers, helper, _copy_constraint, _remove_constraint, PREFIX):
    scale = origin["rrb_stud_scale"]
    mapping = rig["bone_name_by_part"]
    part_by_id = {p["id"]: p for p in rig["parts"]}
    incoming = {m["part1_id"]: m for m in rig["motors"]}
    outputs, visiting = {}, set()

    def part_output(identifier):
        if identifier in outputs:
            return outputs[identifier]
        if identifier in visiting:
            raise ValueError(tr('Motor6D-скелет камеры содержит цикл'))
        visiting.add(identifier)
        name = mapping[identifier]
        rest = actor.data.bones[name].matrix_local
        raw = helper("Part_" + identifier + "_Bone", origin)
        raw.matrix_basis = Matrix.Identity(4)
        for constraint in list(raw.constraints):
            if constraint.name.startswith(PREFIX):
                _remove_constraint(raw, constraint)
        mesh_pivot = identifier == rig["root_part_id"] and "skin_origin" in rig
        if mesh_pivot:
            pivot = helper("Part_" + identifier + "_MeshPivot", actor)
            pivot.matrix_basis = Matrix.Translation(Vector(rig["skin_origin"]))
            _copy_constraint(raw, "COPY_LOCATION", pivot)
            calibration = Matrix(rig["source_basis"])
        elif rig.get("source_basis") is not None:
            target_rest = Matrix(roblox_to_blender_matrix(part_by_id[identifier]["cframe"], scale))
            calibration = (rest.to_quaternion().inverted() @ Matrix(rig["source_basis"]).to_quaternion()
                           @ target_rest.to_quaternion()).to_matrix().to_4x4()
            motor = incoming.get(identifier)
            if motor:
                socket = helper("Part_" + identifier + "_Socket", part_output(motor["part0_id"]))
                c0, c1 = (Matrix(roblox_to_blender_matrix(motor[k], scale)) for k in ("c0", "c1"))
                socket.matrix_basis = Matrix.Translation(c0.translation)
                _copy_constraint(raw, "COPY_LOCATION", socket)
                calibration = calibration @ Matrix.Translation(-c1.translation)
                if motor["part0_id"] == rig["root_part_id"] and "skin_origin" in rig:
                    expected = helper("Part_" + identifier + "_MeshRest", actor)
                    expected.matrix_basis = Matrix.Translation(actor.data.bones[name].head_local)
                else:
                    source_parent_name = mapping[motor["part0_id"]]
                    source_parent_rest = actor.data.bones[source_parent_name]
                    source_parent = helper("Part_" + identifier + "_SourceParent", origin)
                    source_parent.matrix_basis = Matrix.Identity(4)
                    _copy_constraint(source_parent, "COPY_LOCATION", actor, source_parent_name)
                    _copy_constraint(source_parent, "COPY_ROTATION", actor, source_parent_name)
                    expected = helper("Part_" + identifier + "_SourceExpected", source_parent)
                    expected.matrix_basis = Matrix.Identity(4)
                    spacing = source_parent_rest.matrix_local.to_quaternion().inverted() @ (
                        actor.data.bones[name].head_local - source_parent_rest.head_local)
                    for index in range(3):
                        driver = expected.driver_add("location", index).driver
                        for variable in list(driver.variables):
                            driver.variables.remove(variable)
                        variable = driver.variables.new()
                        variable.name, variable.type = "size", "TRANSFORMS"
                        target = variable.targets[0]
                        target.id, target.transform_type, target.transform_space = actor, "SCALE_X", "WORLD_SPACE"
                        driver.expression = f"size * {spacing[index]!r}"
                residual = helper("Part_" + identifier + "_SourceDelta", origin)
                residual.matrix_basis = Matrix.Identity(4)
                _copy_constraint(residual, "COPY_LOCATION", actor, name)
                subtract = _copy_constraint(residual, "COPY_LOCATION", expected, name=PREFIX+"SubtractExpected")
                subtract.use_offset = subtract.invert_x = subtract.invert_y = subtract.invert_z = True
                add = _copy_constraint(raw, "COPY_LOCATION", residual, name=PREFIX+"SourceDisplacement")
                add.use_offset = True
            else:
                _copy_constraint(raw, "COPY_LOCATION", actor, name)
        else:
            root_rest = Matrix(roblox_to_blender_matrix(part_by_id[rig["root_part_id"]]["cframe"], scale))
            part_rest = root_rest.inverted() @ Matrix(roblox_to_blender_matrix(part_by_id[identifier]["cframe"], scale))
            calibration = rest.inverted() @ part_rest
            _copy_constraint(raw, "COPY_LOCATION", actor, name)
        _copy_constraint(raw, "COPY_ROTATION", actor, "" if mesh_pivot else name)
        output = helper("Part_" + identifier, raw)
        output.matrix_basis = calibration
        outputs[identifier] = output
        visiting.remove(identifier)
        return output

    return {identifier: part_output(identifier) for identifier in identifiers}
