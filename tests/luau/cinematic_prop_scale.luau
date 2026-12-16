-- Actual Blender scaled-testProp centers through production playback.
local Host=require("./cinematic_host")
local Validation=require("../../roblox_plugin/CinematicValidation")
local Timeline=require("../../roblox_plugin/CinematicTimeline")
local cases=require("../../artifacts/cinematic_prop_scale_roundtrip")
local checks=0
local function check(ok,message) assert(ok,message); checks+=1 end
local function close(a,b)
	for i=1,12 do check(math.abs(a[i]-b[i])<3e-5,"Scaled testProp center / rotation changed at playback") end
end
for _,case in cases do
	local data=case.bundle
	Validation.Animation(data)
	local host=Host.New()
	local CF=host.CFrame
	local modules=host.instance("Folder","Modules",host.workspace)
	host.script=host.instance("ModuleScript","Test",modules)
	for name,value in {CinematicValidation=Validation,CinematicTimeline=Timeline} do
		host.instance("ModuleScript",name,modules).Module=value
	end
	local runtime=require("../../artifacts/cinematicruntime_factory")(host)
	local playback=require("../../artifacts/cinematicplayback_factory")(host)
	local actor=data.actors[1]
	local model=host.instance("Model","TestProp",host.workspace)
	local parts,originals,sizes={},{},{}
	for _,binding in actor.part_bindings do
		local part=host.instance("Part",binding.name,model)
		part.CFrame=CF.new(100,5,-90)
		part.Size=binding.size
		parts[binding.id],originals[binding.id],sizes[binding.id]=part,part.CFrame,part.Size
	end
	for _,binding in actor.part_bindings do
		if binding.parent_id then
			local motor=host.instance("Motor6D",binding.name.."Joint",model)
			motor.Part0,motor.Part1=parts[binding.parent_id],parts[binding.id]
			motor.C0,motor.C1=CF.new(table.unpack(binding.joint_c0)),CF.new(table.unpack(binding.joint_c1))
		end
	end
	for _,anchor in {CF.identity,CF.new(8300,25,-4200)*CF.Angles(.23,.61,-.14)} do
		local session=playback.New(data,anchor,{Actors={[actor.id]=model},Props={}},runtime)
		session.Begin()
		for index=#case.expected,1,-1 do
			local expected=case.expected[index]
			session.Apply(expected.time)
			for id,frame in expected.parts do
				close(parts[id].CFrame,anchor*CF.new(table.unpack(frame)))
				check(parts[id].Size==sizes[id],"Rigid prop size changed")
			end
		end
		session.Restore()
		for id,part in parts do close(part.CFrame,originals[id]) end
	end
end
print("RRB_LUAU_PROP_SCALE_OK: "..checks.." checks; actual Blender TestProp/JointB scale/shear, rigid centers/hinge/FK, original sizes, far rotated anchor, scrub and restore")
