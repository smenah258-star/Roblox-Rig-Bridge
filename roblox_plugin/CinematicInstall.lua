--!strict
-- Generated helpers are installed once and refreshed transactionally on import.
local Install={}

-- SHA-256 of the exact shipped ModuleScript.Source (LF), keyed by its role
-- inside a saved scene. 1.0–1.5 did not record a source baseline on import.
local released: any = {
	PlaybackAdapter = {
		["ce92d5c917694b01aa8b858a04c40f31286103dd57799cee020634416a1f5a89"]=true, -- 1.0
		["97af20baccb1bcda8e0f460aeda8d09c1d4e42b39c52f82a37d1c841b3bb3199"]=true, -- 1.1
		["e3cb3f9e136f09acd55ff9f55682ff414e9a71b72a8746051c6c6351405db552"]=true, -- 1.2, 1.3
		["40e68a4af368d308cc9dc94fbf458c3530c886039963eee1f2c80ec0ef70f10a"]=true, -- 1.5
	},
	CinematicValidation = {
		["9fb8c51cd06237ba85633e95ac01474afb4640974dd9444e62fcaee1b1faff04"]=true,
		["74417d95a95745eea22e21854350acbca3775d6f4fbe28c2829bfe9bfe798663"]=true,
		["bd70031b9b990f72d2ab75d33a412d4c7a86bb6249342647671ffc43d2951d18"]=true,
		["94eb9eed0a3b76a72192f30d2477732c97d6ca276a227b91e3107842ff9c51d3"]=true,
	},
	CinematicTimeline = {
		["720db57c4442bd1f09edb51c6fb9d28caf286ee162ee9ba3a9d18a0c617a9c08"]=true,
		["14c1fdc0db43e77e37a74a60c8a025402c12edf71ae9680140f4dd8f867f756c"]=true,
		["103b0b7c6876176d5874f76c060cb66aeab8437ef9f9f307b8d178e59c545100"]=true,
		["b384c362f668c77ebf02f128701d2d932cfa6961ef9e7579eeb12f6c4b4af703"]=true, -- 1.6 preview
	},
}

function Install.SourceHash(source: string): string?
	local ok,hash=pcall(function()
		local text=source:gsub("\r\n","\n")
		return game:GetService("EncodingService"):ComputeStringHash(text,Enum.HashAlgorithm.Sha256)
	end)
	if not ok or type(hash)~="string" then return nil end
	if #hash==32 then
		hash=hash:gsub(".",function(c) return string.format("%02x",string.byte(c)) end)
	end
	return if #hash==64 then string.lower(hash) else nil
end

function Install.Unchanged(item: any, current: string): boolean
	if item.Source==current then return true end
	local hash=Install.SourceHash(item.Source)
	if not hash then return false end
	local saved=item:GetAttribute("RRB_SourceHash")
	if saved~=nil then return hash==saved end
	local known=released[item.Name]
	return known~=nil and known[hash]==true
end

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
		local baseline=object:GetAttribute("RRB_SourceHash")
		if version==true and old==text and baseline then return object end
		if old~="" and (baseline or released[name]) then
			assert(Install.Unchanged(object,text),t("Обнаружены изменения в общем модуле ","Custom code detected in shared module ")..object:GetFullName())
		end
		table.insert(changes,function()
			if old~=text then object.Source=old end
			object:SetAttribute("RRB_Generated",version)
			object:SetAttribute("RRB_SourceHash",baseline)
		end)
		if old~=text then object.Source=text end
		object:SetAttribute("RRB_Generated",true)
		object:SetAttribute("RRB_SourceHash",Install.SourceHash(text))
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
