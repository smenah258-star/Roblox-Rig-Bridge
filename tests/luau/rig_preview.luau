local Host = require("./cinematic_host")
local RigPreview = require("../../roblox_plugin/RigPreview")
local Playback = require("../../roblox_plugin/CinematicPlayback")
local Timeline = require("../../roblox_plugin/CinematicTimeline")

local world = Host.New()
local run = world.services.RunService
function run:IsEdit() return true end
local CF = world.CFrame
local modules = world.instance("Folder", "Plugin")
for name, value in {CinematicPlayback = Playback, CinematicTimeline = Timeline} do
	world.instance("ModuleScript", name, modules).Module = value
end
local playbackEnvironment = getfenv(Playback.NewPrivate)
for key, value in world do playbackEnvironment[key] = value end
local previewEnvironment = getfenv(RigPreview.New)
for key, value in world do previewEnvironment[key] = value end
previewEnvironment.script = {Parent = modules}
world.services.TweenService = {GetValue = function(_, alpha) return alpha ^ 3 end}
world.Enum.EasingStyle = {Cubic = "CUBIC"}
world.Enum.EasingDirection = {In = "IN"}

local model = world.instance("Model", "TestRig", world.workspace)
model.Archivable = false
local root = world.instance("Part", "Root", model)
model.PrimaryPart = root
root.CFrame = CF.new(8, 3, -2)
local function child(parent, name, offset)
	local part = world.instance("Part", name, parent)
	part.CFrame = parent.CFrame * offset
	local motor = world.instance("Motor6D", name .. "Motor", parent)
	motor.Part0, motor.Part1 = parent, part
	motor.C0, motor.C1 = offset, CF.identity
	return part
end
local branchA = child(root, "Left", CF.new(-1, 0, 0))
local branchB = child(root, "Right", CF.new(1, 0, 0))
local tipA = child(branchA, "Tip", CF.new(0, 0, -1))
local tipB = child(branchB, "Tip", CF.new(0, 0, -1))
tipA:SetAttribute("RRB_PartId", "duplicate-import-id")
tipB:SetAttribute("RRB_PartId", "duplicate-import-id")
tipA.LocalTransparencyModifier = 0.25
local handle = world.instance("Part", "Handle", model)
handle.CFrame = tipA.CFrame * CF.new(0, 1, 0)
local weld = world.instance("Weld", "AccessoryWeld", handle)
weld.Part0, weld.Part1 = tipA, handle
world.instance("Script", "SourceScript", model)

local sequence = world.instance("KeyframeSequence", "Clip", model)
sequence.Loop = false
sequence.GetKeyframes = function(self) return self:GetChildren() end
local function frame(time, a, b)
	local key = world.instance("Keyframe", "Frame", sequence)
	key.Time = time
	key.GetPoses = function(self) return self:GetChildren() end
	local function pose(parent, name, value)
		local object = world.instance("Pose", name, parent)
		object.GetSubPoses = function(self) return self:GetChildren() end
		object.CFrame = value or CF.identity
		object.Weight = if name == "Left" then 0 else 1
		if object.Weight == 0 then object.CFrame = CF.new(0, 100, 0) end
		object.EasingStyle = {Name = if name == "Tip" and parent.Name == "Left" then "CubicV2" else "Linear"}
		object.EasingDirection = {Name = "In"}
		return object
	end
	local rootPose = pose(key, "Root")
	if a then pose(pose(rootPose, "Left"), "Tip", CF.new(0, a, 0)) end
	if b then pose(pose(rootPose, "Right"), "Tip", CF.new(0, b, 0)) end
end
frame(2, 4, 8)
frame(0, 0, 0)
frame(1, nil, 2)
local failures = {}
local controller = RigPreview.New(model, sequence, function(message) table.insert(failures, message) end)
assert(controller.duration == 2 and RigPreview.Duration(sequence) == 2)
assert(not world.workspace:FindFirstChild("RRB_RigPreview"))
controller.SeekFraction(.5)
local folder = assert(world.workspace:FindFirstChild("RRB_RigPreview"), failures[1])
assert(not folder.Archivable)
local clone = assert(folder:FindFirstChild(model.Name))
assert(not clone:FindFirstChild("SourceScript") and not clone:FindFirstChild("Clip"))
local leftTip = clone.Root.Left.Tip
local rightTip = clone.Root.Right.Tip
assert(math.abs(leftTip.CFrame.Position.Y - 3.5) < 1e-6, "Sparse cubic track was sampled incorrectly")
assert(rightTip.CFrame.Position.Y == 5 and clone.Handle.CFrame.Position.Y == 4.5, "Branches or welded accessory misplaced")
assert(tipA.LocalTransparencyModifier == 1 and tipA.CFrame.Position.Y == 3 and not model.Archivable)
controller.SetSpeed(.5)
controller.Play()
run.Heartbeat:Fire(1)
assert(controller.state == "PLAYING" and math.abs(controller.time - 1.5) < 1e-6)
controller.Pause()
run.Heartbeat:Fire(1)
assert(controller.time == 1.5)
controller.Stop()
assert(not world.workspace:FindFirstChild("RRB_RigPreview") and tipA.LocalTransparencyModifier == .25)
assert(tipA:GetAttribute("RRB_PartId") == "duplicate-import-id")
controller.Seek(2)
assert(world.workspace.RRB_RigPreview.TestRig.Root.Right.Tip.CFrame.Position.Y == 11)
controller.loop=false
controller.Play()
run.Heartbeat:Fire(5)
assert(controller.state=="STOPPED" and tipA.LocalTransparencyModifier==.25)
controller.Seek(1)
world.workspace.RRB_RigPreview:Destroy()
run.Heartbeat:Fire(.1)
assert(controller.state=="STOPPED" and tipA.LocalTransparencyModifier==.25)
controller.Destroy()
assert(not world.workspace:FindFirstChild("RRB_RigPreview") and #failures == 0)

local newPrivate = Playback.NewPrivate
function Playback.NewPrivate(...)
	local session = newPrivate(...)
	session.EnforceVisibility = function() error("visibility update failed") end
	return session
end
local interrupted = RigPreview.New(model, sequence, function(message) table.insert(failures, message) end)
interrupted.Seek(1)
run.Heartbeat:Fire(.1)
assert(not world.workspace:FindFirstChild("RRB_RigPreview") and tipA.LocalTransparencyModifier == .25)
assert(interrupted.state == "STOPPED" and #failures == 1 and failures[1]:find("visibility update failed"))
interrupted.Destroy()
Playback.NewPrivate = newPrivate

local transfer = RigPreview.New(model, sequence, function(message) table.insert(failures, message) end)
transfer.Seek(1)
sequence.Parent = world.workspace
run.Heartbeat:Fire(.1)
assert(transfer.state == "STOPPED" and #failures == 1 and tipA.LocalTransparencyModifier == .25)
transfer.Destroy()
sequence.Parent = model

-- IsRunning alone also reports false when Studio's playtest is paused.
run.IsEdit = function() return false end
local unavailable = RigPreview.New(model, sequence, function(message) table.insert(failures, message) end)
unavailable.Play()
assert(#failures == 2 and not world.workspace:FindFirstChild("RRB_RigPreview"))
unavailable.Destroy()
print("RRB_RIG_PREVIEW_OK: local sparse clips, duplicate paths, transport, welded accessory, restore and edit-mode isolation")
