--!strict
-- Edit-mode preview uses disposable geometry and direct Motor6D pose math.
-- Source Anchored/CanCollide/CFrames/Motor6Ds never change. Only local visibility
-- and the Studio camera are temporarily overridden and always restored.
return function(deps: any): any
	local Preview = {}
	local Runtime, Timeline = deps.runtime, deps.timeline
	local function t(ru: string, en: string): string
		return if deps.locale then deps.locale.t(ru, en) else en
	end
	local function session(data: any, anchor: CFrame, bindings: any): any
		local visibility = deps.newMask()
		local self: any = { folder = nil, pending = {}, actors = {}, props = {}, camera = nil,
			EnforceVisibility = visibility.EnforceVisibility }
		local function cloneForPreview(source: Instance?, factory: any): Instance
			local clone = if source then source:Clone() else factory()
			assert(clone, t("Для предпросмотра включите Archivable у объекта.", "Enable Archivable on the object to preview it."))
			table.insert(self.pending, clone)
			return clone
		end
		local function sanitize(model: Instance)
			local objects = model:GetDescendants()
			if model:IsA("BasePart") then table.insert(objects, model) end
			for _, object in objects do
				if object:IsA("LuaSourceContainer") or object:IsA("Animator")
					or object:IsA("ProximityPrompt") or object:IsA("ClickDetector") then object:Destroy()
				elseif object:IsA("BasePart") then
					object.Anchored, object.CanCollide, object.CanTouch, object.CanQuery = true, false, false, false
					object.LocalTransparencyModifier = 0
				elseif object:IsA("Humanoid") then
					object.DisplayDistanceType = Enum.HumanoidDisplayDistanceType.None
				elseif object:IsA("Motor6D") then object.Enabled = false end
			end
		end
		function self.Begin()
			assert(game:GetService("RunService"):IsEdit(), t("Завершите тестовый запуск для предпросмотра в Studio.", "Stop Play Test to preview in Studio."))
			self.folder = Instance.new("Folder")
			self.folder.Name = "RRB_CinematicPreview"
			self.folder.Archivable = false
			self.folder:SetAttribute("RRB_TemporaryPreview", true)
			local sources = {}
			for _, actor in data.actors do
				local source = bindings.Actors[actor.id]
				assert(source or actor.role == "PLAYER_PLACEHOLDER", t("Нет персонажа для предпросмотра: ", "Missing actor for preview: ") .. actor.name)
				local clone = cloneForPreview(source, function() return deps.player.FromBindings(actor, anchor) end)
				sanitize(clone)
				clone.Parent = self.folder
				local skeleton = deps.bindRig(clone, actor, t)
				skeleton:PrepareVisual()
				local root = skeleton.root
				local rest = {}
				for _, part in skeleton.parts do
					if not skeleton.reached[part] then rest[part] = root.CFrame:ToObjectSpace(part.CFrame) end
				end
				skeleton.data, skeleton.rest, skeleton.delta = actor, rest, Runtime.PlayerDelta(data,actor.id)
				table.insert(self.actors, skeleton)
				if source then sources[source] = true end
			end
			for _, prop in data.animated_props do
				local source = bindings.Props[prop.id]
				assert(source, t("Нет предмета для предпросмотра: ", "Missing prop for preview: ") .. prop.name)
				local clone = cloneForPreview(source, nil)
				sanitize(clone)
				clone.Parent = self.folder
				local layout=Runtime.PropLayout(clone,prop,t)
				table.insert(self.props, {data=prop, object=clone, layout=layout, move=Runtime.PropMover(clone,layout)})
				sources[source] = true
			end
			if deps.placement then
				local auto,offset = deps.placement.Settings(deps.placement.Read(bindings.Settings))
				anchor = if auto then deps.placement.Raise(anchor,anchor,data,self,Runtime,bindings,data,nil) else anchor*offset
			end
			-- Clone first, so the copy keeps the original effects and material settings.
			for source in sources do visibility.Hide(source) end
			self.folder.Parent = workspace
		end
		function self.RestoreCamera()
			local saved = self.camera
			if not saved then return end
			if saved.object.Parent then
				local errors = {}
				local function restore(property: string, value: any)
					local ok, message = pcall(function() saved.object[property] = value end)
					if not ok then table.insert(errors, tostring(message)) end
				end
				-- Restore each field even if another setter fails or its subject was deleted.
				restore("CameraType", saved.type)
				restore("CameraSubject", saved.subject)
				restore("FieldOfViewMode", saved.mode)
				restore("FieldOfView", saved.fov)
				restore("CFrame", saved.cframe)
				restore("Focus", saved.focus)
				if #errors > 0 then error(table.concat(errors, "; "), 0) end
			end
			self.camera = nil
		end
		function self.Apply(time: number, useCamera: boolean)
			local samples = Runtime.Sample(data, time)
			for _, actor in self.actors do
				local poses = Runtime.SamplePoses(actor.data.animation, time)
				actor:Apply(anchor*actor.delta*samples.actors[actor.data.id].cframe, poses)
				for part, offset in actor.rest do part.CFrame = actor.root.CFrame*offset end
			end
			for _, prop in self.props do
				local sample = samples.animated_props[prop.data.id]
				prop.move(anchor*sample.cframe,sample.scale)
			end
			if useCamera and #data.cameras > 0 then
				local camera = workspace.CurrentCamera
				assert(camera, t("Камера Studio отсутствует.", "Studio camera is missing."))
				if self.camera and self.camera.object ~= camera then self.RestoreCamera() end
				if not self.camera then
					self.camera = {object=camera, type=camera.CameraType, subject=camera.CameraSubject,
						mode=camera.FieldOfViewMode, fov=camera.FieldOfView, cframe=camera.CFrame, focus=camera.Focus}
				end
				Runtime.Apply(data, samples, anchor, {Camera=camera})
			else self.RestoreCamera() end
		end
		function self.Restore()
			local errors = {}
			local function attempt(callback: () -> ())
				local ok, message = pcall(callback)
				if not ok then table.insert(errors,tostring(message)) end
			end
			attempt(self.RestoreCamera)
			attempt(function() if self.folder then self.folder:Destroy(); self.folder = nil end end)
			for _, clone in self.pending do attempt(function() clone:Destroy() end) end
			attempt(visibility.Restore)
			self.pending = {}
			self.actors, self.props = {}, {}
			if #errors > 0 then error(table.concat(errors, "; "), 0) end
		end
		return self
	end
	function Preview.New(data: any, anchor: any, bindings: any, onError: any): any
		data = deps.validation.Normalize(data, t)
		local active: any = nil
		local sounds = if data.sounds then Timeline.Sounds(data) else nil
		local controller = Timeline.New(Timeline.Duration(data), {
			begin = function()
				active = if deps.session then deps.session(data,anchor,bindings) else session(data,anchor,bindings)
				active.Begin()
			end,
			apply = function(time: number, camera: boolean) active.Apply(time,camera) end,
			changed = function(state)
				if sounds then
					if state.state=="PLAYING" then sounds.Update(state.time,state.speed,true,true)
					else sounds.Clear() end
				end
			end,
			restore = function() if active then active.Restore(); active = nil end end,
			error = onError,
		})
		local function tick(delta: number)
			if controller.active and active and active.EnforceVisibility then
				local ok, problem = pcall(active.EnforceVisibility)
				if not ok then
					controller.Stop()
					if onError then onError(tostring(problem)) end
					return
				end
			end
			controller.Tick(delta)
		end
		local connection
		if deps.connect then
			connection = deps.connect(tick)
		else
			local runService = game:GetService("RunService")
			connection = runService.Heartbeat:Connect(function(delta)
				if runService:IsEdit() then
					tick(delta)
				elseif controller.active then
					controller.Stop()
				end
			end)
		end
		function controller.Destroy()
			connection:Disconnect()
			controller.Stop()
		end
		return controller
	end
	return Preview
end
