-- Execute the production exporter with direct Explorer children and references.
local factory = require("../../artifacts/cinematic_scene_factory")
local checks, instances, serial = 0, {}, 0
local failProperty = nil
local function check(ok, message) assert(ok, message); checks += 1 end
local function cf(x, y, z, angle)
	local c, s = math.cos(angle or 0), math.sin(angle or 0)
	local result = {x,y,z,c,0,s,0,1,0,-s,0,c}
	function result:GetComponents() return table.unpack(self,1,12) end
	function result:ToAxisAngle() return {},0 end -- import checks the identity frame only
	function result:ToObjectSpace(b)
		local out = cf(0,0,0)
		for i=1,3 do
			out[i] = 0
			for k=1,3 do out[i] += self[3+(k-1)*3+i] * (b[k]-self[k]) end
			for j=1,3 do
				local sum=0
				for k=1,3 do sum += self[3+(k-1)*3+i]*b[3+(k-1)*3+j] end
				out[3+(i-1)*3+j]=sum
			end
		end
		return out
	end
	function result:Inverse() return self:ToObjectSpace(cf(0,0,0)) end
	return setmetatable(result, {
		__index=function(self,key)
			if key=="Position" then return {X=self[1],Y=self[2],Z=self[3],Magnitude=math.sqrt(self[1]^2+self[2]^2+self[3]^2)} end
			if key=="Rotation" then local out=cf(0,0,0); for i=4,12 do out[i]=self[i] end; return out end
		end,
		__add=function(self,vector)
			local out=cf(self[1]+vector.X,self[2]+vector.Y,self[3]+vector.Z)
			for i=4,12 do out[i]=self[i] end
			return out
		end,
	})
end
local function instance(class, name, parent)
	local obj = setmetatable({ClassName=class,Name=name,Parent=parent,attrs={}}, {
		__index=function(self,key)
			if key=="Source" and table.find({"ModuleScript","Script","LocalScript"},self.ClassName) then return "" end
		end,
		__newindex=function(self,key,value)
			if key=="Source" or key=="Value" then
				assert(#value<200000,"Provided string length exceeds max length (200000)")
				if failProperty==key then error("injected "..key.." failure") end
			end
			rawset(self,key,value)
		end,
	})
	function obj:IsA(kind) return kind==self.ClassName or (kind=="BasePart" and (self.ClassName=="Part" or self.ClassName=="MeshPart")) end
	function obj:GetChildren()
		local result={}
		for _, child in instances do if child.Parent==self then table.insert(result,child) end end
		return result
	end
	function obj:GetDescendants()
		local result={}
		for _, child in self:GetChildren() do
			table.insert(result,child)
			for _, descendant in child:GetDescendants() do table.insert(result,descendant) end
		end
		return result
	end
	function obj:IsDescendantOf(other)
		local cursor=self.Parent
		while cursor do if cursor==other then return true end; cursor=cursor.Parent end
		return false
	end
	function obj:FindFirstChild(name)
		for _, child in self:GetChildren() do if child.Name==name then return child end end
		return nil
	end
	function obj:FindFirstChildWhichIsA(kind, recursive)
		for _, child in (if recursive then self:GetDescendants() else self:GetChildren()) do
			if child:IsA(kind) then return child end
		end
		return nil
	end
	function obj:GetAttribute(name) return self.attrs[name] end
	function obj:Destroy()
		for _, child in self:GetChildren() do child:Destroy() end
		self.Parent, self.destroyed = nil,true
	end
	function obj:SetAttribute(name,value) self.attrs[name]=value end
	function obj:GetPivot() return self.WorldPivot end
	function obj:GetFullName() return (if self.Parent then self.Parent:GetFullName().."." else "")..self.Name end
	if obj:IsA("BasePart") then
		obj.CFrame, obj.Size, obj.Color = cf(8300,25,-4200,.7), {X=2,Y=4,Z=1}, {R=.5,G=.4,B=.3}
		obj.Material, obj.Transparency, obj.Reflectance = {Name="Wood"},0,0
		obj.Anchored, obj.CanCollide = true,false
	end
	table.insert(instances,obj)
	return obj
end
local workspace = instance("Workspace","Workspace")
local scene = instance("Model","CinematicScene",workspace)
scene.attrs = {RRB_CinematicScene=true,RRB_SceneVersion=2,RRB_SceneId="testProp-scene",FPS=30,FrameStart=0,FrameEnd=60,EnvironmentMode="INCLUDE_DESCENDANTS"}
scene.WorldPivot=cf(0,0,0)
local actors=instance("Folder","Actors",scene)
local props=instance("Folder","AnimatedProps",scene)
local environment=instance("Folder","Environment",scene)
local testProp=instance("Model","TestProp",props)
testProp.WorldPivot=cf(8300,25,-4200,.7)
local leaf=instance("MeshPart","TestPropLeaf",testProp)
local handle=instance("Part","Handle",testProp)
handle.CFrame=cf(8301,26,-4200,1.2)
local mount=instance("Motor6D","OptionalMount",testProp)
mount.Part0=handle
instance("Script","NeverExport",testProp)
local selected={scene}
local http={GenerateGUID=function() serial+=1; return "id"..serial end}
local failSelection = false
local services={HttpService=http,RunService={IsRunning=function() return false end},Selection={Get=function() return selected end,Set=function(_,value)
	assert(not failSelection,"injected selection failure"); selected=value
end},ReplicatedStorage=instance("Folder","ReplicatedStorage"),
	ServerScriptService=instance("ServerScriptService","ServerScriptService"),
	StarterPlayer=instance("StarterPlayer","StarterPlayer")}
instance("StarterPlayerScripts","StarterPlayerScripts",services.StarterPlayer)
local instanceApi={new=function(class) return instance(class,class) end}
local storage=require("../../artifacts/cinematic_storage_factory")(instanceApi)
local game={GetService=function(_,name) return services[name] end}
local install=require("../../artifacts/cinematic_install_factory")(game,instanceApi)
local dependencies={
	locale={t=function(ru,en) return ru end, get=function() return "ru" end},
	beginRecording=function() end,finishRecording=function() end,
	newVisualBatch=function() return {textures={},read=function(part,data) data.size={part.Size.X,part.Size.Y,part.Size.Z} end} end,
}
local api=factory({workspace=workspace,Instance=instanceApi,Storage=storage,Install=install,
	CFrame={identity=cf(0,0,0),new=function(...) local result=cf(0,0,0); local values={...}; for i=1,12 do result[i]=values[i] or result[i] end; return result end},
	game=game})(dependencies)
local payload=api.Serialize()
check(#payload.actors==0 and #payload.animated_props==1 and #payload.environment.nodes==0,"Prop-only scene omitted direct child")
local prop=payload.animated_props[1]
check(#prop.nodes==3,"Visual hierarchy or Script filtering changed")
for i,value in cf(0,0,0) do if type(i)=="number" then check(math.abs(prop.local_transform[i]-value)<1e-8,"Prop pivot not localized") end end
local expected=testProp.WorldPivot:ToObjectSpace(handle.CFrame)
for _, node in prop.nodes do
	if node.name=="Handle" then for i=1,12 do check(math.abs(node.local_transform[i]-expected[i])<1e-8,"Position/rotation not localized") end end
end
check(leaf.Anchored and not leaf.CanCollide and leaf.Parent==testProp,"Export modified source physics or hierarchy")
check(prop.id==api.Serialize().animated_props[1].id,"Direct child ID is unstable")

-- Direct environment inside CinematicScene must not be blocked by its ancestor.
local floor=instance("Part","Floor",environment)
local result=api.Serialize()
check(#result.environment.nodes==1 and result.environment.nodes[1].name=="Floor","Direct environment excluded")
local link=instance("ObjectValue","TestPropLink",props); link.Value=testProp
result=api.Serialize()
check(#result.animated_props==1,"Reference plus direct child exported twice")
link.Parent=nil
testProp.Parent=workspace
link.Parent=props
result=api.Serialize()
check(#result.animated_props==1,"Existing external references broke")
link.Parent=nil
floor.Parent=workspace
local ok,message=pcall(api.Serialize)
check(not ok and string.find(message,"нет геометрии",1,true),"Empty scene reported success")
link.Parent=props; link.Value=nil
ok,message=pcall(api.Serialize)
check(not ok and string.find(message,"ссылка",1,true),"Deleted source reference ignored")
link.Parent=nil
leaf.Parent=props
local swordLines=instance("Motor6D","AccessoryLines",leaf)
swordLines.Part0=leaf
selected={leaf}
api.AddSelection("AnimatedProps")
selected={scene}
result=api.Serialize()
check(#result.actors==0 and #result.animated_props==1 and #result.animated_props[1].nodes==1,"A MeshPart with an incomplete joint was classified as an actor")
check(result.animated_props[1].id==leaf.attrs.RRB_ObjectId and swordLines.Parent==leaf and swordLines.Part0==leaf,
	"Prop export changed the identity or the mounted joint")
leaf.Parent=actors
ok,message=pcall(api.Serialize)
check(not ok and string.find(message,"Персонажи/TestPropLeaf (MeshPart)",1,true),"Object in the wrong category was not identified")
leaf.Parent=workspace
floor.Parent=environment
result=api.Serialize()
check(#result.actors==0 and #result.animated_props==0 and #result.environment.nodes==1,"Environment-only scene rejected")

-- Match the user's room: only loose parts, alphabetically first a tilted sign.
local billboard=instance("MeshPart","BillboardPart",environment)
billboard.CFrame=cf(8305,28,-4200)
billboard.CFrame[8],billboard.CFrame[9],billboard.CFrame[11],billboard.CFrame[12]=0,-1,1,0
scene.attrs.RRB_OriginReferenceId=nil
scene.attrs.RRB_OriginPolicy=nil -- migrate old stored arbitrary rotation once
scene.WorldPivot=billboard.CFrame
local floorWorld=floor.CFrame
result=api.Serialize()
local frame=api.VirtualOrigin(false)
for i=4,12 do check(math.abs(frame[i]-cf(0,0,0)[i])<1e-8,"Tilted decorative part rotated the whole room") end
check(floor.CFrame==floorWorld,"Origin migration changed source floor")
scene.WorldPivot=cf(100,0,200,1.3)
frame=api.VirtualOrigin(false)
for i=4,12 do check(math.abs(frame[i]-scene.WorldPivot[i])<1e-8,"Deliberate scene rotation was lost") end

-- Full production ImportAnimation with real Blender data above the Source cap.
local large=require("../../artifacts/cinematic_large_roundtrip")
local json=require("../../artifacts/cinematic_large_json")
check(#json>200000,"Large Blender regression fixture is too small")
scene.attrs.RRB_SceneId=large.scene_id
local bindings, targetModels = {}, {}
for _, actor in large.actors do
	local model=instance("Model",actor.name,if actor.role=="ANIMATED_PROP" then props else actors)
	model.attrs={RRB_RigId=actor.animation.rig_id,RRB_ObjectId=actor.id}
	local partsById,motorsByChildId={},{}
	for _, binding in actor.part_bindings do
		local part=instance("Part",binding.name,model)
		part.attrs.RRB_PartId=binding.id; partsById[binding.id]=part
	end
	for _, binding in actor.part_bindings do
		if binding.parent_id then
			local joint=instance("Motor6D","Joint",model)
			joint.Part0,joint.Part1=partsById[binding.parent_id],partsById[binding.id]
			joint.C0, joint.C1 = cf(0,0,0), cf(0,0,0)
			motorsByChildId[binding.id]=joint
		end
	end
	bindings[model]={partsById,motorsByChildId}
	targetModels[actor.id]=model
end
local moving=instance("MeshPart","MovingTestProp",props)
moving.attrs.RRB_ObjectId=large.animated_props[1].id
local unrelatedJoint=instance("Motor6D","AccessoryLines",moving)
unrelatedJoint.Part0=moving
local validation=require("../../roblox_plugin/CinematicValidation")
dependencies.normalizeCinematic,dependencies.validateCinematic=validation.Normalize,validation.Animation
dependencies.inspectRig=function() end
dependencies.bindRig=require("../../artifacts/cinematicplayback_factory")({}).BindRig
dependencies.runtimeSource,dependencies.validationSource,dependencies.timelineSource="return {}","return {}","return {}"
dependencies.playbackSources={}
for _, name in {"CinematicPlayback","CinematicService","CinematicPlacement","CinematicOrigin","CinematicSelection","CinematicServer","CinematicClient","CinematicTrigger"} do
	dependencies.playbackSources[name]="return {}"
end
http.JSONEncode=function() return json end
local failSequence=false
dependencies.createKeyframeSequence=function(model,payload,destination,skeleton)
	local sequence=instance("KeyframeSequence",payload.name,destination)
	assert(not failSequence,"injected sequence failure")
	check(skeleton.partsById[payload.root_part_id]==bindings[model][1][payload.root_part_id],"Wrong actor sequence binding")
	local keys=payload.keyframes
	check(keys[1].frame==large.frame_start and keys[#keys].frame==large.frame_end,"Skeletal track lost its endpoints")
	check(#keys==921 or (#keys==2 and keys[1].poses[1].part_id=="child"),"Moving skeletal frames were dropped")
	return sequence
end
local imported=api.ImportAnimation(large)
check(imported.Parent.Name=="Cinematics","Import not committed")
local configs=services.ServerScriptService:FindFirstChild("RobloxRigBridgeTriggers")
local config=configs:FindFirstChild(scene.Name)
check(config and config:GetAttribute("RRB_SceneId")==large.scene_id,"Missing trigger settings")
config.Source="return {Mode='Player'}"
local opened
dependencies.openScript=function(settings) opened=settings end
check(api.OpenTrigger()==config and opened==config and selected[1]==config,"Trigger shortcut opened the wrong script")
check(config.Source=="return {Mode='Player'}" and scene.attrs.RRB_LastResult==imported.Name,"Setup overwrote game code or animation")
check(imported:FindFirstChild("Bindings"):FindFirstChild(moving.attrs.RRB_ObjectId).Value==moving,
	"A loose joint prevented the moving prop from importing")
local saved=imported:FindFirstChild("SceneData")
check(saved and #saved.Source<2048 and saved.attrs.RRB_ChunkCount>4,"Large scene was not chunked")
local chunks={}
for _, child in saved:GetChildren() do chunks[tonumber(string.match(child.Name,"%d+"))]=child.Value end
check(table.concat(chunks)==json,"Actual Blender data changed in Studio storage")
local previousResult=scene.attrs.RRB_LastResult
local previousDuration=api.Info().duration
local bridge=services.ReplicatedStorage:FindFirstChild("RobloxRigBridge")
local previousTestId=bridge:GetAttribute("RRB_TestSceneId")
local function rejectsImport(message)
	selected={scene}
	local first=#instances+1
	local ok,problem=pcall(api.ImportAnimation,large)
	check(not ok and string.find(tostring(problem),message,1,true),"Import failure not reported: "..tostring(problem))
	for i=first,#instances do check(instances[i].destroyed,"Failed import leaked an Instance") end
	check(scene.attrs.RRB_LastResult==previousResult,"Failure replaced the last successful import")
	check(not imported.destroyed and api.Info().duration==previousDuration,"Failure corrupted previous preview data")
	check(bridge:GetAttribute("RRB_TestSceneId")==previousTestId,"Failure lost the last selected Play Test scene")
end
moving.Parent=workspace
rejectsImport("Подвижный предмет отсутствует")
moving.Parent=props
local firstActor=large.actors[1]
local firstModel=targetModels[firstActor.id]
firstModel.Name="Renamed participant"
firstModel.attrs.RRB_RigId=nil
for _, part in bindings[firstModel][1] do part.attrs.RRB_PartId=nil end
local another=targetModels[large.actors[2].id]
another.attrs.RRB_RigId="stale-rig-id"
for _, part in bindings[another][1] do part.attrs.RRB_PartId="copied-part-id" end
local wrongModel=instance("Model","Duplicate identity",firstModel.Parent)
wrongModel.attrs.RRB_ObjectId=firstActor.id
rejectsImport("Неоднозначная запись")
selected={wrongModel}
api.AddSelection("Actors")
check(wrongModel.attrs.RRB_ObjectId~=firstActor.id and firstModel.attrs.RRB_ObjectId==firstActor.id,
	"Re-adding a copy replaced the original scene ID")
wrongModel:Destroy()
local _, motor=next(bindings[firstModel][2])
local previousParent=motor.Part0
motor.Part0=motor.Part1
rejectsImport("Motor6D")
motor.Part0=previousParent
failProperty="Value"; rejectsImport("injected Value"); failProperty=nil
failSequence=true; rejectsImport("injected sequence"); failSequence=false
failSelection=true; rejectsImport("injected selection"); failSelection=false
local previousClientSource=dependencies.playbackSources.CinematicClient
dependencies.playbackSources.CinematicClient=string.rep("x",200000)
rejectsImport("модуль playback")
dependencies.playbackSources.CinematicClient=previousClientSource
selected={scene}
local repeated=api.ImportAnimation(large)
check(#configs:GetChildren()==1 and config.Source=="return {Mode='Player'}","Reimport reset or duplicated trigger settings")
check(repeated==imported and not imported.destroyed and saved.destroyed,"Expected a stable result with fresh data")
check(scene.attrs.RRB_LastResult==repeated.Name,"Repeat import not activated")
check(repeated:FindFirstChild("Bindings"):FindFirstChild(firstActor.id).Value==firstModel,"Recovered actor lost its scene identity")
check(not firstModel.attrs.RRB_RigId and another.attrs.RRB_RigId=="stale-rig-id","Import changed registered rig IDs")
for _, part in bindings[firstModel][1] do check(not part.attrs.RRB_PartId,"Import rewrote missing part IDs") end
for _, part in bindings[another][1] do check(part.attrs.RRB_PartId=="copied-part-id","Import rewrote copied part IDs") end
-- Stable references, event-bearing data and reimport without replacing game code.
local originalPlay=repeated:FindFirstChild("Play")
-- 1.1 made a Play remote without ownership metadata. The first 1.2 import
-- retains it in a result that now has an event count. The next update must work too.
repeated:SetAttribute("RRB_EventCount",nil)
originalPlay:SetAttribute("RRB_Generated",nil)
local extension=instance("ModuleScript","GameIntegration",repeated)
extension.Source="return {Custom=true}"
config:SetAttribute("RRB_Camera","Off")
config:SetAttribute("RRB_Audience","All")
config:SetAttribute("RRB_OffsetMode","Manual")
local cue=table.clone(large)
cue.scene_version=3
cue.events={{id=1,frame=137,name="Grab",channel="SERVER"}}
cue.sounds={{frame=136,end_frame=165,name="Step",asset_id="rbxassetid://123",channel="VISUAL",volume=1,offset=0}}
local encoded
http.JSONEncode=function(_,document)
	encoded=document
	return '{"scene_version":3,"events":[{"id":1,"name":"Grab","channel":"SERVER","frame":'..document.events[1].frame..'}]}'
end
local stable=api.ImportAnimation(cue)
check(stable==repeated and stable:FindFirstChild("Play")==originalPlay,"Result or remote was replaced")
check(stable:GetAttribute("RRB_EventCount")==1 and encoded.events[1].frame==137,"Lost event before storage")
check(stable:GetAttribute("RRB_SoundCount")==1 and encoded.sounds[1].frame==136,"Lost sound before storage")
local firstData=stable:FindFirstChild("SceneData")
check(firstData:GetChildren()[1].Value:find('"frame":137',1,true),"Stored data lost event")
cue.events[1].frame=138
cue.sounds[1].frame=145
failSelection=true
local swapped,swapError=pcall(api.ImportAnimation,cue)
failSelection=false
check(not swapped and tostring(swapError):find("injected selection failure",1,true),"Legacy Play blocked the swap: "..tostring(swapError))
check(not firstData.destroyed and stable:FindFirstChild("SceneData")==firstData,"Rollback did not restore SceneData")
check(api.EventList()[1].frame==137 and stable:FindFirstChild("Play")==originalPlay,"Rollback lost active cue or remote")
check(select(4,api.EventList())[1].frame==136,"Failed update changed a sound")
api.RenameScene("Renamed")
check(config.Name=="Renamed" and config.Source=="return {Mode='Player'}","Rename lost script")
api.ImportAnimation(cue)
check(stable:FindFirstChild("SceneData")~=firstData and firstData.destroyed,"Data not replaced on update")
check(scene.Name=="Renamed" and api.EventList()[1].frame==138 and config.attrs.RRB_Camera=="Off","Reimport lost settings")
check(select(4,api.EventList())[1].frame==145,"Reimport lost audio timing")
check(stable:FindFirstChild("Play")==originalPlay and originalPlay:GetAttribute("RRB_Generated")==nil,"Replaced or claimed an unmarked remote")
for _,class in {"Script","RemoteEvent"} do
	local extra=instance(class,"Play",stable)
	local stored=stable:FindFirstChild("SceneData")
	local success,reason=pcall(api.ImportAnimation,cue)
	check(not success and tostring(reason):find("Play",1,true),"Accepted ambiguous Play: "..class)
	check(stable:FindFirstChild("SceneData")==stored and extra.Parent==stable and originalPlay.Parent==stable,"Play conflict modified the scene")
	extra:Destroy()
end
local duplicate=api.DuplicateScene("Another")
local copyId=duplicate:GetAttribute("RRB_SceneId")
local copyOutput=stable.Parent:FindFirstChild(duplicate.attrs.RRB_LastResult)
check(copyId~=large.scene_id and copyOutput~=stable and encoded.scene_id==copyId,"Copy did not get independent IDs")
check(api.EventList()[1].frame==138 and api.PlaybackSettings(duplicate).attrs.RRB_Audience=="All","Copy lost data")
check(select(4,api.EventList())[1].frame==145,"Duplicate lost sounds")
check(copyOutput:FindFirstChild("Bindings"):FindFirstChild(firstActor.id).Value==firstModel,"Copy cloned the source model")
check(not copyOutput:FindFirstChild("GameIntegration"),"Cloned game code")
check(not pcall(api.DeleteScene,scene,large.scene_id),"Stale confirmation deleted a different selection")
check(not pcall(api.DeleteScene,duplicate,"incorrect"),"Foreign ID accepted")
api.DeleteScene(duplicate,copyId)
check(copyOutput.destroyed and duplicate.destroyed and not scene.destroyed,"Deleted unrelated scene")
api.SelectScene(scene)
api.DeleteScene(scene,large.scene_id)
check(not firstModel.destroyed and not moving.destroyed and not extension.destroyed and not config.destroyed,"Deleted user content")
check(not originalPlay.destroyed,"Deleted an unmarked Play remote")
check(not scene.attrs.RRB_CinematicScene and not stable:FindFirstChild("SceneData"),"Managed scene left active")
check(bridge:FindFirstChild("CinematicService")~=nil,"Removed shared runtime")
print("RRB_CINEMATIC_SCENE_OK: "..checks.." checks; prop classification, round-trip, missing/stale IDs and rollback")
