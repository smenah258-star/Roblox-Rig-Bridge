-- Two isolated client worlds running the generated LocalScript against one server.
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
local npc=table.clone(data.actors[1])
npc.id,npc.role,npc.name="npc","ACTOR","ActorB"
npc.animation=table.clone(npc.animation)
npc.animation.rig_id="actorB"
npc.root_motion=table.clone(npc.root_motion)
npc.root_motion.keyframes={}
for i,key in data.actors[1].root_motion.keyframes do
	local moved=table.clone(key)
	moved.cframe=table.clone(key.cframe)
	moved.cframe[1]+=5
	npc.root_motion.keyframes[i]=moved
end
data.actors={data.actors[1],npc}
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
local testProp=make("Part","TestProp",world.workspace)
testProp.CFrame=CF.new(-10,3,0)
local inner=make("Part","Inner",testProp)
local tip=make("MeshPart","Tip",inner)
local tipOffset=CF.new(.5,-.25,.43)*CF.Angles(.1,.4,1)
inner.CFrame,tip.CFrame=testProp.CFrame,testProp.CFrame*tipOffset
make("ObjectValue",data.animated_props[1].id,links).Value=testProp
do
	local function emitter(parent,id)
		local obj=make("ParticleEmitter",id,parent)
		obj:SetAttribute("RRB_VFXId",id)
		obj.Enabled,obj.Rate,obj.Transparency=false,0,world.NumberSequence.new(0)
		obj.Clear=function() end
		return obj
	end
	emitter(testProp,"PropSmoke")
	local free=emitter(make("Part","VfxHost",world.workspace),"Dust")
	free.Parent.CFrame=authored*CF.new(1,2,3)
	make("ObjectValue","Dust",make("Folder","VFX",scene)).Value=free
	local dummy=links:FindFirstChild(actor.id).Value
	emitter(dummy.HumanoidRootPart,"PlayerAura")
	data.effects={}
	for _,name in {"PropSmoke","Dust","PlayerAura"} do
		table.insert(data.effects,{id=name,name=name,kind="ParticleEmitter",
			keyframes={{frame=data.frame_start,time=0,enabled=true,rate=16}}})
	end
end
local other=make("Player","Spectator",viewer.Parent)
viewer.UserId,other.UserId=101,202
local players=world.services.Players
function players:GetPlayers() return {viewer,other} end
function players:GetPlayerByUserId(id) return if id==101 then viewer elseif id==202 then other else nil end
local function installClip(env,parent)
	env.Enum.EasingStyle={Linear="Linear"}
	env.Enum.EasingDirection={In="In"}
	env.services.TweenService={GetValue=function(_,alpha) return alpha end}
	local mod=env.instance("ModuleScript","RigClip",parent)
	local scope=setmetatable(table.clone(env),{__index=getfenv()})
	scope.script=mod
	mod.Module=require("../../artifacts/studio_modules").RigPreview(scope)
end
installClip(world,root)
local bridge=require("../../artifacts/cinematicservice_factory")(world)
world.script.Module=bridge
bridge.Init()

local replies=0
local function newClient(player)
	local env=Host.New()
	env.services.SoundService=env.instance("SoundService","SoundService")
	local create=env.Instance.new
	env.Instance.new=function(kind)
		local sound=create(kind)
		if kind=="Sound" then
			sound.TimeLength,sound.IsLoaded,sound.plays=5,true,0
			function sound:Play() self.Playing=true; self.plays+=1 end
			function sound:Stop() self.Playing=false end
		end
		return sound
	end
	local runner=env.services.RunService
	runner.client,runner.studio=true,false
	local folder=env.instance("Folder",root.Name,env.services.ReplicatedStorage)
	local wire=env.instance("RemoteEvent",remote.Name,folder)
	local self=env.instance("Player",player.Name,env.instance("Folder","Players"))
	self.CharacterRemoving=Host.signal()
	env.services.Players.LocalPlayer=self
	env.script=env.instance("LocalScript","Playback",folder)
	local localPlayback=require("../../artifacts/cinematicplayback_factory")(env)
	local scope=setmetatable(table.clone(env),{__index=getfenv()})
	local clientEvents=require("../../artifacts/studio_modules").CinematicTimeline(scope)
	for name,value in {CinematicPlayback=localPlayback,CinematicTimeline=clientEvents,
		CinematicSelection=require("../../roblox_plugin/CinematicSelection")} do
		env.instance("ModuleScript",name,folder).Module=value
	end
	installClip(env,folder)
	local cam=env.instance("Camera","Cam",env.workspace)
	cam.CameraType,cam.FieldOfViewMode,cam.FieldOfView="CUSTOM","DIAGONAL",72
	cam.CFrame,cam.Focus=CF.new(0,10,0),CF.identity
	env.workspace.CurrentCamera=cam
	local map={[player]=self,[root]=folder,[world.workspace]=env.workspace}
	local function replica(source)
		if not source then return nil end
		if map[source] then return map[source] end
		local originals=source:GetDescendants()
		table.insert(originals,1,source)
		for _,o in originals do
			if not map[o] then map[o]=env.instance(o.ClassName,o.Name) end
		end
		for _,o in originals do
			local twin=map[o]
			twin.attrs=table.clone(o.attrs)
			for k,v in o.props do
				if k~="Parent" then twin[k]=map[v] or v end
			end
			-- Model.WorldPivot does not replicate. Approximate the local bounding-box
			-- centre of a vehicle with an authored pivot below the chassis.
			if o:IsA("Model") and o:GetAttribute("RRB_ViewProp") and not o.PrimaryPart then
				twin.WorldPivot=CF.new(o.Chassis.CFrame.Position)
			end
			twin.Parent=map[o.Parent] or env.workspace
		end
		return map[source]
	end
	local imported=env.instance("Folder",result.Name,folder)
	local localBindings=env.instance("Folder","Bindings",imported)
	for _,name in {"SceneData","PlaybackAdapter"} do
		env.instance("ModuleScript",name,imported).Module=result[name].Module
	end
	map[result]=imported
	local avatar=replica(character)
	local prop=replica(testProp)
	env.workspace.StreamingEnabled=player==other
	local streamed
	local function receive(command,value,anchor,start,token,useCamera,packet)
		if command~="start" then wire.OnClientEvent:Fire(command,value,anchor,start); return end
		local copy=table.clone(packet)
		copy.Owner=map[packet.Owner]
		if copy.Temporary then
			local source=root[copy.Temporary]
			local link=replica(source).Original
			link.Changed=Host.signal()
			local original=source.Original.Value
			link.Value=map[original]
			-- The spectator receives the character reference only after the start event.
			if player==other and original==character then
				link.Value=nil
				streamed=link
			end
		end
		if value then
			imported.SceneData.Module=value.SceneData.Module
			local previous=imported:FindFirstChild("_PrivateSceneTemplates")
			if previous and previous~=map[value._PrivateSceneTemplates] then previous:Destroy() end
			replica(value._PrivateSceneTemplates)
		end
		if packet.Sources then
			-- Simulate delayed asset references. All static bindings must be
			-- reconstructed from the replicated folder, not from this packet.
			local masks={}
			for _,o in packet.Sources.Mask do
				if not (streamed and o==character) then table.insert(masks,replica(o)) end
			end
			local actors={}
			if packet.Sources.Actors and packet.Sources.Actors[actor.id] and player==viewer then actors[actor.id]=avatar end
			copy.Sources={Actors=actors,Props={},Mask=masks,SourceAnchor=packet.Sources.SourceAnchor}
		end
		wire.OnClientEvent:Fire(command,map[value],anchor,start,token,useCamera,copy)
		if streamed then
			streamed.Value=avatar
			streamed.Changed:Fire(avatar)
			streamed=nil
		end
	end
	env.sendServer=function(...)
		replies+=1
		remote.OnServerEvent:Fire(player,...)
	end
	require("../../artifacts/cinematicclient_factory")(env)
	return {
		receive=receive,cam=cam,avatar=avatar,prop=prop,env=env,events=clientEvents,links=localBindings,
		render=function(t)
			env.time=t
			runner.RenderStepped:Fire()
			for _,fn in runner.renderBindings do fn() end
		end,
		view=function() return env.workspace:FindFirstChild("RRB_PrivateCinematic") end,
	}
end
local a,b=newClient(viewer),newClient(other)
world.sendClient=function(player,...)
	local client=if player==viewer then a else b
	client.receive(...)
end
local function clear()
	for _,client in {a,b} do
		assert(#client.env.services.SoundService:GetChildren()==0,"Sound leaked after stop")
		assert(not client.view() and client.avatar.HumanoidRootPart.LocalTransparencyModifier==0)
		assert(client.prop.LocalTransparencyModifier==0 and client.cam.CameraType=="CUSTOM" and client.cam.FieldOfView==72)
		assert(not next(client.env.services.RunService.renderBindings))
		for _,connection in client.env.services.RunService.RenderStepped.listeners do
			assert(not connection.connected,"Client renderer still connected after playback")
		end
	end
	for _,child in root:GetChildren() do assert(not string.match(child.Name,"^RRB_View_")) end
end
local first=runtime.PlayerDelta(data,actor.id)*runtime.Sample(data,0).actors[actor.id].cframe
local marker=make("Part","RoomOrigin",world.workspace)
local target=hrp.CFrame
local offset=CF.new(0,2,-3)*CF.Angles(0,.23,0)
local stopped=0
for i,mode in {"Original","Player","Anchor","Anchor"} do
	marker.CFrame=CF.new(i*78,10,-37)*CF.Angles(.2,1.2*i,-.1)
	local expected=if mode=="Original" then authored*offset elseif mode=="Player" then target*offset*first:Inverse() else marker.CFrame*offset
	local count=#world.messages
	local shot=bridge.Trigger(viewer,scene.Name,{
		Mode=mode,Anchor=if mode=="Anchor" then marker else nil,Offset=offset,
		Audience="All",Camera=viewer,
		BeforeBegin=function(ctx)
			assert(ctx.Character==character and ctx.Props[data.animated_props[1].id]==testProp)
			close(ctx.Anchor,expected)
		end,
		OnStopped=function(reason) assert(reason=="Completed"); stopped+=1 end,
	})
	assert(#world.messages==count+2)
	a.render(shot.StartTime-.05)
	assert(not a.view() and a.cam.CameraType=="CUSTOM" and a.prop.LocalTransparencyModifier==0)
	marker.CFrame=CF.identity
	local ack=replies
	for _,t in {0,.33,.77,1.41} do
		world.time=shot.StartTime+t
		local calls,original=0,runtime.Sample
		runtime.Sample=function(...) calls+=1; return original(...) end
		a.render(world.time)
		runtime.Sample=original
		assert(calls==1,"Camera and animation sampled the tracks more than once")
		if t>0 then b.render(world.time) end -- deliberately late first frame
		run.Heartbeat:Fire()
		local sample=runtime.Sample(data,t)
		for _,client in {a,b} do
			if client==b and t==0 then continue end
			local view=assert(client.view(),"Missing replicated playback")
			assert(view.Actor and view.ActorB and view.TestProp)
			assert(view.TestProp.PropSmoke.Enabled and view.TestProp.PropSmoke.Rate==16)
			local dust=assert(view:FindFirstChild("Dust",true))
			if dust:IsA("ObjectValue") then
				for _,item in view:GetDescendants() do
					if item.Name=="Dust" and item:IsA("ParticleEmitter") then dust=item end
				end
			end
			assert(dust.Enabled and not client.prop.PropSmoke.Enabled)
			close(dust.Parent.CFrame,expected*CF.new(1,2,3))
			local aura=assert(view:FindFirstChild("PlayerAura",true))
			assert(aura.Enabled)
			close(aura.Parent.CFrame,view.Actor.HumanoidRootPart.CFrame)
			close(view.Actor.HumanoidRootPart.CFrame,expected*runtime.PlayerDelta(data,actor.id)*sample.actors[actor.id].cframe)
			close(view.ActorB.HumanoidRootPart.CFrame,expected*sample.actors[npc.id].cframe)
			close(view.TestProp.CFrame,expected*sample.animated_props[data.animated_props[1].id].cframe)
			assert(client.avatar.HumanoidRootPart.LocalTransparencyModifier==1)
			assert(client.prop.LocalTransparencyModifier==1)
		end
		local camera=sample.cameras[data.cameras[1].id]
		close(a.cam.CFrame,expected*runtime.PlayerDelta(data,camera.player_actor_id)*camera.cframe)
		assert(math.abs(a.cam.FieldOfView-camera.field_of_view)<1e-5 and b.cam.CameraType=="CUSTOM")
		close(hrp.CFrame,target)
		close(testProp.CFrame,CF.new(-10,3,0))
		assert(hrp.LocalTransparencyModifier==0 and testProp.LocalTransparencyModifier==0)
	end
	assert(#world.messages==count+2 and replies==ack+2,"Network traffic during animation")
	world.time=shot.StartTime+shot.Duration+.01
	run.Heartbeat:Fire()
	assert(stopped==i and #world.messages==count+4)
	shot.Stop()
	clear()
end

-- The real template reaches both clients without the author's WorldPivot.
do
	local id=data.animated_props[1].id
	local link=links:FindFirstChild(id)
	local jeep=make("Model","Jeep",world.workspace)
	jeep.WorldPivot=CF.new(265,47,-9)*CF.Angles(.16,1.1,.1)
	local chassis=testProp:Clone()
	local relative=CF.new(.6,3.4,-2)*CF.Angles(.04,0,0)
	chassis.Name,chassis.Parent="Chassis",jeep
	chassis.CFrame=jeep.WorldPivot*relative
	local original=chassis.CFrame
	-- Gravity acted before the first play. The live wheel must stay fallen,
	-- but the visual copy should use the rest offset recorded during import.
	local wheel=make("Part","Wheel",jeep)
	local rest=CF.new(2,1.8,-3)*CF.Angles(0,0,1.4)
	local fallen=CF.new(260,-16,-8)
	wheel.CFrame=fallen
	wheel:SetAttribute("RRB_VisualId","vis-wheel-1")
	link:SetAttribute("RRB_RestPivot",jeep.WorldPivot)
	link:SetAttribute("RRB_Rest_vis_wheel_1",rest)
	link.Value=jeep
	for _,mode in {"Original","Anchor"} do
		local base=if mode=="Original" then authored else CF.new(35,42,61)*CF.Angles(0,.4,0)
		local shot=bridge.Trigger(viewer,result,{Mode=mode,Anchor=if mode=="Anchor" then base else nil,
			OffsetMode="Manual",Audience="All",Camera=false})
		for _,dt in {0,.34,1.11} do
			local cf=base*runtime.Sample(data,dt).animated_props[id].cframe
			for _,client in {a,b} do
				client.render(shot.StartTime+dt)
				local copy=client.view().Jeep
				close(copy:GetPivot(),cf)
				close(copy.Chassis.CFrame,cf*relative)
				close(copy.Wheel.CFrame,cf*rest)
			end
		end
		shot.Stop()
		clear()
		close(chassis.CFrame,original)
		close(wheel.CFrame,fallen)
	end
	-- Same authored pose with a PrimaryPart and a custom PivotOffset. Its
	-- visible chassis has moved with physics, but the game keeps ownership.
	local driven=jeep:Clone()
	driven.PrimaryPart=driven.Chassis
	driven.Chassis.PivotOffset=relative:Inverse()
	driven.Chassis:SetAttribute("RRB_VisualId","vis-chassis")
	driven.Chassis.CFrame=fallen
	driven.Parent=world.workspace
	link:SetAttribute("RRB_Rest_vis_chassis",relative)
	link.Value=driven
	local shot=bridge.Trigger(viewer,result,{Mode="Original",Audience="All",Camera=false})
	for _,client in {a,b} do
		client.render(shot.StartTime+.34)
		local copy=client.view().Jeep
		local cf=authored*runtime.Sample(data,.34).animated_props[id].cframe
		close(copy:GetPivot(),cf)
		close(copy.Chassis.CFrame,cf*relative)
		close(copy.Wheel.CFrame,cf*rest)
	end
	shot.Stop()
	clear()
	close(driven.Chassis.CFrame,fallen)
	driven:Destroy()
	link:SetAttribute("RRB_Rest_vis_chassis",nil)
	link:SetAttribute("RRB_RestPivot",nil)
	link:SetAttribute("RRB_Rest_vis_wheel_1",nil)
	link.Value=testProp
	jeep:Destroy()
	print("RRB_F5_PROP_PIVOT_OK")
end

-- Use real client presentation masks. Audience and camera may be disjoint.
do
	local stored=result.SceneData.Module
	local bundle=table.clone(stored)
	bundle.sounds={
		{name="Step",asset_id="rbxassetid://123",channel="VISUAL",frame=0,end_frame=30,volume=.4,offset=.1},
		{name="Breath",asset_id="rbxassetid://234",channel="CAMERA",frame=3,end_frame=30,volume=.6,offset=0},
	}
	result.SceneData.Module=bundle
	for _,options in {{Audience="All",Camera=viewer},{Audience=other,Camera=viewer},{Audience=viewer,Camera=false}} do
		local before=#world.messages
		local shot=bridge.Trigger(viewer,scene.Name,options)
		a.render(shot.StartTime+.2)
		b.render(shot.StartTime+.4)
		local one,two=a.env.services.SoundService,b.env.services.SoundService
		local camera=one:FindFirstChild("RRB · Breath")
		local own=one:FindFirstChild("RRB · Step")
		local shared=two:FindFirstChild("RRB · Step")
		assert((camera~=nil)==(options.Camera==viewer) and not two:FindFirstChild("RRB · Breath"))
		assert((own~=nil)==(options.Audience~=other) and (shared~=nil)==(options.Audience~=viewer))
		if shared then assert(shared.Playing and math.abs(shared.TimePosition-.5)<1e-6 and shared.Volume==.4) end
		if camera then assert(camera.Playing and math.abs(camera.TimePosition-.1)<1e-6) end
		local messages=#world.messages
		world.time=shot.StartTime+.52
		for _,client in {a,b} do client.render(world.time) end
		run.Heartbeat:Fire()
		assert(#world.messages==messages and messages>before)
		if own then assert(own.plays==1) end
		shot.Stop()
		clear()
	end
	result.SceneData.Module=stored
	print("RRB_SOUND_AUDIENCE_OK: shared, private, camera only, late client, stop")
end

-- Two independent client VMs. A server cue must never be multiplied by the
-- audience, lost at low FPS, or replayed by a forged marker packet.
do
	local stored=result.SceneData.Module
	local bundle=table.clone(stored)
	bundle.scene_version,bundle.frame_end,bundle.duration=3,60,2
	bundle.events={
		{id=1,name="Hit",frame=0,channel="SERVER"},
		{id=2,name="Spark",frame=0,channel="VISUAL"},
		{id=3,name="Broken",frame=4,channel="SERVER"},
		{id=4,name="Hit",frame=4,channel="SERVER"},
		{id=5,name="Flash",frame=5,channel="CAMERA"},
		{id=6,name="Spark",frame=30,channel="VISUAL"},
		{id=7,name="Hit",frame=60,channel="SERVER"},
		{id=8,name="Spark",frame=60,channel="VISUAL"},
	}
	result.SceneData.Module=bundle
	local hits,visualA,visualB,cameraA,cameraB={},{},{},{},{}
	local function log(target)
		return function(ctx,e)
			assert(ctx.SceneId==data.scene_id and ctx.Token and e.time==e.frame/data.fps)
			table.insert(target,e.id)
		end
	end
	local disconnectA=a.events.Listen(data.scene_id,"Spark",log(visualA))
	local disconnectB=b.events.Listen(scene.Name,"Spark",log(visualB))
	local offA=a.events.Listen(scene.Name,"Flash",log(cameraA))
	local offB=b.events.Listen(scene.Name,"Flash",log(cameraB))
	local callbacks={Hit=log(hits),Broken=function() error("intentional handler failure") end,
		Spark=function() table.insert(hits,99) end}
	local function bindBlast(client)
		local model=client.env.instance("Model","ImpactFX",client.env.workspace)
		local play=client.env.instance("BindableEvent","Play",model)
		local calls=0
		function play:Fire(...) assert(select("#",...)==0); calls+=1 end
		local link=client.env.instance("ObjectValue","RRB_LocalCue_2",client.links)
		link.Value=play
		link:SetAttribute("RRB_Generated",true)
		link:SetAttribute("RRB_LocalCue","VISUAL")
		link:SetAttribute("RRB_CueName","Play")
		return function() return calls end
	end
	local callsA,callsB=bindBlast(a),bindBlast(b)
	bundle.events[2].name="Play"
	local blast=bridge.Trigger(viewer,result,{Mode="Original",Audience=viewer,Camera=other})
	for _,dt in {0,.25,.25} do a.render(blast.StartTime+dt); b.render(blast.StartTime+dt) end
	assert(callsA()==1 and callsB()==0,"Local Play cue repeated or leaked to a camera-only viewer")
	assert(#cameraB==1 and #cameraA==0,"Camera-only viewer did not receive the camera cue")
	table.clear(cameraB)
	blast.Stop()
	clear()
	bundle.events[2].name="Spark"
	-- A viewer present at launch may still be preparing models at frame zero.
	a.env.time=world.time+.61
	local slow=bridge.Trigger(viewer,result,{Audience=viewer,Camera=false})
	a.render(slow.StartTime+.46)
	a.render(slow.StartTime+.48)
	assert(table.concat(visualA,",")=="2","Initial viewer lost the first event during preparation")
	assert(callsA()==1 and callsB()==0,"Reused marker ID invoked a stale target")
	slow.Stop()
	clear()
	for _,mode in {"Original","Player","Anchor"} do
		table.clear(hits); table.clear(visualA); table.clear(visualB); table.clear(cameraA)
		local shot=bridge.Trigger(viewer,result,{Mode=mode,Anchor=if mode=="Anchor" then marker else nil,
			Audience="All",Camera=viewer,Events=callbacks})
		local count=#world.messages
		world.time=shot.StartTime-.01
		run.Heartbeat:Fire()
		assert(#hits==0)
		remote.OnServerEvent:Fire(other,"Hit",shot.Token,60)
		assert(#hits==0)
		for _,elapsed in {0,.7,.7,1.88} do
			world.time=shot.StartTime+elapsed
			a.render(world.time); b.render(world.time)
			run.Heartbeat:Fire()
		end
		assert(#world.messages==count and table.concat(hits,",")=="1,4","Duplicate, premature or lost server event")
		world.time=shot.StartTime+2.1
		run.Heartbeat:Fire() -- completed arrives before the final local render
		assert(table.concat(hits,",")=="1,4,7")
		assert(table.concat(visualA,",")=="2,6,8" and table.concat(visualB,",")=="2,6,8")
		assert(#cameraA==1 and #cameraB==0,"Camera-only cue leaked")
		clear()
	end
	table.clear(hits); table.clear(visualB)
	local shot=bridge.Trigger(viewer,result,{Audience=viewer,Camera=false,Events=callbacks})
	world.time=shot.StartTime+.5
	a.render(world.time); run.Heartbeat:Fire()
	b.env.time=world.time
	assert(shot.AddViewer(other) and not shot.AddViewer(other))
	world.time=shot.StartTime+1.2
	b.render(world.time); run.Heartbeat:Fire()
	assert(#visualB==1 and visualB[1]==6 and #hits==2,"History replayed for a late viewer")
	shot.Stop()
	world.time+=3; run.Heartbeat:Fire()
	assert(not shot.AddViewer(other) and #hits==2 and #visualB==1)
	clear()
	disconnectA(); disconnectB(); offA(); offB()
	local cancel
	local ran=0
	cancel=bridge.Trigger(viewer,result,{Audience=viewer,Camera=false,Events={Hit=function()
		ran+=1; cancel.Stop()
	end}})
	world.time=cancel.StartTime+1
	run.Heartbeat:Fire()
	assert(ran==1,"Callbacks continued after reentrant stop")
	clear()
	result.SceneData.Module=stored
end

-- Private and camera-only delivery. No visual packet or signal leaks.
local before=#world.messages
local solo=bridge.Trigger(viewer,result,{Camera=false})
assert(#world.messages==before+1 and not b.view() and b.prop.LocalTransparencyModifier==0)
remote.OnServerEvent:Fire(other,"failed",solo.Token)
a.render(solo.StartTime+.5)
assert(a.view() and not b.view() and a.cam.CameraType=="CUSTOM")
solo.Stop()
clear()
local separate=bridge.Trigger(viewer,result,{Audience=other,Camera={viewer}})
a.render(separate.StartTime+.5)
b.render(separate.StartTime+.5)
assert(not a.view() and a.prop.LocalTransparencyModifier==0 and a.cam.CameraType=="SCRIPTABLE")
assert(b.view() and b.cam.CameraType=="CUSTOM")
separate.Stop()
clear()

-- Defaults stored by the plugin, per-call group overrides and cleanup of just
-- one failed viewer. The second client must keep rendering until the server stops.
config:SetAttribute("RRB_Audience","101,202,333")
config:SetAttribute("RRB_Camera","All")
local team=bridge.Trigger(viewer,result)
for _,client in {a,b} do
	client.render(team.StartTime+.6)
	assert(client.view() and client.cam.CameraType=="SCRIPTABLE")
end
remote.OnServerEvent:Fire(other,"failed",team.Token)
assert(a.view() and not b.view())
team.Stop()
clear()
config:SetAttribute("RRB_Camera","Off")
local override=bridge.Trigger(viewer,result,{Audience={viewer,other,viewer},Camera={other}})
a.render(override.StartTime+.6)
b.render(override.StartTime+.6)
assert(a.cam.CameraType=="CUSTOM" and b.cam.CameraType=="SCRIPTABLE")
override.Stop()
clear()
local off=bridge.Trigger(viewer,result)
a.render(off.StartTime+.2)
b.render(off.StartTime+.2)
assert(a.view() and b.view() and a.cam.CameraType=="CUSTOM" and b.cam.CameraType=="CUSTOM")
off.Stop()
clear()
config:SetAttribute("RRB_Audience",nil)
config:SetAttribute("RRB_Camera",nil)

-- Without a player role the subject supplies just a coordinate frame. No
-- subject or character is required for an NPC scene in a generated room.
local sceneOnly=table.clone(data)
sceneOnly.actors={npc}
sceneOnly.player_start=nil
sceneOnly.cameras={}
sceneOnly.export_camera=false
result.SceneData.Module=sceneOnly
do
	local payload=table.clone(sceneOnly)
	payload.scene_version=3
	payload.events={{name="Open",channel="SERVER",frame=4,id=1},{name="Open",channel="SERVER",frame=40,id=2}}
	result.SceneData.Module=payload
	local counts={}
	local function hit(ctx)
		counts[ctx.Token]=(counts[ctx.Token] or 0)+1
	end
	local one=bridge.Trigger(nil,result,{Audience=viewer,Events={Open=hit}})
	local two=bridge.Trigger(nil,result,{Audience=other,Events={Open=hit},Mode="Anchor",Anchor=authored})
	world.time=one.StartTime+.5
	a.render(world.time); b.render(world.time); run.Heartbeat:Fire()
	assert(counts[one.Token]==1 and counts[two.Token]==1)
	players.PlayerRemoving:Fire(viewer)
	world.time=two.StartTime+2
	run.Heartbeat:Fire()
	assert(counts[one.Token]==1 and counts[two.Token]==2,"Client removal affected concurrent playback")
	-- The simulated departing viewer no longer receives packets.
	a.receive("stop",one.Token)
	clear()
	result.SceneData.Module=sceneOnly
end
local near=bridge.Trigger(viewer,result,{Mode="Player",Audience="All",Camera="All"})
a.render(near.StartTime+.3)
b.render(near.StartTime+.3)
local pos=runtime.Sample(sceneOnly,.3).actors[npc.id].cframe
close(b.view().ActorB.HumanoidRootPart.CFrame,target*pos)
assert(b.cam.CameraType=="CUSTOM")
local another=bridge.Trigger(nil,result,{Mode="Anchor",Anchor=authored,Audience={viewer,other}})
a.render(another.StartTime)
b.render(another.StartTime)
near.Stop()
assert(a.prop.LocalTransparencyModifier==1 and b.prop.LocalTransparencyModifier==1)
a.render(another.StartTime+.3)
b.render(another.StartTime+.3)
close(a.view().ActorB.HumanoidRootPart.CFrame,authored*pos)
another.Stop()
clear()
local propOnly=table.clone(sceneOnly)
propOnly.actors={}
result.SceneData.Module=propOnly
local propShot=bridge.Trigger(viewer,result,{Mode="Player",Audience=other})
b.render(propShot.StartTime+.44)
close(b.view().TestProp.CFrame,target*runtime.Sample(propOnly,.44).animated_props[data.animated_props[1].id].cframe)
assert(not a.view())
propShot.Stop()
clear()
result.SceneData.Module=data

-- Automatic placement takes the lowest moving corner at any key, not just
-- the pivot at the first frame. Test a non-character scene in all three modes.
local falling=table.clone(propOnly.animated_props[1])
falling.keyframes={
	{time=0,cframe={CF.new(0,4,0):GetComponents()}},
	{time=.75,cframe={(CF.new(0,-1,0)*CF.Angles(0,0,math.pi/2)):GetComponents()}},
	{time=1.5,cframe={CF.new(0,3,0):GetComponents()}},
}
local floorData=table.clone(propOnly)
floorData.fps,floorData.frame_start,floorData.frame_end=20,0,30
for _,entry in falling.keyframes do entry.frame=entry.time*floorData.fps end
floorData.animated_props={falling}
result.SceneData.Module=floorData
testProp.Size=Host.Vector3.new(4,1,1)
local floorY,rays=0,0
local previousRay=world.workspace.Raycast
local sampleCount=0
local previousSample=runtime.Sample
runtime.Sample=function(...)
	sampleCount+=1
	return previousSample(...)
end
function world.workspace:Raycast(origin,dir,params)
	rays+=1
	assert(params.RespectCanCollide and params.IgnoreWater and dir.Y<0)
	if result.SceneData.Module==floorData then assert(table.find(params.FilterDescendantsInstances,testProp)) end
	assert(table.find(params.FilterDescendantsInstances,character))
	if not floorY or origin.Y<floorY then return nil end
	return {Position=Host.Vector3.new(origin.X,floorY,origin.Z), Normal=Host.Vector3.new(0,1,0)}
end
marker.CanCollide=false
-- Automatic fitting is opt-in at the authored location. A deliberate low
-- pose must not trigger even a small floor adjustment on a normal round trip.
do
	local before=rays
	floorY=authored[2]
	local original=bridge.Trigger(viewer,result,{Mode="Original",Audience="All"})
	close(world.messages[#world.messages][4],authored)
	assert(before==rays)
	for _,client in {a,b} do
		client.render(original.StartTime+.75)
		local copy=client.view().TestProp
		close(copy.CFrame,authored*runtime.Sample(floorData,.75).animated_props[falling.id].cframe)
		close(copy.Inner.CFrame,copy.CFrame)
		close(copy.Inner.Tip.CFrame,copy.CFrame*tipOffset)
	end
	original.Stop()
	clear()
end
for i,mode in {"Anchor","Anchor","Original","Player"} do
	marker.CFrame=CF.new(87*i,i*13,-100)*CF.Angles(0,i*0.7,0)
	local base=if mode=="Original" then authored elseif mode=="Player" then target else marker.CFrame
	floorY=base[2]-(if i==2 then 1.5 else 0)
	local count=sampleCount
	local auto=bridge.Trigger(viewer,result,{Mode=mode,Anchor=if mode=="Anchor" then marker else nil,Audience="All",
		OffsetMode=if mode=="Original" or i==2 then "Auto" else nil,
		BeforeBegin=function()
			-- Count only the server's preflight. Each client samples frame zero when it prepares a copy.
			if i==1 then assert(sampleCount>count) end
			if i==2 then assert(sampleCount==count,"Replayed cached geometry was sampled again") end
		end,
	})
	local resolved=world.messages[#world.messages][4]
	local lift=resolved[2]-base[2]
	assert(math.abs(resolved[2]-floorY-3.015)<.01)
	close(resolved,base*CF.new(0,lift,0))
	local startRays=rays
	for _,client in {a,b} do
		client.render(auto.StartTime+.75)
		local copy=client.view().TestProp
		assert(math.abs(copy.CFrame[2]-floorY-2.015)<.01)
		close(copy.Inner.CFrame,copy.CFrame)
		close(copy.Inner.Tip.CFrame,copy.CFrame*tipOffset)
		close(tip.CFrame,testProp.CFrame*tipOffset)
	end
	assert(startRays==rays,"Per-frame raycast")
	auto.Stop()
	clear()
end
testProp.Size=Host.Vector3.new(6,1,1)
floorY=target[2]
local resized=bridge.Trigger(viewer,result,{Mode="Player",Audience="All"})
assert(math.abs(world.messages[#world.messages][4][2]-floorY-4.015)<.01,"Stale geometry size")
resized.Stop()
local noGround
floorY=nil
noGround=bridge.Trigger(viewer,result,{Mode="Player"})
close(world.messages[#world.messages][4],target)
noGround.Stop()
-- No automatic pull down for an intentional aerial scene.
floorY=target[2]-50
local high=bridge.Trigger(viewer,result,{Mode="Player"})
close(world.messages[#world.messages][4],target)
high.Stop()
-- R6 root keys stay still while a Motor6D lowers the entire body during
-- the shot. Both spectators should see the lowest foot graze the same floor.
local body=table.clone(actor)
body.root_motion={root_part_id=actor.root_motion.root_part_id,root_part_name="HumanoidRootPart",keyframes={}}
body.animation=table.clone(actor.animation)
body.animation.keyframes={}
local torso
for _,binding in actor.part_bindings do
	character[binding.name].Size=Host.Vector3.new(table.unpack(binding.size))
	if binding.name=="Torso" then torso=binding end
end
local c0=CF.new(table.unpack(torso.joint_c0))
local c1=CF.new(table.unpack(torso.joint_c1))
for _,key in actor.animation.keyframes do
	local drop=if key.frame==24 then -2.75 else 0
	local pose=c0:Inverse()*CF.new(0,drop,0)*c1
	table.insert(body.animation.keyframes,{time=key.time,frame=key.frame,poses={{part_id=torso.id,transform={pose:GetComponents()}}}})
	table.insert(body.root_motion.keyframes,{time=key.time,frame=key.frame,cframe={first:GetComponents()}})
end
local lowered=table.clone(data)
lowered.actors,lowered.animated_props,lowered.cameras,lowered.export_camera={body},{},{},false
result.SceneData.Module=lowered
floorY=target[2]-3
local drop=bridge.Trigger(viewer,result,{Mode="Player",Audience="All",OffsetMode="Auto"})
for _,client in {a,b} do
	client.render(drop.StartTime+24/data.fps)
	local minY=client.view().Actor["Left Leg"].CFrame[2]-1
	assert(math.abs(minY-floorY-.015)<.001,"Motor6D offset or part size missing from floor calculation")
end
drop.Stop()
clear()
-- A second actor starts completely underground, crosses the floor, then
-- jumps out. Its bounds and a low camera must not move the other tracks.
do
	local diving=table.clone(npc)
	diving.root_motion=table.clone(body.root_motion)
	diving.root_motion.keyframes={}
	diving.animation=table.clone(npc.animation)
	diving.animation.keyframes={}
	for i,key in body.root_motion.keyframes do
		local pose=CF.new(0,if i==1 then -25 else 12,0)
		table.insert(diving.root_motion.keyframes,{time=key.time,frame=key.frame,cframe={pose:GetComponents()}})
		table.insert(diving.animation.keyframes,{time=key.time,frame=key.frame,poses={}})
	end
	local shot=table.clone(lowered)
	shot.actors={body,diving}
	local divingRoot=make("MeshPart","Body",world.workspace)
	divingRoot.Size=Host.Vector3.new(4,12,3)
	local resolve=root.CinematicPlacement.Module.Raise
	local bindings={Actors={[body.id]=character,[diving.id]=divingRoot},Props={}}
	local view=playback.New(lowered,CF.identity,bindings,runtime)
	table.insert(view.actors,{data=diving,root=divingRoot,edges={},delta=CF.identity})
	local camera=table.clone(data.cameras[1])
	camera.keyframes={{time=0,cframe={CF.new(0,-50,0):GetComponents()}}}
	shot.cameras={camera}
	local base=target*first:Inverse()
	floorY=target[2]-3
	local fitted=resolve(base,target,shot,view,runtime,bindings,shot,nil)
	close(fitted,base+Host.Vector3.new(0,2.765,0))
	-- With just the emerging actor, its full path stays intact.
	shot=table.clone(shot)
	shot.actors={diving}
	view.actors={view.actors[2]}
	floorY=base[2]
	close(resolve(base,base,shot,view,runtime,bindings,shot,nil),base)
	-- A lower floor intersects only the bottom of that same actor.
	floorY=base[2]-29
	close(resolve(base,base,shot,view,runtime,bindings,shot,nil),base+Host.Vector3.new(0,2.015,0))
	divingRoot:Destroy()
	print("RRB_DIVE_OK: authored dive, independent contacts, low camera, reused cached shot on another floor")
end
runtime.Sample=previousSample
result.SceneData.Module=data

-- Studio settings use studs and degrees. A one-shot Offset wins over them.
config:SetAttribute("RRB_OffsetMode","Manual")
config:SetAttribute("RRB_OffsetPosition",Host.Vector3.new(-2,1.5,3))
config:SetAttribute("RRB_OffsetRotation",Host.Vector3.new(10,80,-25))
local manualOffset=CF.new(-2,1.5,3)*CF.fromOrientation(math.rad(10),math.rad(80),math.rad(-25))
floorY=target[2]
local oldRays=rays
for _,mode in {"Original","Player","Anchor"} do
	local base=if mode=="Player" then target elseif mode=="Original" then authored else marker.CFrame
	local manual=bridge.Trigger(viewer,result,{Mode=mode,Anchor=if mode=="Anchor" then marker else nil,Camera=viewer,Audience="All"})
	local expected=base*manualOffset*(if mode=="Player" then first:Inverse() else CF.identity)
	close(world.messages[#world.messages][4],expected)
	a.render(manual.StartTime+.34)
	b.render(manual.StartTime+.34)
	local camSample=runtime.Sample(data,.34).cameras[data.cameras[1].id]
	close(a.cam.CFrame,expected*runtime.PlayerDelta(data,camSample.player_actor_id)*camSample.cframe)
	assert(b.cam.CameraType=="CUSTOM")
	manual.Stop()
	clear()
end
local manual=bridge.Trigger(viewer,result,{Mode="Player",Offset=CF.identity})
close(world.messages[#world.messages][4],target*first:Inverse())
manual.Stop()
config:SetAttribute("RRB_OffsetMode","Auto")
manual=bridge.Trigger(viewer,result,{Mode="Player",Offset=manualOffset})
close(world.messages[#world.messages][4],target*manualOffset*first:Inverse())
manual.Stop()
assert(rays==oldRays,"Manual mode raycast or double lift")
config:SetAttribute("RRB_OffsetMode",nil)
config:SetAttribute("RRB_OffsetPosition",nil)
config:SetAttribute("RRB_OffsetRotation",nil)
world.workspace.Raycast=previousRay
print("RRB_FLOOR_OK: late low point, all 3 modes, different floors and rotations, cached bounds, resized prop, no floor, manual XYZ and yaw/pitch/roll")

-- Standalone KeyframeSequence, no cutscene, no player placeholder and no camera.
local rigModel=make("Model","TestNPC",world.workspace)
rigModel.WorldPivot=authored
local base=make("Part","Root",rigModel)
base.CFrame=authored
local part=make("Part","Hand",rigModel)
local motor=make("Motor6D","Joint",base)
motor.Part0,motor.Part1,motor.C0,motor.C1=base,part,CF.new(0,1,0),CF.identity
local clip=make("KeyframeSequence","Wave",rigModel)
clip.Loop=false
clip.GetKeyframes=function(self) return self:GetChildren() end
clip:SetAttribute("RRB_Audience","All")
for _,time in {0,1} do
	local key=make("Keyframe","Frame",clip)
	key.Time=time
	key.GetPoses=function(self) return self:GetChildren() end
	local pose=make("Pose","Hand",key)
	pose.GetSubPoses=key.GetPoses
	pose.CFrame=CF.new(0,0,time*2)
	pose.Weight=1
	pose.EasingStyle,pose.EasingDirection={Name="Linear"},{Name="In"}
end
marker.CFrame=CF.new(38,7,-39)*CF.Angles(.1,.7,0)
for _,mode in {"Original","Player","Anchor"} do
	local shot=bridge.PlayAnimation(if mode=="Player" then viewer else nil,clip,{
		Rig=rigModel,Mode=mode,Anchor=if mode=="Anchor" then marker else nil,Loop=true,
	})
	local expected=if mode=="Player" then target elseif mode=="Anchor" then marker.CFrame else authored
	for _,client in {a,b} do
		client.render(shot.StartTime+1.4)
		close(client.view().Actor.Root.CFrame,expected)
		close(client.view().Actor.Hand.CFrame,expected*CF.new(0,1,.8))
		assert(client.cam.CameraType=="CUSTOM")
	end
	world.time=shot.StartTime+1.4
	run.Heartbeat:Fire()
	assert(a.view() and b.view())
	shot.Stop()
	clear()
end
local private=bridge.PlayAnimation(nil,clip,{Rig=rigModel,Audience=other})
b.render(private.StartTime+.25)
assert(not a.view() and b.view())
world.time=private.StartTime+1.1
run.Heartbeat:Fire()
clear()
print("RRB_MULTIPLAYER_OK: 2 client worlds, shared clock, 3 placements, camera and animation groups, private clips, overlapping masks, late frame and cleanup")
