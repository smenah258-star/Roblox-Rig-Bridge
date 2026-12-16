local host = require("./cinematic_host")
local Retarget = require("../../roblox_plugin/RigRetarget")
local CFrame, Vector3 = host.CFrame, host.Vector3
local environment = getfenv(Retarget.Prepare)
environment.CFrame, environment.Vector3 = CFrame, Vector3

local root = {Name = "HumanoidRootPart"}
local graph = {root = root, children = {}}
local motors = {}
local function joint(parent, name, c0, c1)
	local part = {Name = name}
	local motor = {Part0 = parent, Part1 = part, C0 = c0, C1 = c1 or CFrame.identity}
	graph.children[parent] = graph.children[parent] or {}
	table.insert(graph.children[parent], motor)
	table.insert(motors, motor)
	return part
end

local waist = joint(root, "LowerTorso", CFrame.new(0, -0.2, 0))
local chest = joint(waist, "UpperTorso", CFrame.new(0, 0.4, 0))
local head = joint(chest, "Head", CFrame.new(0, 1.1, 0), CFrame.new(0, -0.2, 0))
local left = joint(chest, "LeftUpperArm", CFrame.new(-1, 0.8, 0) * CFrame.Angles(0, 0, 0.25))
joint(chest, "RightUpperArm", CFrame.new(1, 0.8, 0) * CFrame.Angles(0, 0, -0.25))
local hand = joint(left, "LeftHand", CFrame.new(0, -1.3, 0), CFrame.Angles(0, 0.3, 0))

local names = {
	[waist] = "mixamorig:Hips", [chest] = "DEF-chest", [head] = "Head",
	[left] = "DEF-upper_arm.L", [hand] = "wrist_01",
}
local clip = {bones = {}, keyframes = {}, kind = "retarget_animation"}
local sourceFrame = CFrame.new(9, -5, 2) * CFrame.Angles(0.31, 0.65, -0.30)
local function frameComponents(jointFrame)
	return { (sourceFrame * CFrame.new(jointFrame.Position * 0.5) * jointFrame.Rotation):GetComponents() }
end
table.insert(clip.bones, {name = root.Name, rest = frameComponents(CFrame.identity), deform = true})
-- Mimic an exact-name deformation bone plus a similarly named IK control.
table.insert(clip.bones, {name = "HEAD", rest = frameComponents(CFrame.identity), deform = false})
local rest = {[root] = CFrame.identity}
for _, motor in motors do
	local id = motor.Part1
	local restJoint = rest[motor.Part0] * motor.C0
	rest[id] = restJoint * motor.C1:Inverse()
	clip.bones[#clip.bones + 1] = {
		name = names[id] or id.Name, rest = frameComponents(restJoint), deform = true,
		target_part = if id == hand then "LeftHand" else nil,
	}
end

local targetMotion = {
	[waist] = CFrame.new(0, 0.15, 0) * CFrame.Angles(0.14, -0.26, 0.12),
	[left] = CFrame.new(0.06, 0, 0) * CFrame.Angles(-0.38, 0.8, 0.5),
	[hand] = CFrame.Angles(0.4, 0.1, -0.15),
}
for _, time in {0, 1} do
	local poses = {
		{part_id = root.Name, transform = frameComponents(CFrame.new(2, 1, -4))},
		{part_id = "HEAD", transform = frameComponents(CFrame.Angles(0, 0, 2))},
	}
	local animated = {[root] = CFrame.new(2, 1, -4)}
	for _, motor in motors do
		local id = motor.Part1
		local transform = if time == 0 then CFrame.identity else (targetMotion[id] or CFrame.identity)
		local jointFrame = animated[motor.Part0] * motor.C0 * transform
		animated[id] = jointFrame * motor.C1:Inverse()
		table.insert(poses, {part_id = names[id] or id.Name, transform = frameComponents(jointFrame)})
	end
	table.insert(clip.keyframes, {time = time, poses = poses})
end

local result, parts, _, rootId = Retarget.Prepare(graph, clip)
assert(parts[rootId] == root)
for index, keyframe in result.keyframes do
	assert(#keyframe.poses == #motors)
	for _, pose in keyframe.poses do
		local part = parts[pose.part_id]
		local expected = if index == 2 then (targetMotion[part] or CFrame.identity) else CFrame.identity
		local values = {expected:GetComponents()}
		for component, actual in pose.transform do
			assert(math.abs(actual - values[component]) < 1e-5, part.Name .. " component " .. component)
		end
	end
end

local oldName = clip.bones[#clip.bones].target_part
clip.bones[#clip.bones].target_part = "OtherPart"
local ok, message = pcall(Retarget.Prepare, graph, clip)
assert(not ok and string.find(message, "LeftHand", 1, true), "Report the unmatched part")
clip.bones[#clip.bones].target_part = oldName

print("RRB_RIG_RETARGET_OK: part names, aliases, overrides, joint axes, scale and motion")
