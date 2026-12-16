-- Fit a baked Blender pose to the selected Model's Motor6D rest skeleton.
local Retarget = {}

local aliases = {
	humanoidrootpart = {"root", "rootmotion"},
	lowertorso = {"hips", "pelvis", "lowerbody", "lowtorso"},
	uppertorso = {"chest", "upperbody", "uptorso", "spine2", "spine02", "spine1", "spine001", "spine"},
	torso = {"chest", "spine", "body"},
	head = {"cranium"},
}

for _, side in {"left", "right"} do
	local short = side:sub(1, 1)
	local names = {
		upperarm = {"upperarm", "arm"},
		lowerarm = {"lowerarm", "forearm"},
		hand = {"hand", "wrist"},
		upperleg = {"upperleg", "upleg", "thigh"},
		lowerleg = {"lowerleg", "leg", "shin", "calf"},
		foot = {"foot", "ankle"},
	}
	for segment, terms in names do
		local candidates = {}
		for _, term in terms do
			table.insert(candidates, side .. term)
			table.insert(candidates, term .. short)
			table.insert(candidates, short .. term)
		end
		aliases[side .. segment] = candidates
	end
end

local function normalized(name)
	local base = (name:match("[^:|]+$") or name):lower()
	base = base:gsub("^mixamorig", ""):gsub("^bip0?0?1", "")
	base = base:gsub("^def[%s_.-]+", ""):gsub("^org[%s_.-]+", "")
	return (base:gsub("[^%w]", ""))
end

local function matchBone(partName, bones, used)
	local name = normalized(partName)
	local alternatives = aliases[name] or {}
	local best, bestRank, tied = nil, math.huge, false
	for _, bone in bones do
		if used[bone.name] then continue end
		local rank
		if bone.target_part then
			if bone.target_part == partName then rank = 0 end
		elseif bone.name == partName then
			rank = 2
		elseif bone.normalized == name then
			rank = 4
		else
			local index = table.find(alternatives, bone.normalized)
			if index then rank = 6 + 2 * index end
		end
		if rank then
			rank += if bone.deform then 0 else 1
			if rank < bestRank then
				best, bestRank, tied = bone, rank, false
			elseif rank == bestRank then
				tied = true
			end
		end
	end
	return if tied then nil else best, tied
end

local function bodyAxes(head, hips, left, right)
	if not (head and hips and left and right) then return nil end
	local up = head - hips
	if up.Magnitude < 1e-5 then return nil end
	up = up.Unit
	local across = right - left
	across -= up * across:Dot(up)
	if across.Magnitude < 1e-5 then return nil end
	across = across.Unit
	return CFrame.fromMatrix(Vector3.zero, across, up, across:Cross(up))
end

local function bodyCalibration(partsByName, source, targetJoints)
	local head = partsByName.head
	local hips = partsByName.lowertorso or partsByName.torso
	local left = partsByName.leftupperarm or partsByName.leftarm
	local right = partsByName.rightupperarm or partsByName.rightarm
	if not (source[head] and source[hips] and source[left] and source[right]) then
		return CFrame.identity, 1
	end
	local origin, top = source[hips].rest.Position, source[head].rest.Position
	local targetOrigin, targetTop = targetJoints[hips], targetJoints[head]
	local basisFrom = bodyAxes(top, origin, source[left].rest.Position, source[right].rest.Position)
	local basisTo = bodyAxes(targetTop, targetOrigin, targetJoints[left], targetJoints[right])
	if not basisFrom or not basisTo then return CFrame.identity, 1 end
	return basisTo * basisFrom:Inverse(), (targetTop - targetOrigin).Magnitude / (top - origin).Magnitude
end

-- The mesh origin isn't an animation bone in the source Armature. Derive the
-- source-to-mesh basis from corresponding rest joints, including non-humanoids.
local function skinCalibration(ordered, source, rest)
	local anchor
	for _, part in ordered do if source[part] then anchor = part; break end end
	local first = source[anchor].rest
	local target = rest[anchor]
	local primary, span = nil, 0
	for _, part in ordered do
		if not source[part] then continue end
		local length = (source[part].rest.Position - first.Position).Magnitude
		if length > span and (rest[part].Position - target.Position).Magnitude > 1e-7 then primary, span = part, length end
	end
	if span < 1e-7 then return target.Rotation * first.Rotation:Inverse(), 1 end
	local a = source[primary].rest.Position - first.Position
	local b = rest[primary].Position - target.Position
	local sideA, sideB, best = nil, nil, 0
	for _, part in ordered do
		if not source[part] then continue end
		local u, v = source[part].rest.Position - first.Position, rest[part].Position - target.Position
		local score = math.min(a.Unit:Cross(u).Magnitude / span, b.Unit:Cross(v).Magnitude / b.Magnitude)
		if score > best then sideA, sideB, best = u, v, score end
	end
	if best < 1e-5 then
		best = 0
		for _, axis in {Vector3.new(1,0,0), Vector3.new(0,1,0), Vector3.new(0,0,1)} do
			local u, v = first:VectorToWorldSpace(axis), target:VectorToWorldSpace(axis)
			local score = math.min(a.Unit:Cross(u).Magnitude, b.Unit:Cross(v).Magnitude)
			if score > best then sideA, sideB, best = u, v, score end
		end
	end
	local from = bodyAxes(a, Vector3.zero, Vector3.zero, sideA)
	local to = bodyAxes(b, Vector3.zero, Vector3.zero, sideB)
	return to * from:Inverse(), b.Magnitude / span
end

function Retarget.Prepare(graph, payload, translate)
	local t = translate or function(_ru, en) return en end
	local bones = table.create(#payload.bones)
	for index, bone in payload.bones do
		local rest = CFrame.new(table.unpack(bone.rest))
		bones[index] = {
			name = bone.name, normalized = normalized(bone.name), deform = bone.deform,
			target_part = bone.target_part, rest = rest, inverseRotation = rest.Rotation:Inverse(),
		}
	end

	local root = graph.root
	local meshRoot = graph.bones and #graph.bones > 0 and #graph.motors == 0
	local partsById, childrenById, partIds = {}, {}, {}
	local partsByName, source, used, missing = {}, {}, {}, {}
	local children = graph.children
	local ordered = {}
	local restRotations = {[root] = CFrame.identity}
	local targetJoints = {[root] = Vector3.zero}
	local queue = {root}
	local restParts = {[root] = CFrame.identity}
	while #queue > 0 do
		local part = table.remove(queue)
		local name = normalized(part.Name)
		partsByName[name] = partsByName[name] or part
		local id = tostring(#ordered + 1)
		table.insert(ordered, part)
		partIds[part], partsById[id] = id, part
		local matched, tied
		if part ~= root or not meshRoot then matched, tied = matchBone(part.Name, bones, used) end
		if matched then
			source[part], used[matched.name] = matched, true
		elseif part ~= root or tied then
			table.insert(missing, part.Name)
		end
		for index = #(children[part] or {}), 1, -1 do
			local motor = children[part][index]
			local joint = restParts[part] * motor.C0
			local child = motor.Part1
			local rest = joint * motor.C1:Inverse()
			restParts[child], restRotations[child], targetJoints[child] = rest, rest.Rotation, joint.Position
			table.insert(queue, child)
		end
	end
	assert(#missing == 0, t("Кости не сопоставлены однозначно: ", "Could not match bones unambiguously: ")
		.. table.concat(missing, ", ") .. t(
			". В Blender откройте «Сопоставление костей», укажите имя части Studio и повторите экспорт.",
			". In Blender, open Bone Mapping, enter the Studio part name, and export again."
		))
	assert(#ordered > 1, t("У выбранной модели нет привязанного дерева Motor6D",
		"The selected model has no connected Motor6D hierarchy"))

	local alignment, scale = bodyCalibration(partsByName, source, targetJoints)
	if meshRoot then alignment, scale = skinCalibration(ordered, source, restParts) end
	local inverseAlignment = alignment:Inverse()
	local joints = {}
	local usedBones = {}
	for _, part in ordered do
		if source[part] then table.insert(usedBones, source[part]) end
		for _, motor in children[part] or {} do
			local child = motor.Part1
			local childId = partIds[child]
			local parentId = partIds[part]
			childrenById[parentId] = childrenById[parentId] or {}
			table.insert(childrenById[parentId], childId)
			table.insert(joints, {
				part = child, id = childId, parent = part, c0 = motor.C0.Rotation, c1 = motor.C1.Rotation,
				bone = source[child], parentBone = source[part],
			})
		end
	end

	local result = table.clone(payload)
	result.bones = nil
	result.keyframes = table.create(#payload.keyframes)
	local transforms, deltas, rotations = {}, {}, {}
	for index, frame in payload.keyframes do
		for _, pose in frame.poses do
			if used[pose.part_id] then transforms[pose.part_id] = CFrame.new(table.unpack(pose.transform)) end
		end
		for _, bone in usedBones do
			deltas[bone.name] = transforms[bone.name].Rotation * bone.inverseRotation
		end
		-- The root Pose has weight zero in Roblox. Its movement supplies the
		-- source reference frame; the clip drives the joints below it.
		for _, part in ordered do
			local bone = source[part]
			rotations[part] = if bone then alignment * deltas[bone.name] * inverseAlignment * restRotations[part]
				else restRotations[part]
		end
		local poses = table.create(#joints)
		for jointIndex, joint in joints do
			local bone, parent = joint.bone, joint.parentBone
			local moved = transforms[bone.name].Position - bone.rest.Position
			if parent then
				local spacing = bone.rest.Position - parent.rest.Position
				moved = transforms[bone.name].Position - transforms[parent.name].Position
					- deltas[parent.name]:VectorToWorldSpace(spacing)
			end
			local socket = rotations[joint.parent] * joint.c0
			local translation = socket:VectorToObjectSpace(alignment:VectorToWorldSpace(moved) * scale)
			local rotation = socket:Inverse() * rotations[joint.part] * joint.c1
			poses[jointIndex] = {part_id = joint.id, transform = { (CFrame.new(translation) * rotation):GetComponents() }}
		end
		result.keyframes[index] = {time = frame.time, poses = poses}
	end
	return result, partsById, childrenById, partIds[root]
end

return Retarget
