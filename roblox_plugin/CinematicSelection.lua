--!strict
-- Both plugin-created references and ordinary Explorer children are supported.
local Selection = {}

function Selection.IsEffect(object: Instance): boolean
	return object:IsA("ParticleEmitter") or object:IsA("Beam") or object:IsA("Trail")
end

-- Visual IDs are assigned by the scene exporter. Wheels and other siblings
-- often share a name, so names and the order of GetDescendants are unsafe.
function Selection.PropRestKey(part: Instance): string?
	local id=part:GetAttribute("RRB_VisualId")
	if type(id)~="string" or #id>80 or not id:match("^vis%-[%w%-]+$") then return nil end
	return "RRB_Rest_"..string.gsub(id,"%-","_")
end

-- Only explicitly linked local cues can invoke BindableEvents. A reused
-- marker ID after a rename or channel change must not call an old target.
function Selection.CueKey(event: any): string
	return "RRB_LocalCue_"..tostring(event.id)
end

function Selection.CueLink(bindings: any, event: any): any
	if not bindings or (event.channel~="VISUAL" and event.channel~="CAMERA") then return nil end
	local link=bindings:FindFirstChild(Selection.CueKey(event))
	if link and link:IsA("ObjectValue") and link:GetAttribute("RRB_LocalCue")==event.channel
		and link:GetAttribute("RRB_CueName")==event.name and link:GetAttribute("RRB_Generated")==true then
		return link
	end
	return nil
end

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
		local media=role=="Lights" or role=="Sounds" or role=="VFX"
		if not seen[child] and ((not media and (child:IsA("Model") or child:IsA("BasePart") or child:IsA("Folder")))
			or (role=="Sounds" and child:IsA("Sound")) or (role=="Lights" and child:IsA("Light"))
			or (role=="VFX" and Selection.IsEffect(child))) then
			table.insert(result, {link=child, object=child})
			seen[child] = true
		end
	end
	return result
end

-- Explicit media references can be outside the scene geometry.
-- Mask only sources that actually have an exported replacement track.
function Selection.Media(scene: any, data: any): {any}
	local result,ids={},{}
	if not scene then return result end
	for _,entry in data.lights or {} do ids[entry.id]=true end
	for _,entry in data.effects or {} do ids[entry.id]=true end
	for _,cue in data.sounds or {} do if cue.source_id then ids[cue.source_id]=true end end
	for _,role in {"Lights","Sounds","VFX"} do
		for _,entry in Selection.Entries(scene,role) do
			local object=entry.object
			if object and ((object:IsA("Light") and ids[object:GetAttribute("RRB_LightId")])
				or (Selection.IsEffect(object) and ids[object:GetAttribute("RRB_VFXId")])
				or (object:IsA("Sound") and ids[entry.link:GetAttribute("RRB_ObjectId")])) then
				table.insert(result,object)
			end
		end
	end
	return result
end

return Selection
