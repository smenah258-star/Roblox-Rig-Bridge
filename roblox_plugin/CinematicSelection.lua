--!strict
-- Both plugin-created references and ordinary Explorer children are supported.
local Selection = {}

function Selection.IsSkeletalProp(object: Instance?): boolean
	if not object or not (object:IsA("Model") or object:IsA("BasePart")) then return false end
	for _, joint in object:GetDescendants() do
		if joint:IsA("Bone") then
			local host = joint:FindFirstAncestorWhichIsA("BasePart")
			if host and (host == object or host:IsDescendantOf(object)) then return true end
		elseif joint:IsA("Motor6D") and object:IsA("Model") then
			local parent, child = joint.Part0, joint.Part1
			if parent and child and parent:IsDescendantOf(object) and child:IsDescendantOf(object) then
				return true
			end
		end
	end
	return false
end

function Selection.Entries(scene: any, role: string): {any}
	local group = scene:FindFirstChild(role)
	local result, seen = {}, {}
	if not group then return result end
	local children = group:GetChildren()
	-- Prefer existing reference IDs when a user also moved the source into the folder.
	for _, child in children do
		if child:IsA("ObjectValue") and (not child.Value or not seen[child.Value]) then
			table.insert(result, {link=child, object=child.Value})
			if child.Value then seen[child.Value] = true end
		end
	end
	for _, child in children do
		if not seen[child] and (child:IsA("Model") or child:IsA("BasePart") or child:IsA("Folder")) then
			table.insert(result, {link=child, object=child})
			seen[child] = true
		end
	end
	return result
end

return Selection
