local Validation = require("../../roblox_plugin/CinematicValidation")
local data = require("../../artifacts/cinematic_roundtrip")

local function clone(value)
	if type(value) ~= "table" then return value end
	local result = {}
	for key, item in value do result[key] = clone(item) end
	return result
end
local rejections=0
local function rejects(mutate)
	local copy = clone(data)
	mutate(copy)
	local ok, message = pcall(Validation.Animation, copy)
	assert(not ok and type(message) == "string", "Malformed cinematic was accepted")
	rejections+=1
end

Validation.Animation(data)
local modes = require("../../artifacts/cinematic_modes_roundtrip")
Validation.Animation(modes)
local stored = Validation.Normalize(modes)
assert(stored.cameras[1].keyframes[31].cut == true)
assert(stored.actors[1].part_bindings[1].rest_transform and stored.actors[1].part_bindings[2].joint_c0)
rejects(function(copy) copy.origin.cframe[1] = 8300 end)
rejects(function(copy) copy.actors[2].id = copy.actors[1].id end)
rejects(function(copy) copy.actors[2].animation.fps = 24 end)
rejects(function(copy) copy.actors[2].animation.keyframes[1].time = 1 end)
rejects(function(copy) copy.cameras[1].keyframes[1].field_of_view = 130 end)
rejects(function(copy) copy.animated_props[1].keyframes[1].cframe[4] = 2 end)
for _,bad in {{0,1,2},{1,-1,1},{1,1},{1,1,1,1},{0/0,1,1},{1,math.huge,1}} do
	rejects(function(copy) copy.animated_props[1].keyframes[1].scale=bad end)
end
rejects(function(copy) copy.cameras[1].keyframes[1].scale={1,1,1} end)
rejects(function(copy) copy.actors[1].root_motion.keyframes[1].scale={1,1,1} end)
rejects(function(copy) copy.environment = {} end)
rejects(function(copy) copy.scene_version = 99 end)
rejects(function(copy) copy.actors[1].part_bindings[1].parent_id = copy.actors[1].part_bindings[1].id end)
rejects(function(copy) copy.cameras[1].keyframes[1].time = 0/0 end)
rejects(function(copy) copy.cameras[1].keyframes[1].cut = "bad" end)
rejects(function(copy) copy.animated_props[1].keyframes[1].cut = true end)
rejects(function(copy) copy.actors={}; copy.animated_props={}; copy.cameras={}; copy.export_camera=false; copy.player_start=nil end)
rejects(function(copy) copy.player_start.actor_id="missing" end)
rejects(function(copy) copy.player_start.actor_id=copy.actors[2].id end)
rejects(function(copy) copy.player_start.cframe[4]=2 end)
rejects(function(copy) copy.cameras[1].keyframes[1].player_actor_id=copy.actors[2].id end)
rejects(function(copy) copy.animated_props[1].keyframes[1].player_actor_id=copy.actors[1].id end)
rejects(function(copy) copy.actors[2].role="PLAYER_PLACEHOLDER" end)
local onlyProp=clone(data)
onlyProp.actors={}; onlyProp.cameras={}; onlyProp.export_camera=false; onlyProp.player_start=nil
Validation.Animation(onlyProp)
local onlyCamera=clone(data)
onlyCamera.actors={}; onlyCamera.animated_props={}; onlyCamera.player_start=nil
Validation.Animation(onlyCamera)
local legacy=clone(data); legacy.player_start=nil
Validation.Animation(legacy)
print("RRB_LUAU_CINEMATIC_CONTRACT_OK: native/foreign Blender output, props/camera-only, camera cuts + "..rejections.." rejection cases")
