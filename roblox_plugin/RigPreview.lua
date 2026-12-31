--!strict
-- Local clips reuse the cinematic clock and disposable Motor6D playback.
local RigPreview = {}
local ACTOR_ID = "standalone_rig"

function RigPreview.Duration(sequence: KeyframeSequence): number
	local duration = 0
	for _, frame in sequence:GetKeyframes() do duration = math.max(duration, frame.Time) end
	return duration
end

local function prepare(model: Instance, sequence: KeyframeSequence, tr: (string, string) -> string, playback: any): any
	local partIds, motors, children = {}, {}, {}
	local count = 0
	for _, joint in model:GetDescendants() do
		local link = if joint:IsA("Bone") then playback.BoneLink(joint, model) elseif joint:IsA("Motor6D") then joint else nil
		if not link then continue end
		local parent, child = link.Part0, link.Part1
		-- Skip external links as the isolated clone does.
		if not parent or not child or (parent ~= model and not parent:IsDescendantOf(model)) or not child:IsDescendantOf(model) then continue end
		assert(not motors[child], tr("В риге несколько Motor6D управляют одной частью.", "Multiple Motor6Ds drive the same part."))
		motors[child] = joint
		for _, part in {parent, child} do
			if not partIds[part] then
				count += 1
				partIds[part] = tostring(count)
			end
		end
		local siblings = children[parent] or {}
		-- Full paths disambiguate matching names on separate branches.
		if siblings[child.Name] == nil then siblings[child.Name] = child else siblings[child.Name] = false end
		children[parent] = siblings
	end
	assert(count > 0, tr("У выбранной модели нет связанных Motor6D.", "The selected model has no connected Motor6Ds."))
	local root: BasePart? = nil
	for part in partIds do
		if not motors[part] then
			assert(not root, tr("В риге несколько корней Motor6D.", "The rig has multiple Motor6D roots."))
			root = part
		end
	end
	assert(root, tr("Корень Motor6D не найден.", "Could not find the Motor6D root."))
	local previewRoot = root

	local frames = {}
	for index, frame in sequence:GetKeyframes() do table.insert(frames, {frame = frame, index = index}) end
	assert(#frames > 0, tr("В анимации нет ключевых кадров.", "The animation has no keyframes."))
	table.sort(frames, function(a, b)
		if a.frame.Time == b.frame.Time then return a.index < b.index end
		return a.frame.Time < b.frame.Time
	end)
	local tracks = {}
	local function collect(poses: {Instance}, parent: BasePart, time: number, top: boolean)
		for _, pose in poses do
			if not pose:IsA("Pose") then continue end
			if top and pose.Name == previewRoot.Name then
				collect(pose:GetSubPoses(), previewRoot, time, false)
				continue
			end
			local part = children[parent] and children[parent][pose.Name]
			if part then
				-- Weight-zero containers still define the paths of their descendants.
				if pose.Weight ~= 0 then
					local id = partIds[part]
					local track = tracks[id] or {}
					local key = {time = time, cframe = pose.CFrame, style = pose.EasingStyle.Name, direction = pose.EasingDirection.Name}
					if track[#track] and track[#track].time == time then track[#track] = key else table.insert(track, key) end
					tracks[id] = track
				end
				collect(pose:GetSubPoses(), part, time, false)
			end
		end
	end
	for _, entry in frames do collect(entry.frame:GetPoses(), previewRoot, entry.frame.Time, true) end
	assert(next(tracks), tr("Позы клипа не совпадают со скелетом выбранной модели.", "The clip poses do not match the selected skeleton."))
	return {root = previewRoot, partIds = partIds, tracks = tracks, duration = frames[#frames].frame.Time}
end

local function easing(alpha: number, key: any, tweenService: TweenService): number
	if alpha <= 0 or alpha >= 1 or key.style == "Linear" then return alpha end
	if key.style == "Constant" then
		if key.direction == "Out" then return 1 end
		return if key.direction == "InOut" and alpha >= 0.5 then 1 else 0
	end
	local style = Enum.EasingStyle[if key.style == "CubicV2" then "Cubic" else key.style]
	if not style then return alpha end
	local direction = Enum.EasingDirection[key.direction] or Enum.EasingDirection.In
	return tweenService:GetValue(alpha, style, direction)
end

function RigPreview.Compile(model: Model, sequence: KeyframeSequence, translate: ((string, string) -> string)?): any
	local Timeline = require(script.Parent:WaitForChild("CinematicTimeline"))
	local Playback = require(script.Parent:WaitForChild("CinematicPlayback"))
	local tweenService = game:GetService("TweenService")
	local tr = translate or function(_russian: string, english: string): string return english end
	local clip = prepare(model, sequence, tr, Playback)
	local data = {
		name = sequence.Name, duration = clip.duration, cameras = {},
		actors = {{id = ACTOR_ID, name = model.Name, role = "ACTOR", animation = {root_part_id = clip.partIds[clip.root], keyframes = {}}}},
		animated_props = {},
	}
	local runtime = {}
	function runtime.Sample()
		return {actors = {[ACTOR_ID] = {cframe = CFrame.identity}}}
	end
	function runtime.SamplePoses(_, time: number)
		local poses = {}
		for id, track in clip.tracks do
			local a, b, alpha = Timeline.Interval(track, time)
			poses[id] = a.cframe:Lerp(b.cframe, easing(alpha, a, tweenService))
		end
		return poses
	end
	clip.data, clip.runtime = data, runtime
	return clip
end

function RigPreview.New(model: Model, sequence: KeyframeSequence, onError: ((string) -> ())?, translate: ((string, string) -> string)?): any
	local Timeline = require(script.Parent:WaitForChild("CinematicTimeline"))
	local Playback = require(script.Parent:WaitForChild("CinematicPlayback"))
	local runService = game:GetService("RunService")
	local tr = translate or function(_russian: string, english: string): string return english end
	local clip = RigPreview.Compile(model, sequence, tr)
	local data, runtime = clip.data, clip.runtime
	local clipBelongsToModel = sequence:IsDescendantOf(model)
	local function hasSource()
		return model.Parent and sequence.Parent and (not clipBelongsToModel or sequence:IsDescendantOf(model))
	end
	local active = nil
	local controller = Timeline.New(clip.duration, {
		begin = function()
			assert(hasSource(), tr("Риг или клип больше недоступен.", "The rig or clip is no longer available."))
			assert(runService:IsEdit(), tr("Просмотр доступен в режиме редактирования Studio.", "Preview is available in Studio Edit mode."))
			local anchor = clip.root.CFrame
			active = Playback.NewPrivate(data, anchor, {Actors = {[ACTOR_ID] = model}, Props = {}, SourceAnchor = anchor}, runtime,
				{EditPreview = true, PartIds = clip.partIds})
		end,
		apply = function(time: number)
			assert(hasSource(), tr("Риг или клип больше недоступен.", "The rig or clip is no longer available."))
			active.Apply(time)
		end,
		restore = function()
			local session = active
			active = nil
			if session then session.Restore() end
		end,
		error = onError,
	})
	controller.loop = sequence.Loop
	local connection = runService.Heartbeat:Connect(function(delta)
		if controller.active then
			if not runService:IsEdit() or not hasSource() or not active.Folder.Parent then controller.Stop(); return end
			local ok, problem = pcall(active.EnforceVisibility)
			if not ok then
				controller.Stop()
				if onError then onError(tostring(problem)) end
				return
			end
		end
		local playing=controller.state=="PLAYING"
		controller.Tick(delta)
		if playing and controller.state=="PAUSED" and controller.time>=controller.duration then controller.Stop() end
	end)
	function controller.Destroy()
		connection:Disconnect()
		controller.Stop()
	end
	return controller
end

return RigPreview
