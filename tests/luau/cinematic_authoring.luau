-- New authoring bundles on the unchanged production Studio runtime.
local Host=require("./cinematic_host")
local Validation=require("../../roblox_plugin/CinematicValidation")
local Timeline=require("../../roblox_plugin/CinematicTimeline")
local cases=require("../../artifacts/cinematic_authoring_roundtrip")
local checks=0
local function check(ok,message) assert(ok,message); checks+=1 end
local function close(a,b,message)
	for i=1,12 do check(math.abs(a[i]-b[i])<4e-5,message or "Authoring round-trip drift") end
end
for _,case in cases do
	for _,mode in {"raw","placed"} do
		local data=case[mode]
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
		local bindings={Actors={},Props={}}
		local partsByActor,originals={},{}
		for _,actor in data.actors do
			local model=host.instance("Model",actor.name,host.workspace)
			local parts={}
			for _,binding in actor.part_bindings do
				local part=host.instance("Part",binding.name,model)
				part.CFrame=CF.new(100,5,-90)
				parts[binding.id]=part
				originals[part]=part.CFrame
			end
			for _,binding in actor.part_bindings do
				if binding.parent_id then
					local motor=host.instance("Motor6D",binding.name.."Joint",model)
					motor.Part0,motor.Part1=parts[binding.parent_id],parts[binding.id]
					motor.C0,motor.C1=CF.new(table.unpack(binding.joint_c0)),CF.new(table.unpack(binding.joint_c1))
				end
			end
			if actor.role=="PLAYER_PLACEHOLDER" then host.instance("Humanoid","Humanoid",model) end
			bindings.Actors[actor.id]=model
			partsByActor[actor.id]=parts
		end
		for _,prop in data.animated_props do
			local part=host.instance("Part",prop.name,host.workspace)
			originals[part]=part.CFrame
			bindings.Props[prop.id]=part
		end
		local camera=host.instance("Camera","Preview",host.workspace)
		local player=case.raw.actors[1]
		local delta=CF.new(table.unpack(data.player_start.cframe))*CF.new(table.unpack(player.root_motion.keyframes[1].cframe)):Inverse()
		local anchor=CF.new(8300,25,-4200)*CF.Angles(.17,-.6,.23)
		local session=playback.New(data,anchor,bindings,runtime)
		session.Begin()
		close(runtime.PlayerDelta(data,player.id),CF.identity,"Player start applied twice")
		for _,key in case.raw.cameras[1].keyframes do
			local time=key.time
			session.Apply(time)
			local raw,sample=runtime.Sample(case.raw,time),runtime.Sample(data,time)
			for _,actor in data.actors do
				local parts=partsByActor[actor.id]
				close(parts[actor.root_motion.root_part_id].CFrame,anchor*delta*raw.actors[actor.id].cframe,"Player/held skeleton root uses another time")
				local poses=runtime.SamplePoses(actor.animation,time)
				for _,binding in actor.part_bindings do
					if binding.parent_id then
						close(parts[binding.id].CFrame,parts[binding.parent_id].CFrame*CF.new(table.unpack(binding.joint_c0))*poses[binding.id]
							*CF.new(table.unpack(binding.joint_c1)):Inverse(),"Skeletal prop/character FK mismatch")
					end
				end
			end
			for id,part in bindings.Props do
				close(part.CFrame,anchor*delta*raw.animated_props[id].cframe,"Pick/release prop didn't follow placement")
			end
			runtime.Apply(data,sample,anchor,{Camera=camera})
			local eye=raw.cameras[case.raw.cameras[1].id]
			close(camera.CFrame,anchor*(if eye.player_actor_id then delta else CF.identity)*eye.cframe,"Camera mode/root placement drift")
			check(math.abs(camera.FieldOfView-eye.field_of_view)<1e-6,"Camera FOV/master clock drift")
		end
		session.Restore()
		for part,original in originals do close(part.CFrame,original,"Authoring cleanup left a moved part") end
	end
end
print("RRB_LUAU_AUTHORING_OK: "..checks.." checks; actual Blender mouse-look/mode keys, editable rigid/skeletal attachments, hand-offs/release, camera/FOV/master time, far rotated anchor and restore")
