-- Real Blender output: a moved player's own part cannot become a second anchor.
local Host=require("./cinematic_host")
local Validation=require("../../roblox_plugin/CinematicValidation")
local Timeline=require("../../roblox_plugin/CinematicTimeline")
local cases=require("../../artifacts/player_placement_roundtrip")
local checks=0
local function check(ok,message) assert(ok,message); checks+=1 end
local function close(a,b)
	for index=1,12 do check(math.abs(a[index]-b[index])<3e-5,"Player placement / camera drift") end
end
for _, case in cases do
	for _, mode in {"own_part","anchored"} do
		local data=case[mode]
		Validation.Animation(data)
		local world=Host.New()
		local CF=world.CFrame
		local modules=world.instance("Folder","Modules",world.workspace)
		world.script=world.instance("ModuleScript","Test",modules)
		for name,value in {CinematicValidation=Validation,CinematicTimeline=Timeline} do
			local module=world.instance("ModuleScript",name,modules); module.Module=value
		end
		local runtime=require("../../artifacts/cinematicruntime_factory")(world)
		local playback=require("../../artifacts/cinematicplayback_factory")(world)
		local actor=data.actors[1]
		local raw=case.raw.actors[1]
		local model=world.instance("Model","Character",world.workspace)
		local parts,byId={},{}
		for _, binding in actor.part_bindings do
			local part=world.instance("Part",binding.name,model)
			parts[part]=part.CFrame; byId[binding.id]=part
		end
		for _, binding in actor.part_bindings do
			if binding.parent_id then
				local joint=world.instance("Motor6D",binding.name.."Joint",model)
				joint.Part0,joint.Part1=byId[binding.parent_id],byId[binding.id]
				joint.C0,joint.C1=CF.new(table.unpack(binding.joint_c0)),CF.new(table.unpack(binding.joint_c1))
			end
		end
		world.instance("Humanoid","Humanoid",model)
		local props={}
		for _, prop in data.animated_props do props[prop.id]=world.instance("Part",prop.name,world.workspace) end
		local camera=world.instance("Camera","Camera",world.workspace)
		local anchor=CF.new(8300,25,-4200)*CF.Angles(.3,-.7,.2)
		local first=CF.new(table.unpack(raw.root_motion.keyframes[1].cframe))
		local start=CF.new(table.unpack(data.player_start.cframe))
		local delta=start*first:Inverse()
		close(runtime.PlayerDelta(data,actor.id),CF.identity)
		local session=playback.New(data,anchor,{Actors={[actor.id]=model},Props=props},runtime)
		session.Begin()
		for _, time in {0,.1,.3,.5,.7,1} do
			session.Apply(time)
			local source=runtime.Sample(case.raw,time)
			close(byId[actor.animation.root_part_id].CFrame,anchor*delta*source.actors[raw.id].cframe)
			local poses=runtime.SamplePoses(raw.animation,time)
			for _, binding in actor.part_bindings do
				if binding.parent_id then
					close(byId[binding.id].CFrame,byId[binding.parent_id].CFrame*CF.new(table.unpack(binding.joint_c0))
						*poses[binding.id]*CF.new(table.unpack(binding.joint_c1)):Inverse())
				end
			end
			local samples=runtime.Sample(data,time)
			runtime.Apply(data,samples,anchor,{Camera=camera})
			local eye=source.cameras[case.raw.cameras[1].id]
			close(camera.CFrame,anchor*(if eye.player_actor_id then delta else CF.identity)*eye.cframe)
			check(math.abs(camera.FieldOfView-eye.field_of_view)<1e-6,"FOV changed during placement")
			for id,part in props do close(part.CFrame,anchor*source.animated_props[id].cframe) end
		end
		session.Restore()
		for part,cf in parts do close(part.CFrame,cf); check(not part.Anchored,"Placement cleanup left a frozen part") end
	end
end
print("RRB_LUAU_PLAYER_PLACEMENT_OK: "..checks.." checks; native/foreign Blender output, own part and external anchor, no double placement, root/poses/FP/FREE/FOLLOW/FOV, far rotated room and cleanup")
