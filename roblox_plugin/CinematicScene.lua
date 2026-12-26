--!strict
-- Cinematic authoring extension. Originals are referenced, never reparented.
local HttpService = game:GetService("HttpService")
local Selection = game:GetService("Selection")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Origin = require(script.Parent.CinematicOrigin)
local SceneSelection = require(script.Parent.CinematicSelection)
local Storage = require(script.Parent.CinematicStorage)
local Install = require(script.Parent.CinematicInstall)

return function(deps: any): any
	local api = {}
	local locale = deps.locale
	local function t(ru: string, en: string): string
		return if locale then locale.t(ru, en) else en
	end
	local function roleName(role: string): string
		if role == "Actors" then return t("Персонажи", "Actors") end
		if role == "AnimatedProps" then return t("Предметы", "Moving props") end
		return t("Окружение", "Environment")
	end
	local activeScene: Model? = nil
	local upgradeScene: any = nil
	local preview: any = nil
	local previewData: any = nil
	local previewSource: Instance? = nil
	local previewScene: Model? = nil
	local lastVisualObjects: { [string]: Instance } = {}
	local visualIds: any = setmetatable({}, {__mode = "k"})
	local lastLocalFrames: { [string]: CFrame } = {}
	local lastExportScene: Model? = nil
	local function guid(): string
		return HttpService:GenerateGUID(false)
	end
	local function hasId(value: any): boolean
		return typeof(value) == "string" and value ~= ""
	end
	local function components(cf: CFrame): { number }
		return { cf:GetComponents() }
	end
	local function recording(name: string, callback: () -> any): any
		local token = deps.beginRecording(name)
		local ok, result = pcall(callback)
		deps.finishRecording(token, ok)
		if not ok then error(result, 0) end
		return result
	end
	local function folder(parent: Instance, name: string): Folder
		local child = parent:FindFirstChild(name)
		if child then
			assert(child:IsA("Folder"), name .. t(" должен быть папкой", " must be a Folder"))
			return child :: Folder
		end
		local result = Instance.new("Folder")
		result.Name = name
		result.Parent = parent
		return result
	end
	local function getScene(): Model
		local previousScene = activeScene
		for _, selected in Selection:Get() do
			local cursor: Instance? = selected
			while cursor and cursor ~= workspace do
				if cursor:IsA("Model") and cursor:GetAttribute("RRB_CinematicScene") == true then
					activeScene = cursor
					break
				end
				cursor = cursor.Parent
			end
		end
		if not activeScene or not activeScene.Parent then
			local candidates = {}
			for _, object in workspace:GetDescendants() do
				if object:IsA("Model") and object:GetAttribute("RRB_CinematicScene") then table.insert(candidates, object) end
			end
			if #candidates == 1 then activeScene = candidates[1] end
		end
		assert(activeScene and activeScene.Parent, t("Создайте катсцену или выберите её в проводнике Studio.", "Create a cutscene or select one in Explorer."))
		if upgradeScene then upgradeScene(activeScene) end
		local missingIds = {}
		for _, role in {"Actors", "AnimatedProps", "Environment"} do
			for _, entry in SceneSelection.Entries(activeScene, role) do
				if not hasId(entry.link:GetAttribute("RRB_ObjectId")) then table.insert(missingIds, entry) end
			end
		end
		if #missingIds > 0 then
			recording(t("Назначить идентификаторы объектов катсцены", "Assign cutscene object IDs"), function()
				for _, entry in missingIds do
					local id = entry.object and entry.object:GetAttribute("RRB_ObjectId")
					entry.link:SetAttribute("RRB_ObjectId", if hasId(id) then id else guid())
				end
			end)
		end
		if preview and previousScene ~= activeScene then api.StopPreview() end
		return activeScene :: Model
	end
	local function refs(scene: Model, role: string): { any }
		return SceneSelection.Entries(scene, role)
	end
	local function worldTransform(object: Instance): CFrame
		if object:IsA("BasePart") then return object.CFrame end
		if object:IsA("Model") then return object:GetPivot() end
		if object:IsA("Attachment") then return object.WorldCFrame end
		if object:IsA("Camera") then return object.CFrame end
		error(t("Для опорной точки выберите модель, деталь, крепление или камеру", "The origin or prop must be a Model, BasePart, Attachment, or Camera."), 0)
	end
	local function related(a: Instance, b: Instance): boolean
		return a == b or a:IsDescendantOf(b) or b:IsDescendantOf(a)
	end
	local function newLink(scene: Model, role: string, object: Instance, actorRole: string?): Instance
		for _, existing in refs(scene, role) do
			if existing.object == object then
				local id = existing.link:GetAttribute("RRB_ObjectId")
				local duplicate = false
				for _, otherRole in {"Actors", "AnimatedProps", "Environment"} do
					for _, other in refs(scene, otherRole) do
						if other.link ~= existing.link and other.link:GetAttribute("RRB_ObjectId") == id then
							duplicate = true
							break
						end
					end
					if duplicate then break end
				end
				if duplicate then existing.link:SetAttribute("RRB_ObjectId", guid()) end
				if actorRole then existing.link:SetAttribute("RRB_ActorRole", actorRole) end
				return existing.link
			end
		end
		local link = Instance.new("ObjectValue")
		link.Name = object.Name
		link.Value = object
		link:SetAttribute("RRB_ObjectId", guid())
		if actorRole then link:SetAttribute("RRB_ActorRole", actorRole) end
		link.Parent = folder(scene, role)
		return link
	end


	upgradeScene = function(scene: Model)
		if scene:GetAttribute("RRB_SceneVersion") == 2 then return end
		recording(t("Обновить формат катсцены", "Upgrade cutscene format"), function()
			local old = scene:FindFirstChild("SceneOrigin")
			local source = if old and old:IsA("ObjectValue") then old.Value else old
			if source then scene.WorldPivot = worldTransform(source) end
			if old and (old:IsA("ObjectValue") or old:GetAttribute("RRB_ReferenceHelper")) then old:Destroy() end
			for _, name in {"Events", "Cameras"} do
				local obsolete = scene:FindFirstChild(name)
				if obsolete then obsolete:Destroy() end
			end
			local helpers = scene:FindFirstChild("Helpers")
			if helpers then
				for _, helper in helpers:GetChildren() do
					if helper:IsA("Model") then helper.Parent = folder(scene, "Actors")
					elseif helper:IsA("Camera") then helper:Destroy() end
				end
				if #helpers:GetChildren() == 0 then helpers:Destroy() end
			end
			for _, entry in refs(scene, "Actors") do
				if entry.link:GetAttribute("RRB_ActorRole") == "ANIMATED_PROP" then entry.link.Parent = folder(scene,"AnimatedProps") end
			end
			scene:SetAttribute("ExportCamera", nil)
			scene:SetAttribute("RRB_SceneVersion", 2)
			scene:SetAttribute("RRB_VirtualOrigin", scene:GetPivot())
		end)
	end
	function api.RigEntries(scene: Model): any
		local entries = refs(scene, "Actors")
		for _, entry in refs(scene, "AnimatedProps") do
			if SceneSelection.IsSkeletalProp(entry.object) then table.insert(entries, entry) end
		end
		return entries
	end

	local function actorModels(scene: Model)
		local byActor, byRig, seen = {}, {}, {}
		for _, entry in api.RigEntries(scene) do
			local model = entry.object
			local id = entry.link:GetAttribute("RRB_ObjectId")
			assert(hasId(id) and not seen[id], t("Неоднозначная запись участника: ", "Ambiguous actor record: ") .. entry.link.Name
				.. t(". Выберите копию и добавьте её заново.", ". Select the duplicate and add it again."))
			seen[id] = true
			if model then
				byActor[id] = model
				local rigId = model:GetAttribute("RRB_RigId")
				if hasId(rigId) then
					byRig[rigId] = if byRig[rigId] == nil then model else false
				end
			end
		end
		return byActor, byRig
	end
	function api.VirtualOrigin(save: boolean?): CFrame
		local scene = getScene()
		local frame, reference = Origin.Resolve(scene, {refs(scene,"Environment"), refs(scene,"AnimatedProps"), refs(scene,"Actors")})
		if save then
			recording(t("Сохранить виртуальное начало сцены", "Save the cutscene origin"), function()
				scene.WorldPivot = frame
				scene:SetAttribute("RRB_VirtualOrigin", frame)
				scene:SetAttribute("RRB_OriginPolicy", Origin.Policy)
				if reference then scene:SetAttribute("RRB_OriginReferenceId", reference.link:GetAttribute("RRB_ObjectId")) end
			end)
		end
		return frame
	end
	function api.OpenScene(): Model
		api.StopPreview()
		local ok, scene = pcall(getScene)
		if not ok then scene = api.CreateScene() end
		activeScene = scene
		Selection:Set({scene})
		return scene
	end
	local function outputFor(scene)
		local root=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
		local results=root and root:FindFirstChild("Cinematics")
		local name=scene:GetAttribute("RRB_LastResult")
		local output=results and name and results:FindFirstChild(name)
		if output and output:IsA("Folder") and output:GetAttribute("RRB_SceneId")==scene:GetAttribute("RRB_SceneId") then
			return output
		end
		return nil
	end
	function api.Info(): any
		local ok, scene = pcall(getScene)
		if not ok then return nil end
		local output = outputFor(scene)
		local duration = output and output:GetAttribute("Duration")
		return {scene=scene, data=output and output:FindFirstChild("SceneData"),
			count=output and output:GetAttribute("RRB_EventCount"), actors=#refs(scene,"Actors"), props=#refs(scene,"AnimatedProps"),
			soundCount=output and output:GetAttribute("RRB_SoundCount"),
			environment=#refs(scene,"Environment"), duration=duration}
	end
	function api.Scenes(): any
		local result={}
		for _, object in workspace:GetDescendants() do
			if object:IsA("Model") and object:GetAttribute("RRB_CinematicScene") then table.insert(result,object) end
		end
		table.sort(result,function(a,b) return a.Name<b.Name end)
		return result
	end
	function api.SelectScene(scene: Model)
		assert(scene and scene.Parent and scene:GetAttribute("RRB_CinematicScene"),t("Выберите существующую катсцену", "Select an existing cutscene."))
		api.StopPreview(); previewData=nil; previewScene=nil; previewSource=nil
		activeScene=scene; Selection:Set({scene})
	end
	local function sceneName(value: string, current: any?): string
		value=string.match(value,"^%s*(.-)%s*$") or ""
		assert(#value>0 and #value<=160 and not string.find(value,"%c"),t("Имя сцены: от 1 до 160 байт, без управляющих символов", "The cutscene name must contain 1 to 160 bytes without control characters."))
		for _, scene in api.Scenes() do assert(scene==current or string.lower(scene.Name)~=string.lower(value),t("Сцена с таким именем уже существует", "A cutscene with that name already exists.")) end
		return value
	end
	local function editable()
		assert(not game:GetService("RunService"):IsRunning(),
			t("Завершите тестовый запуск перед редактированием","Stop Play Test before editing scenes"))
	end

	local function unique(scene)
		local id=scene:GetAttribute("RRB_SceneId")
		assert(hasId(id),t("Нет идентификатора сцены","Missing scene ID"))
		for _,other in api.Scenes() do
			assert(other==scene or other:GetAttribute("RRB_SceneId")~=id,
				t("Повторяется ID сцены. Используйте «Дублировать» в плагине.","Duplicate scene ID. Use Duplicate in the plugin."))
		end
	end

	-- Only generated artifacts belong to the bridge. In particular, neither
	-- the target of an ObjectValue nor a game-authored ModuleScript is ours.
	local function owned(item)
		if item.Parent and item.Parent:GetAttribute("RRB_EventCount")~=nil
			and item:GetAttribute("RRB_Generated")~=true then return false end
		if item:IsA("KeyframeSequence") then return hasId(item:GetAttribute("RRB_ActorId")) end
		if item.Name=="SceneData" and item:IsA("ModuleScript") then return item:GetAttribute("RRB_CinematicData")==true end
		if item.Name=="Bindings" and item:IsA("Folder") then return true end
		if item.Name=="Play" and item:IsA("RemoteEvent") then return true end
		if item:IsA("ModuleScript") then
			local signatures={PlaybackAdapter="function Runtime.Sample(",CinematicValidation="function Validation.Normalize(",
				CinematicTimeline="function Timeline.Interval("}
			local signature=signatures[item.Name]
			-- Recognize 1.1 generated adapters without treating arbitrary siblings as ours.
			return signature and (item:GetAttribute("RRB_Generated")==true or item.Source:find(signature,1,true)~=nil)
		end
		return false
	end
	local function safeContents(item)
		if item:IsA("ModuleScript") and item:GetAttribute("RRB_Generated") then
			local source=({PlaybackAdapter=deps.runtimeSource,CinematicValidation=deps.validationSource,
				CinematicTimeline=deps.timelineSource})[item.Name]
			if source and item.Source~=source then return false end
		end
		for _,child in item:GetDescendants() do
			if item:IsA("KeyframeSequence") and (child:IsA("Keyframe") or child:IsA("Pose") or child:IsA("NumberPose")) then continue end
			if child.Parent==item then
				if item.Name=="Bindings" and child:IsA("ObjectValue") then continue end
				if item.Name=="SceneData" and child:IsA("StringValue") and child.Name:match("^Chunk_%d+$") then continue end
			end
			return false
		end
		return true
	end

	local function readScene(scene)
		local output=outputFor(scene)
		local data=output and output:FindFirstChild("SceneData")
		assert(data and data:IsA("ModuleScript") and data:GetAttribute("RRB_CinematicData"),
			t("Сначала импортируйте анимацию этой сцены.","Import this scene's animation first."))
		if previewSource==data and previewScene==scene and previewData then return previewData end
		api.StopPreview()
		local payload=deps.normalizeCinematic(require(data),t)
		assert(payload.scene_id==scene:GetAttribute("RRB_SceneId"),t("Данные от другой сцены","Scene ID mismatch"))
		previewData,previewScene,previewSource=payload,scene,data
		return payload
	end

	function api.EventList()
		local data=readScene(getScene())
		return data.events or {},data.frame_start,data.fps,data.sounds
	end
	function api.TestScene()
		editable()
		local scene=getScene()
		assert(outputFor(scene),t("Сначала импортируйте анимацию","Import an animation first"))
		local root=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
		root:SetAttribute("RRB_TestSceneId",scene:GetAttribute("RRB_SceneId"))
		deps.log("INFO",t("Нажмите F5, затем «Пуск» на панели катсцен в игре. Выбрана сцена ","Press F5, then Play in the in-game cutscene panel. Selected ")..scene.Name)
	end

	-- Called only after the replacement package, bindings and scripts are complete.
	-- Keep the folder and Play remote stable for game-side object references.
	local function replaceData(output, staged, previous, installed, attrs)
		local managed=output:FindFirstChild("SceneData")
		assert(managed and owned(managed),t("Не удалось проверить владельца SceneData","Cannot verify SceneData ownership"))
		local keepPlay=false
		for _,child in output:GetChildren() do
			-- 1.1 created Play without RRB_Generated. Reuse that endpoint on
			-- every update without claiming ownership of it for deletion.
			if child.Name=="Play" and child:IsA("RemoteEvent") then
				local generated=child:GetAttribute("RRB_Generated")
				assert(not keepPlay and (generated==nil or generated==true),
					t("Конфликт с пользовательским объектом: Play","Name conflict with user content: Play"))
				keepPlay=true
			elseif owned(child) then
				assert(safeContents(child),t("Сначала перенесите пользовательские данные из ","Move custom content out of ")..child:GetFullName())
				table.insert(previous,child)
			elseif staged:FindFirstChild(child.Name) then
				error(t("Конфликт с пользовательским объектом: ","Name conflict with user content: ")..child.Name)
			end
		end
		for _,child in previous do child.Parent=nil end
		for _,child in staged:GetChildren() do
			if keepPlay and child.Name=="Play" and child:IsA("RemoteEvent") then continue end
			table.insert(installed,child)
			child.Parent=output
		end
		for _,key in {"FPS","Duration","RRB_Language","RRB_EventCount","RRB_SoundCount","RRB_SceneName"} do
			table.insert(attrs,{key,output:GetAttribute(key)})
			output:SetAttribute(key,staged:GetAttribute(key))
		end
	end

	function api.RenameScene(value: string)
		local scene=getScene()
		value=sceneName(value,scene)
		editable()
		unique(scene)
		local config=api.PlaybackSettings(scene)
		if config then
			local taken=config.Parent:FindFirstChild(value)
			assert(not taken or taken==config,t("Имя настроек уже занято","Trigger name is in use"))
		end
		recording(t("Переименовать катсцену", "Rename cutscene"),function()
			if config then config.Name=value end
			scene.Name=value
			scene:SetAttribute("RRB_StudioName",value)
			local output=outputFor(scene)
			if output then output:SetAttribute("RRB_SceneName",value) end
		end)
	end
	function api.StopPreview()
		if preview then preview.Destroy(); preview = nil end
		if api.PreviewStopped then api.PreviewStopped() end
	end
	function api.Preview(): any
		local scene = getScene()
		local data=readScene(scene)
		if not preview then
			local models, byRig = actorModels(scene)
			local bindings = {Actors={}, Props={}, Settings=api.PlaybackSettings(scene)}
			for _, actor in data.actors do
				bindings.Actors[actor.id] = models[actor.id] or byRig[actor.animation.rig_id] or nil
			end
			for _, entry in refs(scene,"AnimatedProps") do bindings.Props[entry.link:GetAttribute("RRB_ObjectId")] = entry.object end
			preview = deps.createPreview(data, api.VirtualOrigin(false), bindings, function(message: string) deps.log("ERROR",message) end)
		end
		return preview
	end

	function api.CreateScene(name: string?): Model
		api.StopPreview()
		if not name then
			local used={}
			for _, scene in api.Scenes() do used[scene.Name]=true end
			local index=1
			repeat name=t("Катсцена ", "Cutscene ")..tostring(index); index+=1 until not used[name]
		end
		name=sceneName(name)
		return recording(t("Создать катсцену", "Create cutscene"), function()
			local scene = Instance.new("Model")
			scene.Name = name
			scene:SetAttribute("RRB_CinematicScene", true)
			scene:SetAttribute("RRB_SceneId", guid())
			scene:SetAttribute("RRB_SceneVersion", 2)
			scene:SetAttribute("FPS", 30)
			scene:SetAttribute("FrameStart", 0)
			scene:SetAttribute("FrameEnd", 120)
			scene:SetAttribute("EnvironmentMode", "INCLUDE_DESCENDANTS")
			for _, role in { "Actors", "Environment", "AnimatedProps" } do
				folder(scene, role)
			end
			scene.WorldPivot = CFrame.identity
			scene:SetAttribute("RRB_VirtualOrigin", CFrame.identity)
			scene:SetAttribute("RRB_OriginPolicy", Origin.Policy)
			scene.Parent = workspace
			activeScene = scene
			Selection:Set({ scene })
			return scene
		end)
	end
	function api.AddSelection(role: string)
		api.StopPreview()
		assert(table.find({"Actors", "AnimatedProps", "Environment"}, role), t("Выберите «Персонаж», «Предмет» или «Окружение»", "Choose Actor, Moving prop, or Environment."))
		local scene = getScene()
		local selected = Selection:Get()
		assert(#selected > 0, t("Выберите объекты для добавления", "Select objects to add."))
		for _, object in selected do
			assert(object ~= scene and object:GetAttribute("RRB_ReferenceHelper") ~= true,
				t("Выберите исходную геометрию в рабочей области", "Select the source geometry in Workspace."))
			assert(not scene:IsDescendantOf(object) and not (object.Parent == scene and object:IsA("Folder")),
				t("Выберите объект в Workspace вместо папки категории катсцены", "Select an object in Workspace instead of a cutscene category folder."))
			if role == "Actors" then
				assert(object:IsA("Model") or SceneSelection.IsSkeletalProp(object), t("Выберите модель рига или деталь с костями.", "Select a rig model or a part with bones."))
				deps.inspectRig(object)
			elseif role == "AnimatedProps" then
				assert(object:IsA("Model") or object:IsA("BasePart"), t("Для подвижного предмета выберите модель или деталь", "A moving prop must be a Model or BasePart."))
				if SceneSelection.IsSkeletalProp(object) then deps.inspectRig(object) end
			else
				assert(object:IsA("Model") or object:IsA("Folder") or object:IsA("BasePart"),
					t("Для окружения выберите модель, папку или деталь", "Environment accepts Models, Folders, and BaseParts (including MeshParts)."))
			end
		end
		recording(t("Добавить в катсцену: ", "Add to cutscene: ") .. roleName(role), function()
			for _, object in selected do
				local actorRole = if role == "Actors" then "ACTOR" else if role == "AnimatedProps" then "ANIMATED_PROP" else nil
				for _, group in {"Actors", "AnimatedProps", "Environment"} do
					for _, entry in refs(scene, group) do
						if entry.object == object then
							entry.link.Parent = folder(scene, role)
							entry.link:SetAttribute("RRB_ActorRole", actorRole)
						end
					end
				end
				newLink(scene, role, object, actorRole)
			end
		end)
		lastExportScene = nil
	end
	function api.CycleEnvironmentMode()
		api.StopPreview()
		local scene = getScene()
		local modes = {"INCLUDE_DESCENDANTS", "SELECTED_ONLY", "SELECTED_MODELS"}
		local current = table.find(modes, scene:GetAttribute("EnvironmentMode")) or 1
		recording(t("Режим сбора окружения", "Change environment scope"), function()
			scene:SetAttribute("EnvironmentMode", modes[current % #modes + 1])
		end)
		lastExportScene = nil
		local scope = {t("С потомками", "Include descendants"), t("Только выделенное", "Selection only"),
			t("Выбранные модели", "Selected models")}
		deps.log("INFO", t("Режим окружения: ", "Environment scope: ") .. scope[current % #modes + 1])
	end

	local function collectVisual(scene: any, sources: { any }, blocked: { Instance }): { Instance }
		local result, seen = {}, {}
		local mode = scene:GetAttribute("EnvironmentMode") or "INCLUDE_DESCENDANTS"
		local function excluded(object: Instance): boolean
			if object:GetAttribute("RRB_ReferenceHelper") == true or object:IsA("Terrain") then return true end
			for _, root in blocked do
				if object == root or object:IsDescendantOf(root) then return true end
			end
			return false
		end
		local function visit(object: Instance, descendants: boolean)
			if seen[object] or excluded(object) then return end
			if not (object:IsA("BasePart") or object:IsA("Model") or object:IsA("Folder")) then return end
			seen[object] = true
			table.insert(result, object)
			assert(#result <= 10000, t("В окружении больше 10 000 объектов. Выберите меньший участок", "Environment exceeds 10,000 objects. Select a smaller area."))
			if descendants then
				for _, child in object:GetChildren() do visit(child, true) end
			end
		end
		for _, entry in sources do
			local object = entry.object
			assert(object and object.Parent, t("В окружении есть удалённый объект или пустая ссылка", "An environment reference points to a missing object."))
			if mode == "SELECTED_ONLY" then
				if object:IsA("BasePart") then visit(object, false) end
			elseif mode == "SELECTED_MODELS" then
				if object:IsA("Model") then visit(object, true) end
			else
				visit(object, true)
			end
		end
		return result
	end

	function api.Validate(): any
		local scene = getScene()
		local errors, warnings = {}, {}
		local function check(callback: () -> (), subject: string?)
			local ok, message = pcall(callback)
			if not ok then table.insert(errors, (if subject then subject .. ": " else "") .. tostring(message)) end
		end
		local function visualScale(object: Instance)
			if not object:IsA("BasePart") then return end
			local size = object.Size
			assert(size.X > 0 and size.Y > 0 and size.Z > 0, t("Нулевой размер: ", "Zero size: ") .. object.Name)
			local mesh = object:FindFirstChildWhichIsA("DataModelMesh")
			if mesh then
				local file = mesh:IsA("SpecialMesh") and mesh.MeshType.Name == "FileMesh" or mesh.ClassName == "FileMesh"
				local scale = mesh.Scale
				local valid = if file then scale.X ~= 0 and scale.Y ~= 0 and scale.Z ~= 0
					else scale.X > 0 and scale.Y > 0 and scale.Z > 0
				assert(valid, t("Неверный масштаб меша: ", "Invalid mesh scale: ") .. object.Name)
			end
		end
		check(function() api.VirtualOrigin(false) end)
		if not table.find({ "SELECTED_ONLY", "SELECTED_MODELS", "INCLUDE_DESCENDANTS" }, scene:GetAttribute("EnvironmentMode")) then
			table.insert(errors, t("Настройте режим сбора окружения в разделе «Дополнительно»", "EnvironmentMode must be SELECTED_ONLY, SELECTED_MODELS, or INCLUDE_DESCENDANTS."))
		end
		local fps, startFrame, endFrame = scene:GetAttribute("FPS"), scene:GetAttribute("FrameStart"), scene:GetAttribute("FrameEnd")
		if typeof(fps) ~= "number" or fps ~= fps or fps <= 0 or fps > 240 then table.insert(errors, t("Частота кадров должна быть больше 0 и не выше 240", "FPS must be greater than 0 and at most 240.")) end
		if typeof(startFrame) ~= "number" or typeof(endFrame) ~= "number" or startFrame % 1 ~= 0 or endFrame % 1 ~= 0 or endFrame < startFrame then
			table.insert(errors, t("Укажите целые номера первого и последнего кадров по порядку", "FrameStart and FrameEnd must define a whole-number frame range."))
		end
		local seenIds, objects = {}, {}
		local blocked = {}
		local visualCount = 0
		for _, role in { "Actors", "AnimatedProps", "Environment" } do
			local entries = refs(scene, role)
			if role ~= "Environment" and #entries > 64 then table.insert(errors, roleName(role) .. t(": максимум 64 объекта", ": at most 64 objects")) end
			for _, entry in entries do
				local object, link = entry.object, entry.link
				local id = link:GetAttribute("RRB_ObjectId")
				if not hasId(id) or seenIds[id] then
					table.insert(errors, roleName(role) .. t(": неверный или повторяющийся ID у ", ": invalid or duplicate ID for ") .. link.Name
						.. t(". Выберите копию и добавьте её заново.", ". Select the duplicate and add it again."))
				end
				if id then seenIds[id] = true end
				if not object or not object.Parent then
					table.insert(errors, roleName(role) .. "/" .. link.Name .. t(": ссылка на объект пуста", ": object reference is missing"))
					continue
				end
				if object == scene or scene:IsDescendantOf(object) or (object.Parent == scene and object:IsA("Folder")) then
					table.insert(errors, t("Категория ссылается на саму сцену или служебную папку: ", "A category refers to its cutscene or a generated folder: ") .. link.Name)
					continue
				end
				local count = if object:IsA("BasePart") then 1 else 0
				for _, child in object:GetDescendants() do if child:IsA("BasePart") then count += 1 end end
				visualCount += count
				if count == 0 then table.insert(errors, roleName(role) .. "/" .. object.Name .. t(": нет деталей для экспорта", ": no Part or MeshPart to export")) end
				if role ~= "Environment" then
					for other, otherRole in objects do
						if related(object, other) then table.insert(errors, roleName(role) .. "/" .. object.Name .. t(" пересекается с ", " overlaps ") .. roleName(otherRole) .. "/" .. other.Name) end
					end
					objects[object] = role
					table.insert(blocked, object)
				end
				if role == "Actors" or (role == "AnimatedProps" and SceneSelection.IsSkeletalProp(object)) then
					check(function()
						assert(object:IsA("Model") or SceneSelection.IsSkeletalProp(object), t("Для персонажа нужна модель рига или деталь с костями. Для подвижного объекта выберите «Предмет».",
							"Choose a rig model or a part with bones for Actor. Add moving parts as Moving props."))
						local graph = deps.inspectRig(object)
						for _, part in graph.parts do visualScale(part) end
						for _, message in graph.warnings do table.insert(warnings, object.Name .. ": " .. message) end
					end, roleName(role) .. "/" .. object.Name .. " (" .. object.ClassName .. ")")
				elseif role == "AnimatedProps" then
					check(function()
						worldTransform(object)
						visualScale(object)
						for _, descendant in object:GetDescendants() do visualScale(descendant) end
					end)
				end
			end
		end
		if visualCount == 0 then
			table.insert(errors, t("В сцене нет геометрии. Добавьте предмет, окружение или персонажа.", "The cutscene has no geometry. Add a moving prop, scenery, or an actor."))
		end
		check(function()
			for _, entry in refs(scene, "Environment") do
				assert(entry.object and entry.object.Parent, roleName("Environment") .. "/" .. entry.link.Name .. t(": ссылка пуста", ": reference is missing"))
				for object, _ in objects do
					assert(entry.object ~= object and not entry.object:IsDescendantOf(object), t("Окружение включает персонажа или предмет · ", "The environment contains an actor or prop: ") .. entry.link.Name)
				end
			end
			local nodes = collectVisual(scene, refs(scene, "Environment"), blocked)
			for _, object in nodes do visualScale(object) end
		end)
		return { errors = errors, warnings = warnings }
	end

	local function serializeVisual(scene: any, sources: { any }, origin: CFrame, blocked: { Instance }, cache: any): any
		local nodes = collectVisual(scene, sources, blocked)
		local ids, included = {}, {}
		for _, object in nodes do
			visualIds[object] = visualIds[object] or guid()
			ids[object], included[object] = visualIds[object], true
			lastVisualObjects[ids[object]] = object
		end
		local result, warnings = {}, {}
		local batch = deps.newVisualBatch(warnings, cache)
		for _, object in nodes do
			local parent = object.Parent
			while parent and not included[parent] do parent = parent.Parent end
			local cf = if object:IsA("Folder") then origin else worldTransform(object)
			lastLocalFrames[ids[object]] = origin:ToObjectSpace(cf)
			local data: any = {
				id = ids[object], name = object.Name, class_name = object.ClassName,
				roblox_path = object:GetFullName(), parent_id = if parent then ids[parent] else nil,
				local_transform = components(origin:ToObjectSpace(cf)),
			}
			if object:IsA("BasePart") then
				batch.read(object, data)
			end
			table.insert(result, data)
		end
		return { nodes = result, textures = batch.textures, warnings = warnings }
	end

	function api.Serialize(): any
		local validation = api.Validate()
		assert(#validation.errors == 0, table.concat(validation.errors, "\n"))
		local scene = getScene()
		lastVisualObjects = {}
		lastLocalFrames = {}
		lastExportScene = nil
		local origin = api.VirtualOrigin(true)
		local correlation = guid()
		local startFrame, endFrame, fps = scene:GetAttribute("FrameStart"), scene:GetAttribute("FrameEnd"), scene:GetAttribute("FPS")
		local payload: any = {
			protocol_version = 1, scene_version = 2, kind = "cinematic_scene", coordinate_space = "SCENE_LOCAL",
			correlation_id = correlation, scene_id = scene:GetAttribute("RRB_SceneId"), name = scene.Name,
			fps = fps, frame_start = startFrame, frame_end = endFrame, duration = (endFrame-startFrame)/fps,
			origin = { id = scene:GetAttribute("RRB_SceneId") .. ":origin", name = "SceneOrigin", cframe = components(CFrame.identity) },
			actors = {}, animated_props = {}, cameras = {}, export_camera = false,
		}
		local saved=outputFor(scene)
		if saved and ((saved:GetAttribute("RRB_EventCount") or 0)>0 or (saved:GetAttribute("RRB_SoundCount") or 0)>0) then
			local data=readScene(scene)
			payload.events=data.events
			payload.sounds=data.sounds
			payload.scene_version=data.scene_version
			payload.fps,payload.duration=data.fps,data.duration
			payload.frame_start,payload.frame_end=data.frame_start,data.frame_end
		end
		local blocked = {}
		local identityScope = {rigIds = {}, partIds = {}, meshCache = {}}
		for _, entry in api.RigEntries(scene) do
			local graph = deps.inspectRig(entry.object)
			local rig = deps.serializeRig(entry.object, graph, correlation, origin, identityScope)
			for _, part in rig.parts do lastLocalFrames[part.id] = CFrame.new(table.unpack(part.cframe)) end
			rig.coordinate_space = "SCENE_LOCAL"
			table.insert(payload.actors, { id = entry.link:GetAttribute("RRB_ObjectId"), name = entry.object.Name,
				role = if entry.link.Parent == scene:FindFirstChild("AnimatedProps") then "ANIMATED_PROP" else (entry.link:GetAttribute("RRB_ActorRole") or "ACTOR"), rig_type = if graph.bones and #graph.bones > 0 then "SKINNED" else "MOTOR6D", rig = rig })
			table.insert(blocked, entry.object)
		end

		for _, role in { "AnimatedProps" } do
			for _, entry in refs(scene, role) do table.insert(blocked, entry.object) end
		end
		payload.environment = serializeVisual(scene, refs(scene, "Environment"), origin, blocked, identityScope.meshCache)
		for _, entry in refs(scene, "AnimatedProps") do
			if SceneSelection.IsSkeletalProp(entry.object) then continue end
			-- Props include descendants independently from environment filters.
			local config: any = { GetAttribute = function(_self: any, _name: string) return "INCLUDE_DESCENDANTS" end }
			local prop = serializeVisual(config, { entry }, origin, {}, identityScope.meshCache)
			prop.id, prop.name = entry.link:GetAttribute("RRB_ObjectId"), entry.object.Name
			prop.local_transform = components(origin:ToObjectSpace(worldTransform(entry.object)))
			table.insert(payload.animated_props, prop)
		end
		local meshCount = 0
		for _, object in lastVisualObjects do if object:IsA("BasePart") then meshCount += 1 end end
		assert(#payload.actors > 0 or meshCount > 0,
			t("Фильтр окружения исключил всю геометрию. Включите «С потомками» или добавьте предмет.", "The environment scope excluded all geometry. Include descendants or add a moving prop."))
		return payload
	end
	function api.Export()
		local health = deps.request({ Url = deps.endpoint .. "/v1/health", Method = "GET" })
		local capabilities = health.capabilities or {}
		assert(table.find(capabilities, "cinematic_scene_v2") and table.find(capabilities, "cinematic_retarget")
			and table.find(capabilities,"cinematic_named_scenes"),
			string.format(t("Версия Blender-расширения %s устарела. Обновите Rig Bridge и перезапустите Blender. Если порт 32191 занят, закройте старый экземпляр Blender.",
				"Blender extension version %s is out of date. Update Rig Bridge and restart Blender. If port 32191 is busy, close the older Blender instance."),
				tostring(health.addon_version or t("неизвестна", "unknown"))))
		local payload = api.Serialize()
		assert(not payload.events or table.find(capabilities,"timeline_events_v1"),
			t("Для событий обновите расширение Blender до 1.2.0","Update the Blender extension to 1.2.0 for timeline events"))
		assert(not payload.sounds or table.find(capabilities,"sound_tracks_v1"),
			t("Для звуков обновите расширение Blender до 1.5.0","Update the Blender extension to 1.5.0 for sounds"))
		for _, actor in payload.actors do
			if actor.rig_type == "SKINNED" then
				assert(table.find(capabilities, "skinned_mesh"), t("Для мешей с костями обновите расширение Blender до 1.0.0.", "Skinned rigs require Blender extension 1.0.0 or newer."))
			end
			for _, warning in actor.rig.warnings or {} do deps.log("WARNING", warning, payload.correlation_id) end
		end
		local exportedScene = getScene()
		local summary = deps.prepareGeometry(payload, capabilities)
		local body = HttpService:JSONEncode(payload)
		deps.request({ Url = deps.endpoint .. "/v1/scenes", Method = "POST",
			Headers = { ["Content-Type"] = "application/json" }, Body = body }, capabilities)
		lastExportScene = exportedScene
		for _, warning in payload.environment.warnings do deps.log("WARNING", warning, payload.correlation_id) end
		for _, prop in payload.animated_props do
			for _, warning in prop.warnings do deps.log("WARNING", warning, payload.correlation_id) end
		end
		local propRigs = 0
		for _, actor in payload.actors do if actor.role == "ANIMATED_PROP" then propRigs += 1 end end
		deps.log("INFO", string.format(t("Отправлено в Blender  ·  Персонажи %d  ·  Предметы %d  ·  Окружение %d",
			"Sent to Blender  ·  Actors %d  ·  Props %d  ·  Scenery %d"),
			#payload.actors-propRigs, #payload.animated_props+propRigs, #payload.environment.nodes) .. "\n" .. summary, payload.correlation_id)
	end

	function api.ExportExactOBJ()
		api.StopPreview()
		local scene = getScene()
		if lastExportScene ~= scene then api.Export() end
		local entries = {}
		for id, source in lastVisualObjects do
			if source:IsA("BasePart") then
				table.insert(entries, {source = source, id = id, frame = lastLocalFrames[id]})
			end
		end
		for _, entry in api.RigEntries(scene) do
			for _, part in deps.inspectRig(entry.object).parts do
				local id = part:GetAttribute("RRB_PartId")
				assert(typeof(id) == "string", t("Повторите отправку сцены в Blender.", "Send the cutscene to Blender again."))
				table.insert(entries, {source = part, id = id, frame = lastLocalFrames[id]})
			end
		end
		deps.startOBJ(entries, "RobloxRigBridgeSceneExact.obj")
	end


	function api.ImportAnimation(payload: any, destination: Model?, copyFrom: Model?): Instance
		api.StopPreview()
		assert(not game:GetService("RunService"):IsRunning(),t("Завершите тестовый запуск перед импортом", "Stop Play Test before importing."))
		payload = deps.normalizeCinematic(payload, t) -- validates before copying; do not walk every pose twice
		assert(payload.protocol_version == 1 and (payload.scene_version == 2 or payload.scene_version == 3) and payload.kind == "cinematic_animation"
			and payload.coordinate_space == "SCENE_LOCAL", t("Формат данных катсцены не поддерживается", "Unsupported cutscene metadata format."))
		local scene = destination or getScene()
		unique(scene)
		assert(payload.scene_id == scene:GetAttribute("RRB_SceneId"), t("Анимация относится к другой катсцене", "This animation belongs to a different cutscene."))
		local importedName=sceneName(scene:GetAttribute("RRB_StudioName") or payload.name,scene)
		payload.name=importedName
		local existing=outputFor(scene)
		local root=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
		local results=root and root:FindFirstChild("Cinematics")
		assert(existing or not results or not results:FindFirstChild(scene:GetAttribute("RRB_LastResult") or ""),
			t("Конфликт идентификаторов результата","Imported result has a different scene ID"))
		assert(typeof(payload.origin) == "table" and #payload.origin.cframe == 12, t("Нет данных о начале координат катсцены", "The SceneOrigin metadata is missing."))
		local originDelta = CFrame.new(table.unpack(payload.origin.cframe))
		local _, angle = originDelta:ToAxisAngle()
		assert(originDelta.Position.Magnitude < 1e-6 and math.abs(angle) < 1e-6, t("Начало координат анимации должно быть без смещения и поворота", "The animation origin must be an identity transform."))
		local models, modelsByRig = actorModels(scene)
		local propsById, propIds = {}, {}
		for _, entry in refs(scene, "AnimatedProps") do
			local id = entry.link:GetAttribute("RRB_ObjectId")
			assert(hasId(id) and not propIds[id], t("Неоднозначная запись предмета: ", "Ambiguous moving prop record: ") .. entry.link.Name
				.. t(". Выберите копию и добавьте её заново.", ". Select the duplicate and add it again."))
			propIds[id], propsById[id] = true, entry.object
		end
		for _, prop in payload.animated_props do
			local object = propsById[prop.id]
			assert(object and (object:IsA("Model") or object:IsA("BasePart")),
				t("Подвижный предмет отсутствует в сцене: ", "Missing moving prop: ") .. prop.name .. t(". Восстановите объект в категории «Предмет».", ". Restore its source in AnimatedProps."))
			assert(not SceneSelection.IsSkeletalProp(object),
				t("У предмета ", "The joints of ") .. prop.name .. t(" изменилась структура суставов. Экспортируйте сцену в Blender повторно.", " changed. Send the cutscene to Blender again."))
			if deps.propLayout then deps.propLayout(object,prop,t) end
		end
		local resolved, poseTrees, usedModels = {}, {}, {}
		for _, actor in payload.actors do
			if actor.role == "ANIMATED_PROP" and propsById[actor.id] and not models[actor.id] then
				error(t("У предмета больше нет внутреннего скелета (Bone или Motor6D): ", "The prop no longer has an internal skeleton (Bone or Motor6D): ") .. actor.name, 0)
			end
			local model = models[actor.id] or modelsByRig[actor.animation.rig_id]
			if not model and actor.role == "PLAYER_PLACEHOLDER" then
				assert(actor.part_bindings and #actor.part_bindings > 0, t("Не указано соответствие частей рига игрока", "The player placeholder has no part name bindings."))
				continue
			end
			assert(model and (model:IsA("Model") or SceneSelection.IsSkeletalProp(model)), t("В сцене нет персонажа · ", "Missing actor: ") .. actor.name .. t(". Выберите исходный риг, нажмите «Персонаж» и «Добавить выделенное»", ". Select the source rig and add it as an actor."))
			assert(not usedModels[model], t("Две дорожки указывают на одну модель: ", "Two tracks refer to the same model: ") .. model.Name)
			usedModels[model], resolved[actor.id] = true, model
			if not actor.part_bindings then
				assert(model:GetAttribute("RRB_RigId") == actor.animation.rig_id,
					t("Экспортируйте сцену заново: у старой анимации нет дерева костей для ", "Export the scene again. The older animation has no skeleton bindings for ") .. actor.name)
			end
			poseTrees[actor.id] = deps.bindRig(model, actor, t)
		end
		-- Build detached sequences first; commit all actors and data together.
		return recording(t("Импортировать анимацию катсцены", "Import cutscene animation"), function()
			local created: { Instance } = {}
			local undoInstall=nil
			local previous,installed,attrs={},{},{}
			local oldName,oldResult=scene.Name,scene:GetAttribute("RRB_LastResult")
			local existingBridge=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
			local oldTestId=existingBridge and existingBridge:GetAttribute("RRB_TestSceneId")
			local ok, result = pcall(function()
				local resultFolder = Instance.new("Folder")
				resultFolder.Name = payload.name .. "_" .. string.sub(guid(), 1, 8)
				table.insert(created, resultFolder)
				-- Validate/storage failures happen before allocating pose Instances.
				local language = if locale then locale.get() else "en"
				resultFolder:SetAttribute("RRB_Language", language)
				local data = Storage.Create(HttpService:JSONEncode(payload), language)
				data.Parent = resultFolder
				for _, actor in payload.actors do
					local model = resolved[actor.id]
					local staging: Model? = nil
					if not model then
						-- A Blender-created player staging template needs only names
						-- and a pose tree to create its KeyframeSequence. This detached
						-- data helper is destroyed before commit; runtime chooses Character.
						staging = Instance.new("Model")
						model = staging
						model:SetAttribute("RRB_RigId", actor.animation.rig_id)
						table.insert(created, model)
						local parts = {}
						for _, binding in actor.part_bindings do
							local part = Instance.new("Part")
							part.Name = binding.name
							part:SetAttribute("RRB_PartId", binding.id)
							part.Parent = model
							parts[binding.id] = part
						end
						for _, binding in actor.part_bindings do
							if binding.parent_id then
								local motor = Instance.new("Motor6D")
								motor.Part0, motor.Part1 = parts[binding.parent_id], parts[binding.id]
								motor.Parent = model
							end
						end
					end
					local sequence = deps.createKeyframeSequence(model, actor.animation, resultFolder, poseTrees[actor.id])
					if staging then staging:Destroy() end
					sequence.Name = actor.name
					sequence:SetAttribute("RRB_ActorId", actor.id)
					sequence:SetAttribute("RRB_Role", actor.role)
					sequence:SetAttribute("FPS", payload.fps)
					sequence:SetAttribute("Duration", payload.duration)
				end
				local runtime = Instance.new("ModuleScript")
				runtime.Parent = resultFolder
				runtime.Name, runtime.Source = "PlaybackAdapter", deps.runtimeSource
				local validation = Instance.new("ModuleScript")
				validation.Parent = resultFolder
				validation.Name, validation.Source = "CinematicValidation", deps.validationSource
				local timeline = Instance.new("ModuleScript")
				timeline.Parent = resultFolder
				timeline.Name, timeline.Source = "CinematicTimeline", deps.timelineSource
				local links=Instance.new("Folder"); links.Name="Bindings"; links.Parent=resultFolder
				for id,object in resolved do
					local link=Instance.new("ObjectValue"); link.Name=id; link.Value=object; link.Parent=links
				end
				for _, prop in payload.animated_props do
					local link=Instance.new("ObjectValue"); link.Name=prop.id; link.Value=propsById[prop.id]; link.Parent=links
				end
				local event=Instance.new("RemoteEvent"); event.Name="Play"; event.Parent=resultFolder
				local config
				undoInstall,config=Install.Apply(deps.playbackSources, if locale then locale.get() else nil, payload.scene_id, importedName)
				if copyFrom and config then
					local from=api.PlaybackSettings(copyFrom)
					if from then
						for _,attr in {"RRB_Audience","RRB_Camera","RRB_OffsetMode","RRB_OffsetPosition","RRB_OffsetRotation"} do
							config:SetAttribute(attr,from:GetAttribute(attr))
						end
					end
				end
				for _,item in resultFolder:GetChildren() do item:SetAttribute("RRB_Generated",true) end
				resultFolder:SetAttribute("RRB_EventCount",if payload.events then #payload.events else 0)
				resultFolder:SetAttribute("RRB_SoundCount",if payload.sounds then #payload.sounds else 0)
				resultFolder:SetAttribute("RRB_SceneName",importedName)
				resultFolder:SetAttribute("RRB_SceneId", payload.scene_id)
				resultFolder:SetAttribute("FPS", payload.fps)
				resultFolder:SetAttribute("Duration", payload.duration)
				if destination then destination.Parent=workspace end
				if existing then
					replaceData(existing,resultFolder,previous,installed,attrs)
				else
					resultFolder.Parent = folder(folder(ReplicatedStorage, "RobloxRigBridge"), "Cinematics")
				end
				local committed=existing or resultFolder
				local bridge=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
				bridge:SetAttribute("RRB_TestSceneId",payload.scene_id)
				Selection:Set({ committed })
				scene.Name=importedName
				scene:SetAttribute("RRB_LastResult", committed.Name)
				previewData, previewScene, previewSource = payload, scene, data
				return committed
			end)
			if not ok then
				scene.Name=oldName
				scene:SetAttribute("RRB_LastResult",oldResult)
				local bridge=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
				if bridge then bridge:SetAttribute("RRB_TestSceneId",oldTestId) end
				if existing then
					for _,item in installed do item:Destroy() end
					for _,item in previous do item.Parent=existing end
					for _,entry in attrs do existing:SetAttribute(entry[1],entry[2]) end
				end
				if undoInstall then undoInstall() end
				for _, object in created do object:Destroy() end
				error(result, 0)
			end
			if existing then
				for _,item in previous do item:Destroy() end
				created[1]:Destroy()
			end
			return result
		end)
	end
	function api.DuplicateScene(value: string?)
		editable()
		local source=getScene()
		unique(source)
		local payload=table.clone(readScene(source))
		if not value or value=="" then
			local taken={}
			for _,item in api.Scenes() do taken[string.lower(item.Name)]=true end
			local n=1
			repeat
				value=source.Name..t(" копия "," copy ")..n
				n+=1
			until not taken[string.lower(value)]
		end
		payload.name=sceneName(value)
		payload.scene_id=guid()
		payload.origin=table.clone(payload.origin)
		payload.origin.id=payload.scene_id..":origin"
		local copy=Instance.new("Model")
		local ok,result=pcall(function()
			copy.Name=payload.name
			copy:SetAttribute("RRB_CinematicScene",true)
			copy:SetAttribute("RRB_SceneId",payload.scene_id)
			copy:SetAttribute("RRB_SceneVersion",2)
			copy.WorldPivot=source:GetPivot()
			for _,attr in {"FPS","FrameStart","FrameEnd","EnvironmentMode","RRB_VirtualOrigin","RRB_OriginPolicy"} do
				copy:SetAttribute(attr,source:GetAttribute(attr))
			end
			-- Preserve track IDs inside the new namespace. Never clone scripts or actors.
			for _,role in {"Actors","AnimatedProps","Environment"} do
				local group=folder(copy,role)
				for _,entry in refs(source,role) do
					local link=Instance.new("ObjectValue")
					link.Name=entry.link.Name
					link.Value=entry.object
					link:SetAttribute("RRB_ObjectId",entry.link:GetAttribute("RRB_ObjectId"))
					link:SetAttribute("RRB_ActorRole",entry.link:GetAttribute("RRB_ActorRole"))
					link.Parent=group
				end
			end
			return api.ImportAnimation(payload,copy,source)
		end)
		if not ok then copy:Destroy(); error(result,0) end
		activeScene=copy
		return copy
	end

	function api.DeleteScene(expected: Model, confirmedId: string)
		editable()
		local scene=getScene()
		assert(scene==expected and confirmedId==scene:GetAttribute("RRB_SceneId"),
			t("Сцена изменилась. Подтвердите удаление заново.","Scene changed. Confirm deletion again."))
		unique(scene)
		api.StopPreview()
		local bridge=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
		local results=bridge and bridge:FindFirstChild("Cinematics")
		local settings=api.PlaybackSettings(scene)
		recording(t("Удалить катсцену","Delete cutscene"),function()
			if results then
				for _,output in results:GetChildren() do
					local data=output:FindFirstChild("SceneData")
					if output:IsA("Folder") and output:GetAttribute("RRB_SceneId")==confirmedId and data and owned(data) then
						for _,item in output:GetChildren() do
							if owned(item) and safeContents(item) then item:Destroy() end
						end
						if #output:GetChildren()==0 then output:Destroy()
						else output:SetAttribute("RRB_SceneId",nil) end
					end
				end
			end
			if bridge and bridge:GetAttribute("RRB_TestSceneId")==confirmedId then bridge:SetAttribute("RRB_TestSceneId",nil) end
			-- A trigger becomes user-owned as soon as its source is edited.
			if settings and settings:IsA("ModuleScript") and #settings:GetChildren()==0
				and settings.Source==settings:GetAttribute("RRB_DefaultTrigger") then settings:Destroy() end
			for _,role in {"Actors","AnimatedProps","Environment"} do
				local group=scene:FindFirstChild(role)
				if group and group:IsA("Folder") then
					for _,link in group:GetChildren() do
						if link:IsA("ObjectValue") and hasId(link:GetAttribute("RRB_ObjectId"))
							and #link:GetChildren()==0 then link:Destroy() end
					end
					if #group:GetChildren()==0 then group:Destroy() end
				end
			end
			-- Explorer also supports directly nested source Models. Keep their parent intact.
			if #scene:GetChildren()==0 then scene:Destroy()
			else
				for _,key in {"RRB_CinematicScene","RRB_SceneId","RRB_LastResult","RRB_SceneVersion","RRB_StudioName"} do
					scene:SetAttribute(key,nil)
				end
			end
			activeScene,previewData,previewScene,previewSource=nil,nil,nil,nil
			Selection:Set({})
		end)
	end

	function api.PullAnimation()
		local scene=getScene()
		local payload = deps.request({ Url = deps.endpoint .. "/v1/cinematics/latest?scene_version=3&sound_tracks=1&scene_id=" .. HttpService:UrlEncode(scene:GetAttribute("RRB_SceneId")), Method = "GET" })
		assert(scene==getScene(),t("Сцена изменилась","The selection changed"))
		local result = api.ImportAnimation(payload)
		deps.log("INFO", t("Сцена сохранена · ", "Saved cutscene · ") .. result:GetFullName(), payload.correlation_id)
	end

	function api.PlaybackSettings(scene: Model)
		local folder=game:GetService("ServerScriptService"):FindFirstChild("RobloxRigBridgeTriggers")
		if not folder then return nil end
		for _,config in folder:GetChildren() do
			if config:GetAttribute("RRB_Trigger") and config:GetAttribute("RRB_SceneId")==scene:GetAttribute("RRB_SceneId") then return config end
		end
		return nil
	end
	local function configure(target: Model?, audience: string?, camera: string?, placement: any?)
		assert(not game:GetService("RunService"):IsRunning(),t("Завершите тестовый запуск перед настройкой","Stop Play Test before configuring a trigger"))
		local scene=getScene()
		assert(not target or target==scene,t("Сцена изменилась","The selection changed"))
		local bridge=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
		local results=bridge and bridge:FindFirstChild("Cinematics")
		local result=results and results:FindFirstChild(scene:GetAttribute("RRB_LastResult") or "")
		local id=scene:GetAttribute("RRB_SceneId")
		assert(result and result:GetAttribute("RRB_SceneId")==id and result:FindFirstChild("SceneData"),
			t("Сначала заберите анимацию этой катсцены.","Import the animation for this cutscene first."))
		api.StopPreview()
		local settings=recording(t("Настроить запуск катсцены","Set up cutscene trigger"),function()
			local _,config=Install.Apply(deps.playbackSources, if locale then locale.get() else nil, id, scene.Name)
			if target and config then
				config:SetAttribute("RRB_Audience",audience)
				config:SetAttribute("RRB_Camera",camera)
				if placement then
					config:SetAttribute("RRB_OffsetMode",placement.mode)
					if placement.position then
						config:SetAttribute("RRB_OffsetPosition",placement.position)
						config:SetAttribute("RRB_OffsetRotation",placement.rotation)
					end
				end
			end
			return config
		end)
		return settings
	end
	function api.SavePlayback(target: Model,audience: string?,camera: string?,placement: any?)
		configure(target,audience,camera,placement)
	end
	function api.OpenTrigger()
		local settings=configure(nil,nil,nil,nil)
		Selection:Set({settings})
		if deps.openScript then deps.openScript(settings) end
		return settings
	end

	function api.Mount(parent: Instance, makeCard: any, makeLabel: any, colors: any, uiLocale: any?)
		locale = uiLocale or locale
		local presentation = locale or {t = t, bind = function(instance: any, property: string, ru: string, en: string)
			instance[property] = en
		end}
		return require(script.Parent.CinematicUI)(api, deps, parent, makeCard, makeLabel, colors, presentation)
	end
	return api
end
