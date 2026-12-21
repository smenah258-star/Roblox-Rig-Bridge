--!strict
-- Generated helpers are installed once and refreshed transactionally on import.
local Install={}
function Install.Apply(sources: any, language: string?, sceneId: string?, sceneName: string?): (() -> (), ModuleScript?)
	local function t(ru: string,en: string): string
		return if language=="ru" then ru else en
	end
	for _, name in {"CinematicPlayback","CinematicService","CinematicPlacement","CinematicOrigin","CinematicSelection","CinematicServer","CinematicClient"} do
		assert(typeof(sources[name])=="string" and #sources[name]<200000,
			t("Отсутствует / слишком велик модуль playback: ","Playback module is missing or too large: ")..name)
	end
	local changes={}
	local trigger: ModuleScript? = nil
	local function ensure(parent,name,class)
		local object=parent:FindFirstChild(name)
		assert(not object or object:IsA(class),name..t(" имеет неверный тип"," has the wrong instance type"))
		if not object then
			object=Instance.new(class); object.Name=name; object.Parent=parent
			object:SetAttribute("RRB_Generated",true)
			table.insert(changes,function() object:Destroy() end)
		end
		return object
	end
	local function source(parent,name,class,text)
		local object=ensure(parent,name,class)
		assert(object:GetAttribute("RRB_Generated")==true or object.Source=="",
			name..t(" содержит ваш код; переименуйте его для установки playback"," contains your code; rename it before installing playback"))
		local old,version=object.Source,object:GetAttribute("RRB_Generated")
		if version==true and old==text then return object end
		table.insert(changes,function() object.Source=old; object:SetAttribute("RRB_Generated",version) end)
		object.Source=text; object:SetAttribute("RRB_Generated",true)
		return object
	end
	local function undo()
		for index=#changes,1,-1 do pcall(changes[index]) end
	end
	local ok,message=pcall(function()
		local root=ensure(game:GetService("ReplicatedStorage"),"RobloxRigBridge","Folder")
		local oldLanguage = root:GetAttribute("RRB_Language")
		table.insert(changes, function() root:SetAttribute("RRB_Language", oldLanguage) end)
		root:SetAttribute("RRB_Language", language or "en")
		ensure(root,"Cinematics","Folder")
		local remote=ensure(root,"PlayCinematic","RemoteEvent")
		assert(remote:GetAttribute("RRB_Generated")==true,
			t("PlayCinematic уже содержит пользовательский Remote; переименуйте его","Rename your existing PlayCinematic RemoteEvent before installing playback"))
		for _, name in {"CinematicPlayback","CinematicService","CinematicPlacement","CinematicOrigin","CinematicSelection"} do source(root,name,"ModuleScript",sources[name]) end
		if sources.RigClip then
			source(root,"CinematicTimeline","ModuleScript",sources.CinematicTimeline)
			source(root,"RigClip","ModuleScript",sources.RigClip)
		end
		local server=game:GetService("ServerScriptService")
		source(server,"RobloxRigBridgePlayback","Script",sources.CinematicServer)
		if sceneId and sceneName then
			local folder=ensure(server,"RobloxRigBridgeTriggers","Folder")
			for _,candidate in folder:GetChildren() do
				if candidate:IsA("ModuleScript") and candidate:GetAttribute("RRB_Trigger")==true
					and candidate:GetAttribute("RRB_SceneId")==sceneId then
					assert(not trigger,t("Найдены две настройки для одной катсцены","Duplicate trigger settings for this scene"))
					trigger=candidate
				end
			end
			local occupied=folder:FindFirstChild(sceneName)
			if trigger then
				-- This module belongs to the game. Do not overwrite its Source, even on upgrade.
				local existing=trigger
				local previous=existing.Name
				if previous~=sceneName and not occupied then
					table.insert(changes,function() existing.Name=previous end)
					existing.Name=sceneName
				end
			else
				assert(not occupied,t("Имя настройки запуска уже занято: ","Trigger settings name is already in use: ")..sceneName)
				local template=sources.CinematicTrigger
				assert(type(template)=="string" and #template<200000,t("Нет шаблона CinematicTrigger", "Missing CinematicTrigger template"))
				local created=Instance.new("ModuleScript")
				table.insert(changes,function() created:Destroy() end)
				created.Name=sceneName
				created:SetAttribute("RRB_Trigger",true)
				created:SetAttribute("RRB_SceneId",sceneId)
				-- Only substitute inside example comments. Never insert a newline from a scene name.
				local quoted=string.format("%q",(sceneName:gsub("%c"," ")))
				created.Source=template:gsub("__RRB_SCENE__",function() return quoted end)
				created:SetAttribute("RRB_DefaultTrigger",created.Source)
				created.Parent=folder
				trigger=created
			end
		end
		local starter=game:GetService("StarterPlayer"):FindFirstChildWhichIsA("StarterPlayerScripts")
		assert(starter,t("В StarterPlayer нет StarterPlayerScripts","StarterPlayerScripts is missing from StarterPlayer"))
		local client=source(starter,"RobloxRigBridgePlayback","LocalScript",sources.CinematicClient)
		if language=="en" or language=="ru" then
			local previous=client:GetAttribute("RRB_Language")
			table.insert(changes,function() client:SetAttribute("RRB_Language",previous) end)
			client:SetAttribute("RRB_Language",language)
		end
	end)
	if not ok then undo(); error(message,0) end
	return undo,trigger
end
return Install
