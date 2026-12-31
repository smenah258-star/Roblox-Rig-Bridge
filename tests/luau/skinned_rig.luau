local Host = require("./cinematic_host")
local Playback = require("../../roblox_plugin/CinematicPlayback")
local Geometry = require("../../roblox_plugin/MeshGeometry")
local Selection = require("../../roblox_plugin/CinematicSelection")
local Retarget = require("../../roblox_plugin/RigRetarget")
local world = Host.New()
local cf, vec = Host.CFrame, Host.Vector3
world.Vector3 = vec
world.Vector2 = {zero = {X=0, Y=0}, new = function(x,y) return {X=x,Y=y} end}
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

-- Same Studio batch as actors, props and scenery. Simulate a denied ColorMap,
-- shared maps, a live EditableImage, and a receiver without PBR support.
local reads, released = {}, 0
local function image(id)
	local img = {Size = {X=1, Y=1}}
	function img:IsA(kind) return kind == "EditableImage" end
	function img:ReadPixelsBuffer(_, size)
		assert(size.X == 1 and size.Y == 1)
		reads[id] = (reads[id] or 0) + 1
		return buffer.create(4)
	end
	function img:Destroy() released += 1 end
	return img
end
world.services.AssetService.CreateEditableImageAsync = function(_, id)
	if id == "private" then error("permission denied") end
	return image(id)
end
world.services.EncodingService.Base64Encode = function() return buffer.fromstring("AAAAAAAA") end
world.services.HttpService.JSONEncode = function() return "{}" end
mesh.TextureID = "fallback"
local surface = world.instance("SurfaceAppearance", "Surface", mesh)
surface.Color, surface.AlphaMode = {R=.25, G=.5, B=.75}, {Name="Overlay"}
surface.ColorMap = "paint"
surface.NormalMapContent = {Object = image("normal")}
surface.MetalnessMap, surface.RoughnessMap = "values", "values"
local function materials(caps)
	local warnings = {}
	local batch = core.batch(warnings, {})
	local part = {id="part", class_name="MeshPart"}
	batch.read(mesh, part)
	local group = {nodes={part}, textures=batch.textures}
	core.prepare({kind="cinematic_scene", actors={}, environment=group, animated_props={}}, caps)
	return part, group.textures
end
local item, maps = materials({"surface_maps"})
assert(#maps == 3 and item.texture_ref == "paint" and item.surface_appearance.color[2] == .5)
assert(item.surface_appearance.normal_ref == "Normal:part" and item.surface_appearance.alpha_mode == "Overlay")
assert(reads.normal == 1 and reads.values == 1 and released == 2, "destroy only temporary EditableImages")
surface.ColorMap = "private"
local fallback, legacy = materials({})
assert(#legacy == 1 and fallback.texture_ref == "fallback" and not fallback.surface_appearance.alpha_mode)
assert(reads.normal == 1 and reads.values == 1, "skip optional reads for older receivers")
local encode = world.services.HttpService.JSONEncode
world.services.HttpService.JSONEncode = function()
	return setmetatable({}, {__len=function() return 30 * 1024 * 1024 - 100 end})
end
local large, base = materials({"surface_maps", "geometry_gzip"})
world.services.HttpService.JSONEncode = encode
do
	local live=image("live-vfx")
	local function request(texture,object)
		local source=world.instance("ParticleEmitter","Fire",mesh)
		source.Texture=texture
		if object then source.TextureContent={Object=object} end
		return {source=source,preview={}}
	end
	local requests={request("flame"),request("flame"),request("private"),request("",live),request("",live),request("")}
	local scene={kind="cinematic_scene", actors={}, environment={nodes={}}, animated_props={}}
	local previous=released
	core.prepare(scene,{"vfx_tracks_v1"},requests)
	assert(not scene.vfx_textures and not reads.flame)
	core.prepare(scene,{"vfx_textures_v1"},requests)
	assert(#scene.vfx_textures==2 and reads.flame==1 and reads["live-vfx"]==1 and released==previous+1)
	assert(requests[1].preview.texture_ref==requests[2].preview.texture_ref and requests[1].preview.texture_ref=="fx1")
	assert(requests[3].preview.texture_missing and not requests[3].preview.texture_ref)
	assert(requests[4].preview.texture_ref==requests[5].preview.texture_ref and requests[4].preview.texture_ref=="fx2")
	assert(not requests[6].preview.texture_missing and not requests[6].preview.texture_ref)
	assert(not scene.vfx_textures[1].byte_count)
	world.services.HttpService.JSONEncode=function() return setmetatable({}, {__len=function() return 30*1024*1024 end}) end
	local full={kind="cinematic_scene", actors={}, environment={nodes={}}, animated_props={}}
	local over=request("over")
	core.prepare(full,{"vfx_textures_v1"},{over})
	world.services.HttpService.JSONEncode=encode
	assert(not full.vfx_textures and over.preview.texture_missing and not reads.over)
	print("RRB_VFX_TEXTURES_STUDIO_OK")
end
assert(#base == 1 and large.texture_ref == "fallback" and reads.normal == 1 and reads.values == 1,
	"extra maps must not rely on compression to fit an already large scene")
print("RRB_SURFACE_STUDIO_OK: surface, deduplication, live content, fallback and legacy receiver")
local mannequin = world.instance("Model", "Dummy", world.workspace)
world.instance("Part", "HumanoidRootPart", mannequin)
local blocks, parts = {}, {}
for _, name in {"Torso", "Left Arm", "Right Arm", "Left Leg", "Right Leg", "Hat"} do
	local block = world.instance("Part", name, mannequin)
	block.Shape = {Name="Block"}
	table.insert(blocks, block)
	table.insert(parts, {id=name, class_name="Part"})
end
for _, spec in {{"Shirt", "ShirtTemplate"}, {"Pants", "PantsTemplate"}, {"ShirtGraphic", "Graphic"}} do
	local layer = world.instance(spec[1], spec[1], mannequin)
	layer[spec[2]], layer.Color3 = spec[1], {R=1, G=.8, B=.3}
end
local dressed = core.batch({}, {})
dressed.clothing(mannequin, blocks, parts)
core.prepare({kind="rig", parts=parts, textures=dressed.textures}, {"surface_maps"})
assert(#dressed.textures == 3 and #parts[1].classic_clothing == 3)
assert(parts[2].classic_clothing[1].texture_ref == "Shirt" and parts[3].classic_clothing[1].classic_region == "Right")
assert(parts[4].classic_clothing[1].texture_ref == "Pants" and parts[5].classic_clothing[1].classic_region == "Right")
assert(not parts[6].classic_clothing and reads.Shirt == 1 and reads.Pants == 1)
print("RRB_CLASSIC_STUDIO_OK: shirt, pants and graphic grouped on block R6")
