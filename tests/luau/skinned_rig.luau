local Host = require("./cinematic_host")
local Playback = require("../../roblox_plugin/CinematicPlayback")
local Geometry = require("../../roblox_plugin/MeshGeometry")
local Selection = require("../../roblox_plugin/CinematicSelection")
local Retarget = require("../../roblox_plugin/RigRetarget")
local world = Host.New()
local cf, vec = Host.CFrame, Host.Vector3
world.Vector3 = vec
for _, module in {Playback.BoneLink, Geometry.Read, Retarget.Prepare} do
	local env = getfenv(module)
	env.CFrame, env.Vector3 = cf, vec
end
world.script = world.instance("Folder", "Bridge")
for name, module in {CinematicPlayback=Playback, MeshGeometry=Geometry, RigRetarget=Retarget} do
	world.instance("ModuleScript", name, world.script).Module = module
end
world.plugin = {GetSetting=function() end}
world.Content = {none={}, fromUri=function(id) return id end, fromAssetId=function(id) return id end}
world.Enum.FinishRecordingOperation = {Commit=1,Cancel=2}
world.Enum.AnimationPriority = {Core="Core"}
world.Enum.PoseEasingStyle = {Linear="Linear"}
world.Enum.PoseEasingDirection = {InOut="InOut"}
world.services.ChangeHistoryService = {TryBeginRecording=function() return "undo" end, FinishRecording=function() end}
world.services.EncodingService = {}
world.services.Selection = {Set=function() end}
local asset = {}
world.services.AssetService = {CreateEditableMeshAsync=function() return asset end}
local core = require("../../artifacts/skinned_rig_factory")(world)
local model = world.instance("Model", "TestRig", world.workspace)
local mesh = world.instance("MeshPart", "Shell", model)
mesh.CFrame = cf.new(-35, 16, 7) * cf.Angles(.1, .37, .23)
mesh.Size, mesh.MeshSize = vec.new(2,6,4), vec.new(1,2,4)
mesh.Material, mesh.Color, mesh.Transparency = {Name="Plastic"}, {R=.3,G=.4,B=.5}, 0
mesh.MeshId, mesh.TextureID = "rbxassetid://1", ""
local function bone(name, parent, rest)
	local item = world.instance("Bone", name, parent)
	item.CFrame, item.Transform = rest, cf.identity
	item.WorldCFrame = (if parent:IsA("BasePart") then parent.CFrame else parent.WorldCFrame) * rest
	return item
end
local stem = bone("Spoke", mesh, cf.new(0, .4, 0) * cf.Angles(.3, 0, .1))
local tip = bone("Tip", stem, cf.new(0, 0, -1))
local flap = bone("Fin", mesh, cf.new(2, 0, 0))
local broken = world.instance("Motor6D", "UnusedGrip", mesh)
broken.Part0 = mesh
local positions = {[11]=vec.new(.2,.5,0),[60]=vec.new(-.5,0,1),[91]=vec.new(0,1,1)}
function asset:GetVertices() return {60,11,91} end
function asset:GetFaces() return {38} end
function asset:GetPosition(id) return positions[id] end
function asset:GetFaceVertices(id) assert(id == 38); return {11,60,91} end
function asset:GetFaceUVs(_) return {} end
function asset:GetFaceNormals(_) return {8,8,9} end
function asset:GetNormal(id) return if id == 8 then vec.new(1,1,0).Unit else vec.new(0,0,1) end
function asset:GetFaceColors(_) return {7,7,7} end
function asset:GetColor(_) return {R=.5,G=1,B=.25} end
function asset:GetColorAlpha(_) return .75 end
function asset:GetVertexBones(id) return if id == 60 then {75,801} elseif id == 11 then {801} else {} end
function asset:GetVertexBoneWeights(id) return if id == 60 then {.25,.75} elseif id == 11 then {1} else {} end
function asset:GetBoneName(id) return if id == 75 then "Spoke" else "Tip" end
function asset:Destroy() self.destroyed = true end
local graph = core.inspect(model)
assert(graph.root == mesh and #graph.bones == 3 and #graph.motors == 0)
assert(core.inspect(mesh).root == mesh and Selection.IsSkeletalProp(mesh) and Selection.IsSkeletalProp(model))
local rig = core.serialize(model, graph, "exchange")
assert(asset.destroyed and #rig.parts == 4 and #rig.motors == 3)
local geometry = rig.parts[1].geometry
assert(geometry.faces[1][1] == 1 and geometry.vertices[1][1] == -1 and geometry.vertices[2][2] == 1.5)
assert(geometry.uvs == nil and #geometry.normals.values == 2 and #geometry.colors.values == 1)
assert(math.abs(geometry.normals.values[1][1] / geometry.normals.values[1][2] - 1.5) < 1e-6)
local skin = geometry.skin
assert(skin.bones[1] == stem:GetAttribute("RRB_PartId") and skin.bones[2] == tip:GetAttribute("RRB_PartId"))
assert(skin.weights[1][1][2] == .25 and skin.weights[1][2][2] == .75 and #skin.weights[3] == 0)
local again = core.serialize(model, graph, "again")
for i, node in rig.parts do assert(node.id == again.parts[i].id) end
-- A linked EditableMesh belongs to the source. Reading it must preserve it.
function asset:IsA(name) return name == "EditableMesh" end
asset.destroyed = false
mesh.MeshContent = {Object=asset}
local originalBones, originalWeights, originalName = asset.GetVertexBones, asset.GetVertexBoneWeights, asset.GetBoneName
function asset:GetBoneName(id) return if id == 908 then "Virtual" elseif id == 909 then "Shell" else originalName(self,id) end
function asset:GetBoneParent(id) return if id == 908 then 801 else 0 end
function asset:GetVertexBones(id) return if id == 60 then {801,908,909} else originalBones(self,id) end
function asset:GetVertexBoneWeights(id) return if id == 60 then {.5,.25,.25} else originalWeights(self,id) end
local linked = core.serialize(model, graph, "linked")
local inherited = linked.parts[1].geometry.skin
assert(not asset.destroyed and inherited.bones[1] == tip:GetAttribute("RRB_PartId") and inherited.bones[2] == linked.root_part_id)
assert(inherited.weights[1][1][2] == .75 and inherited.weights[1][2][2] == .25)
assert(string.find(table.concat(linked.warnings, "\n"), "Virtual", 1, true))
local function cells(frame) return {frame:GetComponents()} end
local movement = cf.new(.3,-.5,.1) * cf.Angles(.17,.3,-.24)
local motion = {protocol_version=1, kind="animation", rig_id=rig.rig_id, root_part_id=rig.root_part_id,
	keyframes={{time=0,poses={{part_id=skin.bones[1],transform=cells(movement)}}}}}
local originalInstance = world.Instance.new
world.Instance.new = function(class)
	local object = originalInstance(class)
	if class == "Pose" then object.AddSubPose = function(self,item) item.Parent = self end end
	if class == "Keyframe" then object.AddPose = function(self,item) item.Parent = self end end
	if class == "KeyframeSequence" then object.AddKeyframe = function(self,item) item.Parent = self end end
	return object
end
local seq = core.sequence(model, motion)
local posed = seq.Keyframe_0001.Shell.Spoke
assert(posed and posed.Weight == 1 and posed.Tip and seq.Keyframe_0001.Shell.Fin)
assert(math.abs(posed.CFrame.Position.Y + .5) < 1e-7)
local actor = {id="subject",name="TestRig",role="ACTOR",animation=motion}
local runtime = {
	Sample=function() return {actors={subject={cframe=cf.identity}}} end,
	SamplePoses=function() return {[skin.bones[1]]=movement} end,
}
local playback = Playback.New({actors={actor},animated_props={}}, mesh.CFrame, {Actors={subject=model}}, runtime)
local rest = stem.CFrame
playback.Begin(); playback.Apply(0)
assert(stem.Transform == movement and stem.CFrame == rest and flap.Transform == cf.identity)
playback.Restore()
assert(stem.Transform == cf.identity and stem.CFrame == rest)

-- The Blender original has no extra bone named after its MeshPart. Exercise
-- a translated, rotated, differently scaled rest skeleton and root motion.
local basis = cf.Angles(.1, .8, -.3)
local function source(frame)
	return cf.new(3, -2, .3) * basis * cf.new(frame.Position * .4) * frame.Rotation
end
local raw = {kind="retarget_animation", bones={}, keyframes={{time=0,poses={}}}}
for _, item in {stem,tip,flap} do
	local bind = mesh.CFrame:ToObjectSpace(item.WorldCFrame)
	table.insert(raw.bones,{name=item.Name,rest=cells(source(bind)),deform=true})
	local animated = if item == stem then bind * movement elseif item == tip then stem.CFrame * movement * item.CFrame else bind
	table.insert(raw.keyframes[1].poses,{part_id=item.Name,transform=cells(source(animated))})
end
local mapped, nodes = Retarget.Prepare(graph,raw)
for _, pose in mapped.keyframes[1].poses do
	local expected = cells(if nodes[pose.part_id] == stem then movement else cf.identity)
	for i, n in pose.transform do assert(math.abs(n-expected[i]) < 1e-5, nodes[pose.part_id].Name) end
end
-- Repeated rigid assets keep independent transforms and welded accessories.
local assembly = world.instance("Model", "RoomRig", world.workspace)
local function repeated(name)
	local item = world.instance("MeshPart", name, assembly)
	item.MeshId, item.TextureID = mesh.MeshId, ""
	item.MeshSize, item.Size = mesh.MeshSize, mesh.Size
	item.Material, item.Color, item.Transparency = mesh.Material, mesh.Color, 0
	return item
end
local base, lid, trim, gem = repeated("Base"), repeated("Lid"), repeated("Trim"), repeated("Gem")
gem.Size = vec.new(1,2,1)
local hinge = world.instance("Motor6D", "Hinge", base)
hinge.Part0, hinge.Part1, hinge.C0, hinge.C1 = base, lid, cf.identity, cf.identity
local weld1 = world.instance("Weld", "Weld1", gem)
weld1.Part0, weld1.Part1 = gem, trim
local weld2 = world.instance("WeldConstraint", "Weld2", trim)
weld2.Part0, weld2.Part1 = lid, trim
local calls = 0
world.services.AssetService.CreateEditableMeshAsync = function() calls += 1; return asset end
local repeatedRig = core.serialize(assembly,core.inspect(assembly),"reused")
assert(calls == 2, "Expected one read for each unique mesh size")
local pieces = repeatedRig.parts
assert(pieces[3].rigid_parent_id == pieces[2].id and pieces[4].rigid_parent_id == pieces[2].id)
core.prepare(repeatedRig,{})
assert(pieces[1].geometry and pieces[2].geometry and pieces[3].geometry, "Legacy add-on lost meshes")
core.prepare(repeatedRig,{"geometry_ref"})
assert(pieces[1].geometry and pieces[4].geometry and not pieces[2].geometry)
assert(pieces[2].geometry_ref==pieces[1].id and pieces[3].geometry_ref==pieces[1].id)
assert(pieces[1].geometry.vertices[1][1] ~= pieces[4].geometry.vertices[1][1])
-- An unavailable repeated mesh is also cached, only for this one send.
local unavailable = 0
world.services.AssetService.CreateEditableMeshAsync = function() unavailable+=1; error("denied") end
local group = core.batch({}, {})
group.read(lid,{id="one"})
local previous=unavailable
group.read(trim,{id="two"})
assert(previous>0 and unavailable==previous)
local mirrored=Geometry.Read(asset,vec.new(-1,1,1),vec.zero,nil,error)
assert(mirrored.faces[1][2]==2 and mirrored.normals.corners[1][2]==1)
-- A plain Part can hold the shared skeleton for several independently skinned
-- sections. The original mesh pivots and the skin's real joints coexist.
local sampleRig = world.instance("Model", "Shared rig", world.workspace)
local pivot = world.instance("Part", "Origin", sampleRig)
pivot.Shape, pivot.Material, pivot.Size, pivot.Color = {Name="Block"}, mesh.Material, mesh.Size, mesh.Color
local trunk = bone("Spoke", pivot, cf.new(0,2,0))
local leaf = bone("Tip", trunk, cf.new(0,2,0))
local outer, inner, charm = repeated("Outer"), repeated("Inner"), repeated("Charm")
for _, item in {outer, inner, charm} do item.Parent = sampleRig end
for _, item in {outer, inner} do
	local motor = world.instance("Motor6D", "Pivot", item)
	motor.Part0, motor.Part1, motor.C0, motor.C1 = pivot, item, cf.identity, cf.identity
end
local chain = world.instance("Weld", "Chain", charm)
chain.Part0, chain.Part1 = outer, charm
assert(Selection.IsSkeletalProp(sampleRig) and Selection.IsSkeletalProp(pivot))
local mixed = core.inspect(sampleRig)
assert(#mixed.bones == 2 and #mixed.motors == 2 and mixed.root == pivot)
local protected = core.serialize(sampleRig, mixed, "blocked")
local blocked = {}
for _, p in protected.parts do blocked[p.name] = p end
assert(not blocked.Origin.skinned and not blocked.Charm.skinned and blocked.Charm.rigid_parent_id==blocked.Outer.id)
assert(blocked.Outer.skin_host_id==protected.root_part_id and blocked.Inner.skin_host_id==protected.root_part_id)
assert(not pcall(core.prepare, protected, {"skinned_mesh"}))
assert(string.find(core.prepare(protected, {"shared_skin"}), "2 meshes lack weights", 1, true))
asset.GetVertexBones, asset.GetVertexBoneWeights, asset.GetBoneName = originalBones, originalWeights, originalName
function asset:GetBones() return {75,801} end
world.services.AssetService.CreateEditableMeshAsync = function() return asset end
charm:SetAttribute("RRB_UseSkin", false)
local packet = core.serialize(sampleRig, mixed, "shared")
local count = 0
for _, p in packet.parts do
	if p.name=="Outer" or p.name=="Inner" then
		assert(p.skinned and p.skin_host_id==packet.root_part_id)
		assert(p.geometry.skin.bones[1]==trunk:GetAttribute("RRB_PartId"))
		assert(p.geometry.skin.bones[2]==leaf:GetAttribute("RRB_PartId"))
		assert(p.geometry.skin.weights[1][2][2]==.75)
		count+=1
	end
end
assert(count==2)
function asset:GetBones() return {} end
local plain = core.serialize(sampleRig, mixed, "rigid")
for _, p in plain.parts do assert(not p.skinned and not p.skin_host_id) end
local sequence = core.sequence(sampleRig, {protocol_version=1, kind="animation",rig_id=packet.rig_id,root_part_id=packet.root_part_id,
	keyframes={{time=0,poses={{part_id=blocked.Spoke.id,transform=cells(movement)}}}}})
assert(sequence.Keyframe_0001.Origin.Spoke.Tip and sequence.Keyframe_0001.Origin.Outer)
print("RRB_SKIN_STUDIO_OK: shared Part skeleton, protected and rigid sections, pose tree, weights, mirrored normals, welded visuals and mesh reuse")
