--!strict
local function bridgeText(ru: string, en: string): string
	local owner = script and script.Parent
	return if owner and owner:GetAttribute("RRB_Language") == "ru" then ru else en
end
-- Shared standard player staging rig; no asset/description pipeline.
local Player = {}
function Player.Create(origin: CFrame, source: Model?): Model
	local model: Model
	if source then
		model = source:Clone() :: Model
		assert(model, bridgeText("Риг не клонируется; включите Archivable или выберите другой шаблон", "Could not clone the rig. Enable Archivable or choose another template."))
		for _, child in model:GetDescendants() do
			if child:IsA("Animator") or child:IsA("AnimationController") or child:IsA("LuaSourceContainer") or child:IsA("ProximityPrompt") or child:IsA("ClickDetector") then
				child:Destroy()
			else
				child:SetAttribute("RRB_PartId", nil)
				child:SetAttribute("RRB_MotorId", nil)
			end
		end
		model:SetAttribute("RRB_RigId", nil)
	else
		-- Standard R6 joint bases; no HumanoidDescription/asset request.
		model = Instance.new("Model")
		local parts = {}
		local function part(name: string, size: Vector3, position: Vector3): BasePart
			local p = Instance.new("Part")
			p.Name, p.Size, p.CFrame = name, size, origin * CFrame.new(position)
			p.Anchored, p.CanCollide = true, false
			p.Parent = model
			parts[name] = p
			return p
		end
		local root = part("HumanoidRootPart", Vector3.new(2, 2, 1), Vector3.new(0, 3, 0))
		root.Transparency = 1
		part("Torso", Vector3.new(2, 2, 1), Vector3.new(0, 3, 0))
		part("Head", Vector3.new(2, 1, 1), Vector3.new(0, 4.5, 0))
		part("Left Arm", Vector3.new(1, 2, 1), Vector3.new(-1.5, 3, 0))
		part("Right Arm", Vector3.new(1, 2, 1), Vector3.new(1.5, 3, 0))
		part("Left Leg", Vector3.new(1, 2, 1), Vector3.new(-0.5, 1, 0))
		part("Right Leg", Vector3.new(1, 2, 1), Vector3.new(0.5, 1, 0))
		local rootBasis = CFrame.new(0, 0, 0, -1, 0, 0, 0, 0, 1, 0, 1, 0)
		local leftBasis, rightBasis = CFrame.Angles(0, -math.pi/2, 0), CFrame.Angles(0, math.pi/2, 0)
		local function motor(name: string, a: string, b: string, c0: CFrame, c1: CFrame)
			local m = Instance.new("Motor6D")
			m.Name, m.Part0, m.Part1, m.C0, m.C1 = name, parts[a], parts[b], c0, c1
			m.Parent = parts[a]
		end
		motor("RootJoint", "HumanoidRootPart", "Torso", rootBasis, rootBasis)
		motor("Neck", "Torso", "Head", CFrame.new(0, 1, 0)*rootBasis, CFrame.new(0, -0.5, 0)*rootBasis)
		motor("Left Shoulder", "Torso", "Left Arm", CFrame.new(-1, 0.5, 0)*leftBasis, CFrame.new(0.5, 0.5, 0)*leftBasis)
		motor("Right Shoulder", "Torso", "Right Arm", CFrame.new(1, 0.5, 0)*rightBasis, CFrame.new(-0.5, 0.5, 0)*rightBasis)
		motor("Left Hip", "Torso", "Left Leg", CFrame.new(-1, -1, 0)*leftBasis, CFrame.new(-0.5, 1, 0)*leftBasis)
		motor("Right Hip", "Torso", "Right Leg", CFrame.new(1, -1, 0)*rightBasis, CFrame.new(0.5, 1, 0)*rightBasis)
		model.PrimaryPart = root
		local humanoid = Instance.new("Humanoid")
		humanoid.RigType = Enum.HumanoidRigType.R6
		humanoid.Parent = model
	end
	model.Name = "PLAYER_PLACEHOLDER"
	return model
end
function Player.FromBindings(actor: any, origin: CFrame): Model
	if not actor.part_bindings or not actor.part_bindings[1].rest_transform then return Player.Create(origin, nil) end
	local model = Instance.new("Model")
	model.Name = actor.name
	local ok, message = pcall(function()
		local parts = {}
		for _, binding in actor.part_bindings do
			local part = Instance.new("Part")
			part.Name, part.Size = binding.name, Vector3.new(table.unpack(binding.size))
			part.CFrame = origin*CFrame.new(table.unpack(binding.rest_transform))
			part.Anchored, part.CanCollide = true, false
			if binding.name == "HumanoidRootPart" then part.Transparency = 1 end
			part:SetAttribute("RRB_PartId", binding.id)
			part.Parent, parts[binding.id] = model, part
		end
		for _, binding in actor.part_bindings do
			if binding.parent_id then
				local motor = Instance.new("Motor6D")
				motor.Name = binding.name
				motor.Part0, motor.Part1 = parts[binding.parent_id], parts[binding.id]
				motor.C0, motor.C1 = CFrame.new(table.unpack(binding.joint_c0)), CFrame.new(table.unpack(binding.joint_c1))
				motor.Parent = motor.Part0
			end
		end
		model.PrimaryPart = parts[actor.animation.root_part_id]
	end)
	if not ok then model:Destroy(); error(tostring(message), 0) end
	return model
end
return Player
