--!strict
local function bridgeText(ru: string, en: string): string
	local owner = script and script.Parent
	return if owner and owner:GetAttribute("RRB_Language") == "ru" then ru else en
end
-- Resolve one common floor correction before playback. Only the actor poses and
-- prop bounds are cached. A different room always gets fresh world-space rays.
local Placement = {}
local up = Vector3.new(0,1,0)
local cache: any = setmetatable({}, {__mode="k"})

function Placement.Read(config: Instance?): any
	local mode = config and config:GetAttribute("RRB_OffsetMode")
	if not config or not mode then return {} end
	if mode=="Auto" then return {OffsetMode=mode, Offset=CFrame.identity} end
	local p = config:GetAttribute("RRB_OffsetPosition") or Vector3.zero
	local r = config:GetAttribute("RRB_OffsetRotation") or Vector3.zero
	return {OffsetMode=mode, Offset=CFrame.new(p)*CFrame.fromOrientation(math.rad(r.X),math.rad(r.Y),math.rad(r.Z))}
end

function Placement.Settings(options: any, relocated: boolean?): (boolean, CFrame)
	local offset = options.Offset or CFrame.identity
	assert(typeof(offset)=="CFrame", bridgeText("Offset должен быть CFrame", "Offset must be a CFrame"))
	local mode = options.OffsetMode
	assert(mode==nil or mode=="Auto" or mode=="Manual", bridgeText("Задайте OffsetMode как Auto или Manual", "OffsetMode must be Auto or Manual"))
	-- Preserve authored height at the original location, including edit preview.
	-- A relocated shot can fit the new floor unless an exact offset was supplied.
	local automatic = mode=="Auto" or (mode==nil and relocated==true and offset==CFrame.identity)
	return automatic, if automatic then CFrame.identity else offset
end

-- A box's projected half-height depends on its rotation. The standard R6
-- SpecialMesh head is round and narrower than the invisible 2x1x1 hitbox.
local function shape(part: any, signature: any): any
	if not part or part.Transparency==1 or not part.Size then return nil end
	local size, rounded = part.Size, false
	local mesh = part:FindFirstChildOfClass("SpecialMesh")
	if mesh and mesh.MeshType==Enum.MeshType.Head then
		size = mesh.Scale * math.min(size.X,size.Y,size.Z)
		rounded = true
	elseif part:IsA("Part") and part.Shape==Enum.PartType.Ball then
		rounded = true
	end
	table.insert(signature,rounded)
	table.insert(signature,size.X)
	table.insert(signature,size.Y)
	table.insert(signature,size.Z)
	return {half=size*0.5, rounded=rounded}
end

local function geometry(view: any, normal: Vector3)
	local signature: any = {normal.X, normal.Y, normal.Z}
	local actors, props = {}, {}
	for _,actor in view.actors do
		local rig: any = {actor=actor, joints={}, extras={}}
		table.insert(signature,actor.data.id)
		if actor.root.Name~="HumanoidRootPart" then rig.root=shape(actor.root,signature) end
		for _,edge in actor.edges do
			if edge.bone then continue end
			local rest = edge.motor:GetAttribute("RRB_RestC0")
			local c0 = if typeof(rest)=="CFrame" then rest else edge.c0
			table.insert(signature,edge.id or edge.b.Name)
			table.insert(signature,c0)
			table.insert(signature,edge.motor.C1)
			table.insert(rig.joints,{edge=edge,c0=c0,shape=shape(edge.b,signature)})
		end
		local extras=actor.extra or {}
		if actor.rest then
			for part,offset in actor.rest do table.insert(extras,{a=actor.root,b=part,offset=offset}) end
		end
		for _,edge in extras do
			if edge.b:FindFirstAncestorWhichIsA("Accessory") or edge.b:FindFirstAncestorWhichIsA("Tool") then continue end
			local bounds=shape(edge.b,signature)
			if bounds then
				table.insert(signature,edge.offset)
				table.insert(rig.extras,{edge=edge,shape=bounds})
			end
		end
		table.insert(actors,rig)
	end
	for _,prop in view.props do
		local object=prop.object
		local pivot=if object:IsA("Model") then object:GetPivot() else object.CFrame
		local pieces={}
		table.insert(signature,prop.data.id)
		local parts=prop.parts
		if not parts then
			parts=object:GetDescendants()
			if object:IsA("BasePart") then table.insert(parts,object) end
		end
		for _,part in parts do
			if not part:IsA("BasePart") then continue end
			local bounds=shape(part,signature)
			if bounds then
				local offset=if part==object then CFrame.identity else pivot:ToObjectSpace(part.CFrame)
				table.insert(signature,offset)
				table.insert(pieces,{offset=offset,shape=bounds,resize=prop.layout and prop.layout.pieces[part]})
			end
		end
		table.insert(props,{id=prop.data.id,pieces=pieces})
	end
	return signature,actors,props
end

local function sampleTimes(data: any)
	local times={ [0]=true }
	local function include(track: any)
		for _,key in track.keyframes do times[key.time]=true end
	end
	for _,actor in data.actors do include(actor.root_motion); include(actor.animation) end
	for _,prop in data.animated_props do include(prop) end
	if data.cameras[1] then include(data.cameras[1]) end
	local sorted={}
	for t in times do table.insert(sorted,t) end
	table.sort(sorted)
	return sorted
end

local function measure(data: any, runtime: any, view: any, normal: Vector3, key: any)
	local signature,actors,props=geometry(view,normal)
	local last=cache[key]
	if last and #last.signature==#signature then
		local same=true
		for i,value in signature do if last.signature[i]~=value then same=false; break end end
		if same then return last.sites end
	end

	-- Keep tracks separate. A deliberate dive must not replace another actor's
	-- foot contact in the same patch. Cache only scene-local measurements.
	local function newTrack()
		return {patches={},top=-math.huge,lowestTop=math.huge}
	end
	for _,rig in actors do rig.track=newTrack() end
	for _,prop in props do prop.track=newTrack() end
	local cameraTrack=newTrack()
	local function finishPose(track: any)
		if track.top > -math.huge then track.lowestTop=math.min(track.lowestTop,track.top) end
		track.top=-math.huge
	end
	local function record(track: any, frame: CFrame, height: number)
		local point=frame.Position
		local y=point:Dot(normal)
		track.top=math.max(track.top,y+height)
		local bottom=y-height
		local patches=track.patches
		local x,z=math.floor(point.X/2),math.floor(point.Z/2)
		local row=patches[x]
		if not row then row={}; patches[x]=row end
		if not row[z] or row[z].bottom>bottom then row[z]={point=point,bottom=bottom} end
	end
	local function part(track: any, frame: CFrame, bounds: any, factors: Vector3?)
		if not bounds then return end
		local v=frame:VectorToObjectSpace(normal)*bounds.half
		if factors then v=v*factors end
		record(track, frame, if bounds.rounded then v.Magnitude else math.abs(v.X)+math.abs(v.Y)+math.abs(v.Z))
	end
	local positions: any = {}
	local function sample(time: number)
		local samples=runtime.Sample(data,time)
		for _,rig in actors do
			local actor=rig.actor
			local root=actor.delta*samples.actors[actor.data.id].cframe
			positions[actor.root]=root
			part(rig.track,root,rig.root)
			local poses=runtime.SamplePoses(actor.data.animation,time)
			for _,joint in rig.joints do
				local edge=joint.edge
				local frame=positions[edge.a]*joint.c0*(poses[edge.id] or CFrame.identity)*edge.c1
				positions[edge.b]=frame
				part(rig.track,frame,joint.shape)
			end
			for _,extra in rig.extras do
				local edge=extra.edge
				local frame=(positions[edge.a] or root)*edge.offset
				positions[edge.b]=frame
				part(rig.track,frame,extra.shape)
			end
			finishPose(rig.track)
		end
		for _,prop in props do
			local sample=samples.animated_props[prop.id]
			for _,piece in prop.pieces do
				if piece.resize then
					local offset,factors=runtime.PropPart(piece.resize,sample.scale)
					part(prop.track,sample.cframe*offset,piece.shape,factors)
				else
					part(prop.track,sample.cframe*piece.offset,piece.shape)
				end
			end
			finishPose(prop.track)
		end
		local camera=data.cameras[1] and samples.cameras[data.cameras[1].id]
		if camera then
			local delta=if camera.player_actor_id then runtime.PlayerDelta(data,camera.player_actor_id) else CFrame.identity
			record(cameraTrack,delta*camera.cframe,0.1)
			finishPose(cameraTrack)
		end
	end
	local previous=0
	for _,time in sampleTimes(data) do
		-- Include in-between rotations as well as every authored key.
		local steps=math.clamp(math.ceil((time-previous)*60-1e-6),1,12)
		for step=1,steps do sample(previous+(time-previous)*step/steps) end
		previous=time
	end
	local sites={}
	local function append(group: any)
		for _,row in group.patches do
			for _,site in row do
				site.lowestTop=group.lowestTop
				table.insert(sites,site)
			end
		end
	end
	for _,rig in actors do append(rig.track) end
	for _,prop in props do append(prop.track) end
	if #sites==0 then append(cameraTrack) end
	table.sort(sites,function(a,b) return a.bottom<b.bottom end)
	cache[key]={signature=signature,sites=sites}
	return sites
end

-- Called on the server or by the editor's disposable preview, never by a
-- client's render loop. Keep the whole shot fixed once its origin is resolved.
function Placement.Raise(anchor: CFrame, reference: CFrame, data: any, view: any, runtime: any, bindings: any, key: any, marker: Instance?): CFrame
	local ignore={}
	local function exclude(item: any)
		if item then table.insert(ignore,item) end
	end
	for _,list in {bindings.Actors,bindings.Props,bindings.Placeholders or {}} do
		for _,item in list do exclude(item) end
	end
	for _,player in game:GetService("Players"):GetPlayers() do exclude(player.Character) end
	if marker and marker:IsA("BasePart") and not marker.CanCollide then exclude(marker) end
	local params=RaycastParams.new()
	params.FilterType=Enum.RaycastFilterType.Exclude
	params.FilterDescendantsInstances=ignore
	params.IgnoreWater=true
	params.RespectCanCollide=true
	local function floorAt(point: Vector3, height: number): number?
		local hit=workspace:Raycast(Vector3.new(point.X,height,point.Z),up*-512,params)
		if hit and hit.Normal.Y>=0.35 then return hit.Position.Y end
		return nil
	end
	local top=reference.Position.Y+1
	local ground=floorAt(reference.Position,top)
	-- Probe near the reference surface to avoid selecting a ceiling, tabletop
	-- or higher storey just because a limb crosses its horizontal bounds.
	local probeY=if ground then math.min(top,ground+1) else top
	local sites=measure(data,runtime,view,anchor:VectorToObjectSpace(up),key)
	local lift,probes=0,0
	for _,site in sites do
		-- A fully submerged pose is authored motion, not a contact point.
		-- Skip its entire track, including the transition back through the floor.
		local lowestTop=anchor.Position.Y+site.lowestTop
		if ground and lowestTop<ground-1e-4 then continue end
		local point=(anchor*CFrame.new(site.point)).Position
		local floor=floorAt(point,probeY) or ground
		if floor and lowestTop>=floor-1e-4 then lift=math.max(lift,floor-anchor.Position.Y-site.bottom) end
		probes+=1
		if probes==32 then break end
	end
	-- Do not pull jumps, flying actors or intentionally high scenes down.
	if lift<=1e-4 then return anchor end
	return anchor+up*(lift+0.015)
end

return Placement
