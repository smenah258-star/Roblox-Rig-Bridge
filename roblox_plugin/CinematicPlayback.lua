--!strict
local function bridgeText(ru: string, en: string): string
	local owner = script and script.Parent
	return if owner and owner:GetAttribute("RRB_Language") == "ru" then ru else en
end
-- Pose math is shared; live playback binds exclusively to client-owned clones.
local Playback = {}

-- A Bone is driven relative to its rest CFrame, like a joint with C1 = identity.
-- Studio also imports a shared Bone hierarchy under an ordinary root Part,
-- with separate MeshParts connected to that root by Motor6Ds.
function Playback.BoneLink(bone: Bone, model: Instance): any
	local host = bone:FindFirstAncestorWhichIsA("BasePart")
	if not host or (host ~= model and not host:IsDescendantOf(model)) then return nil end
	local parent = bone.Parent
	local rest = bone.CFrame
	while parent and parent ~= host and not parent:IsA("Bone") do
		if parent:IsA("Attachment") then rest = parent.CFrame * rest end
		parent = parent.Parent
	end
	return {Part0 = parent, Part1 = bone, C0 = rest, C1 = CFrame.identity, Name = bone.Name, bone = bone, host = host}
end

-- Edit-only recovery data lives under the non-archivable preview. On
-- plugin reload the old Lua tables may be gone, but the original objects
-- and their per-property values still exist. Never set Part.Transparency.
local function recoverVisibility(folder: Instance)
	if folder.Archivable then return end
	for _,record in folder:GetChildren() do
		if not record:IsA("ObjectValue") or record.Name~="RRB_OriginalVisibility" then continue end
		local source: any=record.Value
		if not source or not source.Parent then continue end
		for _,key in {"LocalTransparencyModifier","CastShadow","Enabled","Transparency","Volume","DisplayDistanceType"} do
			local saved=record:GetAttribute(key)
			if saved==nil then continue end
			pcall(function()
				if key=="Transparency" and not (source:IsA("ParticleEmitter") or source:IsA("Trail")) then return end
				if key=="DisplayDistanceType" then saved=Enum.HumanoidDisplayDistanceType[saved] end
				if key~="LocalTransparencyModifier" or source[key]==1 then source[key]=saved end
			end)
		end
	end
end

function Playback.ClearEditPreviewCopies()
	for _, object in workspace:GetChildren() do
		if object:IsA("Folder") and (object.Name == "RRB_CinematicPreview" or object.Name == "RRB_RigPreview")
			and object:GetAttribute("RRB_TemporaryPreview") == true then
			if game:GetService("RunService"):IsEdit() then recoverVisibility(object) end
			object:Destroy()
		end
	end
end

local function partsOf(object: any): any
	local parts = {}
	if object:IsA("BasePart") then table.insert(parts, object) end
	for _, child in object:GetDescendants() do if child:IsA("BasePart") then table.insert(parts, child) end end
	return parts
end

-- Only called on disposable visual copies, after the ordinary joint solver
-- has been disabled. The server uses BindRig for read-only validation too.
local function prepareVisual(rig: any)
	local hosts, roots = {}, {}
	for _, edge in rig.edges do
		if edge.bone and edge.a:IsA("BasePart") then
			hosts[edge.a] = true
			table.insert(roots, edge)
		end
	end
	if #roots == 0 then return end

	-- Some importers put the whole Bone tree under an invisible Part and
	-- attach separate skinned MeshParts by Motor6D. Anchoring every mesh
	-- splits the assembly. Keep these links live, driven by C0 on the clone.
	local sections = 0
	for _, edge in rig.edges do
		if not edge.bone and hosts[edge.a] and not hosts[edge.b] and edge.b:IsA("MeshPart")
			and edge.b:GetAttribute("RRB_UseSkin") ~= false then
			edge.shared = true
			edge.motor.Transform = CFrame.identity
			edge.b.Anchored = false
			edge.motor.Enabled = true
			sections += 1
		end
	end
	-- When every section shares one skeleton, factor the common root motion
	-- into the invisible carrier. This keeps large displacements inside the
	-- moving mesh bounds. The root Bone must not apply that motion twice.
	if sections > 0 and sections == #rig.parts - 1 and #roots == 1 and roots[1].a == rig.root
		and not rig.root:IsA("MeshPart") and rig.root.Transparency == 1 and roots[1].id then
		rig.carrierBone = roots[1]
	end
end

local function applyRig(rig: any, frame: CFrame, poses: any)
	local carrier = rig.carrierBone
	if carrier then
		frame = frame * carrier.c0 * (poses[carrier.id] or CFrame.identity) * carrier.c1
	end
	rig.root.CFrame = frame
	for _, edge in rig.edges do
		local pose = poses[edge.id] or CFrame.identity
		if edge.shared then
			-- Motor6D.Transform is deferred by the engine. C0 updates the
			-- connected section in both edit mode and client playback.
			edge.motor.C0 = edge.c0 * pose
		elseif edge.bone then
			edge.motor.Transform = if edge == carrier then CFrame.identity else pose
		else
			edge.motor.Transform = pose
			edge.b.CFrame = edge.a.CFrame * edge.c0 * pose * edge.c1
		end
	end
end

function Playback.BindRig(model: any, actor: any, translate: any?): any
	local t = translate or bridgeText
	local function problem(ru, en)
		return actor.name .. ": " .. t(ru, en)
	end
	assert(model and (model:IsA("Model") or model:IsA("BasePart")), problem("нет модели участника", "actor model is missing"))
	local parts = partsOf(model)
	local singleSkin = #parts == 1 and parts[1]:FindFirstChildWhichIsA("Bone", true)
	local motors, children, parents, jointParts = {}, {}, {}, {}
	for _, joint in model:GetDescendants() do
		assert(singleSkin or not joint:IsA("AnimationConstraint"), problem("нужен совместимый Motor6D-скелет", "a compatible Motor6D rig is required"))
		local link = if joint:IsA("Bone") then Playback.BoneLink(joint, model) elseif joint:IsA("Motor6D") then joint else nil
		if not link then continue end
		local parent, child = link.Part0, link.Part1
		if singleSkin and joint:IsA("Motor6D") and (parent ~= parts[1] or child ~= parts[1]) then continue end
		assert(parent and child and (parent == model or parent:IsDescendantOf(model)) and child:IsDescendantOf(model),
			problem("неполный Motor6D или ссылка вне рига", "a Motor6D joint is incomplete or refers outside the model"))
		assert(parent ~= child and not parents[child], problem("у части несколько родителей Motor6D или цикл", "a part has multiple Motor6D parents or a cycle"))
		parents[child], jointParts[child], jointParts[parent] = parent, true, true
		children[parent] = children[parent] or {}
		table.insert(children[parent], child)
		motors[child] = joint
	end
	local roots = {}
	for part in jointParts do if not parents[part] then table.insert(roots, part) end end
	assert(#roots == 1, problem("у дерева Motor6D должен быть один корень", "the Motor6D hierarchy must have one root"))
	local root, rootId = roots[1], actor.animation.root_part_id
	local byId, byPart, childrenById = {}, {}, {}
	if actor.part_bindings and #actor.part_bindings > 0 then
		local bindings, below = {}, {}
		for _, binding in actor.part_bindings do
			bindings[binding.id] = binding
			if binding.parent_id then
				below[binding.parent_id] = below[binding.parent_id] or {}
				table.insert(below[binding.parent_id], binding.id)
			end
		end
		local queue = {rootId}
		local index = 1
		while index <= #queue do
			local id = queue[index]
			local binding = bindings[id]
			local options = if binding.parent_id then (children[byId[binding.parent_id]] or {}) else roots
			local best, rank, ambiguous = nil, 4, false
			for _, candidate in options do
				local sameName, sameId = candidate.Name == binding.name, candidate:GetAttribute("RRB_PartId") == id
				local score = if sameName and sameId then 1 elseif sameName then 2 elseif sameId then 3 else 4
				if score < rank then best, rank, ambiguous = candidate, score, false
				elseif score == rank then ambiguous = true end
			end
			assert(best and not ambiguous and not byPart[best], problem("в дереве Motor6D нельзя однозначно сопоставить часть ",
				"the Motor6D hierarchy has no unambiguous match for ") .. binding.name)
			byId[id], byPart[best] = best, id
			for _, child in below[id] or {} do table.insert(queue, child) end
			index += 1
		end
		assert(#queue == #actor.part_bindings, problem("дерево частей из Blender неполное", "the Blender part hierarchy is incomplete"))
	else
		-- Older exports have only the instance IDs, with no topology in the packet.
		for part in jointParts do
			local id = part:GetAttribute("RRB_PartId")
			if id then
				assert(not byId[id], problem("повторяется ID части", "duplicate part ID"))
				byId[id], byPart[part] = part, id
			end
		end
		assert(byId[rootId] == root or (not byId[rootId] and root.Name == actor.root_motion.root_part_name),
			problem("не совпадает корень скелета", "the skeleton root does not match"))
		byId[rootId], byPart[root] = root, rootId
	end

	local edges, reached, queue = {}, {[root] = true}, {root}
	local index = 1
	while index <= #queue do
		local parent = queue[index]
		for _, child in children[parent] or {} do
			local motor = motors[child]
			local id, parentId = byPart[child], byPart[parent]
			if id and parentId then
				childrenById[parentId] = childrenById[parentId] or {}
				table.insert(childrenById[parentId], id)
			end
			if motor:IsA("Bone") then
				local rest = if parent:IsA("BasePart") then Playback.BoneLink(motor, model).C0 else nil
				table.insert(edges, {a=parent, b=child, motor=motor, bone=true, id=id,
					c0=rest, c1=if rest then rest:Inverse() else nil})
			else
				table.insert(edges, {a=parent, b=child, motor=motor, c0=motor.C0, c1=motor.C1:Inverse(), id=id})
			end
			table.insert(queue, child)
			reached[child] = true
		end
		index += 1
	end
	for part in jointParts do
		assert(reached[part], problem("суставы не соединены с корнем", "joints are disconnected from the root"))
	end
	for _, key in actor.animation.keyframes do
		for _, pose in key.poses do
			assert(byId[pose.part_id] and motors[byId[pose.part_id]], problem("поза не соответствует скелету", "a pose does not match the skeleton"))
		end
	end
	return {parts=parts, root=root, edges=edges, reached=reached, partsById=byId, childrenByPartId=childrenById,
		PrepareVisual=prepareVisual, Apply=applyRig}
end

function Playback.New(data: any, anchor: CFrame, bindings: any, runtime: any): any
	local self: any = {actors={}, props={}, snapshots={}, properties={}, LocalSnapshots={}, begun=false, restored=false, Anchor=anchor}
	local function property(object: any, name: string, value: any)
		if not self.mirrored then
			local saved={object=object, name=name, value=object[name]}
			table.insert(self.properties,saved)
			table.insert(self.LocalSnapshots,saved)
		end
		object[name] = value
	end
	local function rig(actor: any, model: any): any
		local skeleton = Playback.BindRig(model, actor)
		local all, root, ordered, reached = skeleton.parts, skeleton.root, skeleton.edges, skeleton.reached
		-- Accessories welded to Head follow Head instead of a root-relative offset.
		local welded, controlledJoints = {}, {}
		for _, edge in ordered do
			if not edge.bone then table.insert(controlledJoints,edge.motor) end
		end
		for _, joint in model:GetDescendants() do
			if (joint:IsA("Weld") or joint:IsA("WeldConstraint") or joint:IsA("ManualWeld"))
				and joint.Enabled ~= false and joint.Part0 and joint.Part1
				and joint.Part0:IsDescendantOf(model) and joint.Part1:IsDescendantOf(model) then
				table.insert(welded, {a=joint.Part0,b=joint.Part1})
				table.insert(controlledJoints,joint)
			end
		end
		local extra = {}
		local progressed = true
		while progressed do
			progressed=false
			for _, link in welded do
				local a,b=link.a,link.b
				if reached[b] and not reached[a] then a,b=b,a end
				if reached[a] and not reached[b] then
					table.insert(extra,{a=a,b=b,offset=a.CFrame:ToObjectSpace(b.CFrame)})
					reached[b]=true; progressed=true
				end
			end
		end
		for _, part in all do
			if not reached[part] then table.insert(extra,{a=root,b=part,offset=root.CFrame:ToObjectSpace(part.CFrame)}) end
		end
		local delta=CFrame.identity
		if actor.role == "PLAYER_PLACEHOLDER" and data.player_start and data.player_start.actor_id == actor.id then
			delta=runtime.PlayerDelta(data,actor.id)
		end
		return {data=actor,model=model,parts=all,root=root,edges=ordered,extra=extra,delta=delta,joints=controlledJoints,
			PrepareVisual=prepareVisual,Apply=applyRig}
	end
	for _, actor in data.actors do table.insert(self.actors,rig(actor,bindings.Actors[actor.id])) end
	for _, prop in data.animated_props do
		local object=bindings.Props[prop.id]
		assert(object and (object:IsA("Model") or object:IsA("BasePart")), bridgeText("Не найден подвижный предмет: ", "Animated prop not found: ") .. prop.name)
		local parts=partsOf(object)
		assert(#parts>0,bridgeText("У подвижного предмета нет геометрии: ", "Animated prop has no geometry: ")..prop.name)
		local layout=runtime.PropLayout and runtime.PropLayout(object,prop)
		table.insert(self.props,{data=prop,object=object,parts=parts,layout=layout})
	end
	function self.CaptureLocalState(saved: any?)
		assert(not self.localCaptured, bridgeText("Исходное состояние уже сохранено", "The original state has already been saved"))
		self.localCaptured=true
		if saved then self.LocalSnapshots=saved; return end
		for _, actor in self.actors do
			for _, edge in actor.edges do table.insert(self.LocalSnapshots,{object=edge.motor,name="Transform",value=edge.motor.Transform}) end
		end
		for _, list in {self.actors,self.props} do
			for _, entry in list do
				local extras={}
				for _, edge in entry.extra or {} do extras[edge.b]=edge end
				for _, part in entry.parts do
					local edge=extras[part]
					table.insert(self.LocalSnapshots,{object=part,name="CFrame",value=part.CFrame,
						reference=if edge then edge.a else nil,offset=if edge then edge.offset else nil})
				end
			end
		end
		local seen={}
		for _, prop in self.props do
			if prop.layout then
				for _,saved in prop.layout.saved do table.insert(self.LocalSnapshots,saved) end
			end
			local objects=prop.object:GetDescendants()
			table.insert(objects,prop.object)
			for _, object in objects do
				if object:IsA("Model") and not seen[object] then
					seen[object]=true
					local pivot=if object.PrimaryPart then object.WorldPivot else object:GetPivot()
					table.insert(self.LocalSnapshots,{object=object,name="WorldPivot",value=pivot})
				end
			end
		end
	end
	function self.RestoreLocalState(positions: boolean?)
		if self.localRestored then return end
		self.localRestored=true
		local errors={}
		for index=#self.LocalSnapshots,1,-1 do
			local saved=self.LocalSnapshots[index]
			if (saved.name~="WorldPivot" and saved.name~="CFrame" and not saved.propSize) or positions~=false then
				local ok,message=pcall(function() if saved.object and saved.object.Parent then saved.object[saved.name]=saved.value end end)
				if not ok then table.insert(errors,tostring(message)) end
			end
		end
		if #errors>0 then error(table.concat(errors,"; "),0) end
	end
	local function freeze()
		-- Bind only on the visual copy, never during the server's preflight.
		for _,prop in self.props do
			local object=prop.object
			if runtime.PropMover then
				prop.move=runtime.PropMover(object,prop.layout)
			elseif object:IsA("Model") then
				prop.move=function(frame) object:PivotTo(frame) end
			else
				-- Previously imported results keep their own older PlaybackAdapter.
				-- Carry every loose part without rewriting the stored adapter.
				local offsets={}
				for _,part in prop.parts do
					offsets[part]=if part==object then CFrame.identity else object.CFrame:ToObjectSpace(part.CFrame)
				end
				prop.move=function(frame)
					for part,offset in offsets do part.CFrame=frame*offset end
				end
			end
		end
		-- Disable the live engine's joint solver, as edit-preview clones already
		-- do. Otherwise Animator's batched Transform and assembly physics can
		-- overwrite the direct sampled CFrames after PreSimulation.
		for _, actor in self.actors do
			local humanoid=actor.model:FindFirstChildWhichIsA("Humanoid")
			if humanoid then property(humanoid,"RequiresNeck",false) end
		end
		for _, list in {self.actors,self.props} do
			for _, entry in list do
				for _, part in entry.parts do
					if not self.snapshots[part] then
						self.snapshots[part]=part.CFrame
						property(part,"Anchored",true)
						property(part,"CanCollide",false)
					end
				end
			end
		end
		for _, actor in self.actors do
			for _, joint in actor.joints do property(joint,"Enabled",false) end
		end
		for _, actor in self.actors do
			local humanoid=actor.model:FindFirstChildWhichIsA("Humanoid")
			if humanoid then property(humanoid,"AutoRotate",false); property(humanoid,"WalkSpeed",0); property(humanoid,"JumpPower",0); property(humanoid,"JumpHeight",0) end
			local animate=actor.model:FindFirstChild("Animate")
			if animate and animate:IsA("BaseScript") then property(animate,"Enabled",false) end
		end
	end
	function self.BeginMirror(saved: any)
		assert(not self.begun, bridgeText("Катсцена уже запущена", "The cutscene is already playing"))
		self.begun, self.mirrored=true,true
		self.CaptureLocalState(saved)
		local extras={}
		for _, record in self.LocalSnapshots do if record.reference and record.offset then extras[record.object]=record end end
		for _, actor in self.actors do
			for _, edge in actor.extra do
				local record=extras[edge.b]
				if record then edge.a,edge.offset=record.reference,record.offset end
			end
		end
		freeze() -- immediately, without waiting for server property replication
	end
	function self.Begin()
		assert(not self.begun, bridgeText("Катсцена уже запущена", "The cutscene is already playing"))
		self.begun=true
		for _, actor in self.actors do
			for _, edge in actor.extra do edge.offset=edge.a.CFrame:ToObjectSpace(edge.b.CFrame) end
		end
		self.CaptureLocalState()
		freeze()
	end
	function self.Apply(time: number)
		local samples=runtime.Sample(data,time)
		for _, actor in self.actors do
			assert(actor.root.Parent, bridgeText("Персонаж удалён во время катсцены", "An actor was removed during playback"))
			local poses=runtime.SamplePoses(actor.data.animation,time)
			actor:Apply(self.Anchor*actor.delta*samples.actors[actor.data.id].cframe, poses)
			for _, edge in actor.extra do edge.b.CFrame=edge.a.CFrame*edge.offset end
		end
		for _, prop in self.props do
			local sample=samples.animated_props[prop.data.id]
			prop.move(self.Anchor*sample.cframe,sample.scale)
		end
		return samples
	end
	function self.Restore(positions: boolean?)
		if self.restored then return end
		self.restored=true
		local errors={}
		local function attempt(callback)
			local ok,message=pcall(callback); if not ok then table.insert(errors,tostring(message)) end
		end
		if positions ~= false then
			for part,frame in self.snapshots do attempt(function() if part.Parent then part.CFrame=frame end end) end
		end
		-- PivotTo changes WorldPivot independently of part CFrames. Restore it
		-- without moving geometry, and always restore Motor6D.Transform.
		attempt(function() self.RestoreLocalState(positions) end)
		for index=#self.properties,1,-1 do
			local saved=self.properties[index]
			attempt(function() if saved.object.Parent then saved.object[saved.name]=saved.value end end)
		end
		if #errors>0 then error(table.concat(errors,"; "),0) end
	end
	return self
end

-- Static templates may be assembled on the server in ReplicatedStorage, but
-- their geometry is animated only after a client has copied it into Workspace.
function Playback.CloneSources(roots: any, folder: any): any
	local key="RRB_LocalCloneSource"
	local records,map={},{}
	local function all(object)
		local list=object:GetDescendants(); table.insert(list,1,object); return list
	end
	local ok,problem=pcall(function()
		for _,source in roots do
			for _,object in all(source) do
				local record={object=object,archivable=object.Archivable,tag=object:GetAttribute(key)}
				table.insert(records,record)
				object.Archivable=true; object:SetAttribute(key,#records)
			end
			local clone=source:Clone()
			assert(clone,bridgeText("Не удалось создать копию: ", "Could not clone ")..source.Name)
			clone.Parent=folder
			for _,object in all(clone) do
				local id=object:GetAttribute(key)
				assert(id and records[id],bridgeText("Неполная копия: ", "Incomplete clone of ")..source.Name)
				map[records[id].object]=object
				object:SetAttribute(key,records[id].tag)
			end
		end
	end)
	for _,record in records do
		record.object.Archivable=record.archivable
		record.object:SetAttribute(key,record.tag)
	end
	if not ok then error(problem,0) end
	return map
end

-- Reuse native objects on the animated clones. Only standalone effects,
-- missing endpoints and the player stand-in need temporary carriers.
function Playback.StageEffects(data: any, bindings: any, container: any, map: any, offset: CFrame, hide: any?)
	local wanted, found, mounts = {}, {}, {}
	for _,track in data.effects do wanted[track.id]=track.kind end
	local function consider(item: any)
		local id=item:GetAttribute("RRB_VFXId")
		if id and wanted[id]==item.ClassName then found[id]=item end
	end
	for object in map do consider(object) end
	for _,list in {bindings.Placeholders or {},bindings.Environment or {}} do
		for _,root in list do
			if not map[root] then
				for _,item in root:GetDescendants() do consider(item) end
			end
		end
	end
	for _,item in bindings.Media or {} do consider(item) end
	local function onPlayer(item: any)
		for _,dummy in bindings.Placeholders or {} do
			if item==dummy or item:IsDescendantOf(dummy) then return true end
		end
		return false
	end
	local function mount(host: any)
		if mounts[host] then return mounts[host] end
		local player=onPlayer(host)
		if map[host] and not player then return map[host] end
		local socket=host:IsA("Attachment")
		local pose=if socket then host.WorldCFrame else host.CFrame
		local part=Instance.new("Part")
		part.Name="RRB_VFX"
		part.Anchored,part.CanCollide,part.CanTouch,part.CanQuery=true,false,false,false
		part.Transparency,part.CastShadow=1,false
		part.Size=if socket then Vector3.new(.05,.05,.05) else host.Size
		part.CFrame=offset*pose
		part.Parent=container
		if player then
			local limb=if socket then host:FindFirstAncestorWhichIsA("BasePart") else host
			if limb then
				part:SetAttribute("RRB_VFXPart",limb.Name)
				part:SetAttribute("RRB_VFXOffset",limb.CFrame:ToObjectSpace(pose))
			end
		end
		if socket then
			local point=Instance.new("Attachment")
			point.Parent=part
			mounts[host]=point
		else mounts[host]=part end
		return mounts[host]
	end
	for id,source in found do
		local copy=if onPlayer(source) then nil else map[source]
		if not copy then
			copy=Playback.CloneSources({source},container)[source]
			for _,child in copy:GetChildren() do child:Destroy() end
			if source:IsA("ParticleEmitter") then copy.Parent=mount(source.Parent) end
		end
		if not source:IsA("ParticleEmitter") then
			assert(source.Attachment0 and source.Attachment1,source.Name.." · Attachment0 / Attachment1")
			copy.Attachment0,copy.Attachment1=mount(source.Attachment0),mount(source.Attachment1)
		end
		copy.Enabled=false
		if hide and not map[source] then hide(source) end
	end
end

function Playback.SourceRoots(included: any): any
	local roots={}
	for object in included do
		local nested=false; local cursor=object.Parent
		while cursor do if included[cursor] then nested=true; break end; cursor=cursor.Parent end
		if not nested then table.insert(roots,object) end
	end
	return roots
end

-- Share the same visibility and cleanup rules for rig, cutscene and client playback.
-- Two simultaneous shots may hide the same world model on one client.
-- Only the last release restores its original local properties.
local masked: any = {}
local atmosphereLayers: any = {}
function Playback.NewVisibilityMask(): any
	local self: any = {hidden={}, connections={}, restored=false}
	function self.RememberIn(folder: Instance)
		self.backup=folder
	end
	local function remember(object: any, saved: any)
		if not self.backup then return end
		local record=Instance.new("ObjectValue")
		record.Name="RRB_OriginalVisibility"
		record.Archivable=false
		record.Value=object
		for name,value in saved.entry.values do
			record:SetAttribute(name,if name=="DisplayDistanceType" and typeof(value)=="EnumItem" then value.Name else value)
		end
		record.Parent=self.backup
		saved.record=record
	end
	local function restoreMask(object: any, saved: any)
		if saved.record and saved.record.Parent then saved.record:Destroy() end
		local entry=saved.entry
		entry.count-=1
		if entry.count>0 then return end
		masked[object]=nil
		for property,value in entry.values do pcall(function() object[property]=value end) end
	end
	function self.Restore()
		if self.restored then return end
		self.restored=true
		for _,connection in self.connections do connection:Disconnect() end
		for object,saved in self.hidden do restoreMask(object,saved) end
		self.hidden,self.connections={},{}
	end
	local function mask(object: any, root: any)
		if self.hidden[object] then self.hidden[object].root=root; return end
		local values
		if object:IsA("BasePart") then values={LocalTransparencyModifier=1,CastShadow=false}
		-- Studio can start Play while the preview is paused. Never bake a
		-- temporary mask into the face or texture copied into the play session.
		elseif object:IsA("Decal") or object:IsA("Texture") then values={LocalTransparencyModifier=1}
		elseif object:IsA("Humanoid") then values={DisplayDistanceType=Enum.HumanoidDisplayDistanceType.None}
		elseif object:IsA("ParticleEmitter") or object:IsA("Trail") then values={Enabled=false,Transparency=NumberSequence.new(1)}
		elseif object:IsA("Sound") then values={Volume=0}
		elseif object:IsA("ScreenGui") or object:IsA("BillboardGui") or object:IsA("SurfaceGui") or object:IsA("Beam")
			or object:IsA("Fire") or object:IsA("Smoke") or object:IsA("Sparkles")
			or object:IsA("Light") or object:IsA("Highlight") then values={Enabled=false} end
		if not values then return end
		local saved=masked[object]
		if saved then
			saved.count+=1
			self.hidden[object]={entry=saved,root=root}
			remember(object,self.hidden[object])
			return
		end
		saved={values={},hidden=values,count=1}
		masked[object]=saved
		self.hidden[object]={entry=saved,root=root}
		for property in values do saved.values[property]=object[property] end
		remember(object,self.hidden[object])
		for property,value in values do object[property]=value end
	end
	-- F5 shares the original value with any concurrent private shots. Hide
	-- only the layer itself, leaving its children (e.g. sounds) untouched.
	function self.HideOne(object: Instance)
		if not self.restored then mask(object,object) end
	end
	function self.Hide(source: Instance)
		if self.restored or not source.Parent or self.connections[source] then return end
		self.connections[source]=source.DescendantAdded:Connect(function(object)
			if not self.restored then mask(object,source) end
		end)
		mask(source,source)
		for _,object in source:GetDescendants() do mask(object,source) end
	end
	function self.Watch(link: ObjectValue)
		local function update()
			if link.Value then self.Hide(link.Value) end
		end
		self.connections[link]=link.Changed:Connect(update)
		update()
	end
	function self.EnforceVisibility()
		if self.restored then return end
		for object,saved in self.hidden do
			if object.Parent and (object==saved.root or object:IsDescendantOf(saved.root)) then
				for property,value in saved.entry.hidden do if object[property]~=value then object[property]=value end end
			else restoreMask(object,saved); self.hidden[object]=nil end
		end
	end
	return self
end

-- No Animator, physics ownership, or object reference may connect these visual
-- copies to the real Character / shared scene. Originals are only masked locally.
function Playback.NewPrivate(data: any, anchor: CFrame, sources: any, runtime: any, options: any?): any
	local runService = game:GetService("RunService")
	local editPreview = options and options.EditPreview
	if editPreview then
		assert(runService:IsStudio() and runService:IsEdit(), bridgeText("Предпросмотр доступен только в режиме редактирования Studio", "Preview is only available in Studio edit mode"))
	else
		assert(runService:IsClient(), bridgeText("Приватное воспроизведение доступно только на клиенте", "Private playback is client-only"))
	end
	local visibility=Playback.NewVisibilityMask()
	local self: any = {copies={}, map={}, roots={}, restored=false, EnforceVisibility=visibility.EnforceVisibility}
	self.Folder=Instance.new("Folder")
	self.Folder.Name = if editPreview then "RRB_RigPreview" else "RRB_PrivateCinematic"
	self.Folder:SetAttribute(if editPreview then "RRB_TemporaryPreview" else "RRB_PrivateCinematic", true)
	if editPreview then self.Folder.Archivable = false; visibility.RememberIn(self.Folder) end
	function self.Restore()
		if self.restored then return end
		self.restored=true
		if self.atmosphere then self.atmosphere.Restore() end
		local ok, problem=pcall(function() self.Folder:Destroy() end)
		visibility.Restore()
		if not ok then error(problem,0) end
	end
	local function build()
		local included={}
		local function include(object: any)
			assert(object and object.Parent,bridgeText("Объект катсцены ещё не загрузился на клиенте", "A cutscene object has not loaded on this client yet"))
			included[object]=true
		end
		if sources.Scene then include(sources.Scene) end
		for _,list in {sources.Actors,sources.Props,sources.Environment or {}} do
			for _,object in list do include(object) end
		end
		self.roots=Playback.SourceRoots(included)
		-- Stable identity also handles identical sibling names and non-Archivable
		-- character parts. Restore every temporary source field even if Clone fails.
		self.map=Playback.CloneSources(self.roots,self.Folder)
		if options and options.PartIds then
			for source, clone in self.map do
				if source:IsA("BasePart") or source:IsA("Bone") then clone:SetAttribute("RRB_PartId",options.PartIds[source]) end
			end
		end
		-- Remove imported player dummies: the player's appearance supplies this role.
		for _,source in sources.Placeholders or {} do
			local clone=self.map[source]
			if clone then clone:Destroy() end
		end
		local function remap(object: any, property: string)
			local source=object[property]
			if source and typeof(source)=="Instance" and not source:IsDescendantOf(self.Folder) then
				object[property]=self.map[source]
			end
		end
		local offset=anchor*(sources.SourceAnchor or anchor):Inverse()
		for _,object in self.Folder:GetDescendants() do
			if not object:IsDescendantOf(self.Folder) then continue end
			if object:IsA("LuaSourceContainer") or object:IsA("BaseScript") or object:IsA("ModuleScript")
				or object:IsA("Animator") or (not editPreview and object:IsA("Tool"))
				or (editPreview and object:IsA("KeyframeSequence")) or object:IsA("ProximityPrompt")
				or object:IsA("ClickDetector") or object:IsA("ForceField") then object:Destroy()
			elseif object:IsA("BasePart") then
				object.Anchored,object.CanCollide,object.CanTouch,object.CanQuery=true,false,false,false
				object.LocalTransparencyModifier=0
				object.CFrame=offset*object.CFrame
			elseif object:IsA("Decal") or object:IsA("Texture") then
				object.LocalTransparencyModifier=0
			elseif object:IsA("Model") then
				-- Restore the pivot on our local copy before PropLayout or
				-- PivotTo measures offsets. A PrimaryPart defines its own pivot.
				if not object.PrimaryPart then
					local pivot=not editPreview and object:GetAttribute("RRB_ViewProp") and object:GetAttribute("RRB_ViewPivot")
					object.WorldPivot=offset*(if typeof(pivot)=="CFrame" then pivot else object:GetPivot())
				end
				object:SetAttribute("RRB_CinematicScene",nil)
			elseif object:IsA("Humanoid") then
				object.RequiresNeck=false
				object.DisplayDistanceType=Enum.HumanoidDisplayDistanceType.None
			elseif object:IsA("Sound") then
				local playing=object:GetAttribute("RRB_PrivateSoundPlaying") or object.Playing
				object.Playing=false; object.PlayOnRemove=false
				if playing then
					self.sounds=self.sounds or {}; table.insert(self.sounds,object)
				end
			elseif object:IsA("Motor6D") then
				remap(object,"Part0"); remap(object,"Part1")
				local rest=object:GetAttribute("RRB_RestC0")
				if not editPreview and typeof(rest)=="CFrame" then object.C0=rest end
				object.Transform=CFrame.identity; object.Enabled=false
			elseif object:IsA("Weld") or object:IsA("WeldConstraint") or object:IsA("ManualWeld") then
				-- Playback.New must see the original enabled state to bind visual
				-- children. The cloned joints are disabled before entering Workspace.
				remap(object,"Part0"); remap(object,"Part1")
			elseif object:IsA("Constraint") then
				remap(object,"Attachment0"); remap(object,"Attachment1"); object.Enabled=false
			elseif object:IsA("Beam") or object:IsA("Trail") then
				remap(object,"Attachment0"); remap(object,"Attachment1")
			elseif object:IsA("ObjectValue") then remap(object,"Value")
			elseif object:IsA("BillboardGui") or object:IsA("SurfaceGui") or object:IsA("Highlight") then remap(object,"Adornee") end
		end
		-- Tool grips can live under an arm instead of under the removed Tool.
		for _,object in self.Folder:GetDescendants() do
			if object:IsA("Motor6D") or object:IsA("Weld") or object:IsA("WeldConstraint") or object:IsA("ManualWeld") then
				if not object.Part0 or not object.Part1 or not object.Part0:IsDescendantOf(self.Folder)
					or not object.Part1:IsDescendantOf(self.Folder) then object:Destroy() end
			end
		end
		local bindings={Actors={},Props={}}
		for id,source in sources.Actors do bindings.Actors[id]=self.map[source] end
		for id,source in sources.Props do bindings.Props[id]=self.map[source] end
		self.Bindings=bindings
		self.poses=Playback.New(data,anchor,bindings,runtime)
		for _, object in self.Folder:GetDescendants() do
			if object:IsA("Weld") or object:IsA("WeldConstraint") or object:IsA("ManualWeld") then object.Enabled=false end
		end
		self.poses.Begin()
		for _, actor in self.poses.actors do actor:PrepareVisual() end
		self.poses.Apply(0)
		if data.lights then
			self.lights=runtime.NewLights(data,self.Folder,anchor)
			self.lights.Update(0)
		end
		if data.effects then self.effects=runtime.NewEffects(data,self.Folder,bindings) end
		-- A scheduled shot can prepare its copies without revealing them early.
		function self.Show()
			if self.restored or self.Folder.Parent then return end
			for _,source in sources.Mask or self.roots do visibility.Hide(source) end
			for _,link in sources.Watch or {} do visibility.Watch(link) end
			if data.atmosphere then
				self.atmosphere=runtime.NewAtmosphere(data,atmosphereLayers)
				self.atmosphere.Update(self.lastTime or 0)
			end
			self.Folder.Parent=workspace
			-- Emit only after the posed copy has entered Workspace.
			if self.effects then self.effects.Update(self.lastTime or 0) end
		end
		if not (options and options.DeferShow) then self.Show() end
	end
	local ok,problem=pcall(build)
	if not ok then self.Restore(); error(problem,0) end
	function self.Apply(time: number)
		assert(not self.restored,bridgeText("Локальная катсцена уже завершена", "Local playback has ended"))
		local sample=self.poses.Apply(time)
		if self.lights then self.lights.Update(time) end
		if self.effects and self.Folder.Parent then self.effects.Update(time) end
		self.lastTime=time
		if self.atmosphere then self.atmosphere.Update(time) end
		return sample
	end
	function self.StartSounds()
		if self.soundStarted or self.restored then return end
		self.soundStarted=true
		for _,sound in self.sounds or {} do if sound.Parent then sound:Play() end end
	end
	return self
end

return Playback
