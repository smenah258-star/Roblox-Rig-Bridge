--!strict
local function bridgeText(ru: string, en: string): string
	local owner = script and script.Parent
	return if owner and owner:GetAttribute("RRB_Language") == "ru" then ru else en
end
-- Optional playback adapter. SceneData itself has no dependency on this module.
-- The caller chooses player/NPC bindings, Animation assets and replication.
local RunService = game:GetService("RunService")
local Validation = require(script.Parent:WaitForChild("CinematicValidation"))
local Timeline = require(script.Parent:WaitForChild("CinematicTimeline"))
local Runtime = {}

local function cframe(key: any): CFrame
	return CFrame.new(table.unpack(key.cframe, 1, 12))
end

local function sampleTrack(track: any, time: number): any
	local a, b, alpha = Timeline.Interval(track.keyframes, time)
	return {
		cframe = cframe(a):Lerp(cframe(b), alpha),
		field_of_view = if a.field_of_view then a.field_of_view + (b.field_of_view-a.field_of_view)*alpha else nil,
		player_actor_id = a.player_actor_id,
	}
end

function Runtime.PlayerDelta(data: any, actorId: string): CFrame
	if data.player_start and data.player_start.actor_id==actorId then
		for _, actor in data.actors do
			if actor.id==actorId then
				local first=actor.root_motion.keyframes[1].cframe
				local same=true
				for index,value in data.player_start.cframe do if value~=first[index] then same=false; break end end
				if same then return CFrame.identity end
				return CFrame.new(table.unpack(data.player_start.cframe))*CFrame.new(table.unpack(first)):Inverse()
			end
		end
	end
	return CFrame.identity
end

function Runtime.Sample(data: any, time: number): any
	assert(data.kind == "cinematic_animation" and data.scene_version == 2
		and data.coordinate_space == "SCENE_LOCAL", bridgeText("Неподдерживаемые данные катсцены", "Unsupported cutscene data"))
	time = math.clamp(time, 0, Timeline.Duration(data))
	local result: any = { time = time, actors = {}, animated_props = {}, cameras = {} }
	for _, actor in data.actors do result.actors[actor.id] = sampleTrack(actor.root_motion, time) end
	for _, prop in data.animated_props do result.animated_props[prop.id] = sampleTrack(prop, time) end
	for _, camera in data.cameras do result.cameras[camera.id] = sampleTrack(camera, time) end
	return result
end

function Runtime.SamplePoses(animation: any, time: number): any
	local a, b, alpha = Timeline.Interval(animation.keyframes, time)
	local first, second, result = {}, {}, {}
	for _, pose in a.poses do first[pose.part_id] = CFrame.new(table.unpack(pose.transform)) end
	for _, pose in b.poses do second[pose.part_id] = CFrame.new(table.unpack(pose.transform)) end
	for id, transform in first do result[id] = transform:Lerp(second[id] or transform, alpha) end
	for id, transform in second do if not result[id] then result[id] = transform end end
	return result
end

local function anchorFrame(anchor: any): CFrame
	if typeof(anchor) == "CFrame" then return anchor end
	if typeof(anchor) == "function" then return anchorFrame(anchor()) end
	assert(typeof(anchor) == "Instance", bridgeText("Укажите якорь CutsceneAnchor: CFrame, Model, BasePart или Attachment", "Set CutsceneAnchor to a CFrame, Model, BasePart or Attachment"))
	if anchor:IsA("Model") then return anchor:GetPivot() end
	if anchor:IsA("Attachment") then return anchor.WorldCFrame end
	assert(anchor:IsA("BasePart"), bridgeText("CutsceneAnchor должен быть Model, BasePart или Attachment", "CutsceneAnchor must be a Model, BasePart or Attachment"))
	return anchor.CFrame
end

local function rootPart(target: Instance, actor: any): BasePart?
	if target:IsA("BasePart") then return target end
	if not target:IsA("Model") then return nil end
	for _, descendant in target:GetDescendants() do
		if descendant:IsA("BasePart") and descendant:GetAttribute("RRB_PartId") == actor.root_motion.root_part_id then
			return descendant
		end
	end
	local named = target:FindFirstChild(actor.root_motion.root_part_name, true)
	return if named and named:IsA("BasePart") then named else target.PrimaryPart
end

-- Part.CFrame does not carry loose descendants. Bind them once in the same
-- Part frame used by the exporter, so seeking never integrates previous poses.
function Runtime.PropMover(target: any): (CFrame) -> ()
	if target:IsA("Model") then
		return function(frame: CFrame) target:PivotTo(frame) end
	end
	local offsets, pivots = {}, {}
	local base = target.CFrame
	for _, child in target:GetDescendants() do
		if child:IsA("BasePart") then
			offsets[child] = base:ToObjectSpace(child.CFrame)
		elseif child:IsA("Model") and not child.PrimaryPart then
			pivots[child] = base:ToObjectSpace(child:GetPivot())
		end
	end
	return function(frame: CFrame)
		target.CFrame = frame
		for part, offset in offsets do part.CFrame = frame * offset end
		for model, offset in pivots do model.WorldPivot = frame * offset end
	end
end

function Runtime.Apply(data: any, samples: any, anchor: any, bindings: any, offsets: any?)
	bindings = bindings or {}
	local frame = anchorFrame(anchor)
	for _, actor in data.actors do
		local target = (bindings.Actors or {})[actor.id]
		if target then
			local root = rootPart(target, actor)
			assert(root, bridgeText("У привязанного персонажа нет подходящего корня: ", "No compatible root on actor: ") .. actor.name)
			local world = frame * Runtime.PlayerDelta(data,actor.id) * samples.actors[actor.id].cframe
			if target:IsA("Model") then
				local offset = (offsets and offsets[actor.id]) or root.CFrame:ToObjectSpace(target:GetPivot())
				target:PivotTo(world * offset)
			else
				root.CFrame = world
			end
		end
	end
	for _, prop in data.animated_props do
		local target = (bindings.Props or {})[prop.id]
		if target then
			local world = frame * samples.animated_props[prop.id].cframe
			local move = (offsets and offsets[target]) or Runtime.PropMover(target)
			move(world)
		end
	end
	local camera = bindings.Camera
	if camera and #data.cameras > 0 then
		local id = bindings.CameraId or data.cameras[1].id
		local sample = samples.cameras[id]
		assert(sample, bridgeText("Неизвестный идентификатор камеры", "Unknown camera ID"))
		camera.CameraType = Enum.CameraType.Scriptable
		camera.FieldOfViewMode = Enum.FieldOfViewMode.Vertical
		camera.CFrame = frame * (if sample.player_actor_id then Runtime.PlayerDelta(data,sample.player_actor_id) else CFrame.identity) * sample.cframe
		camera.Focus = camera.CFrame * CFrame.new(0, 0, -10)
		camera.FieldOfView = sample.field_of_view
	end
end

function Runtime.Play(data: any, anchor: any, bindings: any, options: any?): any
	data = Validation.Normalize(data)
	options, bindings = options or {}, bindings or {}
	Runtime.Sample(data, 0) -- Validate before mutating bindings.
	anchorFrame(anchor)
	local speed = options.Speed or 1
	assert(typeof(speed) == "number" and speed > 0 and speed < math.huge, bridgeText("Скорость должна быть конечным положительным числом", "Playback speed must be a finite positive number"))
	local offsets, tracks = {}, options.Tracks or {}
	for _, actor in data.actors do
		local target = (bindings.Actors or {})[actor.id]
		if target and target:IsA("Model") then
			local root = rootPart(target, actor)
			assert(root, bridgeText("Отсутствует корень персонажа: ", "Missing actor root: ") .. actor.name)
			offsets[actor.id] = root.CFrame:ToObjectSpace(target:GetPivot())
		end
	end
	for _, prop in data.animated_props do
		local target = (bindings.Props or {})[prop.id]
		if target then offsets[target] = Runtime.PropMover(target) end
	end
	local camera = bindings.Camera
	local previous = if camera then {
		type = camera.CameraType, subject = camera.CameraSubject, fov = camera.FieldOfView,
		mode = camera.FieldOfViewMode, cframe = camera.CFrame, focus = camera.Focus,
	} else nil
	local handle: any = { connection = nil, stopped = false }
	function handle.Stop()
		if handle.stopped then return end
		handle.stopped = true
		if handle.connection then handle.connection:Disconnect() end
		for _, track in tracks do track:Stop(0) end
		if camera and previous and options.RestoreCamera ~= false then
			camera.CameraType, camera.CameraSubject = previous.type, previous.subject
			camera.FieldOfViewMode, camera.FieldOfView = previous.mode, previous.fov
			camera.CFrame, camera.Focus = previous.cframe, previous.focus
		end
	end
	-- AnimationTrack instances are supplied by runtime code; no Animator is
	-- created by this adapter, and PLAYER_PLACEHOLDER has no special binding.
	local started, startError = pcall(function()
		for _, track in tracks do
			track:Play(0, 1, 0)
			track.TimePosition = 0
			track:AdjustSpeed(speed)
		end
		if options.OnStart then options.OnStart(data, bindings) end
	end)
	if not started then handle.Stop(); error(tostring(startError), 0) end
	local elapsed = 0
	local duration = Timeline.Duration(data)
	local function apply(time: number)
		Runtime.Apply(data, Runtime.Sample(data, time), anchor, bindings, offsets)

	end
	local ok, message = pcall(apply, 0)
	if not ok then handle.Stop(); error(tostring(message), 0) end
	local signal = if RunService:IsClient() then RunService.RenderStepped else RunService.Heartbeat
	handle.connection = signal:Connect(function(delta: number)
		if handle.stopped then return end
		elapsed += delta * speed
		local applied, applyError = pcall(apply, math.min(elapsed, duration))
		if not applied then handle.Stop(); warn(bridgeText("Просмотр катсцены остановлен: ", "Cutscene preview stopped: ") .. tostring(applyError)); return end
		if elapsed >= duration then
			if options.Loop == true and duration > 0 then
				elapsed %= duration
				for _, track in tracks do track.TimePosition = elapsed end
				local looped, loopError = pcall(apply, elapsed)
				if not looped then handle.Stop(); warn(bridgeText("Просмотр катсцены остановлен: ", "Cutscene preview stopped: ") .. tostring(loopError)) end
			elseif options.HoldLastFrame == true then
				handle.connection:Disconnect()
			else
				handle.Stop()
			end
		end
	end)
	return handle
end

return Runtime
