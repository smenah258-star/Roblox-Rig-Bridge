-- Corrective-X90 Blender export on canonical R6 joints, not exported test joints.
local Host=require("./cinematic_host")
local Validation=require("../../roblox_plugin/CinematicValidation")
local Timeline=require("../../roblox_plugin/CinematicTimeline")
local data=require("../../artifacts/cinematic_alignment_roundtrip")
local world=Host.New()
local CF=world.CFrame
local checks=0
local function check(ok,message) assert(ok,message); checks+=1 end
local function close(a,b,message)
	for index=1,12 do check(math.abs(a[index]-b[index])<3e-6,(message or "CFrame mismatch").." component "..index..": "..a[index].." vs "..b[index]) end
end
local root=world.instance("Folder","Playback",world.services.ReplicatedStorage)
world.script=world.instance("ModuleScript","Test",root)
for name,value in {CinematicValidation=Validation,CinematicTimeline=Timeline} do
	local module=world.instance("ModuleScript",name,root); module.Module=value
end
local runtime=require("../../artifacts/cinematicruntime_factory")(world)
local playback=require("../../artifacts/cinematicplayback_factory")(world)
Validation.Animation(data)
local actor=data.actors[1]
local model=world.instance("Model","ActualR6",world.workspace)
local parts={}
for _, binding in actor.part_bindings do
	parts[binding.name]=world.instance("Part",binding.name,model)
	parts[binding.name].CFrame=CF.new(100,6,-20)
end
-- The game's R6 bases are fixed independently of the Blender export.
local rootBasis={-1,0,0,0,0,1,0,1,0}
local leftBasis={0,0,-1,0,1,0,1,0,0}
local rightBasis={0,0,1,0,1,0,-1,0,0}
local function joint(name,a,b,x0,y0,z0,x1,y1,z1,basis)
	local object=world.instance("Motor6D",name,parts[a])
	object.Part0,object.Part1=parts[a],parts[b]
	object.C0=CF.new(x0,y0,z0,table.unpack(basis))
	object.C1=CF.new(x1,y1,z1,table.unpack(basis))
end
joint("RootJoint","HumanoidRootPart","Torso",0,0,0,0,0,0,rootBasis)
joint("Neck","Torso","Head",0,1,0,0,-.5,0,rootBasis)
joint("Left Shoulder","Torso","Left Arm",-1,.5,0,.5,.5,0,leftBasis)
joint("Right Shoulder","Torso","Right Arm",1,.5,0,-.5,.5,0,rightBasis)
joint("Left Hip","Torso","Left Leg",-1,-1,0,-.5,1,0,leftBasis)
joint("Right Hip","Torso","Right Leg",1,-1,0,.5,1,0,rightBasis)
local prop=world.instance("Part","TestProp",world.workspace)
local camera=world.instance("Camera","Cinematic",world.workspace)
local bindings={Actors={[actor.id]=model},Props={[data.animated_props[1].id]=prop}}
local anchors={CF.identity,CF.new(8300,25,-4200)*CF.Angles(.23,.61,-.14)}
local function exercise(bundle,anchor)
	local playerDelta=runtime.PlayerDelta(bundle,actor.id)
	local session=playback.New(bundle,anchor,bindings,runtime)
	session.Begin()
	for _, frame in {36,0,24,11,32,12,31,8,20,35} do
		local time=frame/bundle.fps
		session.Apply(time)
		local samples=runtime.Sample(bundle,time)
		runtime.Apply(bundle,samples,anchor,{Camera=camera})
		local rootLocal=(anchor*playerDelta):Inverse()*parts.HumanoidRootPart.CFrame
		check(math.abs(rootLocal[5])<3e-6 and math.abs(rootLocal[8]-1)<3e-6 and math.abs(rootLocal[11])<3e-6,"Upright Blender body became sideways on actual R6 joints")
		local key=bundle.cameras[1].keyframes[frame+1]
		if frame<12 or frame>=32 then
			close(camera.CFrame,parts.Head.CFrame*CF.new(0,.15,-.55),"First-person eye diverged from the runtime Head center")
		elseif frame>=24 then
			close(camera.CFrame,parts.HumanoidRootPart.CFrame*CF.new(0,1.5,3),"Follow eye diverged from the runtime HRP")
		else
			close(camera.CFrame,anchor*CF.new(table.unpack(key.cframe)),"Free flight inherited the player's placement correction")
		end
		check(math.abs(camera.FieldOfView-key.field_of_view)<1e-6,"FOV uses another master time")
	end
	session.Restore()
	close(parts.HumanoidRootPart.CFrame,CF.new(100,6,-20),"Playback leaked the root pose")
end
for _, anchor in anchors do exercise(data,anchor) end
local function clone(value)
	if type(value)~="table" then return value end
	local result={}; for key,item in value do result[key]=clone(item) end; return result
end
local moved=clone(data)
moved.player_start.cframe={(CF.new(4,5,-8)*CF.Angles(.1,.7,-.2)):GetComponents()}
for _, anchor in anchors do exercise(moved,anchor) end
print("RRB_LUAU_ALIGNMENT_OK: "..checks.." checks; actual R6 bases, upright body, FP/FOLLOW eye + FOV, FREE flight, far rotated anchor, player-start delta and scrub/restore")
