local host = require("./cinematic_host").New()
local source = host.instance("MeshPart","Shell",host.workspace)
local decal = host.instance("Decal","Face",source)
host.instance("Script","Nested",decal)
host.instance("Part","NestedPart",source)
host.instance("Motor6D","Joint",source)
source.Archivable = false
local selected, visible, fail = {source}, false, false
local disposed,warning=0,false
local session = require("../../roblox_plugin/StudioOBJ")({
	warn=function() warning=true end,
	buildTerrain=function(config,model,resources,active)
		assert(active() and not model.Parent)
		table.insert(resources,{Destroy=function() disposed+=1 end})
		if config.fail then error("out of memory") end
		return config.count
	end,
	selection = {Get=function() return selected end, Set=function(_,items) selected=items end},
	t = function(_,en) return en end, workspace=host.workspace,
	newModel = function() return host.instance("Model") end,
	token = function(id) return "RRBID_" .. id end,
	export = function() if fail then error("native dialog failed") end end,
	onChange = function(active) visible=active end,
})
local frame=host.CFrame.new(45,7,1)
local entries={{id="abc",frame=frame,source=source}}
session.Start(entries,"scene.obj")
-- Studio reads the selection later, after the call has already returned.
local model=selected[1]
assert(session.Active() and visible and model.Parent==host.workspace and not model.Archivable)
local part=model.RRBID_abc
assert(part.CFrame==frame and part.Anchored and not part.CanCollide and not part.CanQuery)
assert(part.Face and #part:GetDescendants()==1 and source.Face.Nested and source.Joint)
assert(not source.Archivable and source.Name=="Shell" and source.CFrame~=frame)
assert(not pcall(session.Start,entries,"again.obj"))
session.Finish()
assert(not model.Parent and selected[1]==source and not visible)
session.Start(entries,"rig.obj")
selected={decal}
session.Finish()
assert(selected[1]==decal)
session.Start({},"terrain.obj",{count=1})
assert(visible and disposed==0)
session.Finish()
assert(disposed==1 and not visible and selected[1]==decal)
assert(not pcall(session.Start,entries,"terrain.obj",{fail=true}) and disposed==2 and not session.Active())
assert(not pcall(session.Start,{},"terrain.obj",{count=0}) and disposed==3)
session.Start(entries,"terrain.obj",{count=0})
session.Finish()
assert(warning and disposed==4)
fail=true
assert(not pcall(session.Start,entries,"problem.obj"))
assert(not session.Active() and not visible and selected[1]==decal)
source.failClone=true
assert(not pcall(session.Start,entries,"problem.obj") and not source.Archivable)
assert(#host.workspace:GetChildren()==1)
print("RRB_STUDIO_OBJ_OK: deferred selection, stable names, cleanup, cancellation and error recovery")
