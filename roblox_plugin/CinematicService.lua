--!strict
local function bridgeText(ru: string, en: string): string
	local owner = script and script.Parent
	return if owner and owner:GetAttribute("RRB_Language") == "ru" then ru else en
end
-- Generated on import. Edit ServerScriptService/RobloxRigBridgeTriggers/<scene> instead.
-- Настройки и примеры для людей и ИИ находятся в ServerScriptService/RobloxRigBridgeTriggers.
-- From a server Script, after checking the event in the game:
-- local bridge = require(game.ReplicatedStorage.RobloxRigBridge.CinematicService)
-- bridge.Trigger(player, "Intro", {Mode="Original"})                      -- saved origin
-- bridge.Trigger(player, "Intro", {Mode="Player"})                        -- current player transform
-- bridge.Trigger(player, "Intro", {Mode="Anchor", Anchor=anchorPart})    -- selected marker
-- bridge.Trigger(player, "Intro", {Mode="Player", Audience="All", Camera=player})
-- bridge.PlayAnimation(player, sequence, {Rig=npc, Audience={player,friend}})
-- Server scripts choose the recipients. Do not FireClient manually.
local RunService=game:GetService("RunService")
local Players=game:GetService("Players")
local root=script.Parent
local Playback=require(root:WaitForChild("CinematicPlayback"))
local Placement=require(root:WaitForChild("CinematicPlacement"))
local Origin=require(root:WaitForChild("CinematicOrigin"))
local Selection=require(root:WaitForChild("CinematicSelection"))
local Service={}
local active,connections,remoteConnections={},{},{}
local initialized=false
local requestHandlers={}
local templates={}

-- A game owns authorization for registered results; the test adapter cannot bypass it.
function Service.SetRequestHandler(result, handler)
	assert(RunService:IsServer(), bridgeText("Вызывайте SetRequestHandler на сервере", "SetRequestHandler is server-only"))
	assert(type(handler)=="function", bridgeText("Нужна функция обработки запросов", "A request handler is required"))
	requestHandlers[result]=handler
	local event=result:FindFirstChild("Play")
	if event and remoteConnections[event] then
		remoteConnections[event]:Disconnect()
		remoteConnections[event]=nil
	end
end

local function sceneFor(id)
	for _, object in workspace:GetDescendants() do
		if object:IsA("Model") and object:GetAttribute("RRB_CinematicScene") and object:GetAttribute("RRB_SceneId")==id then return object end
	end
	return nil
end
local function resultFor(value)
	local results=root:WaitForChild("Cinematics")
	if typeof(value)=="Instance" then
		assert(value.Parent==results and value:IsA("Folder"),bridgeText("Укажите импортированную катсцену", "Select an imported cutscene"))
		return value
	end
	assert(typeof(value)=="string" and value~="", bridgeText("Укажите имя или ID катсцены", "Provide a cutscene name or ID"))
	local found=nil
	-- A single lookup even when the place contains many earlier imports.
	for _, scene in workspace:GetDescendants() do
		if scene:IsA("Model") and scene:GetAttribute("RRB_CinematicScene")
			and (value==scene.Name or value==scene:GetAttribute("RRB_SceneId")) then
			local result=results:FindFirstChild(scene:GetAttribute("RRB_LastResult") or "")
			if result and result:GetAttribute("RRB_SceneId")==scene:GetAttribute("RRB_SceneId") then
				assert(not found,bridgeText("Повторяется имя катсцены; переименуйте сцены в плагине", "Duplicate cutscene name. Rename one of the scenes in the plugin."))
				found=result
			end
		end
	end
	assert(found,bridgeText("Не найдена импортированная катсцена: ", "Imported cutscene not found: ")..tostring(value))
	return found
end
local function frame(value)
	if typeof(value)=="CFrame" then return value end
	assert(typeof(value)=="Instance",bridgeText("Якорь должен быть CFrame, Model, Part или Attachment", "The anchor must be a CFrame, Model, Part or Attachment"))
	if value:IsA("Model") then return value:GetPivot() end
	if value:IsA("Attachment") then return value.WorldCFrame end
	assert(value:IsA("BasePart"),bridgeText("Неподдерживаемый якорь катсцены", "Unsupported cutscene anchor"))
	return value.CFrame
end

-- Audience is evaluated once by the server. A camera-only recipient never gets
-- a character proxy or a visibility mask. "Player" means the subject of this call.
local function editorOptions(settings, object)
	local out=table.clone(settings)
	for key,value in Placement.Read(object) do out[key]=value end
	for _,field in {"Audience","Camera"} do
		local value=object:GetAttribute("RRB_"..field)
		if value=="Off" and field=="Camera" then out.Camera=false
		elseif value=="All" or value=="Player" then out[field]=value
		elseif value~=nil then
			local ids={}
			for word in string.gmatch(tostring(value),"[^,%s]+") do
				local id=tonumber(word)
				assert(id and id%1==0,bridgeText("Недопустимый UserId", "Invalid UserId"))
				table.insert(ids,id)
			end
			out[field]=ids
		end
	end
	return out
end

local function recipients(subject, options, hasCamera)
	local viewers={}
	local function add(player,channel)
		assert(typeof(player)=="Instance" and player:IsA("Player") and player.Parent, bridgeText("Укажите подключённого игрока", "Expected a connected Player"))
		local view=viewers[player] or {visual=false,camera=false}
		view[channel]=true
		viewers[player]=view
	end
	local function selectGroup(group,channel)
		if group=="Player" then
			assert(subject,bridgeText("Укажите игрока или список зрителей", "Specify a player or an explicit audience"))
			add(subject,channel)
		elseif group=="All" then
			for _,player in Players:GetPlayers() do add(player,channel) end
		elseif typeof(group)=="Instance" then add(group,channel)
		elseif type(group)=="table" then
			for _,member in group do
				if type(member)=="number" then
					local player=Players:GetPlayerByUserId(member)
					if player then add(player,channel) end
				else add(member,channel) end
			end
		else error(bridgeText("Укажите All, Player, объект Player или список игроков", "Expected All, Player, a Player instance or a list of players")) end
	end
	selectGroup(if options.Audience==nil then "Player" else options.Audience,"visual")
	if hasCamera and options.Camera~=false then
		if options.Camera==nil or options.Camera==true then
			if subject and viewers[subject] then add(subject,"camera") end
		else selectGroup(options.Camera,"camera") end
	end
	assert(next(viewers),bridgeText("Среди выбранных зрителей нет подключённых игроков", "No connected viewers selected"))
	return viewers
end


local function configFor(result)
	local folder=game:GetService("ServerScriptService"):FindFirstChild("RobloxRigBridgeTriggers")
	if not folder then return nil end
	local id=result:GetAttribute("RRB_SceneId")
	local found
	for _,config in folder:GetChildren() do
		if config:IsA("ModuleScript") and config:GetAttribute("RRB_Trigger")==true
			and id and config:GetAttribute("RRB_SceneId")==id then
			assert(not found,bridgeText("Повторяются настройки запуска катсцены", "Duplicate trigger settings for this cutscene"))
			found=config
		end
	end
	return found
end
local function settingsFor(result)
	local found=configFor(result)
	if not found then return {} end
	local settings=require(found)
	assert(type(settings)=="table",bridgeText("Настройки катсцены должны возвращать таблицу", "The trigger settings must return a table"))
	return editorOptions(settings,found)
end

local function cleanTemplate(folder,map)
	-- ReplicatedStorage contains inert asset templates, never running scene scripts.
	for _,object in folder:GetDescendants() do
		if not object:IsDescendantOf(folder) then continue end
		if object:IsA("LuaSourceContainer") or object:IsA("BaseScript") or object:IsA("ModuleScript")
			or object:IsA("Animator") or object:IsA("Tool") or object:IsA("ProximityPrompt") or object:IsA("ClickDetector") then object:Destroy()
		elseif object:IsA("BasePart") then
			object.Anchored,object.CanCollide,object.CanTouch,object.CanQuery=true,false,false,false
		elseif object:IsA("Sound") then
			object:SetAttribute("RRB_PrivateSoundPlaying",object.Playing==true)
			object.Playing=false; object.PlayOnRemove=false
		end
	end
	-- References between independently cloned roots must point into the template.
	for _,object in folder:GetDescendants() do
		local properties={}
		if object:IsA("Motor6D") or object:IsA("Weld") or object:IsA("WeldConstraint") or object:IsA("ManualWeld") then properties={"Part0","Part1"}
		elseif object:IsA("Constraint") or object:IsA("Beam") or object:IsA("Trail") then properties={"Attachment0","Attachment1"}
		elseif object:IsA("ObjectValue") then properties={"Value"}
		elseif object:IsA("SurfaceGui") or object:IsA("BillboardGui") or object:IsA("Highlight") then properties={"Adornee"} end
		for _,property in properties do
			local source=object[property]
			if source and not source:IsDescendantOf(folder) then object[property]=map[source] end
		end
	end
end

-- Snapshot the subject once so distant spectators can render it even when its
-- Workspace character isn't streamed in. No server animation or physics here.
local function snapshot(rig,sequence)
	local folder=Instance.new("Folder")
	local ok,problem=pcall(function()
		folder.Name="RRB_View_"..game:GetService("HttpService"):GenerateGUID(false)
		local map=Playback.CloneSources({rig},folder)
		local actor=map[rig]
		actor.Name="Actor"
		for _,item in actor:GetDescendants() do
			if item:IsA("KeyframeSequence") then item:Destroy() end
		end
		if sequence then
			local clip=sequence:Clone()
			assert(clip,bridgeText("Включите Archivable у анимации", "The animation must be Archivable"))
			clip.Name="Clip"
			clip.Parent=folder
		end
		cleanTemplate(folder,map)
		-- ObjectValue follows streaming in and out. Only selected clients mask it.
		local link=Instance.new("ObjectValue")
		link.Name,link.Value,link.Parent="Original",rig,folder
		folder:SetAttribute("RRB_PrivateDescendantCount",#folder:GetDescendants())
		folder.Parent=root
	end)
	if not ok then folder:Destroy(); error(problem,0) end
	return folder
end

local function prepareProp(copy,source,link)
	local pivot=if source:IsA("Model") then source:GetPivot() else source.CFrame
	local basis=link and link:GetAttribute("RRB_RestPivot")
	if typeof(basis)=="CFrame" then
		-- cleanTemplate anchored the private copy. Leave the live vehicle,
		-- its constraints and its network ownership alone.
		for _,part in copy:GetDescendants() do
			if not part:IsA("BasePart") then continue end
			local key=Selection.PropRestKey(part)
			local rest=key and link:GetAttribute(key)
			if typeof(rest)=="CFrame" then
				pivot=basis
				part.CFrame=basis*rest
			end
		end
		if copy:IsA("BasePart") then copy.CFrame=pivot end
	end
	-- WorldPivot does not replicate. Preserve the exact edit-time frame
	-- even when it is far from the centre of the model's bounding box.
	if copy:IsA("Model") then copy:SetAttribute("RRB_ViewPivot",pivot) end
end

local function privateSources(result,scene,data,bindings)
	local cached=templates[result]
	local stale=not cached or not cached.folder.Parent or cached.scene~=scene
	if not stale then
		for _,actor in data.actors do
			if actor.role~="PLAYER_PLACEHOLDER" and not cached.map[bindings.Actors[actor.id]] then stale=true end
		end
		for _,list in {bindings.Props,bindings.Environment} do
			for _,object in list do if not cached.map[object] then stale=true end end
		end
	end
	if stale then
		local folder=Instance.new("Folder"); folder.Name="_PrivateSceneTemplates"
		local included={}
		if scene then included[scene]=true end
		for _,actor in data.actors do
			if actor.role~="PLAYER_PLACEHOLDER" then included[bindings.Actors[actor.id]]=true end
		end
		for _,list in {bindings.Props,bindings.Environment} do for _,object in list do included[object]=true end end
		local ok,map=pcall(function()
			local cloned=Playback.CloneSources(Playback.SourceRoots(included),folder)
			if data.effects and scene then
				bindings.Media=Selection.Media(scene,data)
				Playback.StageEffects(data,bindings,cloned[scene],cloned,CFrame.identity)
			end
			cleanTemplate(folder,cloned)
			return cloned
		end)
		if not ok then folder:Destroy(); error(map,0) end
		-- Instance references in the start event can arrive before a new template.
		if scene then map[scene]:SetAttribute("RRB_ViewScene",true) end
		for _,actor in data.actors do
			if actor.role~="PLAYER_PLACEHOLDER" then map[bindings.Actors[actor.id]]:SetAttribute("RRB_ViewActor",actor.id) end
		end
		local stored=result:FindFirstChild("Bindings")
		for id,source in bindings.Props do
			local copy=map[source]
			copy:SetAttribute("RRB_ViewProp",id)
			prepareProp(copy,source,stored and stored:FindFirstChild(id))
		end
		for _,source in bindings.Environment do map[source]:SetAttribute("RRB_ViewEnvironment",true) end
		for _,source in bindings.Placeholders do
			if map[source] then map[source]:SetAttribute("RRB_ViewPlaceholder",true) end
		end
		if cached then cached.folder:Destroy() end
		local obsolete=result:FindFirstChild(folder.Name)
		if obsolete then obsolete:Destroy() end
		folder:SetAttribute("RRB_PrivateDescendantCount",#folder:GetDescendants())
		folder.Parent=result
		cached={folder=folder,map=map,scene=scene,sourceAnchor=bindings.SourceAnchor}; templates[result]=cached
	end
	local copy={Actors={},Props={},Environment={},Placeholders={},Scene=cached.map[scene],SourceAnchor=cached.sourceAnchor}
	local mask={}
	if scene then mask[scene]=true end
	for _,actor in data.actors do
		local source=bindings.Actors[actor.id]
		copy.Actors[actor.id]=if actor.role=="PLAYER_PLACEHOLDER" then source else cached.map[source]
		mask[source]=true
	end
	for id,source in bindings.Props do copy.Props[id]=cached.map[source]; mask[source]=true end
	for _,source in bindings.Environment do table.insert(copy.Environment,cached.map[source]); mask[source]=true end
	for _,source in bindings.Placeholders do
		mask[source]=true
		if cached.map[source] then table.insert(copy.Placeholders,cached.map[source]) end
	end
	for _,source in Selection.Media(scene,data) do mask[source]=true end
	copy.Mask=Playback.SourceRoots(mask)
	return copy
end
-- One timeline belongs to the server. Acknowledgements never select its start
-- or prolong the scene. Spectators can receive several independent timelines.
local sessions={}
local function finish(state,restorePosition,reason)
	if not state or sessions[state.token]~=state then return end
	sessions[state.token]=nil
	state.admit=nil
	if state.owner and active[state.owner]==state then active[state.owner]=nil end
	if state.connection then state.connection:Disconnect(); state.connection=nil end
	for player in state.viewers do
		if player.Parent then root.PlayCinematic:FireClient(player,"stop",state.token,restorePosition~=false,reason) end
	end
	if state.temporary then state.temporary:Destroy() end
	if state.options.BeforeRestore then
		local ok,problem=pcall(state.options.BeforeRestore,state.context)
		if not ok then warn("[Rig Bridge] "..tostring(problem)) end
	end
	if state.options.OnStopped then
		local ok,problem=pcall(state.options.OnStopped,reason,state.context)
		if not ok then warn("[Rig Bridge] "..tostring(problem)) end
	end
end
function Service.Stop(player, restorePosition)
	finish(active[player],restorePosition,"Stopped")
end

local function dropViewer(state,player,reason)
	if player.Parent and reason=="Failed" then root.PlayCinematic:FireClient(player,"stop",state.token,true) end
	state.viewers[player]=nil
	if not next(state.viewers) then finish(state,true,reason) end
end

local function launch(owner,result,anchor,options,context,viewers,sources,temporary,data)
	assert(options.Events==nil or type(options.Events)=="table",bridgeText("Events должна быть таблицей","Events must be a table"))
	if data then context.SceneId,context.SceneName=data.scene_id,result:GetAttribute("RRB_SceneName") or data.name end
	if owner then finish(active[owner],true,"Replaced") end
	local token=game:GetService("HttpService"):GenerateGUID(false)
	local state={token=token,owner=owner,viewers=viewers,context=context,options=options,temporary=temporary}
	sessions[token]=state
	if owner then active[owner]=state end
	local ok,message=pcall(function()
		if options.BeforeBegin then options.BeforeBegin(context) end
		if sessions[token]~=state then return end
		local start=workspace:GetServerTimeNow()+0.15
		state.start=start
		context.Token,context.StartTime=token,start
		local function send(player,view,skipThrough)
			root.PlayCinematic:FireClient(player,"start",result,anchor,start,token,view.camera,{
				Private=true,Visual=view.visual,Sources=if view.visual then sources else nil,
				EventSkipThrough=skipThrough or 0,
				Owner=owner,Clip=context.Clip,Loop=context.Loop,Duration=context.Duration,
				StudioClean=if player==owner and options._StudioClean==true and RunService:IsStudio() then true else nil,
				Temporary=if state.temporary and view.visual then state.temporary.Name else nil,
			})
		end
		for player,view in viewers do
			if sessions[token]~=state then return end
			send(player,view)
		end
		if data then
			-- Late admission is an explicit server decision. Never restart the clock.
			state.admit=function(player,withCamera)
				assert(typeof(player)=="Instance" and player:IsA("Player") and player.Parent and Players:GetPlayerByUserId(player.UserId)==player,
					bridgeText("Укажите подключённого игрока","Expected a connected player"))
				if viewers[player] or workspace:GetServerTimeNow()>=start+context.Duration then return false end
				if context.Character and player~=owner and not state.temporary then
					state.temporary=snapshot(context.Character)
				end
				local view={visual=true,camera=withCamera==true and #data.cameras>0}
				viewers[player]=view
				send(player,view,math.max(0,workspace:GetServerTimeNow()-start))
				return true
			end
		end
		local advance=nil
		if data and data.events and options.Events then
			local timeline=require(root:WaitForChild("CinematicTimeline"))
			local cursor=timeline.Events(data)
			local function alive() return sessions[token]==state end
			local function emit(event,seconds)
				if event.channel~="SERVER" then return end
				local handler=options.Events[event.name]
				if handler then timeline.Invoke(handler,context,event,seconds) end
			end
			advance=function(elapsed) cursor(elapsed,emit,alive) end
		end
		if sessions[token]~=state then return end
		state.connection=RunService.Heartbeat:Connect(function()
			if owner and (not owner.Parent or (context.Character and owner.Character~=context.Character)) then
				finish(state,true,"CharacterChanged")
				return
			end
			if context.Rig and not context.Rig.Parent then finish(state,true,"RigRemoved"); return end
			local elapsed=workspace:GetServerTimeNow()-start
			if not state.confirmed and elapsed>=8 then
				finish(state,true,"Timeout")
				for player in viewers do
					if player.Parent then root.PlayCinematic:FireClient(player,"error",bridgeText("Клиент не начал воспроизведение", "The client did not start playback")) end
				end
			elseif elapsed>=0 then
				if advance then advance(math.min(elapsed,context.Duration)) end
				if not context.Loop and elapsed>=context.Duration then
					finish(state,options.RestorePosition==true,"Completed")
				end
			end
		end)
	end)
	if not ok then finish(state,true,"Failed"); error(message,0) end
	return {Stop=function() finish(state,true,"Stopped") end,Token=token,StartTime=state.start,Duration=context.Duration,
		AddViewer=if data then function(player,withCamera)
			if sessions[token]~=state or not state.admit then return false end
			return state.admit(player,withCamera)
		end else nil}
end

local function resolveSources(player,value,anchor)
	local result=resultFor(value)
	local data=require(result:WaitForChild("SceneData"))
	local runtime=require(result:WaitForChild("PlaybackAdapter"))
	local validation=require(result:WaitForChild("CinematicValidation"))
	data=validation.Normalize(data)
	local scene=sceneFor(data.scene_id)
	assert(scene or anchor,bridgeText("Не найден исходный Model сцены; передайте CutsceneAnchor", "The original scene Model is missing. Provide CutsceneAnchor."))
	local automatic=anchor==nil
	anchor=if automatic then CFrame.identity else frame(anchor)
	local stored=result:WaitForChild("Bindings")
	local bindings={Actors={},Props={},Environment={},Placeholders={},Scene=scene}
	local playerCount=0
	for _, actor in data.actors do
		local link=stored:FindFirstChild(actor.id)
		local object=link and link.Value
		if actor.role=="PLAYER_PLACEHOLDER" then
			playerCount+=1
			assert(player,bridgeText("В сцене есть роль игрока. Передайте участника первым аргументом.", "This scene has a player role. Pass the subject Player as the first argument."))
			if object and object~=player.Character then table.insert(bindings.Placeholders,object) end
			object=player.Character
			assert(object and object.Parent,bridgeText("Персонаж игрока ещё не появился", "The player character has not spawned"))
			bindings.PlayerCharacter=object
		end
		assert(object,bridgeText("Нет объекта для анимации: ", "Missing animation target: ")..actor.name)
		bindings.Actors[actor.id]=object
	end
	assert(playerCount<=1,bridgeText("Для одного запуска поддерживается один подключённый игрок", "Only one player role can be assigned per run"))
	for _, prop in data.animated_props do
		local link=stored:FindFirstChild(prop.id)
		local object=link and link.Value
		assert(object,bridgeText("Нет подвижного предмета: ", "Missing animated prop: ")..prop.name)
		bindings.Props[prop.id]=object
	end
	if scene then
		for _, entry in Selection.Entries(scene,"Environment") do
			assert(entry.object,bridgeText("Не найден объект окружения: ", "Scenery object not found: ")..entry.link.Name)
			table.insert(bindings.Environment,entry.object)
		end
	end
	bindings.SourceAnchor=if scene then Origin.PlaybackFrame(scene) else anchor
	if automatic then anchor=bindings.SourceAnchor end
	return result,scene,data,bindings,runtime,anchor
end

function Service.Prepare(player,value,anchor)
	assert(RunService:IsServer(),bridgeText("Вызывайте CinematicService.Prepare на сервере", "CinematicService.Prepare is server-only"))
	local result,scene,data,bindings=resolveSources(player,value,anchor)
	-- Begin replication during the fade, without starting an animation or camera.
	privateSources(result,scene,data,bindings)
end

local function playerFrame(player)
	local character=player and player.Character
	local rootPart=character and character:FindFirstChild("HumanoidRootPart")
	assert(rootPart and rootPart:IsA("BasePart"),bridgeText("Для старта у игрока нужен появившийся персонаж с HumanoidRootPart", "Player mode needs a spawned character with HumanoidRootPart"))
	return rootPart.CFrame
end

local function mergeOptions(defaults,overrides)
	local options=table.clone(defaults)
	for key,value in overrides or {} do options[key]=value end
	if overrides and overrides.Offset~=nil and overrides.OffsetMode==nil then options.OffsetMode="Manual" end
	return options
end

local function play(player, value, anchor, options, atPlayer, configured)
	assert(RunService:IsServer(),bridgeText("Запускайте CinematicService.Play из серверного Script", "Call CinematicService.Play from a server Script"))
	options=options or {}
	local result,scene,data,bindings,runtime,resolvedAnchor=resolveSources(player,value,anchor)
	-- Legacy Play/PlayAtPlayer keep their own placement and use UI audience
	-- settings without evaluating game code in the trigger module.
	if not configured then
		local config=configFor(result)
		if config then
			options=mergeOptions(editorOptions({},config),options)
		end
	end
	local marker=if typeof(anchor)=="Instance" then anchor else nil
	local automatic,offset=Placement.Settings(options,atPlayer or anchor~=nil)
	anchor=resolvedAnchor
	local reference=anchor
	-- Read-only compatibility validation. Never Begin/Apply against live objects.
	local preview=Playback.New(data,anchor,bindings,runtime)
	if atPlayer then
		-- Snapshot once. Rebase the entire shot, including the camera and other
		-- actors, against the same effective first frame used by Playback.Apply.
		local subject
		for _, actor in preview.actors do
			if actor.data.role=="PLAYER_PLACEHOLDER" then subject=actor; break end
		end
		if subject then
			local first=runtime.Sample(data,0).actors[subject.data.id].cframe
			reference=subject.root.CFrame
			anchor=reference*offset*(subject.delta*first):Inverse()
		else
			reference=playerFrame(player)
			anchor=reference*offset
		end
	else
		anchor=anchor*offset
	end
	if automatic then
		anchor=Placement.Raise(anchor,reference,data,preview,runtime,bindings,result.SceneData,marker)
	end
	local viewers=recipients(player,options,#data.cameras>0)
	local sources=privateSources(result,scene,data,bindings)
	local temporary
	if bindings.PlayerCharacter then
		for viewer,view in viewers do
			if view.visual and viewer~=player then
				temporary=snapshot(bindings.PlayerCharacter)
				break
			end
		end
	end
	return launch(player,result,anchor,options,{
		Player=player,Character=bindings.PlayerCharacter,Anchor=anchor,Duration=data.duration,
		Actors=bindings.Actors,Props=bindings.Props,Result=result,
	},viewers,sources,temporary,data)
end
function Service.Play(player, value, anchor, options)
	return play(player, value, anchor, options, false)
end
function Service.PlayAtPlayer(player, value, options)
	return play(player, value, nil, options, true)
end

-- A server trigger can override this scene's defaults for just one occurrence.
-- Anchor is sampled on every call. Moving it later does not drag a running shot.
local function trigger(player,result,defaults,overrides)
	assert(overrides==nil or type(overrides)=="table",bridgeText("Ожидается таблица параметров катсцены", "Expected a table of cutscene options"))
	local options=mergeOptions(defaults,overrides)
	local mode=options.Mode or "Original"
	assert(mode=="Original" or mode=="Player" or mode=="Anchor",bridgeText("Укажите режим Original, Player или Anchor", "Mode must be Original, Player or Anchor"))
	if mode=="Anchor" then
		local marker=options.Anchor
		if type(marker)=="function" then marker=marker(player) end
		assert(marker,bridgeText("Задайте Anchor в настройках запуска", "Set Anchor in the trigger settings"))
		return play(player,result,marker,options,false,true)
	end
	assert(not (overrides and overrides.Anchor),bridgeText("При передаче Anchor задайте Mode = 'Anchor'", "Specify Mode = 'Anchor' when passing an Anchor"))
	return play(player,result,nil,options,mode=="Player",true)
end
function Service.Trigger(player,value,options)
	assert(RunService:IsServer(),bridgeText("Вызывайте Trigger из серверного Script", "Use Trigger from a server Script"))
	local result=resultFor(value)
	return trigger(player,result,settingsFor(result),options)
end

-- Public, server-only entry point for an imported KeyframeSequence. No scene,
-- player role, camera or client request is needed for a game-controlled NPC.
function Service.PlayAnimation(player,sequence,overrides)
	assert(RunService:IsServer(),bridgeText("Вызывайте PlayAnimation из серверного Script", "Use PlayAnimation from a server Script"))
	assert(typeof(sequence)=="Instance" and sequence:IsA("KeyframeSequence"),bridgeText("Ожидается KeyframeSequence", "Expected a KeyframeSequence"))
	local options=editorOptions({},sequence)
	for key,value in overrides or {} do options[key]=value end
	local rig=options.Rig or (player and player.Character)
	assert(rig and rig:IsA("Model") and rig.Parent,bridgeText("Передайте модель рига или игрока с персонажем", "Pass a rig Model or a player with a character"))
	local viewers=recipients(player,options,false)
	local clip=require(root:WaitForChild("RigClip")).Compile(rig,sequence)
	local mode=options.Mode or "Original"
	local anchor
	if mode=="Original" then anchor=clip.root.CFrame
	elseif mode=="Player" then anchor=playerFrame(player)
	elseif mode=="Anchor" then
		local marker=options.Anchor
		anchor=frame(if type(marker)=="function" then marker(player) else marker)
	else error(bridgeText("Укажите режим Original, Player или Anchor", "Mode must be Original, Player or Anchor")) end
	assert(not options.Offset or typeof(options.Offset)=="CFrame",bridgeText("Offset должен быть CFrame", "Offset must be a CFrame"))
	anchor=anchor*(options.Offset or CFrame.identity)
	local looped=if options.Loop==nil then sequence.Loop else options.Loop
	assert(type(looped)=="boolean" and (not looped or clip.duration>0),bridgeText("Неверные настройки повтора", "Invalid loop settings"))
	local sources={Mask={rig},SourceAnchor=clip.root.CFrame}
	return launch(player,nil,anchor,options,{
		Player=player,Character=if player and player.Character==rig then rig else nil,
		Rig=rig,Anchor=anchor,Duration=clip.duration,Clip=true,Loop=looped,Sequence=sequence,
	},viewers,sources,snapshot(rig,sequence))
end

-- Client request only. The server decides if, where and for whom to play.
-- LocalScript only. Returns an unsubscribe function. No client-to-server
-- message accepts an event name, frame, time, or callback.
function Service.OnClientEvent(scene, name, callback)
	assert(RunService:IsClient() and type(scene)=="string" and scene~="" and type(name)=="string"
		and name~="" and type(callback)=="function",
		bridgeText("В LocalScript укажите сцену, имя события и функцию","In a LocalScript provide a scene, event name and callback"))
	return require(root:WaitForChild("CinematicTimeline")).Listen(scene,name,callback)
end

function Service.Request(name)
	assert(RunService:IsClient() and typeof(name)=="string",bridgeText("Вызывайте Request(sceneName) из LocalScript", "Use Request(sceneName) from a LocalScript"))
	root:WaitForChild("PlayCinematic"):FireServer("request",name)
end
function Service.Init()
	if initialized then return end
	initialized=true
	assert(RunService:IsServer(),bridgeText("CinematicService.Init работает на сервере", "CinematicService.Init runs on the server"))
	Playback.ClearEditPreviewCopies()
	local remote=root:WaitForChild("PlayCinematic")
	local cooldown={}
	local pending={}
	local function clientRequest(player,value)
		if active[player] or pending[player] or os.clock()-(cooldown[player] or -math.huge)<0.25 then return end
		pending[player]=true
		cooldown[player]=os.clock()
		local ok,problem=pcall(function()
			if type(value)=="string" then
				-- Reject unknown remote names before searching a potentially large map.
				local folder=game:GetService("ServerScriptService"):FindFirstChild("RobloxRigBridgeTriggers")
				if not folder then return end
				local known=false
				for _,config in folder:GetChildren() do
					if config:GetAttribute("RRB_Trigger")==true and (config.Name==value or config:GetAttribute("RRB_SceneId")==value) then
						known=true
						break
					end
				end
				if not known then return end
			end
			local result=resultFor(value)
			if requestHandlers[result] then return end
			local scene=sceneFor(result:GetAttribute("RRB_SceneId"))
			if not scene or scene:GetAttribute("RRB_LastResult")~=result.Name then return end
			local config=settingsFor(result)
			if type(config.Authorize)~="function" then return end
			local character=player.Character
			-- Never forward client-supplied players, anchors, callbacks or options.
			local approved=config.Authorize(player)
			if type(approved)~="table" or active[player] or not player.Parent or player.Character~=character then return end
			trigger(player,result,config,approved)
		end)
		pending[player]=nil
		if not ok then warn("[Rig Bridge] "..tostring(problem)) end
	end
	local function request(player,value,action,camera,placement,clean)
		if action=="started" or action=="failed" then
			local state=sessions[value]
			if state and state.viewers[player] then
				if action=="started" then state.confirmed=true
				else dropViewer(state,player,"Failed") end
			end
			return
		end
		-- Only the Studio panel has direct play / stop controls. An error from a
		-- previous presentation must never stop a newer server-triggered scene.
		if not RunService:IsStudio() then return end
		-- Also stop a registered preparation that has not created a playback yet.
		if action=="stop" then
			for _, handler in requestHandlers do
				local ok,problem=pcall(handler,player,"stop")
				if not ok then warn("[Rig Bridge] "..tostring(problem)) end
			end
			Service.Stop(player,true)
			return
		end
		if action~="play" then return end
		if os.clock()-(cooldown[player] or -math.huge)<0.25 then return end
		cooldown[player]=os.clock()
		local ok,message=pcall(function()
			local result=resultFor(value)
			if requestHandlers[result] then requestHandlers[result](player); return end
			-- The older test panel sent a boolean for the first two placements.
			local mode=if placement==true or placement=="Player" then "Player"
				elseif placement=="Anchor" then "Anchor" else "Original"
			local overrides={Mode=mode,RestorePosition=true}
			if clean==true then overrides._StudioClean=true end
			if camera==false then overrides.Camera=false end
			trigger(player,result,settingsFor(result),overrides)
		end)
		if not ok then remote:FireClient(player,"error",tostring(message)) end
	end
	table.insert(connections,remote.OnServerEvent:Connect(function(player,action,id,camera,placement,clean)
		if action=="request" then
			if typeof(id)=="string" and #id>0 and #id<=256 and camera==nil and placement==nil then
				clientRequest(player,id)
			end
			return
		end
		request(player,id,action,camera,placement,clean)
	end))
	local results=root:WaitForChild("Cinematics")
	local function bind(result)
		if requestHandlers[result] then return end
		local event=result:FindFirstChild("Play")
		if event and event:IsA("RemoteEvent") and not remoteConnections[event] then
			remoteConnections[event]=event.OnServerEvent:Connect(function(player,...)
				if select("#",...)==0 then clientRequest(player,result) end
			end)
		end
	end
	for _, result in results:GetChildren() do bind(result) end
	table.insert(connections,results.ChildAdded:Connect(bind))
	table.insert(connections,Players.PlayerRemoving:Connect(function(player)
		finish(active[player],true,"PlayerLeft")
		for _,state in sessions do
			if state.viewers[player] then dropViewer(state,player,"PlayerLeft") end
		end
		cooldown[player],pending[player]=nil,nil
	end))
end
return Service
