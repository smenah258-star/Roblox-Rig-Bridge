--!strict
local function bridgeText(ru: string, en: string): string
	local owner = script and script.Parent
	return if owner and owner:GetAttribute("RRB_Language") == "ru" then ru else en
end
-- Shared clock and sound cues for Studio preview and in-game playback.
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

-- One cue cursor per local view. Only IDs and timing belong to SceneData.
-- Loading is asynchronous; late or streaming viewers join at the current time.
function Timeline.Sounds(data: any, previewWidget: PluginGui?, sources: any?)
	local tracks=data.sounds
	local nextIndex,last,shown,camera=1,nil,nil,nil
	local active: any={}
	local pending: any={}
	local self: any={}
	local function discard(item)
		if item.sound then
			local sound=item.sound
			item.sound=nil
			pcall(function() sound:Stop() end)
			pcall(function() sound:Destroy() end)
		end
	end
	function self.Clear()
		for _,item in active do discard(item) end
		table.clear(active)
		table.clear(pending)
		nextIndex,last=1,nil
	end
	local function step(item, now, speed)
		local cue=item.cue
		local sound=item.sound
		if not sound then
			local original=sources and sources[cue.asset_id]
			if sources and (not original or not original.Parent or not original.IsLoaded) then return true end
			sound=Instance.new("Sound")
			item.sound=sound
			sound.Name="RRB · "..cue.name
			sound.Volume=cue.volume
			sound.SoundId=if original then original.SoundId else cue.asset_id
			sound.Looped=cue.looped==true
			sound.Parent=previewWidget or game:GetService("SoundService")
		end
		if now<item.start or not sound.IsLoaded then return true end
		local rate=cue.speed or 1
		local position=cue.offset+(now-item.start)*rate
		if sound.TimeLength>0 and position>=sound.TimeLength then
			if not cue.looped then return false end
			position%=sound.TimeLength
		end
		if item.speed~=speed then sound.PlaybackSpeed=speed*rate; item.speed=speed end
		if not item.started then
			sound.TimePosition=position
			sound:Play()
			item.started=true
		elseif not sound.Playing then
			return false
		elseif math.abs(sound.TimePosition-position)>.12 then
			sound.TimePosition=position
		end
		return true
	end
	function self.Update(now: number, speed: number, visual: boolean, hasCamera: boolean)
		if last and now<last then self.Clear() end
		if last and (visual~=shown or hasCamera~=camera) then
			-- Switching shots should not restart the shared audio bed.
			for i=#active,1,-1 do
				local item=active[i]
				if not (if item.cue.channel=="CAMERA" then hasCamera else visual) then
					discard(item)
					pending[item.cue]=nil
					table.remove(active,i)
				end
			end
			if (visual and not shown) or (hasCamera and not camera) then nextIndex=1 end
		end
		last,shown,camera=now,visual,hasCamera
		while nextIndex<=#tracks do
			local cue=tracks[nextIndex]
			local start=(cue.frame-data.frame_start)/data.fps
			if start>now+.75*speed then break end
			nextIndex+=1
			local finish=(cue.end_frame-data.frame_start)/data.fps
			if finish>now and cue.volume>0 and not pending[cue] and (if cue.channel=="CAMERA" then hasCamera else visual) then
				pending[cue]=true
				table.insert(active,{cue=cue,start=start,finish=finish})
			end
		end
		for i=#active,1,-1 do
			local item=active[i]
			local keep=false
			if now<item.finish then
				local ok,playing=pcall(step,item,now,speed)
				if ok then keep=playing else
					(warn or print)("[Rig Bridge] "..item.cue.name.." · "..tostring(playing))
				end
			end
			if not keep then discard(item); table.remove(active,i) end
		end
	end
	return self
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
	local function draw(seeking: boolean?): boolean
		return guarded(function()
			if not self.active then
				self.active = true -- Cleanup also runs if begin fails halfway.
				hooks.begin()
			end
			hooks.apply(self.time, self.camera, seeking)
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
		if draw(true) then changed() end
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
