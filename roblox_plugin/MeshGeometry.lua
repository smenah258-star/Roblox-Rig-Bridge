-- Convert EditableMesh's sparse IDs into packet-local indices without welding
-- coincident vertices or merging corner attributes across seams.
local Geometry = {}

local function corners(faces, readIds, readValue)
	local values, indices, lookup = {}, {}, {}
	for i, faceId in faces do
		local ids, face = readIds(faceId), {}
		for corner = 1, 3 do
			local id = ids[corner]
			local index = if id then lookup[id] else nil
			if index == nil and id then
				local value = readValue(id)
				index = if value then #values else -1
				if value then table.insert(values, value) end
				lookup[id] = index
			end
			face[corner] = index or -1
		end
		indices[i] = face
	end
	return if #values > 0 then {values = values, corners = indices} else nil
end

local function readSkin(mesh, vertices, bindings, warn)
	local byName = {}
	for bone in bindings.ids do
		local list = byName[bone.Name] or {}
		table.insert(list, bone)
		byName[bone.Name] = list
	end
	local resolved, inherited = {}, {}
	local function resolve(id)
		if resolved[id] then return resolved[id] end
		local name = mesh:GetBoneName(id)
		local list = byName[name]
		if list and #list == 1 then
			resolved[id] = bindings.ids[list[1]]
			return resolved[id]
		end
		local parentId = mesh:GetBoneParent(id)
		local parent = if parentId ~= 0 then resolve(parentId) else bindings.hostId
		local match
		for _, candidate in list or {} do
			local ancestor = candidate:FindFirstAncestorWhichIsA("Bone")
			if (bindings.ids[ancestor] or bindings.hostId) == parent then
				assert(not match, "Ambiguous bone: " .. name)
				match = candidate
			end
		end
		-- Roblox assets can include a mesh-pivot influence or virtual bones
		-- without an animatable Bone instance. They follow their bound parent.
		if not match and name ~= bindings.hostName then inherited[name] = true end
		resolved[id] = if match then bindings.ids[match] else parent
		return resolved[id]
	end
	local palette, byNode, weights = {}, {}, {}
	for i, vertex in vertices do
		local ids, amounts = mesh:GetVertexBones(vertex), mesh:GetVertexBoneWeights(vertex)
		assert(#ids == #amounts, "Inconsistent vertex influence count")
		local row, influences = {}, {}
		for j, id in ids do
			local weight = amounts[j]
			if weight > 0 then
				local node = resolve(id)
				local index = byNode[node]
				if index == nil then
					index = #palette
					table.insert(palette, node)
					byNode[node] = index
				end
				if influences[index] then
					influences[index][2] = math.min(1, influences[index][2] + weight)
				else
					influences[index] = {index, weight}
					table.insert(row, influences[index])
				end
			end
		end
		weights[i] = row
	end
	assert(#palette > 0, "EditableMesh returned no vertex influences")
	if next(inherited) then
		local names = {}
		for name in inherited do table.insert(names, name) end
		table.sort(names)
		warn("Bone → parent (no matching Bone instance): " .. table.concat(names, ", "))
	end
	return {bones = palette, weights = weights}
end

function Geometry.Read(mesh, scale, offset, bindings, warn)
	local vertexIds, faceIds = mesh:GetVertices(), mesh:GetFaces()
	assert(#vertexIds > 0 and #faceIds > 0, "EditableMesh returned no triangles")
	local vertices, faces, lookup = {}, {}, {}
	for i, id in vertexIds do
		local p = mesh:GetPosition(id) * scale + offset
		vertices[i], lookup[id] = {p.X, p.Y, p.Z}, i - 1
	end
	for i, id in faceIds do
		local ids = mesh:GetFaceVertices(id)
		assert(#ids == 3, "Expected a triangular mesh")
		faces[i] = {assert(lookup[ids[1]]), assert(lookup[ids[2]]), assert(lookup[ids[3]])}
	end
	local result = {vertices = vertices, faces = faces, smooth = true}
	local function optional(label, read)
		local ok, value = pcall(read)
		if ok then result[label] = value else warn(label .. ": " .. tostring(value)) end
	end
	optional("uvs", function()
		local uv = corners(faceIds, function(id) return mesh:GetFaceUVs(id) end, function(id)
			local v = mesh:GetUV(id)
			return if v then {v.X, v.Y} else nil
		end)
		if not uv then return nil end
		for _, face in uv.corners do
			for i, index in face do face[i] = uv.values[index + 1] or {0, 0} end
		end
		return uv.corners
	end)
	optional("normals", function()
		return corners(faceIds, function(id) return mesh:GetFaceNormals(id) end, function(id)
			local n = mesh:GetNormal(id)
			if not n then return nil end
			local normal = Vector3.new(if scale.X ~= 0 then n.X / scale.X else 0,
				if scale.Y ~= 0 then n.Y / scale.Y else 0, if scale.Z ~= 0 then n.Z / scale.Z else 0)
			if normal.Magnitude == 0 then return nil end
			normal = normal.Unit
			return {normal.X, normal.Y, normal.Z}
		end)
	end)
	optional("colors", function()
		return corners(faceIds, function(id) return mesh:GetFaceColors(id) end, function(id)
			local color = mesh:GetColor(id)
			return if color then {color.R, color.G, color.B, mesh:GetColorAlpha(id) or 1} else nil
		end)
	end)
	if bindings then
		local ok, bones = pcall(function() return mesh:GetBones() end)
		if bindings.shared and ok and type(bones) == "table" and #bones == 0 then
			result.rigid = true
		else
			optional("skin", function() return readSkin(mesh, vertexIds, bindings, warn) end)
		end
	end
	-- Mirrored FileMeshes need opposite winding. Keep all corner attributes
	-- attached to the same vertices, including split normals and seams.
	if scale.X * scale.Y * scale.Z < 0 then
		for _, layer in {faces, result.uvs, result.normals and result.normals.corners,
			result.colors and result.colors.corners} do
			for _, face in layer do face[2], face[3] = face[3], face[2] end
		end
	end
	return result
end

return Geometry
