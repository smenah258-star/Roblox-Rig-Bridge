-- Runtime check against the exported Blender scene with distinct NPC sources.
local Host = require("./cinematic_host")
local Validation = require("../../roblox_plugin/CinematicValidation")
local Timeline = require("../../roblox_plugin/CinematicTimeline")
local data = require("../../artifacts/cinematic_mixed_sources_roundtrip")
local world = Host.New()
local CF = world.CFrame
world.services.RunService.client = true
local modules = world.instance("Folder", "Runtime")
world.script = world.instance("ModuleScript", "PlaybackAdapter", modules)
world.instance("ModuleScript", "CinematicTimeline", modules).Module = Timeline
world.instance("ModuleScript", "CinematicValidation", modules).Module = Validation
local Runtime = require("../../artifacts/cinematicruntime_factory")(world)
local Playback = require("../../artifacts/cinematicplayback_factory")(world)

Validation.Animation(data)
assert(not data.player_start and #data.actors >= 2, "Expected NPCs without a player rig")
local bindings = {Actors = {}, Props = {}, SourceAnchor = CF.identity}
local original = {}
local partTypes = {}
local actors = {}
for _, actor in data.actors do
	if actor.role ~= "ACTOR" then continue end
	table.insert(actors, actor)
	local model = world.instance("Model", "NPC", world.workspace)
	model.WorldPivot = CF.identity
	bindings.Actors[actor.id] = model
	local parts = {}
	for _, entry in actor.part_bindings do
		local part = world.instance("Part", entry.name, model)
		part:SetAttribute("RRB_PartId", entry.id)
		part.CFrame = CF.new(table.unpack(entry.rest_transform))
		parts[entry.id] = part
		original[part] = part.CFrame
		partTypes[entry.name] = true
	end
	for _, entry in actor.part_bindings do
		if entry.parent_id then
			local joint = world.instance("Motor6D", entry.name .. "Joint", model)
			joint.Part0, joint.Part1 = parts[entry.parent_id], parts[entry.id]
			joint.C0, joint.C1 = CF.new(table.unpack(entry.joint_c0)), CF.new(table.unpack(entry.joint_c1))
		end
	end
end
assert(#actors == 2 and partTypes.Torso and partTypes.UpperTorso, "R6 and R15 were not exported independently")
for _, prop in data.animated_props do
	local part = world.instance("Part", "Prop", world.workspace)
	bindings.Props[prop.id] = part
	original[part] = part.CFrame
end

local function near(a, b, message)
	for index = 1, 12 do assert(math.abs(a[index] - b[index]) < 2e-5, message) end
end
local anchor = CF.new(82, 4, -30) * CF.Angles(.2, .6, -.1)
local session = Playback.NewPrivate(data, anchor, bindings, Runtime)
assert(session.Bindings.Actors[actors[1].id] ~= session.Bindings.Actors[actors[2].id])
local camera = world.instance("Camera", "ViewerCamera", world.workspace)
for _, time in {0, data.duration * .5, data.duration} do
	session.Apply(time)
	local samples = Runtime.Sample(data, time)
	if #data.cameras > 0 then
		local view = samples.cameras[data.cameras[1].id]
		assert(not view.player_actor_id)
		Runtime.Apply(data, samples, anchor, {Camera = camera})
		near(camera.CFrame, anchor * view.cframe, "NPC camera placement depended on a player")
		assert(math.abs(camera.FieldOfView - view.field_of_view) < 1e-5)
	end
	for id, part in session.Bindings.Props do
		near(part.CFrame, anchor * samples.animated_props[id].cframe, "The prop track lost its baked attachment")
	end
	for _, actor in actors do
		local pose = Runtime.SamplePoses(actor.animation, time)
		local trackingId = actor.animation.root_part_id
		local expected = {[trackingId] = anchor * samples.actors[actor.id].cframe}
		local partData = {}
		for _, part in actor.part_bindings do partData[part.id] = part end
		local function getPart(id)
			if not expected[id] then
				local p = partData[id]
				expected[id] = getPart(p.parent_id) * CF.new(table.unpack(p.joint_c0))
					* (pose[id] or CF.identity) * CF.new(table.unpack(p.joint_c1)):Inverse()
			end
			return expected[id]
		end
		for _, object in session.Bindings.Actors[actor.id]:GetDescendants() do
			if object:IsA("BasePart") then
				near(object.CFrame, getPart(object:GetAttribute("RRB_PartId")), "A sampled joint used the wrong NPC source")
			end
		end
	end
end
session.Restore()
for part, value in original do near(part.CFrame, value, "Playback moved the original model") end
assert(not world.workspace:FindFirstChild("RRB_PrivateCinematic"))
print("RRB_CINEMATIC_MIXED_RUNTIME_OK: exported R6/R15 NPCs, independent bindings, exact sampled poses and cleanup")
