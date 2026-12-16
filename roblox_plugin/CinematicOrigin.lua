--!strict
-- A virtual frame follows one deterministic source pivot, never a helper Part.
local Origin = {}
Origin.Policy = "SCENE_PIVOT_V2"

function Origin.Frame(scene: any, object: any): any
	if object:IsA("Model") then return object:GetPivot() end
	-- A decorative MeshPart's axes are not the room's axes. In a loose selection,
	-- use the logical scene rotation, including deliberate scene PivotTo rotation.
	-- Old exports saved the arbitrary part rotation into WorldPivot: migrate that
	-- case to upright once, then persist the new policy on a successful export.
	local pivot = scene:GetPivot()
	local rotation = if scene:GetAttribute("RRB_OriginPolicy") == Origin.Policy then pivot.Rotation else pivot:ToObjectSpace(pivot)
	return rotation + object.CFrame.Position
end

function Origin.Choose(entries: any): any
	local expanded = {}
	for _, entry in entries do
		if entry.object and entry.object.Parent then
			if entry.object:IsA("Folder") then
				for _, object in entry.object:GetDescendants() do
					if object:IsA("Model") or object:IsA("BasePart") then
						table.insert(expanded, {object=object, link=entry.link})
					end
				end
			else table.insert(expanded, entry) end
		end
	end
	local included = {}
	for _, entry in expanded do included[entry.object] = true end
	local candidates = {}
	for _, entry in expanded do
		local object = entry.object
		if object and object.Parent and (object:IsA("Model") or object:IsA("BasePart")) then
			local nested = false
			local parent = object.Parent
			-- Walk ancestors instead of comparing every pair in a large room.
			while parent do
				if included[parent] then nested = true; break end
				parent = parent.Parent
			end
			if not nested then table.insert(candidates, entry) end
		end
	end
	table.sort(candidates, function(a: any, b: any)
		if a.object:IsA("Model") ~= b.object:IsA("Model") then return a.object:IsA("Model") end
		local ap, bp = a.object:GetFullName(), b.object:GetFullName()
		if ap ~= bp then return ap < bp end
		return tostring(a.link:GetAttribute("RRB_ObjectId")) < tostring(b.link:GetAttribute("RRB_ObjectId"))
	end)
	return candidates[1]
end

function Origin.Resolve(scene: any, groups: any): (any, any)
	local sourceId = scene:GetAttribute("RRB_OriginReferenceId")
	for _, entries in groups do
		for _, entry in entries do
			if entry.link:GetAttribute("RRB_ObjectId") == sourceId and entry.object and entry.object.Parent then
				local resolved = Origin.Choose({entry})
				if resolved then return Origin.Frame(scene, resolved.object), resolved end
			end
		end
	end
	for _, entries in groups do
		local entry = Origin.Choose(entries)
		if entry then return Origin.Frame(scene, entry.object), entry end
	end
	return scene:GetPivot(), nil
end

function Origin.PlaybackFrame(scene: any): any
	-- Export stores the authoring frame on the logical scene Model. Do not
	-- rediscover it from a live prop or character after gravity or idle animation
	-- has already moved that source. Procedural rooms pass their own anchor.
	local saved=scene:GetAttribute("RRB_VirtualOrigin")
	return saved or scene:GetPivot()
end

return Origin
