-- Use real Blender light samples and the production preview and client adapters.
local Host=require("./cinematic_host")
local validation=require("../../roblox_plugin/CinematicValidation")
local timeline=require("../../roblox_plugin/CinematicTimeline")
local data=validation.Normalize(require("../../artifacts/cinematic_lights_roundtrip"))
local world=Host.New()
local make=world.instance
local run=world.services.RunService
local lighting=make("Lighting","Lighting",world.workspace)
world.services.Lighting=lighting
lighting.ClockTime,lighting.GlobalShadows,lighting.Ambient=14,false,"original"
local air=make("Atmosphere","renamed",lighting)
air:SetAttribute("RRB_AtmosphereId","horizon")
air.Density,air.Haze,air.Color=.23,2.2,"previous"
local sky=make("Sky","Custom",lighting)
local other=make("Atmosphere","Blue haze",lighting)
other.Density=.72
data.sounds=nil
local CF=world.CFrame
world.Color3={new=function(r,g,b) return {R=r,G=g,B=b} end}
world.Enum.NormalId={Front="Front"}
local root=make("Folder","Scene",world.services.ReplicatedStorage)
world.script=make("ModuleScript","Runtime",root)
make("ModuleScript","CinematicValidation",root).Module=validation
make("ModuleScript","CinematicTimeline",root).Module=timeline
local runtime=require("../../artifacts/cinematicruntime_factory")(world)
local playback=require("../../artifacts/cinematicplayback_factory")(world)
local preview=require("../../artifacts/cinematicpreview_factory")(world)({
	runtime=runtime,timeline=timeline,validation=validation,newMask=playback.NewVisibilityMask})
local function checkFrame(a,b)
	for i=1,12 do assert(math.abs(a[i]-b[i])<.00002, "Incorrect emitter transform "..i) end
end
local function lamps(folder)
	local found={}
	for _,item in folder:GetDescendants() do
		if item:IsA("Light") then
			assert(not found[item.Name],"duplicate emitter")
			found[item.Name]=item
		end
	end
	return found
end
local original=make("Part","Wall",world.workspace)
local base=make("SurfaceLight","Test2",original)
base.Enabled=true
base:SetAttribute("RRB_LightId","lamp2")
local unrelated=make("PointLight","Unrelated",original)
unrelated.Enabled=true
local anchor=CF.new(249,31,-560)*CF.Angles(.1,1.3,-.27)
data.actors,data.animated_props,data.cameras,data.player_start,data.export_camera={},{},{},nil,false
validation.Animation(data)
local view=preview.New(data,anchor,{Actors={},Props={},Environment={original}},error)
view.Seek(9/30)
assert(air.Density>.3 and air.Density<.81 and other.Density==.72 and sky.Parent==lighting)
assert(lighting.GlobalShadows==true and lighting.ClockTime~=14)
local folder=world.workspace.RRB_CinematicPreview
local sources=lamps(folder)
assert(not base.Enabled and unrelated.Enabled)
local spot=sources.SpotLight
assert(spot.Enabled==false and spot.Shadows and spot.Angle==121 and spot.Range==33 and spot.Brightness==9)
assert(math.abs(spot.Color.B-.2)<1e-5 and spot.Parent.ClassName=="Attachment")
view.Seek(8/30)
assert(spot.Enabled and not spot.Shadows)
local sample
for _,track in data.lights do if track.id=="external-SpotLight" then sample=track.keyframes end end
assert(sample)
local a,b,t=timeline.Interval(sample,8.5/30)
view.Seek(8.5/30)
assert(math.abs(spot.Brightness-(a.brightness+b.brightness)*.5)<1e-6)
assert(spot.Enabled)
local wall=sources.Test2
assert(wall.Parent.Size.X==4 and wall.Parent.Size.Y==1)
checkFrame(wall.Parent.CFrame*CF.new(0,0,-.025),anchor*CF.new(table.unpack(data.lights[3].keyframes[1].cframe)))
folder:Destroy()
run.Heartbeat:Fire(.02)
assert(not view.active and air.Density==.23 and base.Enabled,"Lost preview did not restore sources")
view.Play()
assert(view.active and not base.Enabled)
run.Heartbeat:Fire(data.duration+1)
assert(view.state=="STOPPED" and base.Enabled,"Completed cutscene left hidden originals")
view.Destroy()
assert(not folder.Parent and base.Enabled and unrelated.Enabled,"edit preview leaked lights")

assert(not lighting.GlobalShadows and lighting.ClockTime==14 and lighting.Ambient=="original")
assert(air.Density==.23 and air.Haze==2.2 and air.Color=="previous")
local orphan=make("Folder","RRB_CinematicPreview",world.workspace)
orphan.Archivable=false
orphan:SetAttribute("RRB_TemporaryPreview",true)
original.Transparency,original.LocalTransparencyModifier=.6,.15
local mask=playback.NewVisibilityMask()
mask.RememberIn(orphan)
mask.Hide(original)
assert(original.LocalTransparencyModifier==1)
playback.ClearEditPreviewCopies()
assert(original.Transparency==.6 and original.LocalTransparencyModifier==.15 and base.Enabled and unrelated.Enabled)
mask.Restore()
run.running,run.client=true,true
local snapshots={Actors={},Props={},Environment={original},SourceAnchor=CF.identity}
for _,where in {CF.identity, anchor, CF.new(-70,2,0)*CF.Angles(0,-2,0)} do
	local private=playback.NewPrivate(data,where,snapshots,runtime,{DeferShow=true})
	assert(base.Enabled and not private.Folder.Parent and air.Density==.23)
	private.Apply(9/30)
	private.Show()
	assert(air.Density>.3 and other.Density==.72)
	local set=lamps(private.Folder)
	assert(not base.Enabled and not set.SpotLight.Enabled and set.Unrelated.Enabled)
	checkFrame(set.Test0.Parent.CFrame,where*CF.new(table.unpack(timeline.Interval(data.lights[1].keyframes,9/30).cframe)))
	private.Apply(0)
	assert(set.SpotLight.Enabled)
	private.Restore()
	assert(air.Density==.23 and not lighting.GlobalShadows)
	assert(base.Enabled and not private.Folder.Parent)
end
local first=playback.NewPrivate(data,anchor,snapshots,runtime)
first.Apply(0)
local second=playback.NewPrivate(data,anchor,snapshots,runtime)
second.Apply(10/30)
first.Restore()
assert(math.abs(air.Density-.8)<1e-5)
second.Restore()
assert(air.Density==.23)
local count=#world.workspace:GetChildren()
local shot=runtime.Play(data,anchor,{Environment={original}},{})
assert(not base.Enabled and unrelated.Enabled)
run.RenderStepped:Fire(.4)
assert(#world.workspace:GetChildren()==count+1)
shot.Stop()
assert(#world.workspace:GetChildren()==count and base.Enabled and unrelated.Enabled)
base.Enabled=false
local interrupted=runtime.Play(data,anchor,{Environment={original}},{})
interrupted.Stop()
assert(not base.Enabled and unrelated.Enabled and #world.workspace:GetChildren()==count)
base.Enabled=true
local skip=runtime.Play(data,anchor,{Environment={original}},{Lights=false})
assert(base.Enabled and #world.workspace:GetChildren()==count)
skip.Stop()
local key=data.lights[1].keyframes[1]
for _,pair in {{"color",{2,1,0}},{"shadows",0},{"enabled","true"},{"range",125},{"brightness",-1}} do
	local name,value=pair[1],pair[2]
	local saved=key[name]; key[name]=value
	assert(not pcall(validation.Normalize,data),name)
	key[name]=saved
end
print("RRB_LIGHTS_OK: Blender samples, preview, overlapping source/clone, relocated private playback, adapter, cleanup")
