-- Several independent rigs with an invisible carrier, a shared skeleton
-- and three separate MeshParts. The host does not simulate Roblox physics:
-- check the exact assembly, joint inputs and effective bone frames.
local Host = require("./cinematic_host")
local Validation = require("../../roblox_plugin/CinematicValidation")
local Timeline = require("../../roblox_plugin/CinematicTimeline")
local world = Host.New()
local cf, instance = world.CFrame, world.instance
local folder = instance("Folder", "Bridge")
world.script = instance("ModuleScript", "Playback", folder)
instance("ModuleScript", "CinematicValidation", folder).Module = Validation
instance("ModuleScript", "CinematicTimeline", folder).Module = Timeline
local runtime = require("../../artifacts/cinematicruntime_factory")(world)
local playback = require("../../artifacts/cinematicplayback_factory")(world)
local previewFactory = require("../../artifacts/cinematicpreview_factory")(world)
local function cells(frame) return {frame:GetComponents()} end
local function close(a, b)
	for k=1,12 do assert(math.abs(a[k]-b[k]) < 1e-5, "Shared skin transform mismatch") end
end
local data = {kind="cinematic_animation", protocol_version=1, scene_version=2,
	coordinate_space="SCENE_LOCAL", correlation_id="test", scene_id="shared", name="Shared",
	fps=30, frame_start=0, frame_end=300, duration=10, origin={id="origin",cframe=cells(cf.identity)},
	export_camera=false, actors={}, cameras={}, animated_props={}}
local bindings = {Actors={},Props={}}
local anchor = cf.new(3,1,2)*cf.Angles(0,.5,0)
local bind = cf.new(1,2,3)*cf.Angles(-math.pi/2,0,math.pi)
local spineRest = cf.new(0,8,0)
for i=1,4 do
	local id = "actor"..i
	local model=instance("Model",id,world.workspace)
	local root=instance("Part","Pivot",model)
	model.PrimaryPart=root
	root.Transparency=1
	local ground=instance("Bone","Ground",root)
	local spine=instance("Bone","Spine",ground)
	ground.CFrame,ground.Transform=bind,cf.identity
	spine.CFrame,spine.Transform=spineRest,cf.identity
	local parts={{id="root",name="Pivot"},{id="ground",name="Ground",parent_id="root"},
		{id="spine",name="Spine",parent_id="ground"}}
	for j,name in {"Body","Face","Hair"} do
		local part=instance("MeshPart",name,model)
		local motor=instance("Motor6D","Join",part)
		part.CFrame,part.Anchored=cf.new(0,10*j,0),true
		motor.Part0,motor.Part1,motor.C0,motor.C1=root,part,part.CFrame,cf.identity
		table.insert(parts,{id=name,name=name,parent_id="root"})
	end
	local initial=cells(cf.new(i*30,0,0))
	local function key(t,shift)
		return {time=t,frame=30*t,poses={
			{part_id="ground",transform=cells(cf.new(-4,-520,42-shift)*cf.Angles(0,i*.07,0))},
			{part_id="spine",transform=cells(cf.Angles(0,0,shift*.004))},
		}}
	end
	table.insert(data.actors,{name=id,id=id,role="ACTOR",part_bindings=parts,
		root_motion={root_part_id="root",keyframes={{time=0,frame=0,cframe=initial},{time=10,frame=300,cframe=initial}}},
		animation={protocol_version=1,kind="animation",rig_id=id,root_part_id="root",fps=30,
			keyframes={key(0,0),key(4,0),key(8,137),key(10,137)}}})
	bindings.Actors[id]=model
end
local function verify(container, time)
	for _, actor in data.actors do
		local copy=container:FindFirstChild(actor.id)
		local carrier=copy.Pivot
		local poses=runtime.SamplePoses(actor.animation,time)
		local frame=anchor*runtime.Sample(data,time).actors[actor.id].cframe
		local ground=carrier.Ground
		close(carrier.CFrame*ground.CFrame*ground.Transform,frame*bind*poses.ground)
		close(ground.Spine.Transform,poses.spine)
		close(ground.Transform,cf.identity)
		assert(carrier.Anchored)
		for _,name in {"Body","Face","Hair"} do
			local section=copy:FindFirstChild(name)
			assert(not section.Anchored and section.Join.Enabled and section.Join.Part0==carrier)
			assert(section.Join.Part1==section)
			local source=bindings.Actors[actor.id]:FindFirstChild(name)
			assert(source.Anchored and source.Join.Enabled)
			close(section.Join.C0,source.Join.C0)
		end
		close(bindings.Actors[actor.id].Pivot.CFrame,cf.identity)
	end
end
local preview=previewFactory({runtime=runtime,timeline=Timeline,validation=Validation,
	newMask=playback.NewVisibilityMask,bindRig=playback.BindRig}).New(data,anchor,bindings,error)
for _,time in {0,6,9,4} do
	preview.Seek(time)
	verify(world.workspace.RRB_CinematicPreview,time)
end
preview.Destroy()
assert(not world.workspace:FindFirstChild("RRB_CinematicPreview"))
world.services.RunService.client=true
local client=playback.NewPrivate(data,anchor,bindings,runtime)
for _,time in {8,6,2} do client.Apply(time); verify(client.Folder,time) end
client.Restore()
assert(not client.Folder.Parent and bindings.Actors.actor1.Body.LocalTransparencyModifier==0)
-- Mixed rigid and skinned sections must not lift the entire carrier.
local mixed=bindings.Actors.actor1:Clone()
mixed.Hair:SetAttribute("RRB_UseSkin",false)
local rig=playback.BindRig(mixed,data.actors[1])
rig:PrepareVisual()
assert(not rig.carrierBone and mixed.Hair.Anchored)
rig:Apply(anchor,{ground=bind,Body=spineRest})
close(mixed.Pivot.CFrame,anchor)
close(mixed.Pivot.Ground.Transform,bind)
close(mixed.Body.Join.C0,cf.new(0,10,0)*spineRest)
print("RRB_SHARED_SKIN_OK: four actors, large offsets, child poses, mixed sections, seek and cleanup")
