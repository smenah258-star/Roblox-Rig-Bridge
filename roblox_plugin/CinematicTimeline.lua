--!strict
local function bridgeText(ru: string, en: string): string
	local owner = script and script.Parent
	return if owner and owner:GetAttribute("RRB_Language") == "ru" then ru else en
end
-- One clock for edit-mode preview. No engine services or AnimationTracks.
local Timeline = {}
-- Blender serializes time to nine decimals. Seeking frame/fps can land a
-- fraction of a nanosecond before the stored cut; treat those as the same key.
local KEY_TIME_EPSILON = 1e-9

function Timeline.Duration(data: any): number
	local duration = if data.frame_end and data.frame_start and data.fps then (data.frame_end-data.frame_start)/data.fps else 0
	local function include(track: any)
		if track and track.keyframes and #track.keyframes > 0 then
			duration = math.max(duration, track.keyframes[#track.keyframes].time)
		end
	end
	for _, actor in data.actors do include(actor.animation); include(actor.root_motion) end
	for _, prop in data.animated_props do include(prop) end
	for _, camera in data.cameras do include(camera) end
	return duration
end

-- One forward-only cursor per playback. A seek in the editor never creates one.
-- Binary search skips history when a viewer joins a running show.
function Timeline.Events(data: any, skipThrough: number?): (number, (any, number) -> (), () -> boolean) -> ()
	local events, fps, first = data.events, data.fps, data.frame_start
	local nextIndex = 1
	if skipThrough and skipThrough > 0 then
		local hi = #events + 1
		while nextIndex < hi do
			local mid = math.floor((nextIndex + hi)/2)
			if (events[mid].frame-first)/fps <= skipThrough + KEY_TIME_EPSILON then nextIndex=mid+1 else hi=mid end
		end
	end
	return function(now, emit, alive)
		while nextIndex <= #events and alive() do
			local event = events[nextIndex]
			local seconds = (event.frame-first)/fps
			if now + KEY_TIME_EPSILON < seconds then break end
			nextIndex += 1 -- consume before user code can stop or replace this playback
			emit(event, seconds)
		end
	end
end

-- Module state belongs to one client VM. Subscriptions are owned by the
-- caller, never attached to a RemoteEvent or to each individual marker.
local listeners: any = {}
function Timeline.Listen(scene: string, name: string, callback: any)
	local item = {scene=scene, callback=callback}
	local group = listeners[name] or {}
	listeners[name] = group
	table.insert(group,item)
	return function()
		local index = table.find(group,item)
		if index then table.remove(group,index) end
		if #group==0 and listeners[name]==group then listeners[name]=nil end
	end
end

function Timeline.Invoke(callback: any, context: any, event: any, seconds: number)
	local copy = table.clone(event)
	copy.time = seconds
	local ok, problem = pcall(callback, context, copy)
	if not ok then
		local report = warn or print
		report(("[Rig Bridge] %s · %s @ %d · %s"):format(context.SceneName,event.name,event.frame,tostring(problem)))
	end
end

function Timeline.Local(context: any, event: any, seconds: number, alive: () -> boolean)
	local group = listeners[event.name]
	if not group then return end
	for _,item in table.clone(group) do
		if not alive() then break end
		if item.scene==context.SceneId or item.scene==context.SceneName then
			Timeline.Invoke(item.callback,context,event,seconds)
		end
	end
end

function Timeline.Interval(keys: any, time: number): (any, any, number)
	if #keys == 0 then error(bridgeText("На таймлайне нет кадров", "No keyframes on the timeline")) end
	local low, high = 1, #keys
	while low < high do
		local middle = math.floor((low + high + 1) / 2)
		if keys[middle].time <= time + KEY_TIME_EPSILON then low = middle else high = middle - 1 end
	end
	local a, b = keys[low], keys[math.min(low + 1, #keys)]
	if b.cut and time < b.time then return a, b, 0 end
	return a, b, if b.time > a.time then math.clamp((time-a.time)/(b.time-a.time), 0, 1) else 0
end

function Timeline.New(duration: number, hooks: any): any
	local self: any = { time = 0, duration = duration, speed = 1, loop = false,
		state = "STOPPED", camera = false, active = false }
	local function changed()
		if hooks.changed then hooks.changed(self) end
	end
	function self.Stop()
		local wasActive = self.active
		self.active, self.state, self.time = false, "STOPPED", 0
		if wasActive then
			local ok, message = pcall(hooks.restore)
			if not ok and hooks.error then hooks.error(tostring(message)) end
		end
		changed()
	end
	local function guarded(callback: () -> ())
		local ok, message = pcall(callback)
		if not ok then
			self.Stop()
			if hooks.error then hooks.error(tostring(message)) end
		end
		return ok
	end
	local function draw(): boolean
		return guarded(function()
			if not self.active then
				self.active = true -- Cleanup also runs if begin fails halfway.
				hooks.begin()
			end
			hooks.apply(self.time, self.camera)
		end)
	end
	function self.Play()
		if self.time >= self.duration and self.duration > 0 then self.time = 0 end
		self.state = "PLAYING"
		if draw() then changed() end
	end
	function self.Pause()
		if self.state == "PLAYING" then self.state = "PAUSED"; changed() end
	end
	function self.Seek(time: number)
		assert(type(time) == "number" and time == time and math.abs(time) < math.huge, bridgeText("Некорректное время таймлайна", "Invalid timeline time"))
		self.time = math.clamp(time, 0, self.duration)
		self.state = "PAUSED"
		if draw() then changed() end
	end
	function self.SeekFraction(fraction: number) self.Seek(math.clamp(fraction, 0, 1)*self.duration) end
	function self.SetCamera(enabled: boolean)
		self.camera = enabled
		if self.active then guarded(function() hooks.apply(self.time, enabled) end) end
		changed()
	end
	function self.SetSpeed(speed: number)
		assert(type(speed) == "number" and speed > 0 and speed < math.huge, bridgeText("Некорректная скорость просмотра", "Invalid playback speed"))
		self.speed = speed
		changed()
	end
	function self.Tick(delta: number)
		if self.state ~= "PLAYING" then return end
		assert(type(delta) == "number" and delta >= 0 and delta < math.huge, bridgeText("Некорректный шаг времени", "Invalid time step"))
		self.time += delta*self.speed
		if self.time >= self.duration then
			if self.loop and self.duration > 0 then self.time %= self.duration
			else self.time, self.state = self.duration, "PAUSED" end
		end
		if draw() then changed() end
	end
	return self
end

return Timeline
