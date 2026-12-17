-- Real keys from Blender, played through both the public API and the Studio preview.
local Host=require("./cinematic_host")
local Validation=require("../../roblox_plugin/CinematicValidation")
local Timeline=require("../../roblox_plugin/CinematicTimeline")
local world=Host.New()
local root=world.instance("Folder","Bridge",world.services.ReplicatedStorage)
world.script=world.instance("ModuleScript","Adapter",root)
world.instance("ModuleScript","CinematicValidation",root).Module=Validation
world.instance("ModuleScript","CinematicTimeline",root).Module=Timeline
local runtime=require("../../artifacts/cinematicruntime_factory")(world)
local playback=require("../../artifacts/cinematicplayback_factory")(world)
local placement=require("../../artifacts/cinematicplacement_factory")(world)
local data=table.clone(require("../../artifacts/cinematic_size_roundtrip"))
data.actors,data.player_start={},nil
data=Validation.Normalize(data)
local track=data.animated_props[1]
local id=track.id
local V,CF=Host.Vector3.new,world.CFrame
local function near(a,b)
	assert((a-b).Magnitude<1e-5,"Unexpected size or offset")
end
local run=world.services.RunService
local anchor=CF.new(300,5,-21)*CF.Angles(0,1.2,0)
local rest=CF.new(9,19,-4)*CF.Angles(.7,1,.3)
local model=world.instance("Model","Prop",world.workspace)
model.WorldPivot=rest
local body=world.instance("Part","Body",model)
body.CFrame,body.Size=rest,V(2,2,6)
local tip=world.instance("MeshPart","Tip",model)
local tilt=CF.Angles(0,math.pi/2,0)
tip.CFrame,tip.Size=rest*CF.new(-2,-1,3)*tilt,V(4,1,2)
tip.PivotOffset=CF.new(2,0,1)
local mark=world.instance("Attachment","Mark",tip)
mark.Position=V(1,0,1)
local mesh=world.instance("SpecialMesh","Skin",body)
mesh.MeshType,mesh.Scale,mesh.Offset=world.Enum.MeshType.FileMesh,V(1,2,3),V(1,1,1)
local bindings={Actors={},Props={[id]=model}}
local t=track.keyframes[2].time
local function sample(time) return runtime.Sample(data,time).animated_props[id] end
near(sample(t).scale,V(2,3,.5))
near(sample(t/2).scale,V(1.5,2,.75))
local function check(target,time)
	local s=sample(time)
	local size=s.scale or V(1,1,1)
	local perm=V(size.Z,size.Y,size.X)
	local frame=anchor*s.cframe
	near(target:GetPivot().Position,frame.Position)
	near(target.Body.Size,V(2,2,6)*size)
	near(target.Tip.Size,V(4,1,2)*perm)
	near(target.Tip.CFrame.Position,(frame*CF.new(V(-2,-1,3)*size)).Position)
	near(target.Tip.PivotOffset.Position,V(2,0,1)*perm)
	near(target.Tip.Mark.Position,V(1,0,1)*perm)
	near(target.Body.Skin.Scale,V(1,2,3)*size)
	near(target.Body.Skin.Offset,size)
end
local function original()
	near(model:GetPivot().Position,rest.Position)
	near(body.Size,V(2,2,6))
	near(tip.Size,V(4,1,2))
	near(tip.CFrame.Position,(rest*CF.new(-2,-1,3)).Position)
	near(tip.PivotOffset.Position,V(2,0,1))
	near(mark.Position,V(1,0,1))
	near(mesh.Scale,V(1,2,3))
end
local times={0,t,t,t/2,20/30,.8,t}
local view=playback.New(data,anchor,bindings,runtime)
function world.workspace:Raycast() return {Position=V(0,0,0),Normal=V(0,1,0)} end
local raised=placement.Raise(CF.identity,CF.identity,data,view,runtime,bindings,data,nil)
assert(math.abs(raised.Position.Y-4.515)<1e-5,"Missing scaled child in ground bounds")
original()
view.Begin()
for _,time in times do view.Apply(time); check(model,time) end
view.Restore()
original()
local preview=require("../../artifacts/cinematicpreview_factory")(world)({
	runtime=runtime,timeline=Timeline,validation=Validation,newMask=playback.NewVisibilityMask,placement=placement,
}).New(data,anchor,bindings,function(message) error(message) end)
for _,time in times do
	preview.Seek(time)
	check(world.workspace:FindFirstChild("RRB_CinematicPreview").Prop,time)
	original()
end
preview.Destroy()
original()
run.client=true
local private=playback.NewPrivate(data,anchor,bindings,runtime)
for _,time in times do
	private.Apply(time)
	check(private.Bindings.Props[id],time)
	original()
end
private.Restore()
original()
local handle=runtime.Play(data,anchor,bindings)
run.RenderStepped:Fire(t)
check(model,t)
handle.Stop()
original()
for _,time in times do
	runtime.Apply(data,runtime.Sample(data,time),anchor,bindings)
	check(model,time)
end
runtime.Apply(data,runtime.Sample(data,0),anchor,bindings)
tip.CFrame=body.CFrame*CF.Angles(0,.5,0)
local ok,message=pcall(runtime.PropLayout,model,track)
assert(not ok and string.find(message,"Tip") and string.find(message,"shear"))
assert(runtime.PropLayout(model,{name="Uniform",keyframes={{scale={2,2,2}}}}))
assert(not pcall(runtime.PropLayout,body,{name="Oversized",keyframes={{scale={400,400,400}}}}))
assert(runtime.PropLayout(model,{name="Old",keyframes={{}}})==nil)
print("RRB_CINEMATIC_SIZE_OK: scale keys, pivot, rotated parts, attachment, mesh, ground, seek, restore, edit preview and private playback")
