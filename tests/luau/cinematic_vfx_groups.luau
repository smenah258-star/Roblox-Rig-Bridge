-- A real Blender export, played by the ordinary per-effect runtime.
local world = require("./cinematic_host").New()
local validation = require("../../roblox_plugin/CinematicValidation")
local timeline = require("../../roblox_plugin/CinematicTimeline")
local raw = require("../../artifacts/cinematic_vfx_groups_roundtrip")
local data = validation.Normalize(raw)
local folder = world.instance("Folder", "Shot", world.workspace)
world.script = world.instance("ModuleScript", "Runtime", folder)
world.instance("ModuleScript", "CinematicValidation", folder).Module = validation
world.instance("ModuleScript", "CinematicTimeline", folder).Module = timeline
local runtime = require("../../artifacts/cinematicruntime_factory")(world)
local sources = {}
for _, track in data.effects do
	local obj = world.instance(track.kind, track.id, folder)
	obj:SetAttribute("RRB_VFXId",track.id)
	obj.Enabled = false
	obj.Clear = function() end
	obj.total = 0
	obj.Emit = function(self, n) self.total += n end
	sources[track.id] = obj
	assert(track.group.frames[1] == 9 and track.group.frames[2] == 19)
end
local player = runtime.NewEffects(data, folder)
local function at(frame)
	player.Update(frame / data.fps)
end
at(0)
at(8)
assert(sources.Fire.total == 0 and not sources.Ray.Enabled)
at(9)
assert(sources.Fire.total == 25 and sources.Smoke.total == 0)
assert(sources.Ray.Enabled and sources.Streak.Enabled)
at(11)
at(11)
assert(sources.Smoke.total == 13 and sources.Ray.Enabled)
at(12)
assert(not sources.Ray.Enabled and not sources.Streak.Enabled)
at(20)
assert(sources.Fire.total == 50 and sources.Ray.Enabled)
at(24)
assert(sources.Smoke.total == 38 and not sources.Ray.Enabled)
raw.effects[1].group.frames = {9, 9}
assert(not pcall(validation.Normalize,raw))
print("RRB_VFX_GROUPS_RUNTIME_OK")
