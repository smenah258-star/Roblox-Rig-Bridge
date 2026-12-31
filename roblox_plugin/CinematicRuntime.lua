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

-- Only existing, explicitly exported Lighting objects participate. No
-- name lookup or replacement of the user's sky, post effects or atmosphere.
local directLayers: any={}
function Runtime.NewAtmosphere(data: any, layers: any?): any
	local stacks=layers or directLayers
	local lighting=game:GetService("Lighting")
	local targets: any={}
	for _,item in lighting:GetChildren() do
		if item:IsA("Atmosphere") then
			local id=item:GetAttribute("RRB_AtmosphereId")
			if id then
				if targets[id]==nil then targets[id]=item else targets[id]=false end
			end
		end
	end
	local entries={}
	for _,track in data.atmosphere do
		local target=if track.kind=="Lighting" then lighting else targets[track.id]
		if not target then continue end
		local props={}
		for field in track.keyframes[1].values do
			local rule=(Validation.AtmosphereFields :: any)[track.kind][field]
			if not rule then continue end
			local readable,value=pcall(function() return target[field] end)
			if not readable or value==nil then continue end
			local bucket=stacks[target] or {}
			stacks[target]=bucket
			local stack=bucket[field] or {base=value}
			bucket[field]=stack
			local slot={stack=stack,rule=rule,value=value}
			table.insert(stack,slot)
			props[field]=slot
		end
		table.insert(entries,{target=target,props=props,keys=track.keyframes})
	end
	local function update(time: number)
		for _,entry in entries do
			local item=entry.target
			if item~=lighting and item.Parent~=lighting then continue end
			local a,b,k=Timeline.Interval(entry.keys,time)
			for name,slot in entry.props do
				local x,y=a.values[name],b.values[name]
				local value=x
				if slot.rule=="color" then
					value=Color3.new(x[1]+(y[1]-x[1])*k,x[2]+(y[2]-x[2])*k,x[3]+(y[3]-x[3])*k)
				elseif slot.rule~="flag" then
					local delta=y-x
					if name=="ClockTime" and math.abs(delta)>12 then delta=(delta+12)%24-12 end
					value=x+delta*k
					if name=="ClockTime" then value%=24 end
				end
				slot.value=value
				if slot.stack[#slot.stack]==slot and item[name]~=value then item[name]=value end
			end
		end
	end
	local function restore()
		for _,entry in entries do
			local item=entry.target
			for name,slot in entry.props do
				local stack=slot.stack
				local top=stack[#stack]==slot
				table.remove(stack,table.find(stack,slot))
				if top and (item==lighting or item.Parent==lighting) then
					local value=if #stack>0 then stack[#stack].value else stack.base
					pcall(function() item[name]=value end)
				end
				if #stack==0 then stacks[item][name]=nil end
			end
			if stacks[item] and next(stacks[item])==nil then stacks[item]=nil end
		end
		table.clear(entries)
	end
	return {Update=update,Restore=restore}
end

-- Light tracks are baked in scene space, like the camera. The caller owns
-- the temporary folder. Never parent effects to live characters or Lighting.
-- Binding is done once. The render loop only samples native controls and
-- advances a per-emitter cursor across skipped frames.
function Runtime.NewEffects(data: any, folder: Instance?, bindings: any?): any
	local byId, active, follows = {}, {}, {}
	local player
	if bindings then
		for _,actor in data.actors do
			if actor.role=="PLAYER_PLACEHOLDER" then player=(bindings.Actors or {})[actor.id] end
		end
	end
	local function index(object: any)
		if object:IsA("ParticleEmitter") or object:IsA("Beam") or object:IsA("Trail") then
			local id=object:GetAttribute("RRB_VFXId")
			if id then byId[id]=object end
		elseif player and object:IsA("BasePart") then
			local name=object:GetAttribute("RRB_VFXPart")
			local limb=name and player:FindFirstChild(name,true)
			if limb and limb:IsA("BasePart") then
				table.insert(follows,{part=object,limb=limb,offset=object:GetAttribute("RRB_VFXOffset")})
			end
		end
	end
	if folder then
		for _,item in folder:GetDescendants() do index(item) end
	else
		for _,group in {bindings.Actors or {},bindings.Props or {},bindings.Environment or {},bindings.Media or {}} do
			for _,root in group do
				index(root)
				for _,item in root:GetDescendants() do index(item) end
			end
		end
	end
	for _,track in data.effects do
		local object=byId[track.id]
		if not object or object.ClassName~=track.kind then
			warn(bridgeText("Не найден эффект катсцены · ","Missing cutscene effect · ")..track.name)
			continue
		end
		local saved:any={Enabled=object.Enabled}
		if track.kind=="ParticleEmitter" then saved.Rate=object.Rate
		elseif track.kind=="Beam" then saved.Width0,saved.Width1=object.Width0,object.Width1
		else saved.Lifetime=object.Lifetime end
		local clock=if track.kind=="ParticleEmitter" then "TimeScale" elseif track.kind=="Beam" then "TextureSpeed" else nil
		table.insert(active,{object=object,track=track,saved=saved,cursor=1,
			clock=clock,initialSpeed=if clock then (object :: any)[clock] else nil})
	end
	local previous: number?=nil
	local function update(time: number, seeking: boolean?)
		for _,entry in follows do entry.part.CFrame=entry.limb.CFrame*entry.offset end
		if time==previous then return end
		local frame=data.frame_start+math.floor(time*data.fps+1e-6)
		local rewind=not seeking and previous~=nil and time<previous
		local jump=(seeking and (not previous or math.floor(previous*data.fps+1e-6)~=frame-data.frame_start))
			or (previous==nil and time>0.1)
		for _,entry in active do
			local object,track=entry.object,entry.track
			if not object.Parent then continue end
			if rewind or jump then
				entry.cursor=1
				if folder and track.kind~="Beam" then object:Clear() end
			end
			if not previous or #track.keyframes>1 then
				local a,b,k=Timeline.Interval(track.keyframes,time)
				if track.kind=="ParticleEmitter" then
					object.Rate=a.rate+(b.rate-a.rate)*k
				elseif track.kind=="Beam" then
					object.Width0=a.width0+(b.width0-a.width0)*k
					object.Width1=a.width1+(b.width1-a.width1)*k
				else
					object.Lifetime=a.lifetime+(b.lifetime-a.lifetime)*k
				end
				object.Enabled=a.enabled
			end
			local bursts=track.bursts
			if bursts then
				while entry.cursor<=#bursts and bursts[entry.cursor].frame<=frame do
					local burst=bursts[entry.cursor]
					if not jump or burst.frame==frame then object:Emit(burst.count) end
					entry.cursor+=1
				end
			end
		end
		previous=time
	end
	local function previewSpeed(speed: number)
		if not folder then return end
		for _,entry in active do
			if entry.initialSpeed and entry.object.Parent then
				local value=entry.initialSpeed*speed
				entry.object[entry.clock]=if entry.clock=="TimeScale" then math.min(1,value) else value
			end
		end
	end
	local function restore()
		for _,entry in active do
			if entry.object.Parent then
				for property,value in entry.saved do entry.object[property]=value end
			end
		end
	end
	return {Update=update,Restore=restore,PreviewSpeed=previewSpeed}
end

function Runtime.NewLights(data: any, folder: Instance, anchor: any): any
	local byId, lamps = {}, {}
	for _, track in data.lights do byId[track.id] = true end
	-- Keep unrelated lights in cloned props, remove only exported ones.
	for _, child in folder:GetDescendants() do
		if child:IsA("Light") and byId[child:GetAttribute("RRB_LightId")] then child:Destroy() end
	end
	for _, track in data.lights do
		local carrier=Instance.new("Part")
		carrier.Name="RRB_Light"
		carrier.Anchored,carrier.CanCollide,carrier.CanQuery,carrier.CanTouch=true,false,false,false
		carrier.Transparency,carrier.CastShadow=1,false
		carrier.Size=Vector3.new(.05,.05,.05)
		carrier.Parent=folder
		local source=Instance.new(track.kind) :: any
		source.Name=track.name
		source.Enabled=false
		if track.kind~="PointLight" then source.Face=Enum.NormalId.Front end
		if track.kind=="SpotLight" or track.on_attachment then
			local socket=Instance.new("Attachment")
			socket.Parent=carrier
			source.Parent=socket
		else
			source.Parent=carrier
		end
		table.insert(lamps,{track=track,source=source,carrier=carrier})
	end
	local fixed=typeof(anchor)=="CFrame"
	local function mix(a: number,b: number,k: number): number return a+(b-a)*k end
	local function update(time: number)
		local base=anchorFrame(anchor)
		for _,lamp in lamps do
			local keys=lamp.track.keyframes
			if fixed and lamp.applied and #keys==1 then continue end
			local a,b,k=Timeline.Interval(keys,time)
			local pose=base*cframe(a):Lerp(cframe(b),k)
			local source=lamp.source
			local x,y=a.color,b.color
			source.Color=Color3.new(mix(x[1],y[1],k),mix(x[2],y[2],k),mix(x[3],y[3],k))
			source.Brightness=mix(a.brightness,b.brightness,k)
			source.Range=mix(a.range,b.range,k)
			if lamp.track.kind~="PointLight" then source.Angle=mix(a.angle,b.angle,k) end
			if lamp.track.kind=="SurfaceLight" and not lamp.track.on_attachment then
				lamp.carrier.Size=Vector3.new(mix(a.width,b.width,k),mix(a.height,b.height,k),.05)
				pose=pose*CFrame.new(0,0,.025) -- keep the emitting face at the key
			end
			lamp.carrier.CFrame=pose
			source.Shadows=a.shadows
			source.Enabled=a.enabled
			lamp.applied=true
		end
	end
	return {Update=update,Ids=byId}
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
	local lightFolder: Folder? = nil
	local hiddenLights: {[Instance]: boolean} = {}
	local effects: any = nil
	local lights: any = nil
	local atmosphere: any = nil
	local handle: any = { connection = nil, stopped = false }
	function handle.Stop()
		if handle.stopped then return end
		handle.stopped = true
		if handle.connection then handle.connection:Disconnect() end
		if atmosphere then atmosphere.Restore() end
		if lightFolder then lightFolder:Destroy() end
		if effects then effects.Restore() end
		for light in hiddenLights do
			if light.Parent and light:IsA("Light") then light.Enabled=true end
		end
		table.clear(hiddenLights)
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
		if data.atmosphere and options.Lights~=false and RunService:IsClient() then
			atmosphere=Runtime.NewAtmosphere(data)
		end
		if data.lights and options.Lights~=false and RunService:IsClient() then
			local folder=Instance.new("Folder")
			lightFolder=folder
			folder.Name="RRB_CinematicLights"
			lights=Runtime.NewLights(data,folder,anchor)
			-- The direct adapter uses the caller's objects, not disposable
			-- clones. Only mask original lamps with a replacement track.
			for _,group in {bindings.Actors or {},bindings.Props or {},bindings.Environment or {}} do
				for _,root in group do
					for _,item in root:GetDescendants() do
						if item:IsA("Light") and item.Enabled and lights.Ids[item:GetAttribute("RRB_LightId")] then
							hiddenLights[item]=true
							item.Enabled=false
						end
					end
				end
			end
			folder.Parent=workspace
		end
		if data.effects and options.Effects~=false and RunService:IsClient() then
			effects=Runtime.NewEffects(data,nil,bindings)
		end
		if options.OnStart then options.OnStart(data, bindings) end
	end)
	if not started then handle.Stop(); error(tostring(startError), 0) end
	local elapsed = 0
	local duration = Timeline.Duration(data)
	local function apply(time: number)
		Runtime.Apply(data, Runtime.Sample(data, time), anchor, bindings, offsets)
		if lights then lights.Update(time) end
		if effects then effects.Update(time) end
		if atmosphere then atmosphere.Update(time) end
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
