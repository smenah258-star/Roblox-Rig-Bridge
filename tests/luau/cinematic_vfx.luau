-- Consume an isolated VFX-only take exported by tools/blender_vfx_test.py.
local Host=require("./cinematic_host")
local validation=require("../../roblox_plugin/CinematicValidation")
local timeline=require("../../roblox_plugin/CinematicTimeline")
local data=validation.Normalize(require("../../artifacts/cinematic_vfx_roundtrip"))
local world=Host.New()
local make,run,CF=world.instance,world.services.RunService,world.CFrame
local root=make("Folder","Scene",world.services.ReplicatedStorage)
world.script=make("ModuleScript","Runtime",root)
make("ModuleScript","CinematicValidation",root).Module=validation
make("ModuleScript","CinematicTimeline",root).Module=timeline
local runtime=require("../../artifacts/cinematicruntime_factory")(world)
local playback=require("../../artifacts/cinematicplayback_factory")(world)
local preview=require("../../artifacts/cinematicpreview_factory")(world)({
	runtime=runtime,timeline=timeline,validation=validation,newMask=playback.NewVisibilityMask,
	cloneSources=playback.CloneSources,stageEffects=playback.StageEffects})
local source=make("Part","Host",world.workspace)
local a=make("Attachment","A",source)
local b=make("Attachment","B",make("Part","Other",world.workspace))
a.WorldCFrame,b.WorldCFrame=CF.new(1,3,4),CF.new(4,2,5)
local function effect(kind,id,parent)
	local obj=make(kind,id,parent)
	obj:SetAttribute("RRB_VFXId",id)
	obj.Enabled=true
	obj.Transparency=world.NumberSequence.new(.2)
	obj.Texture="Studio authored"
	obj.Clear=function(self) self.cleared=(self.cleared or 0)+1 end
	return obj
end
local dust=effect("ParticleEmitter","Dust",a)
dust.Rate,dust.total=43,0
dust.TimeScale=.8
dust.Emit=function(self,count)
	assert(self:IsDescendantOf(world.workspace),"Burst emitted before the copy entered Workspace")
	self.total+=count
end
local unrelated=effect("ParticleEmitter","Fire",a)
local laser=effect("Beam","Laser",source)
laser.Width0,laser.Width1,laser.Attachment0,laser.Attachment1=8,9,a,b
laser.TextureSpeed=2
local trail=effect("Trail","Streak",b)
trail.Lifetime,trail.Attachment0,trail.Attachment1=2,b,a
local sources={Actors={},Props={},Media={trail},Environment={source}}
local view=preview.New(data,CF.identity,sources,error)
view.Play()
local folder=assert(world.workspace.RRB_CinematicPreview)
local smoke=assert(folder:FindFirstChild("Dust",true))
local ray=assert(folder:FindFirstChild("Laser",true))
local streak=assert(folder:FindFirstChild("Streak",true))
assert(not folder:FindFirstChild("Fire",true) and unrelated.Enabled)
assert(not smoke.Enabled and smoke.Rate==7 and smoke.total==10 and smoke.Texture==dust.Texture)
assert(not dust.Enabled and not laser.Enabled and not trail.Enabled and dust.total==0)
assert(ray.Attachment0==smoke.Parent and ray.Attachment1==streak.Attachment0)
assert(ray.Attachment1~=b and ray.Attachment0~=a and ray.Width1==2)
assert(ray.Attachment1:IsDescendantOf(folder) and streak.Attachment1==ray.Attachment0)
run.Heartbeat:Fire(2/30)
assert(smoke.Enabled and streak.Enabled and ray.Width0>1)
run.Heartbeat:Fire(7/30)
assert(not smoke.Enabled and smoke.total==32 and streak.Lifetime>.5)
view.Pause()
assert(smoke.TimeScale==0 and ray.TextureSpeed==0 and laser.TextureSpeed==2 and dust.TimeScale==.8)
view.SetCamera(false)
view.Play()
assert(smoke.TimeScale==.8 and ray.TextureSpeed==2)
assert(smoke.total==32)
view.Seek(1/30)
view.Seek(10/30)
assert(smoke.total==32 and smoke.cleared>=2 and streak.cleared>=2)
view.Seek(7/30)
view.Seek(7/30)
view.Seek(7.1/30)
view.Seek(7/30)
assert(smoke.total==54,"Seek on burst must emit exactly once")
view.Destroy()
assert(not folder.Parent and dust.Enabled and laser.Enabled and trail.Enabled and unrelated.Enabled)
assert(dust.Rate==43 and laser.Width0==8 and trail.Lifetime==2 and laser.Attachment1==b)
run.running,run.client=true,true
-- Model a server template where only one endpoint is in the cloned geometry.
local templates=make("Folder","Templates",root)
local mapped=playback.CloneSources({source},templates)
playback.StageEffects(data,sources,templates,mapped,CF.identity)
local packet={Scene=templates,Actors={},Props={},Mask={source,trail},SourceAnchor=CF.identity}
local anchor=CF.new(333,12,-56)*CF.Angles(.1,.3,0)
local private=playback.NewPrivate(data,anchor,packet,runtime,{DeferShow=true})
local localDust=private.Folder:FindFirstChild("Dust",true)
local localBeam=private.Folder:FindFirstChild("Laser",true)
assert(localBeam.Attachment0==localDust.Parent and localBeam.Attachment1:IsDescendantOf(private.Folder))
local expected=anchor*b.WorldCFrame
for i=1,12 do assert(math.abs(localBeam.Attachment1.Parent.CFrame[i]-expected[i])<1e-5) end
private.Apply(.02)
assert(localDust.total==0 and not private.Folder.Parent)
private.Show()
assert(localDust.total==10)
private.Apply(.32)
private.Apply(.32)
assert(localDust.total==32)
private.Apply(0)
assert(localDust.total==42 and localDust.cleared==1)
private.Restore()
local late=playback.NewPrivate(data,anchor,packet,runtime,{DeferShow=true})
late.Apply(.6)
late.Show()
assert(late.Folder:FindFirstChild("Dust",true).total==0,"Late spectator replayed old bursts")
late.Restore()
local clip=runtime.Play(data,CF.identity,sources,{})
assert(dust.total==10 and dust.Rate==7)
run.RenderStepped:Fire(.4)
assert(dust.total==32 and laser.Width0==3 and trail.Lifetime==1.5)
clip.Stop()
assert(dust.Enabled and dust.Rate==43 and laser.Width0==8 and trail.Lifetime==2)
local skip=runtime.Play(data,CF.identity,sources,{Effects=false})
assert(dust.total==32)
skip.Stop()
for _,track in data.effects do
	local original=track.kind
	track.kind="Fire"
	assert(not pcall(validation.Normalize,data))
	track.kind=original
	local saved=track.bursts
	track.bursts={{frame=data.frame_start,count=1001}}
	assert(not pcall(validation.Normalize,data))
	track.bursts=saved
end
print("RRB_VFX_OK: Blender samples, cross-root endpoints, standalone effects, burst boundaries, seek, late client, restore")
