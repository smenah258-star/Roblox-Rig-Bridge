-- Verify the public API against actual Blender output and both RemoteEvent paths.
local Host=require("./cinematic_host")
local world,CF=Host.New(),Host.CFrame
local run=world.services.RunService
run.studio=false
world.os={clock=function() return world.time end}
local make=world.instance
local function module(parent,name,value)
	local mod=make("ModuleScript",name,parent)
	mod.Module=value
	return mod
end
local function close(a,b)
	for i=1,12 do assert(math.abs(a[i]-b[i])<1e-5,"CFrame mismatch") end
end
local data=table.clone(require("../../artifacts/cinematic_scenes_roundtrip"))
data.name="Intro"
data.animated_props={}
local root=make("Folder","RobloxRigBridge",world.services.ReplicatedStorage)
local remote=make("RemoteEvent","PlayCinematic",root)
local scene=make("Model",data.name,world.workspace)
scene:SetAttribute("RRB_CinematicScene",true)
scene:SetAttribute("RRB_SceneId",data.scene_id)
local authored=CF.new(-80,5,20)*CF.Angles(0,.55,0)
scene.WorldPivot=CF.new(400,50,40)
scene:SetAttribute("RRB_VirtualOrigin",authored)
for _,name in {"Actors","Environment","AnimatedProps"} do make("Folder",name,scene) end
local results=make("Folder","Cinematics",root)
local result=make("Folder","Clip",results)
result:SetAttribute("RRB_SceneId",data.scene_id)
scene:SetAttribute("RRB_LastResult",result.Name)
local event=make("RemoteEvent","Play",result)
local links=make("Folder","Bindings",result)
world.script=module(root,"CinematicService",{})
local validation=require("../../roblox_plugin/CinematicValidation")
module(root,"CinematicValidation",validation)
module(root,"CinematicTimeline",require("../../roblox_plugin/CinematicTimeline"))
module(root,"CinematicOrigin",require("../../roblox_plugin/CinematicOrigin"))
module(root,"CinematicSelection",require("../../roblox_plugin/CinematicSelection"))
local runtime=require("../../artifacts/cinematicruntime_factory")(world)
local playback=require("../../artifacts/cinematicplayback_factory")(world)
module(root,"CinematicPlayback",playback)
module(root,"CinematicPlacement",require("../../artifacts/cinematicplacement_factory")(world))
module(result,"SceneData",data)
module(result,"PlaybackAdapter",runtime)
module(result,"CinematicValidation",validation)
local configFolder=make("Folder","RobloxRigBridgeTriggers",world.services.ServerScriptService)
local settings=require("../../artifacts/studio_modules").CinematicTrigger(world)
assert(settings.Mode=="Original" and settings.Camera and settings.Authorize({})==nil)
settings.Camera=false
local config=module(configFolder,scene.Name,settings)
config:SetAttribute("RRB_Trigger",true)
config:SetAttribute("RRB_SceneId",data.scene_id)
local viewer=make("Player","Viewer",make("Folder","Players"))
world.localPlayer=viewer
local function rig(actor,name)
	local model=make("Model",name,world.workspace)
	model.WorldPivot=CF.identity
	local parts={}
	for _,binding in actor.part_bindings do
		parts[binding.id]=make("Part",binding.name,model)
	end
	for _,binding in actor.part_bindings do
		if binding.parent_id then
			local m=make("Motor6D","Joint",model)
			m.Part0,m.Part1=parts[binding.parent_id],parts[binding.id]
			m.C0,m.C1=CF.new(table.unpack(binding.joint_c0)),CF.new(table.unpack(binding.joint_c1))
		end
	end
	return model
end
local actor
for _,entry in data.actors do
	make("ObjectValue",entry.id,links).Value=rig(entry,entry.name)
	if entry.role=="PLAYER_PLACEHOLDER" then actor=entry end
end
assert(actor)
local character=rig(actor,"Avatar")
viewer.Character=character
local hrp=character.HumanoidRootPart
hrp.CFrame=CF.new(93,17,6)*CF.Angles(0,1.3,0)
local bridge=require("../../artifacts/cinematicservice_factory")(world)
world.script.Module=bridge
bridge.Init()
local function latest() return world.messages[#world.messages] end
assert(not pcall(bridge.OnClientEvent,"Intro","Blade",function() end))
run.client=true
local seen=0
local unsubscribe=bridge.OnClientEvent("Intro","Blade",function(ctx,e) seen+=1; assert(e.time==1) end)
local function notify()
	root.CinematicTimeline.Module.Local({SceneName="Intro",SceneId=data.scene_id},{name="Blade",frame=30},1,function() return true end)
end
notify(); unsubscribe(); notify()
assert(seen==1,"Public client API failed to unsubscribe")
run.client=false
local offset=CF.new(0,1,-4)*CF.Angles(0,.4,0)
local first=runtime.PlayerDelta(data,actor.id)*runtime.Sample(data,0).actors[actor.id].cframe
local shot=bridge.Trigger(viewer,scene.Name)
close(latest()[4],authored)
assert(latest()[7]==false)
shot.Stop()
shot=bridge.Trigger(viewer,data.scene_id,{Mode="Player",Offset=offset,Camera=true})
close(latest()[4]*first,hrp.CFrame*offset)
assert(latest()[7] and latest()[8].Sources.Actors[actor.id]==character)
assert(table.find(latest()[8].Sources.Mask,links:FindFirstChild(actor.id).Value),"StandIn was not masked")
shot.Stop()
local marker=make("Part","CutsceneAnchor",world.workspace)
local attachment=make("Attachment","Start",marker)
config.Module.Mode="Anchor"
config.Module.Anchor=function(player) assert(player==viewer); return marker end
for index=1,2 do
	marker.CFrame=CF.new(440*index,8,-5)*CF.Angles(0,index,0)
	shot=bridge.Trigger(viewer,scene.Name,{Offset=offset})
	local frame=marker.CFrame
	marker.CFrame=CF.identity
	close(latest()[4],frame*offset)
	shot.Stop()
end
attachment.WorldCFrame=CF.new(34,12,-27)*CF.Angles(.4,0,.7)
shot=bridge.Trigger(viewer,scene.Name,{Mode="Anchor",Anchor=attachment})
close(latest()[4],attachment.WorldCFrame)
shot.Stop()
assert(not pcall(bridge.Trigger,viewer,scene.Name,{Mode="Typo"}))
config.Module.Anchor=nil
assert(not pcall(bridge.Trigger,viewer,scene.Name,{Mode="Anchor"}))
local n=#world.messages
event:FireServer()
assert(#world.messages==n,"Default trigger accepted a client request")
config.Module.Authorize=function(player,...)
	assert(player==viewer and select("#",...)==0)
	return {Mode="Anchor",Anchor=attachment}
end
world.time+=1
event:FireServer(viewer,CF.identity)
remote:FireServer("request",scene.Name,viewer,CF.identity)
assert(#world.messages==n,"Client selected a participant or coordinates")
run.client=true
bridge.Request(scene.Name)
run.client=false
assert(#world.messages==n+1 and latest()[1]==viewer)
close(latest()[4],attachment.WorldCFrame)
world.time+=1
event:FireServer()
remote:FireServer("stop")
remote:FireServer("failed","stale-token")
assert(#world.messages==n+1,"Duplicate request replaced the running scene")
bridge.Stop(viewer)
event:FireServer()
assert(latest()[2]=="start")
close(latest()[4],attachment.WorldCFrame)
remote:FireServer("failed",latest()[6])
assert(latest()[2]=="stop","A failed client left the matching presentation active")
world.time+=1
scene:SetAttribute("RRB_LastResult","Other")
n=#world.messages
event:FireServer()
assert(#world.messages==n,"Stale result accepted a request")
scene:SetAttribute("RRB_LastResult",result.Name)
n=#world.messages
remote:FireServer("play",data.scene_id,true,"Anchor",true)
assert(#world.messages==n,"The Studio-only UI action started a published game session")
run.studio=true
config.Module.Anchor=attachment
world.time+=1
local observer=make("Player","Observer",viewer.Parent)
local oldAudience=config.Module.Audience
config.Module.Audience={viewer,observer}
remote:FireServer("play",data.scene_id,true,"Anchor",true)
close(latest()[4],attachment.WorldCFrame)
assert(#world.messages==n+2,"The F5 launch did not reach both players")
for i=n+1,n+2 do
	local msg=world.messages[i]
	assert(msg[2]=="start" and (msg[8].StudioClean==true)==(msg[1]==viewer),"Only the F5 initiator should lose their UI")
end
bridge.Stop(viewer)
config.Module.Audience=oldAudience
world.time+=1
remote:FireServer("play",data.scene_id,true,"Anchor")
assert(latest()[2]=="start" and latest()[8].StudioClean==nil,"Normal F5 launch inherited the clean view")
bridge.Stop(viewer)
run.studio=false

-- Server-side completion callback with an exclusive lock and a synthetic budget.
local humanoid=make("Humanoid","Humanoid",character)
humanoid.AutoRotate=true
local state={remaining=50,locked=false}
local spend=require("../../artifacts/cinematic_callback_factory")(world)(viewer,humanoid,state)
n=#world.messages
spend(25)
assert(state.remaining==25 and not hrp.Anchored and #world.messages==n)
state.locked=true
spend(25)
assert(state.remaining==25 and #world.messages==n)
state.locked=false
spend(25)
spend(25)
assert(state.remaining==25 and hrp.Anchored and not humanoid.AutoRotate and #world.messages==n+1)
close(latest()[4]*first,hrp.CFrame)
remote:FireServer("started",latest()[6])
-- The first frame is scheduled on the server, independent of the ACK.
world.time=latest()[5]+data.duration-.05
run.Heartbeat:Fire()
assert(state.remaining==25)
state.remaining+=1
world.time+=.1
run.Heartbeat:Fire()
assert(state.remaining==0 and not hrp.Anchored and humanoid.AutoRotate)
state.remaining=12
spend(25)
viewer.Character=make("Model","Replacement",world.workspace)
run.Heartbeat:Fire()
assert(state.remaining==12 and not hrp.Anchored and humanoid.AutoRotate)
viewer.Character=character
spend(25)
world.time+=9
run.Heartbeat:Fire()
assert(state.remaining==0 and not hrp.Anchored)
print("RRB_TRIGGER_OK: three placements, generated markers, authorized remotes, deferred callback, timeout, respawn")
