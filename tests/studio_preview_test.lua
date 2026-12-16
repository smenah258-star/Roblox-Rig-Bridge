--!strict
-- Real-engine assertions, invoked by the disposable Studio round-trip fixture.
return function(modules: Instance, api: any, data: any, scene: Model)
	local Runtime = require(modules.CinematicRuntime)
	local Timeline = require(modules.CinematicTimeline)
	local Validation = require(modules.CinematicValidation)
	local Factory = require(modules.CinematicPreview)
	local Player = require(modules.CinematicPlayer)
	local function same(a: CFrame, b: CFrame)
		local delta = a:ToObjectSpace(b)
		local _, angle = delta:ToAxisAngle()
		assert(delta.Position.Magnitude < .003 and math.abs(angle) < .001, "Preview transform drift")
	end
	local sourceParts, motors = {}, {}
	local bindings = {Actors={},Props={}}
	for _, role in {"Actors","AnimatedProps"} do
		for _, link in scene[role]:GetChildren() do
			if link:IsA("ObjectValue") and link.Value then
				local source = link.Value
				bindings[if role=="Actors" then "Actors" else "Props"][link:GetAttribute("RRB_ObjectId")] = source
				local descendants = source:GetDescendants()
				if source:IsA("BasePart") then table.insert(descendants,source) end
				for _, part in descendants do
					if part:IsA("BasePart") then
						sourceParts[part] = {cf=part.CFrame, anchored=part.Anchored, collide=part.CanCollide, visibility=part.LocalTransparencyModifier}
					elseif part:IsA("Motor6D") then motors[part] = {c0=part.C0,c1=part.C1,transform=part.Transform,enabled=part.Enabled} end
				end
			end
		end
	end
	local camera = workspace.CurrentCamera
	assert(camera, "Studio camera is missing")
	local savedCamera = {cf=camera.CFrame,focus=camera.Focus,fov=camera.FieldOfView,
		mode=camera.FieldOfViewMode,type=camera.CameraType,subject=camera.CameraSubject}
	local function restored()
		assert(not workspace:FindFirstChild("RRB_CinematicPreview"), "Preview clone leaked")
		for part, state in sourceParts do
			same(part.CFrame,state.cf)
			assert(part.Anchored==state.anchored and part.CanCollide==state.collide and part.LocalTransparencyModifier==state.visibility,"Source state changed")
		end
		for motor, state in motors do
			assert(motor.C0==state.c0 and motor.C1==state.c1 and motor.Transform==state.transform and motor.Enabled==state.enabled,"Source motor changed")
		end
		same(camera.CFrame,savedCamera.cf); same(camera.Focus,savedCamera.focus)
		assert(camera.FieldOfView==savedCamera.fov and camera.CameraType==savedCamera.type
			and camera.FieldOfViewMode==savedCamera.mode and camera.CameraSubject==savedCamera.subject,"Studio camera did not restore")
	end
	local origin = api.VirtualOrigin(false)
	local preview = api.Preview()
	local ok, message = pcall(function()
		preview.SetCamera(true)
		preview.Seek(.5)
		local samples = Runtime.Sample(data,.5)
		local clones = workspace:FindFirstChild("RRB_CinematicPreview")
		assert(clones and not clones.Archivable and #clones:GetChildren()==#data.actors+#data.animated_props)
		for _, actor in data.actors do
			local model = clones:FindFirstChild(actor.name)
			assert(model)
			local root = model:FindFirstChild(actor.root_motion.root_part_name,true)
			same(root.CFrame,origin*Runtime.PlayerDelta(data,actor.id)*samples.actors[actor.id].cframe)
			local poses = Runtime.SamplePoses(actor.animation,.5)
			for _, motor in model:GetDescendants() do
				if motor:IsA("Motor6D") then
					same(motor.Part1.CFrame,motor.Part0.CFrame*motor.C0*(poses[motor.Part1:GetAttribute("RRB_PartId")] or CFrame.identity)*motor.C1:Inverse())
				end
			end
		end
		for _, prop in data.animated_props do
			local object = clones:FindFirstChild(prop.name)
			same(if object:IsA("Model") then object:GetPivot() else object.CFrame,origin*samples.animated_props[prop.id].cframe)
		end
		local cameraSample=samples.cameras[data.cameras[1].id]
		same(camera.CFrame,origin*(if cameraSample.player_actor_id then Runtime.PlayerDelta(data,cameraSample.player_actor_id) else CFrame.identity)*cameraSample.cframe)
		assert(math.abs(camera.FieldOfView-samples.cameras[data.cameras[1].id].field_of_view)<1e-5)
		preview.SetCamera(false)
		same(camera.CFrame,savedCamera.cf)
		assert(camera.FieldOfView==savedCamera.fov)
		preview.SetCamera(true)
		preview.Seek(.2); preview.Play(); preview.Tick(.13); preview.Pause()
		assert(math.abs(preview.time-.33)<1e-6)
		preview.Tick(10); assert(math.abs(preview.time-.33)<1e-6)
		preview.Play(); preview.Tick(.12); preview.Pause()
		assert(math.abs(preview.time-.45)<1e-6)
	end)
	api.StopPreview()
	restored()
	assert(ok,tostring(message))

	-- Exercise actual clone/camera cleanup after an Apply exception.
	local fail = false
	local errors = {}
	local injected = Factory({
		runtime={Sample=function(payload,time) if fail then error("intentional sampling failure") end; return Runtime.Sample(payload,time) end,
			SamplePoses=Runtime.SamplePoses, Apply=Runtime.Apply, PlayerDelta=Runtime.PlayerDelta},
		timeline=Timeline,validation=Validation,player=Player,bindRig=require(modules.CinematicPlayback).BindRig,
	})
	local broken = injected.New(data,origin,bindings,function(errorText) table.insert(errors,errorText) end)
	broken.SetCamera(true); broken.Seek(.2)
	assert(workspace:FindFirstChild("RRB_CinematicPreview"))
	fail = true
	broken.Seek(.4)
	assert(broken.state=="STOPPED" and #errors==1)
	broken.Destroy()
	restored()

	-- A missing later actor causes partial Begin cleanup.
	local missing = table.clone(bindings.Actors)
	missing[data.actors[2].id] = nil
	local partial = injected.New(data,origin,{Actors=missing,Props=bindings.Props},function(errorText) table.insert(errors,errorText) end)
	partial.Play()
	assert(partial.state=="STOPPED" and #errors==2)
	partial.Destroy()
	restored()

	-- Standard player helper does not require an origin Part or description.
	local player = Player.Create(origin,nil)
	local count = 0
	for _, object in player:GetDescendants() do if object:IsA("Motor6D") then count += 1 end end
	assert(count==6 and player.PrimaryPart and not player:FindFirstChildWhichIsA("Animator",true))
	player:Destroy()
	local generic = Player.FromBindings(data.actors[1],origin)
	assert(generic.PrimaryPart and not generic:FindFirstChildWhichIsA("Animator",true))
	local genericParts = 0
	for _, object in generic:GetDescendants() do if object:IsA("BasePart") then genericParts += 1 end end
	assert(genericParts==#data.actors[1].part_bindings)
	generic:Destroy()
	local keys = data.cameras[1].keyframes
	keys[2].cut = true
	local held = Runtime.Sample(data,(keys[1].time+keys[2].time)/2).cameras[data.cameras[1].id]
	assert((held.cframe.Position-CFrame.new(table.unpack(keys[1].cframe)).Position).Magnitude < 1e-6)
	assert(math.abs(held.field_of_view-keys[1].field_of_view)<1e-6)
	keys[2].cut = nil
	print("RRB_STUDIO_MASTER_PREVIEW_OK: actors, props, root, camera/FOV scrub; pause/resume/stop; camera restore; errors; source preservation")
end
