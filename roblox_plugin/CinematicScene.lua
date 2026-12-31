--!strict
-- Cinematic authoring extension. Originals are referenced, never reparented.
local HttpService = game:GetService("HttpService")
local Selection = game:GetService("Selection")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local EnvironmentFields = require(script.Parent.CinematicValidation).AtmosphereFields
local roles = {"Actors","AnimatedProps","Environment","Lights","Sounds","VFX"}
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
		if role == "Lights" then return t("Освещение","Lighting") end
		if role == "Sounds" then return t("Звуки","Sounds") end
		if role == "VFX" then return t("Эффекты","VFX") end
		return t("Окружение", "Environment")
	end
	local activeScene: Model? = nil
	local upgradeScene: any = nil
	local preview: any = nil
	local previewData: any = nil
	local previewSource: Instance? = nil
	local previewScene: Model? = nil
	local lastVisualObjects: { [string]: Instance } = {}
	-- Keep a copied Part from stealing the ID of its source when Explorer reorders siblings.
	local visualOwners: any = setmetatable({}, {__mode = "v"})
	local lastLocalFrames: { [string]: CFrame } = {}
	local lastExportScene: Model? = nil
	local lastSceneOrigin: CFrame? = nil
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
		for _, role in roles do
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
				for _, otherRole in roles do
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
	-- A tagged Model may contain real actors and buildings in addition to
	-- ObjectValues. Do not select all that geometry just to change a UI entry.
	local function selectSceneMetadata(scene: Model)
		if scene:FindFirstChildWhichIsA("BasePart",true) then Selection:Set({})
		else Selection:Set({scene}) end
	end

	local function sameFrame(a: CFrame,b: CFrame): boolean
		local x,y={a:GetComponents()},{b:GetComponents()}
		for i=1,12 do
			if math.abs(x[i]-y[i])>(if i<=3 then .01 else .0001) then return false end
		end
		return true
	end
	local function displaced(scene: Model): boolean
		local saved=scene:GetAttribute("RRB_VirtualOrigin")
		if not saved or not scene:GetAttribute("RRB_OriginReferenceId") or not (scene:GetAttribute("RRB_LastResult") or scene:GetAttribute("RRB_SentToBlender"))
			or sameFrame(saved,scene:GetPivot()) then return false end
		for _,group in {"Actors","AnimatedProps","Environment"} do
			for _,entry in refs(scene,group) do
				if entry.object and entry.object:IsDescendantOf(scene) then return true end
			end
		end
		return false
	end
	local function checkLocation(scene: Model)
		assert(not displaced(scene),t("Модель катсцены перемещена. Верните её на место или подтвердите новое положение.",
			"The cutscene model moved. Restore its position or confirm the new location."))
	end

	function api.ConfirmLocation(expected: Model,restore: boolean)
		api.StopPreview()
		local scene=getScene()
		assert(scene==expected and displaced(scene) and game:GetService("RunService"):IsEdit(),t("Сцена изменилась.","The scene changed."))
		local saved=scene:GetAttribute("RRB_VirtualOrigin")
		local current=scene:GetPivot()
		local anchor,ref=Origin.Resolve(scene,{refs(scene,"Environment"),refs(scene,"AnimatedProps"),refs(scene,"Actors")})
		assert(ref and ref.link:GetAttribute("RRB_ObjectId")==scene:GetAttribute("RRB_OriginReferenceId") and sameFrame(anchor,current),
			t("Опора перемещена отдельно. Проверьте Pivot и положение объектов.","Reference moved separately. Check the pivot and source objects."))
		for _,group in {"Actors","AnimatedProps","Environment"} do
			for _,entry in refs(scene,group) do
				assert(entry.object and entry.object:IsDescendantOf(scene),
					t("Часть объектов вне модели. Проверьте привязки.","Some sources are outside the scene model. Check the references."))
			end
		end
		recording(t("Положение катсцены","Cutscene location"),function()
			if restore then
				scene:PivotTo(saved)
				assert(sameFrame(scene:GetPivot(),saved),t("Не удалось вернуть сцену.","Could not restore the cutscene."))
			else scene:SetAttribute("RRB_VirtualOrigin",current) end
		end)
	end

	function api.VirtualOrigin(save: boolean?, updating: boolean?): CFrame
		local scene = getScene()
		checkLocation(scene)
		if save and scene:GetAttribute("RRB_VirtualOrigin") and (scene:GetAttribute("RRB_SentToBlender")
			or ((updating or scene:GetAttribute("RRB_LastResult")) and scene:GetAttribute("RRB_OriginReferenceId"))) then
			return Origin.PlaybackFrame(scene)
		end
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
		selectSceneMetadata(scene)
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
	-- Explorer edits can happen outside the plugin. Count only direct entries
	-- and live links here, never descendants or a previous export.
	function api.FolderCounts(scene: Model): any
		local counts = {actors=0, props=0, environment=0, sounds=0, lamps=0, globals=0, effects=0}
		for _, role in roles do
			for _, entry in refs(scene,role) do
				local item = entry.object
				if not item or not item.Parent then continue end
				if role=="Actors" then counts.actors+=1
				elseif role=="AnimatedProps" then counts.props+=1
				elseif role=="Environment" then counts.environment+=1
				elseif role=="Sounds" and item:IsA("Sound") then counts.sounds+=1
				elseif role=="VFX" and SceneSelection.IsEffect(item) then counts.effects+=1
				elseif role=="Lights" then
					if item:IsA("Light") then counts.lamps+=1
					elseif item:IsA("Lighting") or item:IsA("Atmosphere") then counts.globals+=1 end
				end
			end
		end
		return counts
	end
	function api.Info(): any
		local ok, scene = pcall(getScene)
		if not ok then return nil end
		local output = outputFor(scene)
		local info = api.FolderCounts(scene)
		info.scene, info.displaced = scene, displaced(scene)
		info.lights = info.lamps + info.globals
		info.duration = output and output:GetAttribute("Duration")
		info.data = output and output:FindFirstChild("SceneData")
		info.count = output and output:GetAttribute("RRB_EventCount")
		info.soundCount = output and output:GetAttribute("RRB_SoundCount")
		return info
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
		activeScene=scene; selectSceneMetadata(scene)
	end
	local function sceneName(value: string, current: any?): string
		value=string.match(value,"^%s*(.-)%s*$") or ""
		assert(#value>0,t("Введите название катсцены.", "Enter a cutscene name."))
		assert(#value<=160 and utf8.len(value) and not string.find(value,"%c"),t("Допустимо до 160 байт без управляющих символов.", "Use up to 160 bytes without control characters."))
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
		if item:IsA("ModuleScript") then
			if item.Name=="SceneData" and not Storage.IsLoader(item) then return false end
			local source=({PlaybackAdapter=deps.runtimeSource,CinematicValidation=deps.validationSource,
				CinematicTimeline=deps.timelineSource})[item.Name]
			if source and not Install.Unchanged(item,source) then return false end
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
		local scene=getScene()
		local data=readScene(scene)
		return data.events or {},data.frame_start,data.fps,data.sounds,outputFor(scene):FindFirstChild("Bindings")
	end

	local function addCueLink(bindings, event, target)
		local name=SceneSelection.CueKey(event)
		assert(not bindings:FindFirstChild(name),t("Занято имя привязки события: ","Event binding name in use: ")..name)
		local link=Instance.new("ObjectValue")
		link.Name,link.Value=name,target
		link:SetAttribute("RRB_Generated",true)
		link:SetAttribute("RRB_LocalCue",event.channel)
		link:SetAttribute("RRB_CueName",event.name)
		link.Parent=bindings
	end

	function api.EventTarget(bindings, event)
		local link=SceneSelection.CueLink(bindings,event)
		if not link then return nil end
		local target=link.Value
		if not target or not target.Parent then return t("Цель удалена","Missing target") end
		return target.Parent.Name.."."..target.Name
	end

	function api.LinkEvent(event, remove)
		editable()
		local events,_,_,_,bindings=api.EventList()
		assert(bindings and table.find(events,event) and (event.channel=="VISUAL" or event.channel=="CAMERA"),
			t("Заново откройте список событий зрителей или камеры.","Reopen the list of viewer or camera events."))
		local link=SceneSelection.CueLink(bindings,event)
		if remove then
			assert(link and #link:GetChildren()==0,t("Проверьте привязку события.","Check the event binding."))
			recording(t("Отвязать событие","Unlink event"),function() link:Destroy() end)
			return
		end
		local items=Selection:Get()
		local selected=if #items==1 then items[1] else nil
		local target=nil
		if selected and selected:IsA("BindableEvent") then target=selected
		elseif selected then
			for _,child in selected:GetChildren() do
				if child.Name==event.name and child:IsA("BindableEvent") then
					assert(not target,t("Выберите конкретный BindableEvent.","Select the exact BindableEvent."))
					target=child
				end
			end
		end
		assert(target and (target:IsDescendantOf(workspace) or target:IsDescendantOf(ReplicatedStorage)),
			t("Выберите BindableEvent или объект с дочерним BindableEvent «","Select a BindableEvent or an object with a child BindableEvent named “")
			..event.name..t("» в Workspace или ReplicatedStorage.","” in Workspace or ReplicatedStorage."))
		recording(t("Связать событие","Link event"),function()
			addCueLink(bindings,event,target)
		end)
		deps.log("INFO",event.name.." → "..target:GetFullName()..t(" · Проверка в F5"," · Test in F5"))
	end
	function api.TestScene()
		editable()
		local scene=getScene()
		checkLocation(scene)
		assert(outputFor(scene),t("Сначала импортируйте анимацию","Import an animation first"))
		local root=ReplicatedStorage:FindFirstChild("RobloxRigBridge")
		root:SetAttribute("RRB_TestSceneId",scene:GetAttribute("RRB_SceneId"))
		local scripts=game:GetService("StarterPlayer"):FindFirstChild("StarterPlayerScripts")
		local client=scripts and scripts:FindFirstChild("RobloxRigBridgePlayback")
		if not client or not client:IsA("LocalScript") or client.Source~=deps.playbackSources.CinematicClient then
			deps.log("INFO",t("Для кнопки «Пуск без интерфейса» нажмите «Сохранить для игры» перед F5. Выбрана сцена ","For Play without UI, click Save for in-game playback before F5. Selected ")..scene.Name)
			return
		end
		deps.log("INFO",t("Нажмите F5, затем «Пуск» или «Пуск без интерфейса». F1 вернёт интерфейс. Выбрана сцена ","Press F5, then Play or Play without UI. F1 restores the UI. Selected ")..scene.Name)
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
				assert(safeContents(child),t("Обновление отменено. Проверьте изменённый код или вложенные объекты в ",
					"Update cancelled. Check for changed code or nested objects in ")..child:GetFullName())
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
		for _,key in {"FPS","Duration","RRB_Language","RRB_EventCount","RRB_SoundCount","RRB_VFXCount","RRB_SceneName"} do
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
		api.StopAudition()
		local scene = getScene()
		checkLocation(scene)
		local data=readScene(scene)
		if not preview then
			local models, byRig = actorModels(scene)
			local bindings = {Actors={}, Props={}, Environment={}, Media=SceneSelection.Media(scene,data), Settings=api.PlaybackSettings(scene)}
			if data.lights or data.effects then
				for _, entry in refs(scene,"Environment") do
					if entry.object then table.insert(bindings.Environment,entry.object) end
				end
			end
			for _, actor in data.actors do
				bindings.Actors[actor.id] = models[actor.id] or byRig[actor.animation.rig_id] or nil
			end
			for _, entry in refs(scene,"AnimatedProps") do bindings.Props[entry.link:GetAttribute("RRB_ObjectId")] = entry.object end
			-- Preview an imported take in the same frame as original-position game
			-- playback. Moving a reference after export must not move the take.
			preview = deps.createPreview(data, Origin.PlaybackFrame(scene), bindings, function(message: string) deps.log("ERROR",message) end)
		end
		return preview
	end

	function api.CreateScene(name: string?): Model
		api.StopPreview()
		if not name then
			local used={}
			for _, scene in api.Scenes() do used[string.lower(scene.Name)]=true end
			local index=1
			repeat name=t("Катсцена ", "Cutscene ")..tostring(index); index+=1 until not used[string.lower(name)]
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
			for _, role in roles do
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
	-- Media entries are references to exact existing instances. A selected
	-- folder or model is expanded once without importing its geometry.
	local function mediaSelection(role: string, selected: {Instance})
		local objects,seen,groups={},{},{}
		local function add(object: Instance)
			if seen[object] then return end
			if role=="Sounds" then
				if not object:IsA("Sound") then return end
			elseif role=="VFX" then
				if not SceneSelection.IsEffect(object) then return end
			elseif object:IsA("Light") then
				local host=object.Parent
				if not host or not (host:IsA("BasePart") or host:IsA("Attachment")) then return end
			elseif object:IsA("Atmosphere") then
				if not object.Parent or not object.Parent:IsA("Lighting") then return end
			elseif not object:IsA("Lighting") then return end
			seen[object]=true
			table.insert(objects,object)
		end
		for _,object in selected do
			add(object)
			if object:IsA("Folder") or object:IsA("Model") or object:IsA("BasePart") or object:IsA("Attachment") or object:IsA("Lighting") or object:IsA("SoundService") then
				for _,child in object:GetDescendants() do
					add(child)
					if role=="VFX" and seen[child] then groups[child]=object end
				end
			end
		end
		assert(#objects>0,if role=="Sounds" then t("Выберите Sound или папку со звуками.","Select a Sound or a folder of sounds.")
			elseif role=="VFX" then t("Выберите ParticleEmitter, Beam, Trail или объект с эффектами.","Select a ParticleEmitter, Beam, Trail or their parent.")
			else t("Выберите лампу, объект с лампами, Lighting или Atmosphere.","Select a lamp, its parent, Lighting or Atmosphere."))
		return objects,groups
	end

	local function soundId(sound: any)
		local raw=sound.SoundId or ""
		if raw=="rbxasset://sounds/action_jump.mp3" or raw=="rbxasset://sounds/action_jump_land.mp3" then return raw end
		local number=raw:match("^rbxassetid://([1-9]%d*)$") or raw:match("^([1-9]%d*)$") or raw:match("[?&]id=([1-9]%d*)")
		return if number and #number<=19 then "rbxassetid://"..number else nil
	end

	-- Poll only while an editor has explicitly linked local Sound objects.
	-- No remote asset is accepted from an audition packet.
	local audition: any=nil
	local owner: any=nil
	local token,epoch,last,nextPoll="",0,0,0
	local currentTime,waiting=0,false
	local function audioState(state: string)
		if api.AudioState then api.AudioState(state) end
	end
	function api.StopAudition()
		if audition then audition.Clear() end
		epoch+=1
		audition,owner,token=nil,nil,""
		audioState("idle")
	end
	function api.AuditionStep(enabled:boolean)
		if not enabled or not activeScene or not activeScene.Parent or (preview and preview.active) then
			if owner then api.StopAudition() end
			return
		end
		local scene=activeScene
		if owner~=scene then api.StopAudition(); owner=scene; nextPoll=0 end
		local now=os.clock()
		if audition then
			if now-last>1.25 then api.StopAudition(); return end
			audition.Update(currentTime+now-last,1,true,true)
		end
		if waiting or now<nextPoll then return end
		local sources={}
		for _,entry in refs(scene,"Sounds") do
			local item=entry.object
			local id=item and item:IsA("Sound") and soundId(item)
			if id then sources[id]=item end
		end
		if not next(sources) then api.StopAudition(); return end
		local requestId=epoch
		waiting=true
		task.spawn(function()
			local ok,response=pcall(function()
				return deps.request({Url=deps.endpoint.."/v1/cinematics/audition?scene_id="..HttpService:UrlEncode(scene:GetAttribute("RRB_SceneId"))
					.."&session="..HttpService:UrlEncode(token),Method="GET"})
			end)
			waiting=false
			if epoch~=requestId or scene~=activeScene then return end
			local received=os.clock()
			nextPoll=received+(if ok then .22 else 2)
			if not ok or type(response)~="table" then audioState("offline")
			elseif not response.playing then audioState("idle") end
			if not ok or type(response)~="table" or response.playing~=true or received-now>1.25 then
				if audition then audition.Clear(); audition=nil; token="" end
				return
			end
			local valid=pcall(function()
				local position=response.time+math.min(.12,math.max(0,response.age or 0))
				if response.session~=token then
					if audition then audition.Clear() end
					local clip=response.clip
					assert(type(response.session)=="string" and #response.session>0 and #response.session<=48 and #clip.sounds<=256
						and clip.fps>0 and clip.fps<=240 and type(clip.frame_start)=="number")
					local filtered={}
					local missing=false
					for _,cue in clip.sounds do
						if sources[cue.asset_id] and cue.volume>=0 and cue.volume<=10 and cue.end_frame>cue.frame
							and cue.offset>=0 and (cue.speed or 1)>0 and (cue.speed or 1)<=20 and type(cue.name)=="string" then
							table.insert(filtered,cue)
							if not sources[cue.asset_id].IsLoaded then missing=true end
						else missing=true end
					end
					if missing then deps.log("WARNING",t("Проверьте доступ к звукам и добавьте их в «Звуки» этой катсцены.",
						"Check sound access and add the matching Sounds to this cutscene.")) end
					clip.sounds=filtered
					audition=deps.previewSounds(clip,sources)
					token=response.session
					audioState(if missing then "missing" else "playing")
				else
					-- A one-frame polling jitter is not a backwards timeline seek.
					-- Keep playing rather than restarting every active sound.
					local estimate=currentTime+received-last
					if math.abs(position-estimate)<.08 then position=estimate end
				end
				currentTime=position
				last=received
			end)
			if not valid then api.StopAudition() end
		end)
	end

	local function collectSounds(scene: any,payload: any)
		local entries=refs(scene,"Sounds")
		if #entries==0 then return end
		local cues,bySource,legacy={}, {}, {}
		for _,cue in payload.sounds or {} do
			local item=table.clone(cue)
			table.insert(cues,item)
			if item.source_id then bySource[item.source_id]=true
			else
				local bucket=legacy[item.asset_id] or {}
				legacy[item.asset_id]=bucket
				table.insert(bucket,item)
			end
		end
		for _,entry in entries do
			local object=entry.object
			local asset=object and soundId(object)
			local id=entry.link:GetAttribute("RRB_ObjectId")
			assert(asset,t("Звук без ID · ","Missing sound ID · ")..entry.link.Name)
			if bySource[id] then continue end
			local existing=legacy[asset] and table.remove(legacy[asset],1)
			if existing then existing.source_id=id; continue end
			local name=object.Name:gsub("%c"," "):gsub("%[RS:","RS ")
			if not name:match("%S") then name="Sound" end
			if #name>36 then name=name:sub(1,36); while not utf8.len(name) do name=name:sub(1,-2) end end
			assert(payload.frame_end>payload.frame_start,t("Для звука нужен диапазон кадров.","A sound needs a frame range."))
			local speed=object.PlaybackSpeed or 1
			assert(speed>0 and speed<=20,name.." · PlaybackSpeed")
			table.insert(cues,{name=name,source_id=id,asset_id=asset,frame=payload.frame_start,end_frame=payload.frame_end,
				volume=object.Volume,channel="VISUAL",offset=object.TimePosition or 0,looped=object.Looped==true,speed=speed})
		end
		assert(#cues<=256,t("Максимум 256 звуков","Up to 256 sounds"))
		table.sort(cues,function(a,b) return a.frame<b.frame end)
		payload.sounds=cues
	end

	local function atmosphereRecord(item: any,link: any)
		local kind=item.ClassName
		local values={}
		for name,rule in (EnvironmentFields :: any)[kind] do
			local ok,v=pcall(function() return item[name] end)
			if not ok or v==nil then continue end -- optional fields vary across Studio builds
			values[name]=if rule=="color" then {v.R,v.G,v.B} else v
		end
		local id=link:GetAttribute("RRB_ObjectId")
		if kind=="Atmosphere" then
			id=item:GetAttribute("RRB_AtmosphereId")
			if not hasId(id) then id=guid(); item:SetAttribute("RRB_AtmosphereId",id) end
		end
		return {kind=kind,name=if item.Name=="" then kind else item.Name,id=id,values=values}
	end

	-- A visual cue only. No Explosion instance, scripts, damage or automatic playback.
	function api.AddImpact()
		api.StopPreview()
		local scene = getScene()
		local selected = Selection:Get()
		local target = selected[1]
		assert(#selected==1 and (target:IsA("BasePart") or target:IsA("Attachment"))
			and target:IsDescendantOf(workspace), t("Выберите одну деталь или Attachment в Workspace.",
				"Select a single part or Attachment in Workspace."))
		local preset = require(script.Parent.CinematicImpact)
		local function numbers(points: any)
			local keys = {}
			for _,p in points do table.insert(keys,NumberSequenceKeypoint.new(p[1],p[2],p[3])) end
			return NumberSequence.new(keys)
		end
		local base = t("Взрыв","Impact")
		local used = {}
		for _,entry in refs(scene,"VFX") do
			local name = entry.link:GetAttribute("RRB_VFXName")
			if hasId(name) then used[name]=true end
		end
		local label,number = base,1
		while used[label] do
			number+=1
			label=base.." "..tostring(number)
		end
		recording(t("Добавить взрыв","Add impact"),function()
			local mount: Instance = target
			local id = guid()
			if target:IsA("BasePart") then
				mount = Instance.new("Attachment")
				mount.Name = label
				mount:SetAttribute("RRB_VFXGroupId",id)
				mount.Parent = target
			end
			for _,item in preset do
				local fx=Instance.new("ParticleEmitter")
				fx.Name=item.name
				fx.Enabled=false
				fx.Rate=0
				fx.LockedToPart=false
				fx.VelocityInheritance=0
				fx.Texture="rbxasset://textures/particles/"..item.texture..".dds"
				fx.Lifetime=NumberRange.new(item.life[1],item.life[2])
				fx.Speed=NumberRange.new(item.speed[1],item.speed[2])
				fx.SpreadAngle=Vector2.new(item.spread,item.spread)
				fx.Acceleration=Vector3.new(0,item.acceleration,0)
				fx.Drag=item.drag
				fx.LightEmission=item.glow
				fx.LightInfluence=0
				local colors = {}
				for _,p in item.color do
					table.insert(colors,ColorSequenceKeypoint.new(p[1],Color3.new(p[2],p[3],p[4])))
				end
				fx.Color=ColorSequence.new(colors)
				fx.Size=numbers(item.size)
				fx.Transparency=numbers(item.alpha)
				fx:SetAttribute("EmitCount",item.count)
				fx:SetAttribute("EmitDelay",item.delay)
				fx.Parent=mount
				local link=newLink(scene,"VFX",fx)
				link:SetAttribute("RRB_VFXGroup",id)
				link:SetAttribute("RRB_VFXName",label)
			end
			Selection:Set({mount})
		end)
		lastExportScene=nil
	end

	local terrainRadii = {32,64,128,192,256}
	function api.TerrainOptions(scene: Model): (boolean, number)
		local radius=scene:GetAttribute("RRB_TerrainRadius")
		return scene:GetAttribute("RRB_TerrainOBJ")==true, if table.find(terrainRadii,radius) then radius else 128
	end
	function api.ConfigureTerrain(resize: boolean)
		api.StopPreview()
		local scene=getScene()
		local enabled,radius=api.TerrainOptions(scene)
		recording("Terrain · OBJ", function()
			if resize then
				local i=table.find(terrainRadii,radius) or 3
				scene:SetAttribute("RRB_TerrainRadius",terrainRadii[i%#terrainRadii+1])
			else
				scene:SetAttribute("RRB_TerrainOBJ",not enabled)
			end
		end)
	end

	function api.TerrainCenter()
		api.StopPreview()
		local scene=getScene()
		local center: Vector3?=nil
		if not scene:GetAttribute("RRB_TerrainCenter") then
			local selected=Selection:Get()
			assert(#selected==1 and not selected[1]:IsA("Terrain") and selected[1]~=scene,
				t("Выберите одну деталь, модель, Attachment или камеру в центре участка.",
					"Select one part, model, Attachment or camera at the centre of the area."))
			center=worldTransform(selected[1]).Position
		end
		recording(t("Центр Terrain","Terrain centre"),function() scene:SetAttribute("RRB_TerrainCenter",center) end)
	end

	function api.AddSelection(role: string)
		api.StopPreview()
		assert(table.find(roles, role), t("Выберите категорию катсцены.", "Choose a cutscene category."))
		local scene = getScene()
		local selected = Selection:Get()
		assert(#selected > 0, t("Выберите объекты для добавления", "Select objects to add."))
		if role=="Sounds" or role=="Lights" or role=="VFX" then
			api.StopAudition()
			local media,groups=mediaSelection(role,selected)
			recording(t("Добавить · ","Add · ")..roleName(role),function()
				local ids,member={},{}
				if role=="VFX" then
					for _,entry in refs(scene,role) do
						local key=entry.link:GetAttribute("RRB_VFXGroup")
						if hasId(key) then member[key]=entry.object end
					end
				end
				for _,item in media do
					local link=newLink(scene,role,item)
					local parent=groups[item]
					if parent then
						if not ids[parent] then
							-- Duplicate in Studio copies attributes. A second blast site needs its own cue.
							local key=parent:GetAttribute("RRB_VFXGroupId")
							if not hasId(key) or (member[key] and not member[key]:IsDescendantOf(parent)) then
								key=guid()
								parent:SetAttribute("RRB_VFXGroupId",key)
							end
							ids[parent],member[key]=key,item
						end
						link:SetAttribute("RRB_VFXGroup",ids[parent])
						link:SetAttribute("RRB_VFXName",parent.Name)
					end
				end
			end)
			lastExportScene=nil
			return
		end
		local terrain=false
		for _, object in selected do
			if object:IsA("Terrain") then
				assert(role=="Environment",t("Добавьте Terrain через «Окружение».","Add Terrain under Environment."))
				terrain=true
				continue
			end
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
			if terrain then scene:SetAttribute("RRB_TerrainOBJ",true) end
			for _, object in selected do
				if object:IsA("Terrain") then continue end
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
		local mediaCount=0
		for _,role in {"Lights","Sounds","VFX"} do
			for _,entry in refs(scene,role) do
				local item=entry.object
				if not item or not item.Parent or (role=="Sounds" and (not item:IsA("Sound") or not soundId(item)))
					or (role=="VFX" and not SceneSelection.IsEffect(item))
					or (role=="Lights" and not (item:IsA("Light") or item:IsA("Lighting") or item:IsA("Atmosphere"))) then
					table.insert(errors,roleName(role).." · "..entry.link.Name..t(" · Проверьте ссылку и ID."," · Check the reference and ID."))
				else mediaCount+=1 end
			end
		end
		if visualCount == 0 and mediaCount == 0 and not api.TerrainOptions(scene) then
			table.insert(errors, t("Добавьте персонажа, предмет, окружение, эффект, освещение или звук.", "Add an actor, moving prop, scenery, VFX, lighting or sound."))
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
			local id=object:GetAttribute("RRB_VisualId")
			local owner=if hasId(id) then visualOwners[id] else nil
			if not hasId(id) or not id:match("^vis%-[%w%-]+$") or lastVisualObjects[id]
				or (owner and owner~=object and owner.Parent and owner:GetAttribute("RRB_VisualId")==id) then
				id="vis-"..guid()
				object:SetAttribute("RRB_VisualId",id)
			end
			ids[object], included[object] = id, true
			lastVisualObjects[id],visualOwners[id] = object,object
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

	-- Only emit lights on participating parts. A nested part may belong to a
	-- different prop, so descend through attachments/bones, not arbitrary models.
	local function lightsFor(payload: any, origin: CFrame, mounts: any)
		local used, visited, tracks, emitted = {}, {}, {}, {}
		local function visit(host: any, actor: any?, partId: string?, only: any?)
			if not only and visited[host] then return end
			if not only then
				visited[host]=true
				mounts[host]={target=actor,part=partId}
			end
			for _,light in (if only then {only} else host:GetChildren()) do
				if emitted[light] then continue end
				if light:IsA("Attachment") then
					local bone=if light:IsA("Bone") and actor then light:GetAttribute("RRB_PartId") else nil
					visit(light,actor,bone or partId)
					continue
				end
				if not (light:IsA("PointLight") or light:IsA("SpotLight") or light:IsA("SurfaceLight")) then continue end
				emitted[light]=true
				assert(#tracks<128,t("В катсцене больше 128 источников света","More than 128 lights in the cutscene"))
				local id=light:GetAttribute("RRB_LightId")
				if not hasId(id) or used[id] then
					id=guid()
					light:SetAttribute("RRB_LightId",id)
				end
				used[id]=true
				local socket=host:IsA("Attachment")
				local pose=if socket then host.WorldCFrame else host.CFrame
				local c=light.Color
				local item: any={id=id,name=if light.Name~="" then light.Name else light.ClassName,kind=light.ClassName,
					source_path=host:GetFullName(),
					mount=host.ClassName,
					target_id=actor,part_id=partId,enabled=light.Enabled,shadows=light.Shadows,
					color={c.R,c.G,c.B},range=light.Range,brightness=light.Brightness}
				if not light:IsA("PointLight") then
					item.angle=light.Angle
					local size=if socket then Vector3.new(1,1,1) else host.Size
					local w,h,d=size.X,size.Y,size.Z
					local pitch,yaw=0,0
					local face=light.Face
					if face==Enum.NormalId.Top or face==Enum.NormalId.Bottom then
						pitch=if face==Enum.NormalId.Top then math.pi/2 else -math.pi/2
						h,d=d,h
					elseif face==Enum.NormalId.Right or face==Enum.NormalId.Left then
						yaw=if face==Enum.NormalId.Right then -math.pi/2 else math.pi/2
						w,d=d,w
					elseif face==Enum.NormalId.Back then yaw=math.pi end
					pose=pose*CFrame.Angles(pitch,yaw,0)
					if not socket then pose=pose*CFrame.new(0,0,-d/2) end
					if light:IsA("SurfaceLight") then
						item.width,item.height=w,h
						if socket then item.on_attachment=true end
					end
				end
				item.local_transform=components(origin:ToObjectSpace(pose))
				table.insert(tracks,item)
				payload.lights=tracks
			end
		end
		return visit
	end

	-- Rendering hints are local to the Blender preview. The game keeps the Studio originals.
	local function previewSequence(sequence: any, color: boolean?)
		if not sequence or not sequence.Keypoints then return nil end
		local result={}
		for _,point in sequence.Keypoints do
			local value=point.Value
			table.insert(result,if color then {point.Time,value.R,value.G,value.B}
				else {point.Time,value,point.Envelope or 0})
		end
		return result
	end
	local function previewEffect(item: any, origin: CFrame, mounts: any)
		local p:any={color=previewSequence(item.Color,true),alpha=previewSequence(item.Transparency),
			glow=item.LightEmission}
		if item:IsA("ParticleEmitter") then
			p.size=previewSequence(item.Size)
			p.direction=item.EmissionDirection and item.EmissionDirection.Name
			p.speed=item.Speed and {item.Speed.Min,item.Speed.Max}
			p.life=item.Lifetime and {item.Lifetime.Min,item.Lifetime.Max}
			local spread,acc=item.SpreadAngle,item.Acceleration
			p.spread=spread and {spread.X,spread.Y}
			p.acceleration=acc and {acc.X,acc.Y,acc.Z}
			p.drag,p.locked,p.inherit,p.clock=item.Drag,item.LockedToPart,item.VelocityInheritance,item.TimeScale
		else
			local point=item.Attachment1
			local mount=mounts[point]
			p.endpoint={local_transform=components(origin:ToObjectSpace(point.WorldCFrame)),
				target_id=mount and mount.target,part_id=mount and mount.part}
			if item:IsA("Beam") then p.curve={item.CurveSize0 or 0,item.CurveSize1 or 0}
			else p.width=previewSequence(item.WidthScale) end
		end
		return if next(p) then p else nil
	end

	local function textureSettings(item: any, preview: any)
		local function pair(value: any)
			return value and {value.Min,value.Max}
		end
		if not item:IsA("Trail") then preview.offset=item.ZOffset end
		if item:IsA("ParticleEmitter") then
			preview.rotation=pair(item.Rotation)
			preview.spin=pair(item.RotSpeed)
			preview.squash=previewSequence(item.Squash)
			preview.orientation=item.Orientation and item.Orientation.Name
			local layout=item.FlipbookLayout and item.FlipbookLayout.Name
			if layout and layout~="None" then
				local x,y=layout:match("^Grid(%d+)x(%d+)$")
				local cols,rows=tonumber(x),tonumber(y)
				if layout=="Custom" then cols,rows=item.FlipbookSizeX,item.FlipbookSizeY end
				if cols and rows and cols>=1 and rows>=1 and cols<=1024 and rows<=1024 then
					preview.flipbook={columns=cols,rows=rows,mode=item.FlipbookMode.Name,
						fps=pair(item.FlipbookFramerate),random_start=item.FlipbookStartRandom}
				end
			end
		else
			preview.texture_mode=item.TextureMode and item.TextureMode.Name
			preview.texture_length=item.TextureLength
			preview.face_camera=item.FaceCamera
			if item:IsA("Beam") then preview.texture_speed=item.TextureSpeed end
		end
		preview.light_influence=item.LightInfluence
		preview.brightness=item.Brightness
	end

	local function collectEffects(scene: Model, payload: any, origin: CFrame, mounts: any, previous: any, requests: {any}?)
		local used, seen, effects = {}, {}, {}
		local owners, links = {}, {}
		for _,entry in refs(scene,"VFX") do links[entry.object]=entry.link end
		local function groupFor(item: any, host: any, count: number?)
			local link=links[item]
			local explicit=link and link:GetAttribute("RRB_VFXGroup")
			local groupId=explicit or host:GetAttribute("RRB_VFXGroupId")
			if not hasId(groupId) or (not explicit and owners[groupId] and owners[groupId]~=host) then
				groupId=guid()
				host:SetAttribute("RRB_VFXGroupId",groupId)
			end
			if not explicit then owners[groupId]=host end
			local name=if explicit then link:GetAttribute("RRB_VFXName") else host.Name
			local function frames(key: string, fallback: number)
				local seconds=item:GetAttribute(key)
				if type(seconds)=="number" and seconds>=0 and seconds<=60 then
					return math.min(10000,math.round(seconds*payload.fps))
				end
				return fallback
			end
			return {id=groupId,name=if hasId(name) then name else "VFX",include=true,
				count=count or 10,delay=frames("EmitDelay",0),duration=math.max(1,frames("EmitDuration",3))}
		end
		local function add(item: any, explicit: boolean)
			if seen[item] or not SceneSelection.IsEffect(item) then return end
			local particle = item:IsA("ParticleEmitter")
			local host = if particle then item.Parent else item.Attachment0
			if not host or not (host:IsA("Attachment") or host:IsA("BasePart")) or (not particle and not item.Attachment1) then
				local message = item:GetFullName()..(if particle then " · Part / Attachment" else " · Attachment0 / Attachment1")
				if explicit then error(message,0) end
				deps.log("WARNING",message,payload.correlation_id)
				return
			end
			seen[item]=true
			assert(#effects<256,t("В катсцене больше 256 эффектов.","More than 256 effects in this cutscene."))
			local id=item:GetAttribute("RRB_VFXId")
			if not hasId(id) or used[id] then
				id=guid()
				item:SetAttribute("RRB_VFXId",id)
			end
			used[id]=true
			local mount=mounts[host]
			local record:any={id=id,kind=item.ClassName,name=if item.Name~="" then item.Name else item.ClassName,
				source_path=item:GetFullName(),enabled=item.Enabled,
				target_id=mount and mount.target,part_id=mount and mount.part,
				local_transform=components(origin:ToObjectSpace(worldTransform(host)))}
			if particle then
				record.rate=item.Rate
				local count=item:GetAttribute("EmitCount")
				if type(count)=="number" and count%1==0 and count>=1 and count<=1000 then
					record.emit_count=count
				end
			elseif item:IsA("Beam") then record.width0,record.width1=item.Width0,item.Width1
			else record.lifetime=item.Lifetime end
			record.preview=previewEffect(item,origin,mounts)
			if requests then
				local preview=record.preview or {}
				-- Optional properties vary between Studio versions. Keep timing usable in all cases.
				pcall(textureSettings,item,preview)
				record.preview=preview
				table.insert(requests,{source=item,preview=preview})
			end
			local take=previous[id]
			if take and take.kind==record.kind then
				record.keyframes,record.bursts=take.keyframes,take.bursts
				record.group=take.group
				if take.group and not (links[item] and links[item]:GetAttribute("RRB_VFXGroup")) then
					owners[take.group.id]=host
				end
			end
			record.group=record.group or groupFor(item,host,record.emit_count)
			table.insert(effects,record)
		end
		for _,role in {"Actors","AnimatedProps","Environment"} do
			for _,entry in refs(scene,role) do
				for _,item in entry.object:GetDescendants() do
					if not SceneSelection.IsEffect(item) then continue end
					-- Respect filtered scenery, including Beams stored in a folder.
					if role~="Environment" or mounts[item.Parent] or
						(not item:IsA("ParticleEmitter") and (mounts[item.Attachment0] or mounts[item.Attachment1])) then
						add(item,false)
					end
				end
			end
		end
		-- A manually added duplicate must not take over its owner's animated ID.
		for _,entry in refs(scene,"VFX") do add(entry.object,true) end
		if #effects>0 then payload.effects=effects end
	end

	function api.Serialize(updating: boolean?, vfxRequests: {any}?): any
		api.StopPreview() -- read actual source light flags, never the preview mask
		local validation = api.Validate()
		assert(#validation.errors == 0, table.concat(validation.errors, "\n"))
		local scene = getScene()
		lastVisualObjects = {}
		lastLocalFrames = {}
		lastExportScene = nil
		local origin = api.VirtualOrigin(true,updating)
		lastSceneOrigin = origin
		local correlation = guid()
		local startFrame, endFrame, fps = scene:GetAttribute("FrameStart"), scene:GetAttribute("FrameEnd"), scene:GetAttribute("FPS")
		local payload: any = {
			protocol_version = 1, scene_version = 2, kind = "cinematic_scene", coordinate_space = "SCENE_LOCAL",
			correlation_id = correlation, scene_id = scene:GetAttribute("RRB_SceneId"), name = scene.Name,
			fps = fps, frame_start = startFrame, frame_end = endFrame, duration = (endFrame-startFrame)/fps,
			origin = { id = scene:GetAttribute("RRB_SceneId") .. ":origin", name = "SceneOrigin", cframe = components(CFrame.identity) },
			-- The reference model can be tilted. Let Blender recover Studio's axes
			-- without baking a world position into local tracks or Exact OBJ.
			studio_rotation = { select(4, origin:GetComponents()) },
			actors = {}, animated_props = {}, cameras = {}, export_camera = false,
		}
		if api.TerrainOptions(scene) then payload.terrain_obj=true end
		local saved=outputFor(scene)
		local previousEffects={}
		if saved and ((saved:GetAttribute("RRB_EventCount") or 0)>0 or (saved:GetAttribute("RRB_SoundCount") or 0)>0
			or (saved:GetAttribute("RRB_VFXCount") or 0)>0) then
			local data=readScene(scene)
			for _,track in data.effects or {} do previousEffects[track.id]=track end
			payload.events=data.events
			payload.sounds=data.sounds
			payload.scene_version=data.scene_version
			payload.fps,payload.duration=data.fps,data.duration
			payload.frame_start,payload.frame_end=data.frame_start,data.frame_end
		end
		local blocked = {}
		local mounts={}
		local addLights=lightsFor(payload,origin,mounts)
		local identityScope = {rigIds = {}, partIds = {}, meshCache = {}}
		for _, entry in api.RigEntries(scene) do
			local graph = deps.inspectRig(entry.object)
			local rig = deps.serializeRig(entry.object, graph, correlation, origin, identityScope)
			for _, part in rig.parts do lastLocalFrames[part.id] = CFrame.new(table.unpack(part.cframe)) end
			rig.coordinate_space = "SCENE_LOCAL"
			for _,part in graph.parts or {} do
				local owner=(graph.visualOwner and graph.visualOwner[part]) or part
				addLights(part,entry.link:GetAttribute("RRB_ObjectId"),owner:GetAttribute("RRB_PartId") or rig.root_part_id)
			end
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
			for _,node in prop.nodes do
				local part=lastVisualObjects[node.id]
				if part and part:IsA("BasePart") then addLights(part,prop.id,nil) end
			end
		end
		for _,node in payload.environment.nodes do
			local part=lastVisualObjects[node.id]
			if part and part:IsA("BasePart") then addLights(part,nil,nil) end
		end
		local globals,ids={},{}
		for _,entry in refs(scene,"Lights") do
			local item=entry.object
			if item:IsA("Light") then
				local parent=item.Parent
				assert(parent and (parent:IsA("BasePart") or parent:IsA("Attachment")),item.Name.." · Part / Attachment")
				addLights(parent,nil,nil,item)
			else
				assert(item:IsA("Lighting") or (item:IsA("Atmosphere") and item.Parent:IsA("Lighting")),item.Name.." · Lighting")
				local track=atmosphereRecord(item,entry.link)
				if ids[track.id] and item:IsA("Atmosphere") then track.id=guid(); item:SetAttribute("RRB_AtmosphereId",track.id) end
				ids[track.id]=true
				table.insert(globals,track)
			end
		end
		if #globals>0 then payload.atmosphere=globals end
		collectSounds(scene,payload)
		collectEffects(scene,payload,origin,mounts,previousEffects,vfxRequests)
		local meshCount = 0
		for _, object in lastVisualObjects do if object:IsA("BasePart") then meshCount += 1 end end
		assert(#payload.actors > 0 or meshCount > 0 or payload.lights or payload.atmosphere or payload.sounds or payload.effects or payload.terrain_obj,
			t("Фильтр окружения исключил всю геометрию. Включите «С потомками» или добавьте предмет.", "The environment scope excluded all geometry. Include descendants or add a moving prop."))
		return payload
	end
	function api.Export(updating: boolean?)
		local exportedScene=getScene()
		local health = deps.request({ Url = deps.endpoint .. "/v1/health", Method = "GET" })
		local capabilities = health.capabilities or {}
		assert(table.find(capabilities, "cinematic_scene_v2") and table.find(capabilities, "cinematic_retarget")
			and table.find(capabilities,"cinematic_named_scenes"),
			string.format(t("Версия Blender-расширения %s устарела. Обновите Rig Bridge и перезапустите Blender. Если порт 32191 занят, закройте старый экземпляр Blender.",
				"Blender extension version %s is out of date. Update Rig Bridge and restart Blender. If port 32191 is busy, close the older Blender instance."),
				tostring(health.addon_version or t("неизвестна", "unknown"))))
		assert(not updating or table.find(capabilities,"scene_update_v1"),
			t("Для дополнения сцены обновите расширение Blender.","Update the Blender extension to extend an existing scene."))
		assert(exportedScene==getScene(),t("Сцена изменилась","The selection changed"))
		assert(not api.TerrainOptions(exportedScene) or table.find(capabilities,"terrain_obj_v1"),
			t("Установите сборку Blender 1.6.0 с Terrain и перезапустите Blender.",
				"Install the Blender 1.6.0 build with Terrain and restart Blender."))
		local requests=if table.find(capabilities,"vfx_textures_v1") then {} else nil
		local payload = api.Serialize(updating,requests)
		-- Capture the source breakdown before the HTTP request can yield.
		-- An effect linked explicitly and found on a prop counts only once.
		local linked, nested = {}, {}
		for _, entry in refs(exportedScene,"VFX") do
			local id = entry.object:GetAttribute("RRB_VFXId")
			if id then linked[id] = true end
		end
		for _, effect in payload.effects or {} do
			if not linked[effect.id] then table.insert(nested,effect.source_path) end
		end
		local extraLamps = #(payload.lights or {}) - api.FolderCounts(exportedScene).lamps
		assert(not payload.events or table.find(capabilities,"timeline_events_v1"),
			t("Для событий обновите расширение Blender до 1.2.0","Update the Blender extension to 1.2.0 for timeline events"))
		assert((not payload.atmosphere and #refs(getScene(),"Sounds")==0) or table.find(capabilities,"studio_media_v1"),
			t("Обновите расширение Blender для освещения и звуков Studio.","Update Blender for Studio lighting and sounds."))
		assert(not payload.lights or table.find(capabilities,"light_tracks_v1"),
			t("Для света обновите расширение Blender до версии 1.6.0","Update Blender extension to 1.6.0 for light tracks"))
		assert(not payload.effects or table.find(capabilities,"vfx_tracks_v1"),
			t("Для эффектов установите сборку Blender 1.6.0 с VFX.","Install the 1.6.0 Blender build with VFX support."))
		assert(not payload.sounds or table.find(capabilities,"sound_tracks_v1"),
			t("Для звуков обновите расширение Blender до 1.5.0","Update the Blender extension to 1.5.0 for sounds"))
		for _, actor in payload.actors do
			if actor.rig_type == "SKINNED" then
				assert(table.find(capabilities, "skinned_mesh"), t("Для мешей с костями обновите расширение Blender до 1.0.0.", "Skinned rigs require Blender extension 1.0.0 or newer."))
			end
			for _, warning in actor.rig.warnings or {} do deps.log("WARNING", warning, payload.correlation_id) end
		end
		local summary = deps.prepareGeometry(payload, capabilities,requests)
		local body = HttpService:JSONEncode(payload)
		local headers={["Content-Type"]="application/json"}
		if updating then headers["X-RRB-Scene-Update"]="1" end
		deps.request({ Url = deps.endpoint .. "/v1/scenes", Method = "POST",
			Headers = headers, Body = body }, capabilities)
		if not exportedScene:GetAttribute("RRB_SentToBlender") then exportedScene:SetAttribute("RRB_SentToBlender",true) end
		lastExportScene = exportedScene
		for _, warning in payload.environment.warnings do deps.log("WARNING", warning, payload.correlation_id) end
		for _, prop in payload.animated_props do
			for _, warning in prop.warnings do deps.log("WARNING", warning, payload.correlation_id) end
		end
		local propRigs = 0
		for _, actor in payload.actors do if actor.role == "ANIMATED_PROP" then propRigs += 1 end end
		if #nested > 0 then
			local limit = math.min(6,#nested)
			deps.log("INFO",t("VFX внутри объектов","VFX inside objects").."\n"..table.concat(nested,"\n",1,limit)
				..(if #nested>limit then "\n… +"..(#nested-limit) else ""),payload.correlation_id)
		end
		local function breakdown(total: number, automatic: number): string
			return if automatic>0 then string.format(t(" (из папки %d, из объектов %d)"," (%d from folder, %d from objects)"),
				total-automatic,automatic) else ""
		end
		deps.log("INFO", string.format(t("Отправлено в Blender  ·  Персонажи %d  ·  Предметы %d  ·  Окружение %d",
			"Sent to Blender  ·  Actors %d  ·  Props %d  ·  Scenery %d"),
			#payload.actors-propRigs, #payload.animated_props+propRigs, #payload.environment.nodes)
			.. (if payload.lights then t("  ·  Лампы ","  ·  Lamps ")..#payload.lights..breakdown(#payload.lights,extraLamps) else "")
			.. (if payload.atmosphere then t("  ·  Мир ","  ·  World ")..#payload.atmosphere else "")
			.. (if payload.effects then "  ·  VFX "..#payload.effects..breakdown(#payload.effects,#nested) else "")
			.. (if payload.sounds then t("  ·  Звуки ","  ·  Sounds ")..#payload.sounds else "") .. "\n" .. summary
			.. (if updating then t("\nВ Blender выберите «Дополнить» или «Обновить».","\nChoose Add missing or Update in Blender.") else ""), payload.correlation_id)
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
		local terrain,radius=api.TerrainOptions(scene)
		deps.startOBJ(entries, "RobloxRigBridgeSceneExact.obj", if terrain then {
			origin=lastSceneOrigin, sceneId=scene:GetAttribute("RRB_SceneId"), radius=radius,
			center=scene:GetAttribute("RRB_TerrainCenter"),
		} else nil)
	end


	-- Physics may have moved loose parts by the time the first viewer starts.
	-- Keep their edit-time offsets on the generated binding only. Static props
	-- and old exports without visual IDs do not need extra instances or data.
	local function capturePropRest(link, object)
		local basis=nil
		for _,part in object:GetDescendants() do
			if not part:IsA("BasePart") or part.Anchored then continue end
			local key=SceneSelection.PropRestKey(part)
			if not key then continue end
			basis=basis or worldTransform(object)
			link:SetAttribute(key,basis:ToObjectSpace(part.CFrame))
		end
		if basis then link:SetAttribute("RRB_RestPivot",basis) end
	end

	function api.ImportAnimation(payload: any, destination: Model?, copyFrom: Model?): Instance
		api.StopPreview()
		assert(not game:GetService("RunService"):IsRunning(),t("Завершите тестовый запуск перед импортом", "Stop Play Test before importing."))
		payload = deps.normalizeCinematic(payload, t) -- validates before copying; do not walk every pose twice
		assert(payload.protocol_version == 1 and (payload.scene_version == 2 or payload.scene_version == 3) and payload.kind == "cinematic_animation"
			and payload.coordinate_space == "SCENE_LOCAL", t("Формат данных катсцены не поддерживается", "Unsupported cutscene metadata format."))
		local scene = destination or getScene()
		checkLocation(scene)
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
				-- Runtime lookups use exact child names. Keep the actor name in
				-- SceneData, disambiguating only the Explorer sequence.
				local names: {[string]: boolean} = {
					SceneData=true, Bindings=true, Play=true,
					PlaybackAdapter=true, CinematicValidation=true, CinematicTimeline=true,
				}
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
					local name, index = actor.name, 1
					while names[name] do
						index += 1
						name = actor.name .. "_" .. index
					end
					names[name] = true
					sequence.Name = name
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
					capturePropRest(link,propsById[prop.id])
				end
				local prior=existing or (copyFrom and outputFor(copyFrom))
				local oldBindings=prior and prior:FindFirstChild("Bindings")
				for _,event in payload.events or {} do
					local old=SceneSelection.CueLink(oldBindings,event)
					if old then addCueLink(links,event,old.Value) end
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
				for _,item in resultFolder:GetChildren() do
					item:SetAttribute("RRB_Generated",true)
					if item:IsA("ModuleScript") and item~=data then
						item:SetAttribute("RRB_SourceHash",Install.SourceHash(item.Source))
					end
				end
				resultFolder:SetAttribute("RRB_EventCount",if payload.events then #payload.events else 0)
				resultFolder:SetAttribute("RRB_SoundCount",if payload.sounds then #payload.sounds else 0)
				resultFolder:SetAttribute("RRB_VFXCount",if payload.effects then #payload.effects else 0)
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
		checkLocation(source)
		unique(source)
		local payload=table.clone(readScene(source))
		if not value or not value:find("%S") then
			local taken={}
			for _,item in api.Scenes() do taken[string.lower(item.Name)]=true end
			local n=1
			repeat
				local suffix=t(" копия "," copy ")..n
				local base=string.sub(source.Name,1,160-#suffix)
				while not utf8.len(base) do base=string.sub(base,1,-2) end
				value=base..suffix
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
			for _,attr in {"FPS","FrameStart","FrameEnd","EnvironmentMode","RRB_VirtualOrigin","RRB_OriginPolicy",
				"RRB_OriginReferenceId","RRB_TerrainOBJ","RRB_TerrainRadius","RRB_TerrainCenter"} do
				copy:SetAttribute(attr,source:GetAttribute(attr))
			end
			-- Preserve track IDs inside the new namespace. Never clone scripts or actors.
			for _,role in roles do
				local group=folder(copy,role)
				for _,entry in refs(source,role) do
					local link=Instance.new("ObjectValue")
					link.Name=entry.link.Name
					link.Value=entry.object
					link:SetAttribute("RRB_ObjectId",entry.link:GetAttribute("RRB_ObjectId"))
					link:SetAttribute("RRB_ActorRole",entry.link:GetAttribute("RRB_ActorRole"))
					link:SetAttribute("RRB_VFXGroup",entry.link:GetAttribute("RRB_VFXGroup"))
					link:SetAttribute("RRB_VFXName",entry.link:GetAttribute("RRB_VFXName"))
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
			for _,role in roles do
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
				for _,key in {"RRB_CinematicScene","RRB_SceneId","RRB_LastResult","RRB_SceneVersion","RRB_StudioName","RRB_SentToBlender"} do
					scene:SetAttribute(key,nil)
				end
			end
			activeScene,previewData,previewScene,previewSource=nil,nil,nil,nil
			Selection:Set({})
		end)
	end

	function api.PullAnimation()
		local scene=getScene()
		local payload = deps.request({ Url = deps.endpoint .. "/v1/cinematics/latest?scene_version=3&sound_tracks=1&light_tracks=1&studio_media=1&vfx_tracks=1&scene_id=" .. HttpService:UrlEncode(scene:GetAttribute("RRB_SceneId")), Method = "GET" })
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
			-- Upgrade existing results on Save for game without a Blender round trip.
			local links=target and result:FindFirstChild("Bindings")
			if links and links:GetAttribute("RRB_Generated") then
				for _,entry in refs(scene,"AnimatedProps") do
					local propId=entry.link:GetAttribute("RRB_ObjectId")
					local link=hasId(propId) and links:FindFirstChild(propId)
					if link and link:IsA("ObjectValue") and entry.object and link.Value==entry.object
						and not link:GetAttribute("RRB_RestPivot") and not SceneSelection.IsSkeletalProp(entry.object) then
						capturePropRest(link,entry.object)
					end
				end
			end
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
