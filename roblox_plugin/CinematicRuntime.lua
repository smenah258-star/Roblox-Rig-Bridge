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

local unit = Vector3.new(1, 1, 1)
local function keyScale(key: any): Vector3
	return if key.scale then Vector3.new(key.scale[1], key.scale[2], key.scale[3]) else unit
end

local function sampleTrack(track: any, time: number): any
	local a, b, alpha = Timeline.Interval(track.keyframes, time)
	return {
		cframe = cframe(a):Lerp(cframe(b), alpha),
		scale = if a.scale or b.scale then keyScale(a)*(1-alpha) + keyScale(b)*alpha else nil,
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
	assert(data.kind == "cinematic_animation" and (data.scene_version == 2 or data.scene_version == 3)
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

-- Only props with size keys need this binding. The basis, offsets and sizes
-- always come from the original geometry, including when seeking backwards.
local function scaledOffset(offset: CFrame, factors: Vector3): CFrame
	return CFrame.new(offset.Position * factors) * offset.Rotation
end

function Runtime.PropPart(piece: any, factors: Vector3?): (CFrame, Vector3)
	local s: any = factors or unit
	return scaledOffset(piece.offset, s), Vector3.new(s[piece.x], s[piece.y], s[piece.z])
end

function Runtime.PropLayout(target: any, track: any, translate: any?): any
	local t = translate or bridgeText
	local lower, upper = {X=1,Y=1,Z=1}, {X=1,Y=1,Z=1}
	local xy, xz, yz, scaled = false, false, false, false
	for _,key in track.keyframes do
		if not key.scale then continue end
		local s = keyScale(key)
		scaled = true
		for _,axis in {"X","Y","Z"} do
			lower[axis] = math.min(lower[axis], s[axis])
			upper[axis] = math.max(upper[axis], s[axis])
		end
		xy = xy or math.abs(s.X-s.Y)>1e-5*math.max(s.X,s.Y)
		xz = xz or math.abs(s.X-s.Z)>1e-5*math.max(s.X,s.Z)
		yz = yz or math.abs(s.Y-s.Z)>1e-5*math.max(s.Y,s.Z)
	end
	if not scaled then return nil end
	local base = if target:IsA("Model") then target:GetPivot() else target.CFrame
	local layout: any = {base=base, pieces={}, pivots={}, saved={}}
	local function save(object: any, name: string)
		local value = object[name]
		table.insert(layout.saved, {object=object,name=name,value=value,propSize=true})
		return value
	end
	local objects = target:GetDescendants()
	table.insert(objects, target)
	for _,part in objects do
		if part:IsA("Model") and not part.PrimaryPart then
			layout.pivots[part] = base:ToObjectSpace(part:GetPivot())
		end
		if not part:IsA("BasePart") then continue end
		local label = track.name .. " / " .. part.Name
		local offset = if part==target then CFrame.identity else base:ToObjectSpace(part.CFrame)
		-- A rotated child can stretch along equal-scale axes. A mix of axes
		-- with differing scale would shear the mesh, which Size cannot express.
		local function axis(direction: Vector3, length: number): string
			local v = offset:VectorToWorldSpace(direction)
			local x,y,z = math.abs(v.X),math.abs(v.Y),math.abs(v.Z)
			local skew = (xy and x>1e-4 and y>1e-4) or (xz and x>1e-4 and z>1e-4) or (yz and y>1e-4 and z>1e-4)
			assert(not skew,label .. t(" — повёрнутая деталь требует одинакового масштаба по затронутым осям", " — use uniform scale on the rotated axes to avoid shear"))
			local name = if x>=y and x>=z then "X" elseif y>=z then "Y" else "Z"
			assert(length*lower[name]>=0.001-1e-8 and length*upper[name]<=2048.0001,
				label .. t(" — размер выходит за пределы 0,001–2048 studs", " — size falls outside 0.001–2048 studs"))
			return name
		end
		local size = save(part, "Size")
		local piece: any = {offset=offset, size=size, x=axis(Vector3.new(1,0,0),size.X),
			y=axis(Vector3.new(0,1,0),size.Y), z=axis(Vector3.new(0,0,1),size.Z), vectors={}}
		if part.PivotOffset and part.PivotOffset.Position.Magnitude>0 then piece.pivot=save(part, "PivotOffset") end
		local function vector(child: any, property: string)
			table.insert(piece.vectors,{object=child,name=property,value=save(child,property)})
		end
		for _,child in part:GetChildren() do
			if child:IsA("Attachment") and not child:IsA("Bone") then
				vector(child,"Position")
			elseif child:IsA("DataModelMesh") then
				vector(child,"Offset")
				if child.ClassName=="FileMesh" or (child:IsA("SpecialMesh") and child.MeshType==Enum.MeshType.FileMesh) then
					vector(child,"Scale")
				end
			end
		end
		layout.pieces[part] = piece
	end
	return layout
end

local function sizeMover(layout: any)
	local previous: Vector3? = nil
	return function(frame: CFrame, factors: Vector3?)
		local scale = factors or unit
		for part,piece in layout.pieces do
			if scale ~= previous then
				local offset, localScale = Runtime.PropPart(piece, scale)
				piece.current = offset
				part.Size = piece.size * localScale
				if piece.pivot then part.PivotOffset = scaledOffset(piece.pivot,localScale) end
				for _,v in piece.vectors do v.object[v.name] = v.value * localScale end
			end
			part.CFrame = frame * piece.current
		end
		for model,pivot in layout.pivots do model.WorldPivot = frame * scaledOffset(pivot,scale) end
		previous = scale
	end
end

-- Part.CFrame does not carry loose descendants. Bind them once in the same
-- Part frame used by the exporter, so seeking never integrates previous poses.
function Runtime.PropMover(target: any, layout: any?): any
	if layout then return sizeMover(layout) end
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

-- Manual samplers can call Apply repeatedly with the same Props table.
-- Cache per binding so a second sample never treats the previous Size as rest.
local propBindings: any = setmetatable({}, {__mode="k"})
local function propMove(bindings: any, target: any, track: any)
	local mapped = propBindings[bindings]
	if not mapped then mapped={}; propBindings[bindings]=mapped end
	local entry = mapped[track.id]
	if not entry or entry.object~=target or entry.track~=track then
		entry = {object=target,track=track,move=Runtime.PropMover(target,Runtime.PropLayout(target,track))}
		mapped[track.id] = entry
	end
	return entry.move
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
			local sample = samples.animated_props[prop.id]
			local move = (offsets and offsets[target]) or propMove(bindings.Props,target,prop)
			move(frame * sample.cframe, sample.scale)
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
	local scaledProps = {}
	for _, prop in data.animated_props do
		local target = (bindings.Props or {})[prop.id]
		if target then
			local layout = Runtime.PropLayout(target,prop)
			offsets[target] = Runtime.PropMover(target, layout)
			if layout then scaledProps[target]=layout.base end
		end
	end
	local camera = bindings.Camera
	local previous = if camera then {
		type = camera.CameraType, subject = camera.CameraSubject, fov = camera.FieldOfView,
		mode = camera.FieldOfViewMode, cframe = camera.CFrame, focus = camera.Focus,
	} else nil
	local sounds = if data.sounds and options.Sounds~=false and RunService:IsClient() then Timeline.Sounds(data) else nil
	local handle: any = { connection = nil, stopped = false }
	function handle.Stop()
		if handle.stopped then return end
		handle.stopped = true
		if handle.connection then handle.connection:Disconnect() end
		if sounds then sounds.Clear() end
		for _, track in tracks do track:Stop(0) end
		for target,base in scaledProps do offsets[target](base,unit) end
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
		if sounds then sounds.Update(time,speed,true,camera~=nil) end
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
