-- Execute production server/client playback against real Blender R6/FOV output.
local Host=require("./cinematic_host")
local Validation=require("../../roblox_plugin/CinematicValidation")
local Timeline=require("../../roblox_plugin/CinematicTimeline")
local Origin=require("../../roblox_plugin/CinematicOrigin")
local Selection=require("../../roblox_plugin/CinematicSelection")
local data=require("../../artifacts/cinematic_scenes_roundtrip")
local world=Host.New()
local CF=world.CFrame
local checks=0
local function check(ok,message) assert(ok,message); checks+=1 end
local function close(a,b,message)
	for index=1,12 do check(math.abs(a[index]-b[index])<2e-6,message or "CFrame mismatch") end
end
local function clone(value)
	if type(value)~="table" then return value end
	local out={}
	for key,item in value do out[key]=clone(item) end
	return out
end
local function module(parent,name,value)
	local object=world.instance("ModuleScript",name,parent); object.Module=value; return object
end
local run=world.services.RunService
local root=world.instance("Folder","RobloxRigBridge",world.services.ReplicatedStorage)
local remote=world.instance("RemoteEvent","PlayCinematic",root)
world.script=world.instance("ModuleScript","Test",root)
module(root,"CinematicValidation",Validation)
module(root,"CinematicTimeline",Timeline)
module(root,"CinematicOrigin",Origin)
module(root,"CinematicSelection",Selection)
local runtime=require("../../artifacts/cinematicruntime_factory")(world)
local playback=require("../../artifacts/cinematicplayback_factory")(world)
module(root,"CinematicPlayback",playback)
module(root,"CinematicPlacement",require("../../artifacts/cinematicplacement_factory")(world))
local results=world.instance("Folder","Cinematics",root)
local scene=world.instance("Model",data.name,world.workspace)
scene.WorldPivot=CF.identity
scene:SetAttribute("RRB_CinematicScene",true); scene:SetAttribute("RRB_SceneId",data.scene_id)
for _, role in {"Actors","Environment","AnimatedProps"} do world.instance("Folder",role,scene) end
local result=world.instance("Folder","Imported",results)
result:SetAttribute("RRB_SceneId",data.scene_id); scene:SetAttribute("RRB_LastResult",result.Name)
module(result,"SceneData",data)
module(result,"PlaybackAdapter",runtime)
module(result,"CinematicValidation",Validation)
world.instance("RemoteEvent","Play",result)
local links=world.instance("Folder","Bindings",result)
local player=world.instance("Player","Player",world.instance("Folder","Players"))
player.CharacterRemoving=Host.signal()
world.services.Players.LocalPlayer=player; world.localPlayer=player

local function character(name,actor)
	local model=world.instance("Model",name,world.workspace)
	model.WorldPivot=CF.new(100,5,30)
	local byId={}
	for _, binding in actor.part_bindings do
		local part=world.instance("Part",binding.name,model)
		-- Real Character has names, not exporter-specific GUID attributes.
		part.CFrame=CF.new(100,5,30)*CF.new(table.unpack(binding.rest_transform))
		byId[binding.id]=part
	end
	for _, binding in actor.part_bindings do
		if binding.parent_id then
			local joint=world.instance("Motor6D",binding.name.."Joint",model)
			joint.Part0,joint.Part1=byId[binding.parent_id],byId[binding.id]
			joint.C0,joint.C1=CF.new(table.unpack(binding.joint_c0)),CF.new(table.unpack(binding.joint_c1))
		end
	end
	local humanoid=world.instance("Humanoid","Humanoid",model)
	humanoid.AutoRotate,humanoid.WalkSpeed,humanoid.JumpPower,humanoid.JumpHeight=true,16,50,7.2
	local animate=world.instance("LocalScript","Animate",model); animate.Enabled=true
	return model,byId,humanoid,animate
end
local actor=data.actors[1]
player.Character,world.parts,world.humanoid,world.animate=character("RealCharacter",actor)
local head=player.Character:FindFirstChild("Head")
local hat=world.instance("Part","AccessoryHandle",player.Character)
hat.CFrame=head.CFrame*CF.new(0,.5,0)
local weld=world.instance("Weld","AccessoryWeld",hat); weld.Part0,weld.Part1=head,hat
local prop=world.instance("Part","ActualTestProp",world.workspace)
prop.CFrame=CF.new(47,3,-8)
local link=world.instance("ObjectValue",data.animated_props[1].id,links); link.Value=prop
local anchor=CF.new(8300,25,-4200)*CF.Angles(.2,.7,.1)
local original={}
for _, object in player.Character:GetDescendants() do if object:IsA("BasePart") then original[object]=object.CFrame end end
original[prop]=prop.CFrame
local service=require("../../artifacts/cinematicservice_factory")(world)
local leftover={}
for index=1,2 do
	local folder=world.instance("Folder",if index==1 then "RRB_CinematicPreview" else "RRB_RigPreview",world.workspace)
	folder:SetAttribute("RRB_TemporaryPreview",true)
	leftover[index]=world.instance("Model","PreviewRig",folder)
end
local userFolder=world.instance("Folder","RRB_CinematicPreview",world.workspace)
service.Init()
check(leftover[1].Parent==nil and leftover[2].Parent==nil,"Legacy preview rigs survived server startup")
check(userFolder.Parent==world.workspace and player.Character.Parent==world.workspace,"Startup cleanup touched real scene objects")
userFolder:Destroy()
-- Server authorizes private playback; real geometry is never animated.
local rootPart=world.parts[actor.animation.root_part_id]
do
	local capture=clone(data)
	local npc=clone(actor)
	npc.id,npc.name,npc.role,npc.animation.rig_id="chaser","Chaser","ACTOR","other-rig"
	local npcStart=CF.new(-3,1,-4)*CF.Angles(0,.9,0)
	local start=CF.new(1,2,7)*CF.Angles(0,-.6,0)
	npc.root_motion.keyframes[1].cframe={npcStart:GetComponents()}
	capture.player_start.cframe={start:GetComponents()}
	table.insert(capture.actors,1,npc) -- the player is not necessarily first
	local other=character("Other",npc)
	local npcLink=world.instance("ObjectValue",npc.id,links)
	npcLink.Value=other
	result.SceneData.Module=capture
	local saved=rootPart.CFrame
	for _, target in {CF.new(207,5,-243)*CF.Angles(0,1.3,0),CF.new(-8,6,17)*CF.Angles(.1,-.4,.2)} do
		rootPart.CFrame=target
		local play=service.PlayAtPlayer(player,data.scene_id)
		local sent=world.messages[#world.messages]
		local origin=sent[4]
		close(origin*start,target,"The first player frame missed the requested transform")
		run.client=true
		local localScene=playback.NewPrivate(capture,origin,sent[8].Sources,runtime)
		close(localScene.Bindings.Actors[actor.id]:FindFirstChild(actor.root_motion.root_part_name).CFrame,target)
		close(localScene.Bindings.Actors[npc.id]:FindFirstChild(npc.root_motion.root_part_name).CFrame,target*start:Inverse()*npcStart)
		localScene.Restore()
		run.client=false
		play.Stop()
	end
	result.SceneData.Module=data
	rootPart.CFrame=saved
	npcLink:Destroy()
	other:Destroy()
end
local neck=player.Character:FindFirstChild("HeadJoint")
local neckRest=neck.C0
neck:SetAttribute("RRB_RestC0",neckRest)
neck.C0=neck.C0*CF.Angles(.3,.5,.1); neck.Transform=CF.Angles(.2,0,0)
local liveNeck,liveTransform=neck.C0,neck.Transform
player.Character.Archivable=false; head.Archivable=false
local wall=world.instance("Part","Wall",scene.Environment); wall.CFrame=CF.new(5,2,3)
local anotherWall=world.instance("Part","Wall",scene.Environment); anotherWall.CFrame=CF.new(-5,2,3)
local surface=world.instance("SurfaceGui","Display",wall); surface.Enabled=true; surface.Adornee=prop
local sound=world.instance("Sound","Ambience",wall); sound.Volume=.4
local face=world.instance("Decal","face",head)
face.Transparency,face.LocalTransparencyModifier=0,.2
local label=world.instance("Texture","Label",wall)
label.Transparency,label.LocalTransparencyModifier=.6,0
local animator=world.instance("Animator","Animator",world.humanoid)
local tool=world.instance("Tool","SharikTool",player.Character)
local toolHandle=world.instance("Part","Handle",tool)
local toolGrip=world.instance("Motor6D","RightGrip",head); toolGrip.Part0,toolGrip.Part1=head,toolHandle
toolGrip.C0,toolGrip.C1=CF.identity,CF.identity
local handle=service.Play(player,data.scene_id,anchor,{RestorePosition=true})
local packet=world.messages[#world.messages]
check(packet[1]==player and packet[2]=="start" and packet[8].Private,"Playback was not addressed only to the owner")
check(packet[8].Sources.Scene~=scene and packet[8].Sources.Scene:IsDescendantOf(result),"Static scene geometry was not available as a storage template")
close(rootPart.CFrame,original[rootPart],"Server teleported a real player")
close(prop.CFrame,original[prop],"Server moved a shared prop")
check(world.humanoid.WalkSpeed==16 and world.humanoid.AutoRotate and world.animate.Enabled,"Server changed real avatar controls/Animate")
close(neck.C0,liveNeck,"Server neutralized the real rig")
close(neck.Transform,liveTransform,"Server stopped the ordinary avatar animation")
world.time=.75; run.Heartbeat:Fire()
close(rootPart.CFrame,original[rootPart],"Server animated real root motion")
close(prop.CFrame,original[prop],"Server animated shared geometry")

run.client=true
local testingSources={Actors={[actor.id]=player.Character},Props={[data.animated_props[1].id]=prop},Scene=scene,SourceAnchor=packet[8].Sources.SourceAnchor}
local private=playback.NewPrivate(data,anchor,testingSources,runtime)
local proxy=private.Bindings.Actors[actor.id]
local proxyRoot=proxy:FindFirstChild(actor.root_motion.root_part_name)
local proxyHead=proxy:FindFirstChild("Head")
local proxyProp=private.Bindings.Props[data.animated_props[1].id]
check(proxy~=player.Character and proxyProp~=prop,"Playback reused a replicated actor or prop")
check(not player.Character.Archivable and not head.Archivable,"Cloning leaked Archivable changes")
check(player.Character:GetAttribute("RRB_LocalCloneSource")==nil,"Cloning leaked identity tags")
check(proxy:FindFirstChild("SharikTool")==nil and not proxyHead:FindFirstChild("RightGrip"),"The clone retained balloon Tool / external grip")
check(not proxy:FindFirstChild("Animate") and not proxy.Humanoid:FindFirstChild("Animator"),"A game script/Animator survived in the clone")
close(proxy:FindFirstChild("HeadJoint").C0,neckRest,"Live joint offsets contaminated the private rig")
close(proxyRoot.CFrame,anchor*CF.new(table.unpack(data.player_start.cframe)),"Private player start differs from the authored pose")
check(private.map[wall]~=private.map[anotherWall],"Duplicate sibling names were merged")
check(private.map[surface].Adornee==proxyProp,"Local GUI still referred to a shared part")
check(private.map[sound].Volume==.4 and sound.Volume==0,"Sound was lost or not private")
check(face.Transparency==0 and face.LocalTransparencyModifier==1 and label.Transparency==.6,"Source decal transparency changed")
local overlapping=playback.NewPrivate(data,anchor,testingSources,runtime)
check(overlapping.map[face].Transparency==0 and overlapping.map[face].LocalTransparencyModifier==0,"Masked face copied into playback")
check(overlapping.map[label].Transparency==.6 and overlapping.map[label].LocalTransparencyModifier==0,"Authored texture transparency lost")
overlapping.Restore()
check(face.LocalTransparencyModifier==1,"Releasing one of two masks revealed original face")
check(wall.LocalTransparencyModifier==1 and rootPart.LocalTransparencyModifier==1,"Shared sources were not masked for the viewer")
for _,part in private.Folder:GetDescendants() do
    if part:IsA("BasePart") then check(part.Anchored and not part.CanCollide and not part.CanTouch and not part.CanQuery,"Private geometry can interact with gameplay") end
end
local delta=runtime.PlayerDelta(data,actor.id)
for _,time in {0,.4,.6,1.2,data.duration} do
    private.Apply(time)
    local sample=runtime.Sample(data,time)
    close(proxyRoot.CFrame,anchor*delta*sample.actors[actor.id].cframe,"Private root uses another master clock")
    close(proxyProp.CFrame,anchor*sample.animated_props[data.animated_props[1].id].cframe,"Private prop uses another master clock")
    local poses=runtime.SamplePoses(actor.animation,time)
    for _,joint in proxy:GetDescendants() do
        if joint:IsA("Motor6D") then
            local id=nil
            for _,b in actor.part_bindings do if b.name==joint.Part1.Name then id=b.id end end
            close(joint.Part1.CFrame,joint.Part0.CFrame*joint.C0*(poses[id] or CF.identity)*joint.C1:Inverse(),"Private skeletal pose diverged")
        end
    end
    close(proxy:FindFirstChild("AccessoryHandle").CFrame,proxyHead.CFrame*CF.new(0,.5,0),"Private accessory attachment drifted")
    for source,frame in original do close(source.CFrame,frame,"Private playback changed shared CFrames") end
end
local offset=anchor*packet[8].Sources.SourceAnchor:Inverse()
close(private.map[wall].CFrame,offset*wall.CFrame,"Static environment ignored an explicit scene anchor")
wall.LocalTransparencyModifier=0; private.EnforceVisibility()
check(wall.LocalTransparencyModifier==1,"Camera overwrote source masking")
private.Restore(); private.Restore()
check(face.Transparency==0 and face.LocalTransparencyModifier==.2 and label.LocalTransparencyModifier==0,"Decal mask leaked")
check(not private.Folder.Parent and wall.LocalTransparencyModifier==0 and rootPart.LocalTransparencyModifier==0,"Private scene or visibility leaked on stop")
check(surface.Enabled and sound.Volume==.4 and world.humanoid.RequiresNeck,"Source effects or humanoid flags leaked")
close(neck.C0,liveNeck,"Private restoration changed the actual rig")
close(neck.Transform,liveTransform,"Private restoration changed the actual animation")
run.client=false; handle.Stop()

-- Same testProp can be played concurrently. Old handles cannot stop another player.
local another=world.instance("Player","OtherPlayer",player.Parent)
another.Character=character("AnotherCharacter",actor)
local occupied=service.Play(player,scene.Name,anchor)
local otherSession=service.Play(another,scene.Name,anchor)
local newer=service.Play(player,scene.Name,anchor)
local count=#world.messages; occupied.Stop()
check(#world.messages==count,"An obsolete handle stopped a new private session")
newer.Stop()
check(world.messages[#world.messages][1]==player,"Stopping one viewer sent a stop to another")
count=#world.messages; otherSession.Stop()
check(#world.messages==count+1 and world.messages[#world.messages][1]==another,"Another viewer's playback was interrupted")
close(prop.CFrame,original[prop],"Concurrent playback moved the shared testProp")

-- Read-only server validation cannot write character CFrames, even on a tick.
head.failProperty="CFrame"
local readOnly=service.Play(player,scene.Name,anchor)
world.time+=1; run.Heartbeat:Fire(); readOnly.Stop(); head.failProperty=nil
check(world.humanoid.WalkSpeed==16 and world.animate.Enabled and not rootPart.Anchored,"Server touched live avatar physics")

-- Incompatible rigs and interrupted Clone fail without changing originals.
run.client=true
prop.failClone=true
local ok,message=pcall(playback.NewPrivate,data,anchor,testingSources,runtime)
prop.failClone=nil
check(not ok and string.find(tostring(message),"Clone failure",1,true),"Clone failure was swallowed")
check(not player.Character.Archivable and not head.Archivable and not world.workspace:FindFirstChild("RRB_PrivateCinematic"),"Clone failure leaked source fields or geometry")
local torso=player.Character:FindFirstChild("Torso"); torso.Name="UpperTorso"
ok,message=pcall(playback.NewPrivate,data,anchor,testingSources,runtime)
torso.Name="Torso"
check(not ok and string.find(tostring(message),"Motor6D",1,true),"Bad private skeleton was silently accepted")
check(rootPart.LocalTransparencyModifier==0 and sound.Volume==.4,"Failed preparation masked the real world")

-- Model props retain their original pivots on every stop/replay/completion.
local testPropModel=world.instance("Model","RigidTestProp",world.workspace)
testPropModel.WorldPivot=CF.new(47,3,-8)*CF.Angles(.1,.5,.2)
local panel=world.instance("Part","Panel",testPropModel); panel.CFrame=testPropModel.WorldPivot*CF.new(0,2,0)
local nested=world.instance("Model","HandleGroup",testPropModel); nested.WorldPivot=testPropModel.WorldPivot*CF.new(1,1,0)
local grip=world.instance("Part","Handle",nested); grip.CFrame=nested.WorldPivot
local initialPivot,initialNested,initialPanel,initialGrip=testPropModel.WorldPivot,nested.WorldPivot,panel.CFrame,grip.CFrame
link.Value=testPropModel
scene:SetAttribute("RRB_VirtualOrigin",CF.new(47,3,-8)*CF.Angles(.2,.5,.1))
run.client=false
local waiting=service.Play(player,scene.Name,anchor)
remote.OnServerEvent:Fire(player,"started","forged-token")
world.time+=9; run.Heartbeat:Fire()
check(world.messages[#world.messages][2]=="error","A forged start ACK or missing first frame kept the server session alive")
waiting.Stop()
run.client=true
local camera=world.instance("Camera","StudioCamera",world.workspace)
camera.CameraType,camera.CameraSubject="CUSTOM",nil
camera.FieldOfViewMode,camera.FieldOfView="DIAGONAL",73
camera.CFrame,camera.Focus=CF.new(10,11,12),CF.new(13,14,15)
world.workspace.CurrentCamera=camera
world.script=world.instance("LocalScript","Client")
run.studio=false
-- The host delivers the owner's client callbacks with the client's context.
world.deliverAsClient=true
require("../../artifacts/cinematicclient_factory")(world)
run.client=false; world.time=0
local play=service.Play(player,scene.Name,anchor,{RestorePosition=true})
world.time=.15; run.RenderStepped:Fire()
world.time=.15+.4
run.RenderStepped:Fire(); run.Heartbeat:Fire()
local cameraSample=runtime.Sample(data,.4).cameras[data.cameras[1].id]
close(camera.CFrame,anchor*cameraSample.cframe,"Camera uses another master time")
check(math.abs(camera.FieldOfView-cameraSample.field_of_view)<1e-7,"FOV was not sampled")
check(camera.CameraType=="SCRIPTABLE" and player:GetAttribute("RRB_PlaybackStartedToken")==play.Token,"First frame did not publish the actual playing token")
close(testPropModel.WorldPivot,initialPivot,"Client changed a shared Model pivot")
close(nested.WorldPivot,initialNested,"Client changed a shared nested pivot")
local replacement=world.instance("Camera","Replacement",world.workspace)
replacement.CameraType,replacement.CameraSubject="CUSTOM",nil
replacement.FieldOfViewMode,replacement.FieldOfView="DIAGONAL",85
replacement.CFrame,replacement.Focus=CF.new(20,21,22),CF.new(23,24,25)
world.workspace.CurrentCamera=replacement; run.RenderStepped:Fire()
check(camera.CameraType=="CUSTOM" and camera.FieldOfView==73,"Old camera was not restored on replacement")
play.Stop()
check(replacement.CameraType=="CUSTOM" and replacement.FieldOfView==85,"Stop leaked camera settings")
close(replacement.CFrame,CF.new(20,21,22),"Stop leaked camera position")
close(panel.CFrame,initialPanel,"Stop changed shared prop geometry")
check(not world.workspace:FindFirstChild("RRB_PrivateCinematic") and next(run.renderBindings)==nil,"Stop leaked private geometry or its visibility hook")
local failing=service.Play(player,scene.Name,anchor)
world.time=failing.StartTime
replacement.failProperty="CFrame"; run.RenderStepped:Fire(); replacement.failProperty=nil
check(not world.workspace:FindFirstChild("RRB_PrivateCinematic") and player:GetAttribute("RRB_PlaybackStartedToken")==nil,"Frame failure leaked a clone or its playing token")
failing.Stop()
world.time=0; service.Play(player,scene.Name,anchor)
world.time=.15; run.RenderStepped:Fire()
world.time=.15+data.duration; run.RenderStepped:Fire(); run.Heartbeat:Fire()
close(testPropModel.WorldPivot,initialPivot,"Natural completion changed the shared Model pivot")
close(grip.CFrame,initialGrip,"Natural completion changed shared nested geometry")
close(neck.Transform,liveTransform,"Natural completion changed the real avatar animation")
check(not world.workspace:FindFirstChild("RRB_PrivateCinematic"),"Natural completion leaked private clones")
local previousToken=#world.messages
remote.OnServerEvent:Fire(player,"play",data.scene_id,true)
check(#world.messages==previousToken,"Published-game Studio test controls bypassed authorization")

-- An NPC or prop-only cutscene can play before spawn and survive viewer respawn.
local function watchWithoutAvatar(bundle, suffix, npc)
	bundle.scene_id ..= suffix
	bundle.player_start=nil
	for _, cameraTrack in bundle.cameras do
		for _, key in cameraTrack.keyframes do key.player_actor_id=nil end
	end
	local content=world.instance("Folder","Imported_"..suffix,results)
	module(content,"SceneData",bundle)
	module(content,"PlaybackAdapter",runtime)
	module(content,"CinematicValidation",Validation)
	local sourceLinks=world.instance("Folder","Bindings",content)
	world.instance("ObjectValue",bundle.animated_props[1].id,sourceLinks).Value=testPropModel
	if npc then world.instance("ObjectValue",bundle.actors[1].id,sourceLinks).Value=npc end
	local realCharacter=player.Character
	player.Character=nil
	world.time=0
	local handle=service.Play(player,content,anchor)
	world.time=.15
	run.RenderStepped:Fire()
	check(player:GetAttribute("RRB_PlaybackStartedToken")==handle.Token,"NPC/prop-only playback required an avatar")
	player.Character=realCharacter
	run.Heartbeat:Fire()
	player.CharacterRemoving:Fire(realCharacter)
	check(player:GetAttribute("RRB_PlaybackStartedToken")==handle.Token,"The viewer's respawn interrupted a cutscene without a player rig")
	handle.Stop()
	check(not world.workspace:FindFirstChild("RRB_PrivateCinematic"),"Cutscene without an avatar leaked geometry")
end
local npcBundle=clone(data)
npcBundle.actors={npcBundle.actors[1]}
npcBundle.actors[1].role="ACTOR"
local npc,npcParts=character("IndependentNPC",npcBundle.actors[1])
for id, part in npcParts do part:SetAttribute("RRB_PartId",id) end
watchWithoutAvatar(npcBundle,"-npc",npc)
local propsOnly=clone(data)
propsOnly.actors={}
watchWithoutAvatar(propsOnly,"-props-only")

-- An explicit player start also shifts first-person/follow camera samples;
-- a hard switch to free flight preserves its authored room-space position.
local attached=clone(data)
for _, key in attached.cameras[1].keyframes do key.player_actor_id=actor.id end
local last=attached.cameras[1].keyframes[#attached.cameras[1].keyframes]
last.player_actor_id=nil; last.cut=true
Validation.Animation(attached)
local attachedSamples=runtime.Sample(attached,.4)
runtime.Apply(attached,attachedSamples,anchor,{Camera=camera})
close(camera.CFrame,anchor*runtime.PlayerDelta(attached,actor.id)*attachedSamples.cameras[data.cameras[1].id].cframe,"First-person camera ignored changed player start")
local freeSamples=runtime.Sample(attached,attached.duration)
runtime.Apply(attached,freeSamples,anchor,{Camera=camera})
close(camera.CFrame,anchor*freeSamples.cameras[data.cameras[1].id].cframe,"Free camera inherited player start offset")

-- Execute the actual edit-mode clone session, not only its timeline controller.
run.studio=true
local previewFactory=require("../../artifacts/cinematicpreview_factory")(world)
local previewErrors={}
local glow=world.instance("Highlight","SourceEffect",testPropModel)
glow.Enabled=true
panel.LocalTransparencyModifier=.35
local previewFace=world.instance("Decal","face",panel)
previewFace.Transparency,previewFace.LocalTransparencyModifier=0,0
local preview=previewFactory({runtime=runtime,timeline=Timeline,validation=Validation,bindRig=playback.BindRig,
	placement=root.CinematicPlacement.Module,
	newMask=playback.NewVisibilityMask,
	player={FromBindings=function(entry) local model=character(entry.name,entry); return model end},
}).New(attached,anchor,{Actors={},Props={[data.animated_props[1].id]=testPropModel}},function(message) table.insert(previewErrors,message) end)
local previewCamera=world.workspace.CurrentCamera
local savedCamera=previewCamera.CFrame
preview.SetCamera(true); preview.Seek(.4)
local cloneFolder=world.workspace:FindFirstChild("RRB_CinematicPreview")
check(cloneFolder and not cloneFolder.Archivable and cloneFolder:Clone()==nil,"Edit preview folder missing or archivable")
check(previewFace.Transparency==0 and previewFace.LocalTransparencyModifier==1,"Edit preview would save a hidden face on F5")
check(panel.LocalTransparencyModifier==1 and not glow.Enabled,"Source or effect visible alongside copy")
local late=world.instance("Part","Late",nil)
late.LocalTransparencyModifier=.15
late.Parent=testPropModel
check(late.LocalTransparencyModifier==1,"Part added during preview was visible")
panel.LocalTransparencyModifier=0
glow.Enabled=true
run.Heartbeat:Fire(.016)
check(panel.LocalTransparencyModifier==1 and not glow.Enabled,"Paused preview let the source reappear")
late.Parent=nil
run.Heartbeat:Fire(.016)
check(late.LocalTransparencyModifier==.15,"Detached part stayed hidden")
local previewRoot=cloneFolder:FindFirstChild(actor.name):FindFirstChild(actor.root_motion.root_part_name)
close(previewRoot.CFrame,anchor*runtime.PlayerDelta(attached,actor.id)*attachedSamples.actors[actor.id].cframe,"Edit preview ignored the authored player start")
close(previewCamera.CFrame,anchor*runtime.PlayerDelta(attached,actor.id)*attachedSamples.cameras[data.cameras[1].id].cframe,"Edit preview camera ignored the player start")
preview.Seek(attached.duration)
close(previewCamera.CFrame,anchor*freeSamples.cameras[data.cameras[1].id].cframe,"Edit preview free camera retained the player offset")
check(#previewErrors==0,"Edit preview failed during ordinary scrubbing")
-- An explicit last-frame seek is allowed to hold, a natural end is not.
run.Heartbeat:Fire(.016)
check(preview.active and panel.LocalTransparencyModifier==1,"Manual end pose was lost")
preview.Play()
run.Heartbeat:Fire(attached.duration+1)
check(not preview.active and not cloneFolder.Parent and panel.LocalTransparencyModifier==.35 and glow.Enabled
	and previewFace.LocalTransparencyModifier==0,"Natural end left the original prop or face masked")
preview.Seek(.4)
local missing=world.workspace:FindFirstChild("RRB_CinematicPreview")
missing:Destroy()
run.Heartbeat:Fire(.016)
check(not preview.active and panel.LocalTransparencyModifier==.35 and glow.Enabled, "Missing preview folder stranded the source mask")
preview.Seek(.4)
world.workspace:FindFirstChild("RRB_CinematicPreview"):GetChildren()[1].Parent=nil
run.Heartbeat:Fire(.016)
check(not preview.active and panel.LocalTransparencyModifier==.35 and glow.Enabled,"Missing preview actor stranded the source mask")
-- The original edit-mode pivot must be used again on every new session.
preview.Stop()
local settings=world.instance("ModuleScript","Settings")
settings:SetAttribute("RRB_OffsetMode","Manual")
settings:SetAttribute("RRB_OffsetPosition",Host.Vector3.new(-1,2.5,4))
settings:SetAttribute("RRB_OffsetRotation",Host.Vector3.new(-10,75,5))
local shifted=anchor*CF.new(-1,2.5,4)*CF.fromOrientation(math.rad(-10),math.rad(75),math.rad(5))
local edit=previewFactory({runtime=runtime,timeline=Timeline,validation=Validation,bindRig=playback.BindRig,
	placement=root.CinematicPlacement.Module,newMask=playback.NewVisibilityMask,
	player={FromBindings=function(entry) local model=character(entry.name,entry); return model end},
}).New(attached,anchor,{Actors={},Props={[data.animated_props[1].id]=testPropModel},Settings=settings},function(message) error(message) end)
for _=1,2 do
	edit.SetCamera(true)
	edit.Seek(.4)
	close(previewCamera.CFrame,shifted*runtime.PlayerDelta(attached,actor.id)*attachedSamples.cameras[data.cameras[1].id].cframe,"Manual preview drift")
	edit.Stop()
	close(previewCamera.CFrame,savedCamera,"Preview did not restore camera")
end
edit.Destroy()
-- A Studio prop may itself be a Part containing loose geometry. Use its CFrame
-- even with a custom PivotOffset and move the nested Model pivot as well.
do
	local source=world.instance("Part","Shell",world.workspace)
	local child=world.instance("MeshPart","Core",source)
	local group=world.instance("Model","Group",child)
	local tip=world.instance("Part","Tip",group)
	local rest=CF.new(23,8,-5)*CF.Angles(.4,.7,.8)
	local offset=CF.new(1,.3,-.8)*CF.Angles(.6,-.9,.1)
	local pivot=CF.new(.4,2,1)
	source.PivotOffset=CF.new(1,2,3)
	source.CFrame,child.CFrame,group.WorldPivot,tip.CFrame=rest,rest,rest*pivot,rest*offset
	local id=propsOnly.animated_props[1].id
	local bindings={Actors={},Props={[id]=source}}
	local function verify(object,expected)
		close(object.CFrame,expected,"Incorrect prop frame")
		close(object.Core.CFrame,expected,"Concentric child detached")
		close(object.Core.Group:GetPivot(),expected*pivot,"Detached nested model pivot")
		close(object.Core.Group.Tip.CFrame,expected*offset,"Detached nested part")
	end
	local previousRay=world.workspace.Raycast
	function world.workspace:Raycast() error("Original preview must keep authored height") end
	local controller=previewFactory({runtime=runtime,timeline=Timeline,validation=Validation,
		placement=root.CinematicPlacement.Module,newMask=playback.NewVisibilityMask,
	}).New(propsOnly,anchor,bindings,function(message) error(message) end)
	for _,t in {.4,.95,.1,0,.4} do
		controller.Seek(t)
		local copy=world.workspace:FindFirstChild("RRB_CinematicPreview").Shell
		verify(copy,anchor*runtime.Sample(propsOnly,t).animated_props[id].cframe)
		verify(source,rest)
	end
	controller.Destroy()
	world.workspace.Raycast=previousRay
	verify(source,rest)
	-- An existing result may use the previous embedded PlaybackAdapter.
	local legacy=table.clone(runtime)
	legacy.PropMover=nil
	local view=playback.New(propsOnly,anchor,bindings,legacy)
	view.Begin()
	for _,time in {.9,.1,.75} do
		view.Apply(time)
		local expected=anchor*runtime.Sample(propsOnly,time).animated_props[id].cframe
		close(child.CFrame,expected,"Legacy prop core detached")
		close(tip.CFrame,expected*offset,"Legacy prop tip detached")
	end
	view.Restore()
	verify(source,rest)
	local samples=runtime.Sample(propsOnly,.4)
	runtime.Apply(propsOnly,samples,anchor,bindings)
	verify(source,anchor*samples.animated_props[id].cframe)
	local other=CF.new(-4,8,70)*CF.Angles(0,1.2,0)
	runtime.Apply(propsOnly,samples,other,bindings)
	verify(source,other*samples.animated_props[id].cframe)
	source:Destroy()
	print("RRB_NESTED_PROP_OK: edit scrubbing, original height, custom pivot, nested model, legacy and standalone adapters")
end
preview.Seek(.4)
cloneFolder=world.workspace:FindFirstChild("RRB_CinematicPreview")
run.running=true
run.Heartbeat:Fire(.016)
check(preview.state=="STOPPED" and cloneFolder.Parent==nil,"Paused edit preview survived transition into Play Test")
check(panel.LocalTransparencyModifier==.35 and glow.Enabled,"Source settings lost after preview")
check(previewFace.Transparency==0 and previewFace.LocalTransparencyModifier==0,"Preview leaked face visibility")
glow:Destroy()
panel.LocalTransparencyModifier=0
run.paused=true
preview.Seek(.4)
check(preview.state=="STOPPED" and #previewErrors==1,"Paused Play Test accepted a new edit preview")
run.studio,run.running,run.paused=false,false,false
preview.Destroy()
close(previewCamera.CFrame,savedCamera,"Edit preview did not restore the camera")
close(testPropModel:GetPivot(),initialPivot,"Edit preview changed the source pivot")
close(panel.CFrame,initialPanel,"Edit preview changed the source geometry")
check(not world.workspace:FindFirstChild("RRB_CinematicPreview"),"Edit preview clone leaked")

-- Multiple NPCs including the real exported Motor6D testProp, with one root/pose clock.
local large=require("../../artifacts/cinematic_large_roundtrip")
local largeBindings={Actors={},Props={}}
local originals={}
for _, entry in large.actors do
	local model=character(entry.name,entry)
	largeBindings.Actors[entry.id]=model
	for _, part in model:GetDescendants() do if part:IsA("BasePart") then originals[part]=part.CFrame end end
end
for _, entry in large.animated_props do
	local object=world.instance("Part",entry.name,world.workspace)
	largeBindings.Props[entry.id]=object; originals[object]=object.CFrame
end
run.client=true
local session=playback.NewPrivate(large,anchor,largeBindings,runtime)
session.Apply(3.25)
local largeSamples=runtime.Sample(large,3.25)
local testPropChecked=false
for _, entry in large.actors do
	local model=session.Bindings.Actors[entry.id]
	local poses=runtime.SamplePoses(entry.animation,3.25)
	close(model:FindFirstChild(entry.root_motion.root_part_name).CFrame,anchor*largeSamples.actors[entry.id].cframe,"Actor roots have different master times")
	for _, joint in model:GetDescendants() do
		if joint:IsA("Motor6D") then
			local id=nil
			for _, binding in entry.part_bindings do if binding.name==joint.Part1.Name then id=binding.id end end
			close(joint.Part1.CFrame,joint.Part0.CFrame*joint.C0*poses[id]*joint.C1:Inverse(),"TestProp/NPC skeletal animation was skipped")
		end
	end
	if entry.role=="ANIMATED_PROP" then testPropChecked=true end
end
check(testPropChecked,"Regression did not include a skeletal testProp")
session.Restore()
for part,cf in originals do close(part.CFrame,cf,"Multi-actor Stop leaked placement") end

-- Remote delivery can precede server property / accessory CFrame replication.
local mirrorModel,mirrorParts,mirrorHumanoid,mirrorAnimate=character("DelayedClientCharacter",actor)
local mirrorHead=mirrorModel:FindFirstChild("Head")
local mirrorHat=world.instance("Part","DelayedHat",mirrorModel)
mirrorHat.CFrame=mirrorHead.CFrame*CF.new(0,.5,0)
local mirrorWeld=world.instance("Weld","AccessoryWeld",mirrorHat)
mirrorWeld.Part0,mirrorWeld.Part1=mirrorHead,mirrorHat
local mirrorTestProp=world.instance("Part","DelayedTestProp",world.workspace)
mirrorTestProp.CFrame=CF.new(31,7,11)
local mirrorBindings={Actors={[actor.id]=mirrorModel},Props={[data.animated_props[1].id]=mirrorTestProp}}
local mirrorOriginal={}
for _, part in mirrorModel:GetDescendants() do if part:IsA("BasePart") then mirrorOriginal[part]=part.CFrame end end
mirrorOriginal[mirrorTestProp]=mirrorTestProp.CFrame
local disabledMotor=mirrorModel:FindFirstChild("TorsoJoint")
disabledMotor.Enabled=false -- preserve an originally disabled joint on cleanup
local authoritative=playback.New(data,anchor,mirrorBindings,runtime)
authoritative.Begin()
for part in mirrorOriginal do part.Anchored=false; part.CanCollide=true end
for _, joint in mirrorModel:GetDescendants() do
	if joint:IsA("Motor6D") or joint:IsA("Weld") then joint.Enabled=true end
end
mirrorHumanoid.RequiresNeck=true; mirrorAnimate.Enabled=true
mirrorHat.CFrame=CF.new(-30,-50,12) -- mixed head/hat replication must not become an offset
local mirror=playback.New(data,anchor,mirrorBindings,runtime)
mirror.BeginMirror(authoritative.LocalSnapshots)
check(not mirrorHumanoid.RequiresNeck and not mirrorAnimate.Enabled,"Client waited for server neck/Animate replication")
for part in mirrorOriginal do check(part.Anchored and not part.CanCollide,"Client waited for server physics replication") end
for _, joint in mirrorModel:GetDescendants() do
	if joint:IsA("Motor6D") or joint:IsA("Weld") then check(not joint.Enabled,"Client waited for server joint replication") end
end
authoritative.Apply(.4)
local authoritativeHead=mirrorHead.CFrame
mirror.Apply(.4)
close(mirrorHead.CFrame,authoritativeHead,"Client and server poses use different bases")
close(mirrorHat.CFrame,mirrorHead.CFrame*CF.new(0,.5,0),"Mixed accessory replication baked a random attachment offset")
mirror.RestoreLocalState(true); authoritative.Restore()
for part,cf in mirrorOriginal do close(part.CFrame,cf,"Delayed client Stop restored a replicated cinematic pose") end
check(mirrorHumanoid.RequiresNeck and mirrorAnimate.Enabled and mirrorWeld.Enabled,"Delayed client Stop leaked neck/Animate/weld state")
check(not disabledMotor.Enabled and not mirrorTestProp.Anchored and mirrorTestProp.CanCollide,"Cleanup lost original joint / physics flags")
authoritative=playback.New(data,anchor,mirrorBindings,runtime)
authoritative.Begin()
mirror=playback.New(data,anchor,mirrorBindings,runtime)
mirror.BeginMirror(authoritative.LocalSnapshots); mirror.Apply(data.duration)
local finalMirrorRoot=mirrorParts[actor.animation.root_part_id].CFrame
mirror.RestoreLocalState(false); authoritative.Restore(false)
close(mirrorParts[actor.animation.root_part_id].CFrame,finalMirrorRoot,"Client completion restored the start position")
check(mirrorHumanoid.RequiresNeck and mirrorAnimate.Enabled and mirrorWeld.Enabled and not disabledMotor.Enabled,
	"Client completion did not restore original joint flags")
check(not mirrorParts[actor.animation.root_part_id].Anchored and not mirrorTestProp.Anchored,"Client completion left anchored parts")

-- Transactional auto-installer: repeat import, upgrade, undo and user code collisions.
local installation=Host.New()
local installer=require("../../artifacts/cinematic_install_factory")(installation.game,installation.Instance)
local sources={}
for _, name in {"CinematicPlayback","CinematicService","CinematicPlacement","CinematicOrigin","CinematicSelection","CinematicServer","CinematicClient"} do sources[name]="return 'v1'" end
installer.Apply(sources,"ru")
local shared=installation.services.ReplicatedStorage:FindFirstChild("RobloxRigBridge")
check(shared and shared.PlayCinematic and installation.services.ServerScriptService.RobloxRigBridgePlayback,"Automatic Remote/server was not installed")
local starter=installation.services.StarterPlayer:FindFirstChildWhichIsA("StarterPlayerScripts")
check(starter.RobloxRigBridgePlayback:IsA("LocalScript"),"Automatic player client was not installed")
check(starter.RobloxRigBridgePlayback:GetAttribute("RRB_Language")=="ru","Preview did not receive the editor language")
local count=#installation.instances
installer.Apply(sources)
check(#installation.instances==count,"Repeat imports duplicated runtime helpers")
local update=clone(sources)
update.CinematicClient="return 'v2'"
local undo=installer.Apply(update,"en")
check(starter.RobloxRigBridgePlayback.Source==update.CinematicClient,"Runtime upgrade did not apply")
check(starter.RobloxRigBridgePlayback:GetAttribute("RRB_Language")=="en","Preview did not receive the updated language")
undo()
check(starter.RobloxRigBridgePlayback.Source==sources.CinematicClient,"Runtime rollback lost prior source")
check(starter.RobloxRigBridgePlayback:GetAttribute("RRB_Language")=="ru","Runtime rollback lost the prior language")
starter.RobloxRigBridgePlayback:SetAttribute("RRB_Generated",nil)
starter.RobloxRigBridgePlayback.Source="user code"
update.CinematicPlayback="return 'changed'"
ok,message=pcall(installer.Apply,update)
check(not ok and string.find(tostring(message),"your code",1,true),"Existing user script was overwritten")
check(shared.CinematicPlayback.Source==sources.CinematicPlayback,"Later install failure did not roll back earlier module")
check(starter.RobloxRigBridgePlayback.Source=="user code","User client was modified")
local invalid=clone(sources); invalid.CinematicClient=string.rep("x",200000)
ok,message=pcall(installer.Apply,invalid)
check(not ok and string.find(tostring(message),"module",1,true),"Runtime source limit was not validated")

local panelWorld=Host.New()
local function packed(...) return {...} end
panelWorld.Color3={fromRGB=packed}
panelWorld.UDim2={new=packed,fromOffset=packed,fromScale=packed}
panelWorld.UDim={new=packed}
panelWorld.Vector2={new=packed}
setmetatable(panelWorld.Enum,{__index=function()
	return setmetatable({}, {__index=function(_,name) return name end})
end})
local originalNew=panelWorld.Instance.new
function panelWorld.Instance.new(class)
	local widget=originalNew(class)
	if class=="TextButton" then widget.Activated=Host.signal() end
	return widget
end
local previewRoot=panelWorld.instance("Folder","RobloxRigBridge",panelWorld.services.ReplicatedStorage)
panelWorld.instance("RemoteEvent","PlayCinematic",previewRoot)
local playbackModule=panelWorld.instance("ModuleScript","CinematicPlayback",previewRoot)
playbackModule.Module=require("../../artifacts/cinematicplayback_factory")(panelWorld)
local previewPlayer=panelWorld.instance("Player","Editor")
previewPlayer.CharacterRemoving=Host.signal()
panelWorld.services.Players.LocalPlayer=previewPlayer
local playerGui=panelWorld.instance("PlayerGui","PlayerGui",previewPlayer)
panelWorld.script=panelWorld.instance("LocalScript","Client")
panelWorld.script:SetAttribute("RRB_Language","en")
require("../../artifacts/cinematicclient_factory")(panelWorld)
local cutscenePanel=playerGui.RigBridgeCinematics.CutscenePreview
check(cutscenePanel.Title.Text=="Cutscene preview" and cutscenePanel.Actions.Play.Text=="Play",
	"Generated English test panel did not initialize in the editor language")
check(cutscenePanel.PlayWithoutUI.Text=="Play without UI  ·  F1 to restore","Missing clean preview in English")
cutscenePanel.Language.Activated:Fire()
cutscenePanel.Placement.Activated:Fire()
check(cutscenePanel.Placement.Text=="Старт у игрока","Play Test did not switch placement")
cutscenePanel.Placement.Activated:Fire()
check(cutscenePanel.Placement.Text=="Старт у объекта","Play Test did not offer the anchor")
cutscenePanel.Placement.Activated:Fire()
check(cutscenePanel.Placement.Text=="Старт в исходной точке","Unexpected fourth placement")
check(cutscenePanel.Title.Text=="Просмотр катсцен" and cutscenePanel.Actions.Play.Text=="Пуск",
	"Test panel RU/EN switch did not update labels")
cutscenePanel.Actions.Play.Activated:Fire()
check(cutscenePanel.Status.Text=="Сначала импортируйте анимацию из Blender",
	"Test panel did not show its localized no-selection status")
local function testCleanPreview()
	local services=panelWorld.services
	local input={InputBegan=Host.signal(),MouseIconEnabled=true}
	services.UserInputService=input
	services.GuiService={TouchControlsEnabled=true}
	services.ProximityPromptService={Enabled=false}
	services.TextChatService=panelWorld.instance("TextChatService")
	local bubble=panelWorld.instance("BubbleChatConfiguration","BubbleChatConfiguration",services.TextChatService)
	bubble.Enabled=true
	panelWorld.Enum.CoreGuiType={All="All",GetEnumItems=function() return {"All","Chat","Unavailable","Backpack"} end}
	local core={Chat=true,Backpack=false,TopbarEnabled=true}
	services.StarterGui={
		GetCoreGuiEnabled=function(_,kind) assert(kind~="Unavailable"); return core[kind] end,
		SetCoreGuiEnabled=function(_,kind,v) core[kind]=v end,
		GetCore=function(_,key) return core[key] end,
		SetCore=function(_,key,v) core[key]=v end,
	}
	local function gui(item,enabled,parent)
		local signal=Host.signal()
		item.Enabled=enabled
		item.GetPropertyChangedSignal=function() return signal end
		if parent then item.Parent=parent end
		return item,signal
	end
	local panel=gui(playerGui.RigBridgeCinematics,true)
	local hud,changed=gui(panelWorld.instance("ScreenGui","HUD"),true,playerGui)
	local disabled=gui(panelWorld.instance("SurfaceGui","Off"),false,panelWorld.workspace)
	local char=panelWorld.instance("Humanoid","Host",panelWorld.workspace)
	local namesChanged=Host.signal()
	char.GetPropertyChangedSignal=function() return namesChanged end
	-- The map uses filtered lookup. PlayerGui simulates older clients with
	-- GetDescendants only. Neither lookup may run on every render step.
	local mapQueries=0
	function panelWorld.workspace:QueryDescendants(selector)
		mapQueries+=1
		local matches={}
		for _,item in self:GetDescendants() do
			if string.find(selector,item.ClassName,1,true) then table.insert(matches,item) end
		end
		return matches
	end
	local sent
	panelWorld.sendServer=function(...) sent={...} end
	local btn=cutscenePanel.PlayWithoutUI
	btn.Activated:Fire()
	check(string.find(btn.Text,"Пуск без интерфейса",1,true) and not sent and panel.Enabled,
		"Missing scene must leave the Russian panel accessible")
	local folder=panelWorld.instance("Folder","Cinematics",previewRoot)
	local result=panelWorld.instance("Folder","DemoResult",folder)
	local scene=panelWorld.instance("Model","Demo",panelWorld.workspace)
	scene:SetAttribute("RRB_CinematicScene",true)
	scene:SetAttribute("RRB_LastResult",result.Name)
	scene:SetAttribute("RRB_SceneId","demo-id")
	result:SetAttribute("RRB_SceneId","demo-id")
	panelWorld.instance("ModuleScript","SceneData",result).Module={name="Demo",duration=2,actors={},cameras={}}
	panelWorld.instance("ModuleScript","PlaybackAdapter",result).Module={}
	cutscenePanel.ChooseScene.Activated:Fire()
	for _,entry in cutscenePanel:GetDescendants() do
		if entry:IsA("TextButton") and entry.Text=="Demo" then entry.Activated:Fire() end
	end
	cutscenePanel.Actions.Play.Activated:Fire()
	check(sent and sent[1]=="play" and not sent[5],"Normal Play sent a clean request")
	btn.Activated:Fire()
	check(sent[1]=="play" and sent[2]=="demo-id" and sent[3] and sent[4]=="Original" and sent[5]==true and panel.Enabled,
		"Clean play must preserve camera and placement and wait for server acceptance")
	local event=previewRoot.PlayCinematic.OnClientEvent
	local render=services.RunService.RenderStepped
	local function start(token,owner,clean)
		event:Fire("start",result,Host.CFrame.new(),panelWorld.time+0.1,token,false,
			{Private=true,Visual=false,Owner=owner,StudioClean=clean})
		render:Fire()
		check(panel.Enabled,"Interface hidden before the first frame")
		panelWorld.time+=0.2
		render:Fire()
	end
	local function restored()
		check(panel.Enabled and hud.Enabled and not disabled.Enabled and char.DisplayDistanceType=="VIEWER"
			and input.MouseIconEnabled and services.GuiService.TouchControlsEnabled and not services.ProximityPromptService.Enabled
			and core.Chat and not core.Backpack and core.TopbarEnabled and bubble.Enabled
			and not previewPlayer:GetAttribute("RRB_StudioCleanView"),"Did not restore the exact prior GUI state")
	end
	event:Fire("error","denied")
	restored()
	start("normal",previewPlayer,false)
	restored()
	event:Fire("stop","normal")
	start("clean",previewPlayer,true)
	render:Fire()
	check(mapQueries==1,"Clean preview rescanned the map while playing")
	check(not panel.Enabled and not hud.Enabled and not core.Chat and not core.TopbarEnabled and not bubble.Enabled
		and not input.MouseIconEnabled and not services.GuiService.TouchControlsEnabled and char.DisplayDistanceType=="NONE"
		and previewPlayer:GetAttribute("RRB_StudioCleanView"),"Clean preview missed UI")
	local late=gui(panelWorld.instance("BillboardGui","Late"),true,panelWorld.workspace)
	hud.Enabled=true; changed:Fire()
	event:Fire("stop","normal")
	input.InputBegan:Fire({KeyCode="F2"})
	check(not hud.Enabled and not late.Enabled and not panel.Enabled,"Late HUD or stale stop leaked into clean view")
	input.InputBegan:Fire({KeyCode="F1"},true)
	render:Fire()
	restored()
	check(late.Enabled and previewPlayer:GetAttribute("RRB_PlaybackStartedToken")=="clean" and sent[1]=="started",
		"F1 must return controls without cancelling playback")
	event:Fire("stop","clean")
	start("other",panelWorld.instance("Player","Observer"),true)
	restored()
	event:Fire("stop","other")
	local shared=playbackModule.Module.NewVisibilityMask()
	local tag=gui(panelWorld.instance("BillboardGui","Shared"),true,panelWorld.workspace)
	shared.Hide(tag)
	start("overlay",previewPlayer,true)
	shared.Restore()
	check(not tag.Enabled,"A second scene finishing brought nameplates back during the clean shot")
	event:Fire("stop","overlay")
	check(tag.Enabled,"An overlapping shot left a nameplate disabled")
	shared=playbackModule.Module.NewVisibilityMask()
	start("overlay2",previewPlayer,true)
	shared.Hide(tag)
	event:Fire("stop","overlay2")
	check(not tag.Enabled,"Ending clean view unmasked another running scene")
	shared.Restore()
	check(tag.Enabled,"Nameplate must return after the last scene ends")
	-- Local effects can draw camera-facing sprites as 3D GUI under the
	-- active camera. Test the real marker path including F5 clean recording.
	do
		services.RunService.client=true
		panelWorld.instance("ModuleScript","CinematicTimeline",previewRoot).Module=Timeline
		panelWorld.instance("ModuleScript","CinematicSelection",previewRoot).Module=Selection
		panelWorld.instance("Folder","_PrivateSceneTemplates",result):SetAttribute("RRB_PrivateDescendantCount",0)
		local data=result.SceneData.Module
		local cue={name="Play",channel="VISUAL",id=1,frame=0}
		data.events,data.fps,data.frame_start,data.animated_props={cue},30,0,{}
		result.PlaybackAdapter.Module.Sample=function() return {} end
		local camera=panelWorld.instance("Camera","Camera",panelWorld.workspace)
		panelWorld.workspace.CurrentCamera=camera
		local fx=panelWorld.instance("Model","Impact",panelWorld.workspace)
		local play=panelWorld.instance("BindableEvent","Play",fx)
		local links=panelWorld.instance("Folder","Bindings",result)
		local bind=panelWorld.instance("ObjectValue",Selection.CueKey(cue),links)
		bind.Value=play
		bind:SetAttribute("RRB_Generated",true)
		bind:SetAttribute("RRB_LocalCue",cue.channel)
		bind:SetAttribute("RRB_CueName",cue.name)
		local initial=gui(panelWorld.instance("SurfaceGui","Sky"),true,camera)
		local count,sprite,projection=0
		function play:Fire()
			count+=1
			local folder=panelWorld.instance("Folder","Local effect",camera)
			local carrier=panelWorld.instance("Part","Origin",folder)
			local mount=panelWorld.instance("Attachment","Mount",carrier)
			local card=panelWorld.instance("BillboardGui","Cloud")
			card.Adornee=mount
			local changed
			sprite,changed=gui(card,false,mount)
			sprite.Enabled=true
			changed:Fire()
			local flash=panelWorld.instance("SurfaceGui","Flash")
			flash.Adornee=carrier
			projection=gui(flash,true,playerGui)
		end
		for index,clean in {false,true} do
			local token="cue"..index
			event:Fire("start",result,Host.CFrame.new(),panelWorld.time,token,false,
				{Private=true,Visual=true,Sources={Actors={},Props={},Mask={scene}},Owner=previewPlayer,StudioClean=clean})
			render:Fire()
			render:Fire()
			check(count==index and hud.Enabled~=clean,"F5 failed to deliver the event or hide the HUD")
			check(initial.Enabled and sprite.Enabled and projection.Enabled,"F5 hid the graphics of a camera-local event")
			sprite.Enabled=false
			event:Fire("stop",token)
			check(not sprite.Enabled,"Restoring the HUD incorrectly changed an effect")
			restored()
		end
		data.events=nil
	end
	services.StarterGui.GetCore=function() error("TopbarEnabled has not registered yet") end
	for _,reason in {"Completed","Replaced","Failed","Respawn","Unload"} do
		start(reason,previewPlayer,true)
		check(not panel.Enabled and not core.Chat and core.TopbarEnabled,"Unavailable TopbarEnabled blocked other controls")
		if reason=="Respawn" then previewPlayer.CharacterRemoving:Fire({}) end
		if reason=="Unload" then panelWorld.script.Destroying:Fire() end
		if reason=="Respawn" or reason=="Unload" then restored() end
		event:Fire("stop",reason,true,reason)
		restored()
	end
	for _,signal in {input.InputBegan,playerGui.DescendantAdded,panelWorld.workspace.DescendantAdded,changed,namesChanged} do
		for _,connection in signal.listeners do check(not connection.connected,"Clean view leaked a connection") end
	end
end
testCleanPreview()
print("RRB_CINEMATIC_PLAYBACK_OK: "..checks.." checks; Blender poses/root/start/props/camera/FOV, private clones, concurrent viewers, stop/end/failure/retry")
