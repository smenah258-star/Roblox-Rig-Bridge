-- Real Blender external-control export, on actual R6 bases at sparse timestamps.
local Host=require("./cinematic_host")
local Validation=require("../../roblox_plugin/CinematicValidation")
local Timeline=require("../../roblox_plugin/CinematicTimeline")
local data=require("../../artifacts/cinematic_camera_roundtrip")
local world=Host.New()
local CF=world.CFrame
local checks=0
local function check(ok,message) assert(ok,message); checks+=1 end
local function close(a,b,message)
	for i=1,12 do check(math.abs(a[i]-b[i])<.015,(message or "CFrame mismatch").." component "..i..": "..a[i].." vs "..b[i]) end
end
local root=world.instance("Folder","Playback",world.services.ReplicatedStorage)
world.script=world.instance("ModuleScript","Test",root)
do
	local now = 0
	local encode, player = require("../../artifacts/standalone_camera_factory")(world, function() return now end)
	local cam = world.instance("Camera","OneRig",world.workspace)
	world.workspace.CurrentCamera = cam
	local function key(frame, x, fov, cut)
		return {time=frame/30, cframe={x,0,0,1,0,0,0,1,0,0,0,1}, field_of_view=fov, cut=cut}
	end
	local clip={kind="camera_animation", mode="WORLD", name="Cut", keyframes={
		key(0,0,50),key(1,20,70,true),key(2,30,80),key(3,-20,40,true)}}
	local _, count = encode(clip):gsub("cut = true", "")
	check(count==2, "Standalone serialization lost cut flags")
	player.Play(clip,nil,{HoldLastFrame=true})
	local function tick(frame, x, fov)
		now=frame/30
		world.services.RunService.RenderStepped:Fire()
		check(math.abs(cam.CFrame[1]-x)<1e-6 and math.abs(cam.FieldOfView-fov)<1e-6, "Unexpected standalone frame "..frame)
	end
	tick(.5,0,50)
	tick(1,20,70)
	tick(1.5,25,75)
	tick(2.999,30,80)
	tick(3,-20,40)
	player.Stop()
	world.workspace.CurrentCamera=nil
end
for name,value in {CinematicValidation=Validation,CinematicTimeline=Timeline} do
	world.instance("ModuleScript",name,root).Module=value
end
local runtime=require("../../artifacts/cinematicruntime_factory")(world)
local playback=require("../../artifacts/cinematicplayback_factory")(world)
Validation.Animation(data)
local actor=data.actors[1]
local model=world.instance("Model","ActualR6",world.workspace)
local parts={}
for _,binding in actor.part_bindings do
	parts[binding.name]=world.instance("Part",binding.name,model)
	parts[binding.name].CFrame=CF.new(100,6,-20)
end
local rootBasis={-1,0,0,0,0,1,0,1,0}
local leftBasis={0,0,-1,0,1,0,1,0,0}
local rightBasis={0,0,1,0,1,0,-1,0,0}
local function joint(name,a,b,c0,c1,basis)
	local motor=world.instance("Motor6D",name,parts[a])
	motor.Part0,motor.Part1=parts[a],parts[b]
	motor.C0=CF.new(c0[1],c0[2],c0[3],table.unpack(basis))
	motor.C1=CF.new(c1[1],c1[2],c1[3],table.unpack(basis))
end
joint("RootJoint","HumanoidRootPart","Torso",{0,0,0},{0,0,0},rootBasis)
joint("Neck","Torso","Head",{0,1,0},{0,-.5,0},rootBasis)
joint("Left Shoulder","Torso","Left Arm",{-1,.5,0},{.5,.5,0},leftBasis)
joint("Right Shoulder","Torso","Right Arm",{1,.5,0},{-.5,.5,0},rightBasis)
joint("Left Hip","Torso","Left Leg",{-1,-1,0},{-.5,1,0},leftBasis)
joint("Right Hip","Torso","Right Leg",{1,-1,0},{.5,1,0},rightBasis)
local prop=world.instance("Part","TestProp",world.workspace)
local camera=world.instance("Camera","Preview",world.workspace)
local view
for _,entry in data.cameras do if entry.name=="CameraAuthoring" then view=entry end end
assert(view,"Missing Blender authoring camera")
local bindings={Actors={[actor.id]=model},Props={[data.animated_props[1].id]=prop}}
for _,anchor in {CF.identity,CF.new(8300,25,-4200)*CF.Angles(.23,.61,-.14)} do
	local session=playback.New(data,anchor,bindings,runtime)
	session.Begin()
	for _,frame in {48,0,28,11,36,12,7,35,42,27,14} do
		local time=frame/data.fps
		session.Apply(time)
		local samples=runtime.Sample(data,time)
		runtime.Apply(data,samples,anchor,{Camera=camera,CameraId=view.id})
		local key
		for _,sample in view.keyframes do if sample.frame==frame then key=sample end end
		assert(key,"Missing sparse camera sample "..frame)
		if frame<12 or frame>=36 then
			close(camera.CFrame,parts.Head.CFrame*CF.new(0,.15,-.55),"Camera ignored external torso/head displacement at "..frame)
		elseif frame>=28 then
			close(camera.CFrame,parts.HumanoidRootPart.CFrame*CF.new(0,1.5,3),"Follow camera used another root clock")
		else
			close(camera.CFrame,anchor*CF.new(table.unpack(key.cframe)),"FREE snapped pose did not survive export")
		end
		check(math.abs(camera.FieldOfView-key.field_of_view)<1e-6,"FOV uses another master time")
	end
	session.Restore()
	close(parts.HumanoidRootPart.CFrame,CF.new(100,6,-20),"Preview cleanup leaked player pose")
end
print("RRB_LUAU_CAMERA_OK: "..checks.." checks; external control translation, sparse cuts, pose/FOV keys, actual R6, far rotated anchor and cleanup")
