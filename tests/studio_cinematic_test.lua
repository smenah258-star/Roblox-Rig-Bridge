--!strict
-- Explicit test-plugin helper. Run only in a disposable blank Studio place.
return function(deps: any, api: any)
	assert(api, "Cinematic modules are missing")
	local Selection = game:GetService("Selection")
	local HttpService = game:GetService("HttpService")
	local testRoot: Model? = nil
	local testScene: Model? = nil
	local imported: Instance? = nil
	local savedSelection = {}
	local function same(a: CFrame, b: CFrame)
		local delta = a:ToObjectSpace(b)
		local _, angle = delta:ToAxisAngle()
		assert(delta.Position.Magnitude < 0.002 and math.abs(angle) < 0.001, "CFrame round-trip drift")
	end
	local function setup()
		assert(not testRoot, "Fixture already exists; use Cleanup first")
		savedSelection = Selection:Get()
		local root = Instance.new("Model")
		root.Name = "RRB_CINEMATIC_TEST_FIXTURE"
		root.Parent = workspace
		testRoot = root
		local origin = CFrame.new(8300,25,-4200) * CFrame.Angles(0.31,1.1,-0.17)
		testScene = api.CreateScene()
		testScene.Name = "RRB_CINEMATIC_TEST_SCENE"
		local function rig(name: string, x: number): Model
			local model = Instance.new("Model")
			model.Name = name
			model.Parent = root
			local a, b = Instance.new("Part"), Instance.new("Part")
			a.Name, a.Size, a.CFrame, a.Anchored = "Root", Vector3.new(2,2,2), origin*CFrame.new(x,2,0), true
			b.Name, b.Size, b.CFrame, b.Anchored = "Child", Vector3.new(1,2,1), origin*CFrame.new(x,4,0), true
			a.Parent, b.Parent = model, model
			local motor = Instance.new("Motor6D")
			motor.Name, motor.Part0, motor.Part1 = "Joint", a, b
			motor.C0, motor.C1 = CFrame.new(0,1,0), CFrame.new(0,-1,0)
			motor.Parent = a
			model.PrimaryPart = a
			return model
		end
		local a, b = rig("Player",0), rig("ActorB",5)
		Selection:Set({a,b})
		api.AddSelection("Actors")
		local room = Instance.new("Model")
		room.Name, room.Parent = "Room", root
		local nested = Instance.new("Model")
		nested.Name, nested.Parent = "NestedWalls", room
		local floor, wall = Instance.new("Part"), Instance.new("Part")
		floor.Name, floor.Size, floor.CFrame = "Floor", Vector3.new(20,1,20), origin*CFrame.new(0,-0.5,0)
		wall.Name, wall.Size, wall.CFrame = "Wall", Vector3.new(20,8,1), origin*CFrame.new(0,3,-8)
		floor.Parent, wall.Parent = room, nested
		room.WorldPivot = origin
		local logic = Instance.new("Script")
		logic.Name, logic.Enabled, logic.Parent = "ShouldNeverExport", false, floor
		local before = {floor.CFrame, floor.Anchored, floor.CanCollide, floor:GetAttributes()}
		Selection:Set({room,nested,floor})
		api.AddSelection("Environment")
		local prop = Instance.new("Part")
		prop.Name, prop.CFrame, prop.Parent = "TestProp", origin*CFrame.new(2,2,-6), root
		Selection:Set({prop})
		api.AddSelection("Environment")
		api.AddSelection("AnimatedProps")
		for _, link in (testScene :: Model).Environment:GetChildren() do
			assert(not link:IsA("ObjectValue") or link.Value ~= prop, "Explicit prop remained in Environment")
		end
		assert(not testScene:FindFirstChild("SceneOrigin") and not testScene:FindFirstChild("Cameras"))
		same(api.VirtualOrigin(false), origin)
		local validation = api.Validate()
		assert(#validation.errors == 0, table.concat(validation.errors,"\n"))
		local payload = api.Serialize()
		assert(#payload.cameras == 0 and payload.export_camera == false and payload.events == nil)
		assert(#payload.actors == 2 and #payload.environment.nodes == 4 and #payload.animated_props == 1)
		assert(floor.CFrame == before[1] and floor.Anchored == before[2] and floor.CanCollide == before[3])
		assert(next(floor:GetAttributes()) == nil, "Static source attributes were modified")
		assert(not floor:FindFirstChildWhichIsA("AnimationController",true), "Controller was added to environment")
		for _, actor in payload.actors do
			local model = if actor.name == "Player" then a else b
			for _, part in actor.rig.parts do
				same(origin * CFrame.new(table.unpack(part.cframe)), (model:FindFirstChild(part.name) :: BasePart).CFrame)
			end
		end
		for _, node in payload.environment.nodes do
			assert(node.class_name == "Model" or node.class_name == "Part", "Runtime logic leaked into geometry")
			assert(math.abs(node.local_transform[1]) < 30, "Absolute room coordinates leaked")
		end
		assert(#deps.inspectRig(a).motors == 1)
		local relocated = CFrame.new(-2700,123,9910)*CFrame.Angles(-.2,-1.2,.4)
		local delta = relocated*origin:Inverse()
		root:PivotTo(delta*root:GetPivot())
		same(api.VirtualOrigin(false), relocated)
		local moved = api.Serialize()
		for index, actor in moved.actors do
			for i, part in actor.rig.parts do same(CFrame.new(table.unpack(part.cframe)), CFrame.new(table.unpack(payload.actors[index].rig.parts[i].cframe))) end
		end
		root:PivotTo(delta:Inverse()*root:GetPivot())
		print("RRB_STUDIO_LOCAL_CINEMATIC_OK: references, nested dedup, transforms, non-destructive export")
		return payload
	end
	local function checkReturn(payload: any)
		assert(testScene, "Send fixture first")
		Selection:Set({testScene})
		assert(#payload.actors == 2 and #payload.cameras == 1 and #payload.animated_props == 1)
		assert(payload.environment == nil and payload.coordinate_space == "SCENE_LOCAL")
		imported = api.ImportAnimation(payload)
		local saved = imported:FindFirstChild("SceneData") :: ModuleScript
		assert(saved and #saved.Source < 200000 and saved:GetAttribute("RRB_StorageVersion") == 1)
		local decoded = require(saved)
		assert(decoded.scene_id == payload.scene_id and #decoded.actors == #payload.actors)
		assert(#decoded.cameras[1].keyframes == #payload.cameras[1].keyframes)
		assert(decoded.cameras[1].keyframes[1].field_of_view == payload.cameras[1].keyframes[1].field_of_view)
		local sequences = 0
		for _, child in imported:GetChildren() do
			if child:IsA("KeyframeSequence") then
				sequences += 1
				local keys = child:GetKeyframes()
				assert(keys[1].Time == 0 and math.abs(keys[#keys].Time-payload.duration) < 1e-5)
			end
		end
		assert(sequences == 2)
		require(script.Parent.StudioPreviewTest)(script.Parent, api, payload, testScene)
		print("RRB_STUDIO_BLENDER_STUDIO_ROUNDTRIP_OK")
	end
	local runner = {Setup=setup, CheckReturn=checkReturn}
	function runner.Cleanup()
		api.StopPreview()
		if imported then imported:Destroy(); imported = nil end
		if testRoot then testRoot:Destroy(); testRoot = nil end
		if testScene then testScene:Destroy(); testScene = nil end
		Selection:Set(savedSelection)
	end
	if not deps.plugin then return runner end
	local toolbar = deps.plugin:CreateToolbar("RRB Cinematic Tests")
	local send = toolbar:CreateButton("RRB_TestSend","Create an isolated round-trip fixture in a blank place","","1 Send Fixture")
	local pull = toolbar:CreateButton("RRB_TestPull","After Blender import/export, validate the actual return payload","","2 Check Return")
	local cleanup = toolbar:CreateButton("RRB_TestCleanup","Remove only this test's generated fixture and output","","3 Cleanup")
	send.Click:Connect(function()
		local ok, message = pcall(function()
			local payload = setup()
			deps.request({Url=deps.endpoint.."/v1/scenes",Method="POST",
				Headers={["Content-Type"]="application/json"},Body=HttpService:JSONEncode(payload)})
			print("In Blender: Import Cinematic Scene, Create Cinematic Camera, animate, then Export Cinematic Animation")
		end)
		if not ok then warn(message) end
	end)
	pull.Click:Connect(function()
		local ok, message = pcall(function()
			local payload = deps.request({Url=deps.endpoint.."/v1/cinematics/latest",Method="GET"})
			checkReturn(payload)
		end)
		if not ok then warn(message) end
	end)
	cleanup.Click:Connect(runner.Cleanup)
	return runner
end
