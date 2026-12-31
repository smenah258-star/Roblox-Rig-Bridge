local Timeline = require("../../roblox_plugin/CinematicTimeline")
local Validation = require("../../roblox_plugin/CinematicValidation")
local PreviewFactory = require("../../roblox_plugin/CinematicPreview")
local Origin = require("../../roblox_plugin/CinematicOrigin")
local fixture = require("../../artifacts/cinematic_roundtrip")
local checks = 0
local function check(condition, message)
	assert(condition, message)
	checks += 1
end
local function close(a, b) check(math.abs(a-b) < 1e-7, tostring(a).." ~= "..tostring(b)) end
local function copy(value)
	if type(value) ~= "table" then return value end
	local result = {}
	for key, item in value do result[key] = copy(item) end
	return result
end
-- Real Blender output with nonzero start, FPS base and off-grid events.
do
	local original = require("../../artifacts/cinematic_events_roundtrip")
	local scene = Validation.Normalize(original)
	check(#scene.events==4 and scene.events[2].frame==27 and scene.events[3].frame==27,"Event import")
	scene.events[2].name="Moved"
	check(original.events[2].name=="Hit","Shared mutable events")
	for _,patch in {{frame=98},{id=2},{id=1},{frame=24},{name=" "},{channel="maybe"},{code="run"}} do
		local bad=copy(scene)
		for k,v in patch do bad.events[3][k]=v end
		check(not pcall(Validation.Normalize,bad),"Invalid event accepted")
	end
	for _,patch in {{duration=1},{scene_version=2},{events={}}} do
		local bad=copy(scene)
		for k,v in patch do bad[k]=v end
		check(not pcall(Validation.Normalize,bad),"Invalid event bundle accepted")
	end
	scene.frame_end+=30
	scene.duration=110/scene.fps
	scene.events[4].frame=scene.frame_end
	local saved=Validation.Normalize(scene)
	close(saved.duration,110/scene.fps)
	close(Timeline.Duration(saved),saved.duration)
	local seen={}
	local function emit(e,s) close(s,(e.frame-17)/scene.fps); table.insert(seen,e.id) end
	local function alive() return true end
	local tick=Timeline.Events(saved)
	tick(-0.2,emit,alive)
	check(#seen==0,"Early event")
	tick(0,emit,alive)
	tick(28/scene.fps,emit,alive)
	tick(0,emit,alive)
	tick(28/scene.fps,emit,alive)
	tick(saved.duration,emit,alive)
	check(table.concat(seen,",")=="1,2,3,4","Order, catch-up or replay")
	seen={}
	Timeline.Events(saved,11/scene.fps)(saved.duration,emit,alive)
	check(#seen==1 and seen[1]==4,"Late viewer replayed history")
	local old=copy(fixture)
	old.frame_end+=old.fps
	close(Validation.Normalize(old).duration,2)
	close(Timeline.Duration(old),2)
end
local data = copy(fixture)
data.duration = 999 -- Imported sample times are authoritative.
data.debug_payload = {private=true}
data.actors[1].animation.keyframes = {data.actors[1].animation.keyframes[1]}
data.actors[2].root_motion.keyframes = {data.actors[2].root_motion.keyframes[1]}
data.animated_props[1].keyframes = {data.animated_props[1].keyframes[1]}
local normalized = Validation.Normalize(data)
close(normalized.duration, 1)
check(data.duration == 999, "Normalization mutated caller data")
check(normalized.debug_payload == nil, "Unknown authoring data entered stored animation metadata")
normalized.actors[1].root_motion.keyframes[1].cframe[1] += 10
check(normalized.actors[1].root_motion.keyframes[1].cframe[1] ~= data.actors[1].root_motion.keyframes[1].cframe[1], "Normalization retained mutable caller tracks")
local longer = copy(data)
local last = longer.cameras[1].keyframes[#longer.cameras[1].keyframes]
last.time, last.frame = 3, longer.frame_start+3*longer.fps
close(Validation.Normalize(longer).duration, 3)
close(Timeline.Duration(longer), 3)
local a,b,alpha = Timeline.Interval({{time=0},{time=1},{time=2}},1.25)
close(a.time,1); close(b.time,2); close(alpha,.25)
a,b,alpha = Timeline.Interval({{time=1},{time=2}},-20)
close(alpha,0)
a,b,alpha = Timeline.Interval({{time=0},{time=.5}},10)
check(a == b and a.time == .5, "Short track did not hold its last sample")
a,b,alpha = Timeline.Interval({{time=0},{time=1,cut=true},{time=2}},.999)
close(alpha,0)
a,b,alpha = Timeline.Interval({{time=0},{time=1,cut=true},{time=2}},1)
close(a.time,1); close(alpha,0)
a,b,alpha = Timeline.Interval({{time=0},{time=1,cut=true},{time=2}},1.5)
close(alpha,.5)
local roundedCut={{time=0},{time=1.066666667,cut=true},{time=2}}
a,b,alpha=Timeline.Interval(roundedCut,32/30)
check(a==roundedCut[2], "Rounded timestamp selected the preceding camera mode at its exact frame")
close(alpha,0)
a,b,alpha=Timeline.Interval(roundedCut,32/30-1e-6)
check(a==roundedCut[1], "Timestamp tolerance advanced a real pre-cut sample")
close(alpha,0)
local adjacent={{time=118/30},{time=119/30,cut=true},{time=120/30}}
for _,f in {118,118.25,118.5,118.999} do
	a,b,alpha=Timeline.Interval(adjacent,f/30)
	check(a==adjacent[1] and alpha==0, "Blended camera pose during an adjacent-frame cut")
end
a,b,alpha=Timeline.Interval(adjacent,119.5/30)
check(a==adjacent[2] and math.abs(alpha-.5)<1e-6, "Smooth interpolation must resume after the cut")

-- The injected session models visible participants and camera ownership.
-- Production uses the same controller with disposable Studio clone geometry.
local camera = {cframe=123, fov=71}
local saved = {cframe=camera.cframe, fov=camera.fov}
local times, restores, begins, errors = {}, 0, 0, {}
local failApply, failBegin = false, false
local connected, disconnected = nil, 0
local visible = false
local factory = PreviewFactory({
	timeline=Timeline, validation=Validation,
	connect=function(callback)
		connected = callback
		return {Disconnect=function() disconnected += 1 end}
	end,
	session=function(payload, anchor, bindings)
		check(anchor == "virtual-frame", "Wrong scene frame")
		return {
			Begin=function()
				begins += 1
				visible = true
				if failBegin then error("partial initialization failed") end
			end,
			Apply=function(time, useCamera)
				times = {player=time, actorB=time, root=time, prop=time, camera=time, fov=time}
				-- Sample actual individual clocks to verify endpoint holding.
				local propEnd = Timeline.Interval(payload.animated_props[1].keyframes,time)
				check(propEnd.time == 0, "Short prop did not hold")
				if useCamera then camera.cframe, camera.fov = time, 70-time
				else camera.cframe, camera.fov = saved.cframe, saved.fov end
				if failApply then error("sampling failed") end
			end,
			Restore=function()
				restores += 1
				visible = false
				camera.cframe, camera.fov = saved.cframe, saved.fov
			end,
		}
	end,
})
local preview = factory.New(data, "virtual-frame", {}, function(message) table.insert(errors,message) end)
preview.Play()
check(visible and preview.state == "PLAYING", "Play did not start")
connected(.23)
for _, time in times do close(time,.23) end
preview.Pause()
connected(10)
close(preview.time,.23)
check(visible, "Pause must preserve the displayed pose")
preview.Play()
connected(.12)
close(preview.time,.35)
check(begins == 1, "Resume recreated the preview")
preview.SetCamera(true)
close(camera.cframe,.35); close(camera.fov,69.65)
preview.Seek(.7)
for _, time in times do close(time,.7) end
check(preview.state == "PAUSED", "Scrub should pause")
close(camera.cframe,.7)
preview.SetCamera(false)
check(camera.cframe == 123 and camera.fov == 71, "Camera toggle failed to restore")
preview.SetCamera(true)
preview.Stop()
check(not visible and preview.state == "STOPPED" and preview.time == 0, "Stop failed")
check(camera.cframe == 123 and camera.fov == 71 and restores == 1, "Stop failed to clean up")
preview.Stop()
check(restores == 1, "Repeated Stop repeated cleanup")
preview.SeekFraction(.5)
close(preview.time,.5)
preview.SetSpeed(.25)
preview.Play()
connected(.4)
close(preview.time,.6)
preview.loop = true
connected(4)
close(preview.time,.6)
preview.loop = false
connected(8)
close(preview.time,0)
check(preview.state == "STOPPED" and not visible and camera.cframe == 123, "Natural finish left originals hidden")
preview.Seek(preview.duration)
connected(3)
check(preview.state == "PAUSED" and visible and preview.time==1, "Explicit last-frame seek should hold the pose")
preview.Play()
close(preview.time,0)
failApply = true
connected(.1)
check(preview.state == "STOPPED" and not visible and #errors == 1, "Apply error leaked preview")
check(camera.cframe == 123 and camera.fov == 71, "Error failed to restore camera")
failApply, failBegin = false, true
preview.Play()
check(preview.state == "STOPPED" and not visible and #errors == 2, "Partial Begin leaked preview")
preview.Destroy()
check(disconnected == 1, "Preview did not disconnect its clock")
failBegin=false

do
	local clip=require("../../artifacts/cinematic_events_roundtrip")
	local test=factory.New(clip,"virtual-frame",{})
	check(not test.EventLabel(),"Stopped preview displayed an event")
	local seconds=(27-clip.frame_start)/clip.fps
	test.Seek(seconds)
	check(test.EventLabel()=="Hit +1","Missing simultaneous event markers")
	test.Seek(seconds+2/clip.fps)
	check(not test.EventLabel(),"Scrubbing kept a previous event on screen")
	test.Seek(0)
	check(test.EventLabel()=="Grab","Rewinding lost frame zero")
	test.Play()
	connected(seconds+0.1)
	check(test.EventLabel()=="Hit +1","Playing skipped a marker between UI refreshes")
	test.Destroy()
end

local restoreErrors = {}
local badCleanup = Timeline.New(1, {
	begin=function() end, apply=function() end,
	restore=function() error("intentional cleanup failure") end,
	error=function(message) table.insert(restoreErrors,message) end,
})
badCleanup.Play(); badCleanup.Stop()
check(badCleanup.state == "STOPPED" and badCleanup.time == 0 and not badCleanup.active, "Cleanup exception retained an active timeline")
check(#restoreErrors == 1, "Cleanup exception was not reported")

-- Deterministic origin follows the original full pivot when the room moves.
local function object(name, class, parent, frame)
	local self = {Name=name, class=class, Parent=parent, frame=frame, CFrame=frame}
	function self:IsA(value) return value==self.class or (value=="BasePart" and self.class=="Part") end
	function self:IsDescendantOf(other)
		local cursor = self.Parent
		while cursor do if cursor == other then return true end; cursor = cursor.Parent end
		return false
	end
	function self:GetFullName()
		return (if self.Parent then self.Parent:GetFullName().."." else "")..self.Name
	end
	function self:GetPivot() return self.frame end
	function self:GetDescendants()
		local result = {}
		for _, child in self.children or {} do
			table.insert(result,child)
			for _, descendant in child:GetDescendants() do table.insert(result,descendant) end
		end
		return result
	end
	return self
end
local function entry(target,id)
	return {object=target,link={GetAttribute=function(_,name) return if name=="RRB_ObjectId" then id else nil end}}
end
local world = object("Workspace","Folder",nil,{})
local frame = {position={8300,25,-4200}, rotation={.31,1.1,-.17}}
local room = object("Room","Model",world,frame)
local floor = object("Floor","Part",room,{})
local actor = object("Player","Model",world,{})
local other = object("AAA","Part",world,{})
room.children = {floor}
local sourceId = nil
local scene = {GetAttribute=function() return sourceId end, GetPivot=function() return "fallback" end}
local roomEntry, floorEntry = entry(room,"room"),entry(floor,"floor")
local result, reference = Origin.Resolve(scene,{{floorEntry,roomEntry,entry(other,"other")},{},{entry(actor,"actor")}})
check(result == frame and reference.object == room,"Model / nested priority changed")
result = Origin.Resolve(scene,{{roomEntry,floorEntry},{},{}})
check(result == frame,"Selection order changed the origin")
sourceId = "room"
room.frame = {position={-2700,123,9910}, rotation={-.2,-1.2,.4}}
result = Origin.Resolve(scene,{{roomEntry,entry(actor,"actor")},{},{}})
check(result == room.frame,"Moved / rotated room did not update virtual frame")
local group = object("Group","Folder",world,{})
room.Parent, group.children = group,{room}
sourceId = "folder"
result,reference = Origin.Resolve(scene,{{entry(group,"folder")},{},{}})
check(result == room.frame and reference.object == room,"Folder reference did not resolve visual pivot")
local many = {}
for index = 1, 2000 do table.insert(many, object("Part"..index,"Part",room,{})) end
room.children = many
result,reference = Origin.Resolve(scene,{{entry(group,"folder")},{},{}})
check(result == room.frame and reference.object == room,"Large nested room changed the selected pivot")
sourceId = nil
result = Origin.Resolve(scene,{{},{},{}})
check(result == "fallback","Empty scene did not use its logical pivot")
print("RRB_LUAU_MASTER_TIMELINE_OK: "..checks.." checks; shared scrubbing, pause/resume/stop, camera restore, errors, virtual origin")
