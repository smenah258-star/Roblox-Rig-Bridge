-- Every cinematic actor, prop, effect and camera belongs only to this client.
-- Запуск и проверку события выполняет сервер. Не редактируйте сгенерированный LocalScript.
-- Optional client request in your own LocalScript: require(root.CinematicService).Request("Intro")
-- Enable it in ServerScriptService/RobloxRigBridgeTriggers/<scene> via Authorize(player).
local Players=game:GetService("Players")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local RunService=game:GetService("RunService")
local root=ReplicatedStorage:WaitForChild("RobloxRigBridge")
local remote=root:WaitForChild("PlayCinematic")
local Playback=require(root:WaitForChild("CinematicPlayback"))
local active=nil
local statusLabel=nil
local language=script:GetAttribute("RRB_Language")=="ru" and "ru" or "en"
local function t(ru,en)
	return if language=="en" then en else ru
end
local statusRu,statusEn="Выберите катсцену и нажмите «Пуск»","Choose a cutscene and press Play"
-- Local presentation signal: preparation is not the first animated frame.
local STARTED_ATTRIBUTE="RRB_PlaybackStartedToken"
Players.LocalPlayer:SetAttribute(STARTED_ATTRIBUTE,nil)
local function status(ru,en)
	statusRu,statusEn=ru,en or ru
	local text=t(statusRu,statusEn)
	if statusLabel then statusLabel.Text=text end
	print("[Rig Bridge] "..text)
end
local function showError(message)
	status("Ошибка · "..tostring(message),"Error · "..tostring(message))
end
local function restoreCamera(state)
	local camera=state.camera; state.camera=nil
	if camera and camera.object.Parent then
		for _, saved in camera.values do pcall(function() camera.object[saved[1]]=saved[2] end) end
	end
end
local function setCamera(state, enabled)
	state.useCamera=enabled
	if state.camera and (not enabled or state.camera.object~=workspace.CurrentCamera) then restoreCamera(state) end
	if not enabled or state.camera or not state.data or #state.data.cameras==0 then return end
	local camera=workspace.CurrentCamera
	assert(camera,t("Нет активной камеры","CurrentCamera is unavailable"))
	state.camera={object=camera,values={}}
	for _, name in {"CameraType","CameraSubject","FieldOfViewMode","FieldOfView","CFrame","Focus"} do
		table.insert(state.camera.values,{name,camera[name]})
	end
end
local sessions={}
local cameraState=nil
local visibilityBound=false
local serial=0

-- The F5 panel installs this only in Studio. A shot owns its own restore
-- callback so a late stop from another viewer cannot change the interface.
local hidePreviewUI

-- Only a shot that was granted a camera can temporarily take it over.
local function chooseCamera()
	local nextState=nil
	for _,state in sessions do
		if state.useCamera and state.ready and (not nextState or state.order>nextState.order) then nextState=state end
	end
	if cameraState~=nextState then
		if cameraState then restoreCamera(cameraState) end
		cameraState=nextState
	end
end

local function stop(state)
	if not state or sessions[state.token]~=state then return end
	sessions[state.token]=nil
	if active==state then active=nil end
	if state.restoreUI then state.restoreUI() end
	if state.connection then state.connection:Disconnect() end
	if state.sounds then state.sounds.Clear() end
	if visibilityBound and not next(sessions) then
		visibilityBound=false
		RunService:UnbindFromRenderStep("RRB_PrivateSceneVisibility")
	end
	chooseCamera()
	if state.poses then
		local ok,message=pcall(state.poses.Restore)
		if not ok then warn("[Rig Bridge] "..tostring(message)) end
	end
	if Players.LocalPlayer:GetAttribute(STARTED_ATTRIBUTE)==state.token then
		Players.LocalPlayer:SetAttribute(STARTED_ATTRIBUTE,nil)
	end
end

local function waitTemplates(state,parent,name)
	local folder=parent:WaitForChild(name,5)
	assert(folder,t("Геометрия сцены ещё загружается","Scene geometry is still loading"))
	local deadline=workspace:GetServerTimeNow()+5
	while sessions[state.token]==state do
		local count=folder:GetAttribute("RRB_PrivateDescendantCount")
		if count and #folder:GetDescendants()>=count then return folder end
		assert(workspace:GetServerTimeNow()<deadline,t("Не удалось загрузить всю сцену","The full scene could not load"))
		RunService.Heartbeat:Wait()
	end
	return nil
end

local function sceneSources(state,result,data,packet,temporary)
	local folder=waitTemplates(state,result,"_PrivateSceneTemplates")
	if not folder then return end
	local sources=packet.Sources
	local actors,props=table.clone(sources.Actors),table.clone(sources.Props)
	local environment,placeholders={},{}
	local scene=sources.Scene
	for _,item in folder:GetDescendants() do
		local actor,prop=item:GetAttribute("RRB_ViewActor"),item:GetAttribute("RRB_ViewProp")
		if actor and not actors[actor] then actors[actor]=item end
		if prop and not props[prop] then props[prop]=item end
		if item:GetAttribute("RRB_ViewScene") then scene=item end
		if item:GetAttribute("RRB_ViewEnvironment") then table.insert(environment,item) end
		if item:GetAttribute("RRB_ViewPlaceholder") then table.insert(placeholders,item) end
	end
	for _,actor in data.actors do
		if actor.role=="PLAYER_PLACEHOLDER" then
			state.character=actors[actor.id]
			if temporary then actors[actor.id]=temporary.Actor end
		end
	end
	local watch={}
	if workspace.StreamingEnabled then
		local links=result:FindFirstChild("Bindings")
		if links then
			for _,link in links:GetChildren() do
				if link:IsA("ObjectValue") and not link:GetAttribute("RRB_LocalCue") then table.insert(watch,link) end
			end
		end
		if temporary then table.insert(watch,temporary.Original) end
	end
	return {Scene=scene,Actors=actors,Props=props,SourceAnchor=sources.SourceAnchor,Mask=sources.Mask,Watch=watch,
		Environment=if #environment>0 then environment else sources.Environment,
		Placeholders=if #placeholders>0 then placeholders else sources.Placeholders}
end

local function prepare(state,result,anchor,packet)
	local temporary
	if packet.Temporary then
		temporary=waitTemplates(state,root,packet.Temporary)
		if not temporary then return end
	end
	if packet.Clip then
		local clip=require(root:WaitForChild("RigClip")).Compile(temporary.Actor,temporary.Clip)
		local sources={Actors={[clip.data.actors[1].id]=temporary.Actor},Props={},
			Watch=if workspace.StreamingEnabled then {temporary.Original} else nil,
			Mask=packet.Sources.Mask,SourceAnchor=packet.Sources.SourceAnchor}
		state.poses=Playback.NewPrivate(clip.data,anchor,sources,clip.runtime,{PartIds=clip.partIds,DeferShow=true})
		return clip.data,clip.runtime
	end
	local data=require(result:WaitForChild("SceneData",10))
	local runtime=require(result:WaitForChild("PlaybackAdapter",10))
	if packet.Visual~=false then
		local sources=sceneSources(state,result,data,packet,temporary)
		if not sources or sessions[state.token]~=state then return end
		state.poses=Playback.NewPrivate(data,anchor,sources,runtime,{DeferShow=true})
	end
	return data,runtime
end

remote.OnClientEvent:Connect(function(command,result,anchor,start,token,useCamera,presentation)
	if command=="error" then showError(result); return end
	if command=="stop" then
		local ending=sessions[result]
		-- A completion packet can beat the last RenderStepped on a slow client.
		if ending and start=="Completed" and ending.advance then ending.advance(ending.data.duration) end
		if ending then stop(ending); status("Катсцена завершена","Cutscene finished") end
		return
	end
	if command~="start" or sessions[token] then return end
	serial+=1
	local state={token=token,order=serial,allowCamera=useCamera,useCamera=useCamera}
	sessions[token]=state
	local function fail(message)
		if sessions[token]~=state then return end
		stop(state)
		remote:FireServer("failed",token)
		showError(message)
	end
	local ok,message=pcall(function()
		assert(presentation and presentation.Private==true,t("Обновите проигрыватель","Update the cutscene player"))
		if presentation.Owner==Players.LocalPlayer then active=state end
		local data,runtime=prepare(state,result,anchor,presentation)
		if sessions[token]~=state then
			if state.poses then state.poses.Restore() end
			return
		end
		state.data=data
		local displayName=(result and result:GetAttribute("RRB_SceneName")) or data.name
		if data.sounds then
			local timeline=require(root:WaitForChild("CinematicTimeline"))
			if sessions[token]~=state then return end
			state.sounds=timeline.Sounds(data)
			local lead=workspace:GetServerTimeNow()-start
			if lead<0 then state.sounds.Update(lead,1,presentation.Visual~=false,state.useCamera==true) end
		end
		if data.events then
			local timeline=require(root:WaitForChild("CinematicTimeline"))
			local selection=require(root:WaitForChild("CinematicSelection"))
			if sessions[token]~=state then return end
			-- Only viewers admitted mid-shot skip history. Waiting for the model
			-- or a slow first render must not discard an opening cue.
			local cursor=timeline.Events(data,presentation.EventSkipThrough or 0)
			local context={SceneId=data.scene_id,SceneName=displayName,Token=token,StartTime=start,
				Player=presentation.Owner,Anchor=anchor,Result=result,Duration=data.duration}
			local function alive() return sessions[token]==state end
			local function emit(event,seconds)
				if (event.channel=="VISUAL" and presentation.Visual)
					or (event.channel=="CAMERA" and state.useCamera and (cameraState==state or not state.ready)) then
					local link=selection.CueLink(result:FindFirstChild("Bindings"),event)
					if link then
						local target=link.Value
						if target and target.Parent and target:IsA("BindableEvent") then
							target:Fire()
						else
							warn("[Rig Bridge] "..displayName.." · "..event.name..t(" · BindableEvent не загружен"," · BindableEvent unavailable"))
						end
					end
					if alive() then timeline.Local(context,event,seconds,alive) end
				end
			end
			state.advance=function(now) cursor(now,emit,alive) end
		end
		if state.poses and not visibilityBound then
			visibilityBound=true
			RunService:BindToRenderStep("RRB_PrivateSceneVisibility",Enum.RenderPriority.Last.Value,function()
				for _,view in sessions do if view.poses then view.poses.EnforceVisibility() end end
			end)
		end
		state.connection=RunService.RenderStepped:Connect(function()
			if sessions[token]~=state then return end
			-- Never reset zero to the first local frame. A delayed client catches up.
			local elapsed=workspace:GetServerTimeNow()-start
			if elapsed<0 then return end
			local time=if presentation.Loop then elapsed%data.duration else math.min(elapsed,data.duration)
			local applied,problem=pcall(function()
				-- The pose pass already sampled every track, including the camera.
				-- Camera-only viewers still need a sample of their own.
				local samples = if state.poses then state.poses.Apply(time) else nil
				if not state.ready then
					if state.poses then state.poses.Show() end
					state.ready=true
					chooseCamera()
					if hidePreviewUI and presentation.StudioClean and active==state then
						local hidden,reason=pcall(hidePreviewUI,state)
						if not hidden then
							if state.restoreUI then state.restoreUI() end
							warn("[Rig Bridge] "..tostring(reason))
						end
					end
				end
				if cameraState==state then
					setCamera(state,true)
					if state.camera then runtime.Apply(data,samples or runtime.Sample(data,time),anchor,{Camera=state.camera.object}) end
				end
				if not state.started and state.poses then state.poses.StartSounds() end
				if state.sounds then state.sounds.Update(time,1,presentation.Visual~=false,cameraState==state) end
				if state.advance then state.advance(time) end
			end)
			if not applied then fail(problem); return end
			if sessions[token]~=state then return end
			if not state.started then
				state.started=true
				remote:FireServer("started",token)
				if active==state then Players.LocalPlayer:SetAttribute(STARTED_ATTRIBUTE,token) end
			end
			if statusLabel and active==state then statusLabel.Text=string.format("%s  ·  %.2f / %.2f %s",displayName,time,data.duration,t("с","s")) end
		end)
		status("Запущена · "..displayName,"Playing · "..displayName)
	end)
	if not ok then fail(message) end
end)

-- An automatically installed test panel: no user-authored LocalScript needed.
if RunService:IsStudio() then
	local player=Players.LocalPlayer
	local playerGui=player:WaitForChild("PlayerGui")
	local cleanState
	hidePreviewUI=function(state)
		if cleanState then cleanState.restoreUI() end
		local input=game:GetService("UserInputService")
		local starter=game:GetService("StarterGui")
		local layers=Playback.NewVisibilityMask()
		local listeners,undo,seen={},{layers.Restore},{}
		local function listen(signal,callback)
			table.insert(listeners,signal:Connect(callback))
		end
		local function restore()
			if cleanState~=state then return end
			cleanState,state.restoreUI=nil,nil
			for _,connection in listeners do connection:Disconnect() end
			for i=#undo,1,-1 do pcall(undo[i]) end
			player:SetAttribute("RRB_StudioCleanView",nil)
		end
		cleanState,state.restoreUI=state,restore
		listen(input.InputBegan,function(key)
			if key.KeyCode==Enum.KeyCode.F1 then restore() end
		end)
		-- Read before writing. Unsupported CoreGui types and unregistered
		-- CoreScripts are skipped individually, never restored to a guessed value.
		local function temporarily(read,write,value)
			local ok,old=pcall(read)
			if ok and old~=nil and old~=value and pcall(write,value) then
				table.insert(undo,function() write(old) end)
			end
		end
		local function hideProperty(object,key,value)
			temporarily(function() return object[key] end,function(v) object[key]=v end,value)
		end
		local function hideLayer(item)
			if cleanState~=state or seen[item] then return end
			local key,value
			if item:IsA("BillboardGui") or item:IsA("SurfaceGui") then
				-- Local VFX often draw sprites on parts inside CurrentCamera.
				-- Leave those layers to their renderer, including PlayerGui
				-- projections onto camera-local parts, even if created mid-shot.
				local camera=workspace.CurrentCamera
				if camera and (item:IsDescendantOf(camera)
					or (item.Adornee and item.Adornee:IsDescendantOf(camera))) then return end
				key,value="Enabled",false
			elseif item:IsA("ScreenGui") then
				key,value="Enabled",false
			elseif item:IsA("Humanoid") then
				key,value="DisplayDistanceType",Enum.HumanoidDisplayDistanceType.None
			else return end
			seen[item]=true
			layers.HideOne(item)
			listen(item:GetPropertyChangedSignal(key),function()
				if cleanState==state and item[key]~=value then item[key]=value end
			end)
		end
		for _,container in {playerGui,workspace} do
			listen(container.DescendantAdded,hideLayer)
			-- Avoid copying every part of a large map into Luau on frame one.
			local ok,items=pcall(function()
				return container:QueryDescendants("ScreenGui, BillboardGui, SurfaceGui, Humanoid")
			end)
			for _,item in (if ok then items else container:GetDescendants()) do hideLayer(item) end
		end
		hideProperty(input,"MouseIconEnabled",false)
		hideProperty(game:GetService("GuiService"),"TouchControlsEnabled",false)
		hideProperty(game:GetService("ProximityPromptService"),"Enabled",false)
		local bubble=game:GetService("TextChatService"):FindFirstChildOfClass("BubbleChatConfiguration")
		if bubble then hideProperty(bubble,"Enabled",false) end
		for _,kind in Enum.CoreGuiType:GetEnumItems() do
			if kind~=Enum.CoreGuiType.All then
				temporarily(function() return starter:GetCoreGuiEnabled(kind) end,
					function(v) starter:SetCoreGuiEnabled(kind,v) end,false)
			end
		end
		temporarily(function() return starter:GetCore("TopbarEnabled") end,
			function(v) starter:SetCore("TopbarEnabled",v) end,false)
		player:SetAttribute("RRB_StudioCleanView",true)
	end
	local colors={
		panel=Color3.fromRGB(29,32,42), border=Color3.fromRGB(60,65,81),
		control=Color3.fromRGB(47,52,67), accent=Color3.fromRGB(132,222,202),
		text=Color3.fromRGB(241,243,249), muted=Color3.fromRGB(184,191,210),
	}
	local function round(object,radius)
		local corner=Instance.new("UICorner")
		corner.CornerRadius=UDim.new(0,radius)
		corner.Parent=object
	end
	local function border(object)
		local stroke=Instance.new("UIStroke")
		stroke.ApplyStrokeMode=Enum.ApplyStrokeMode.Border
		stroke.Color=colors.border
		stroke.Parent=object
	end
	local gui=Instance.new("ScreenGui")
	gui.Name="RigBridgeCinematics"; gui.ResetOnSpawn=false
	gui.Parent=playerGui
	gui.Destroying:Connect(function()
		if cleanState then cleanState.restoreUI() end
	end)
	local panel=Instance.new("Frame")
	panel.Name="CutscenePreview"
	panel.AutoLocalize=false
	panel.Size=UDim2.new(1,-32,0,217); panel.AnchorPoint=Vector2.new(1,1)
	panel.Position=UDim2.new(1,-16,1,-16); panel.BackgroundColor3=colors.panel; panel.BorderSizePixel=0
	panel.Parent=gui
	local limits=Instance.new("UISizeConstraint")
	limits.MaxSize=Vector2.new(420,217); limits.Parent=panel
	round(panel,12); border(panel)
	local function control(class,parent,position,size)
		local object=Instance.new(class)
		object.Position,object.Size=position,size
		object.Font=Enum.Font.BuilderSans
		object.TextSize=14; object.TextColor3=colors.text; object.TextTruncate=Enum.TextTruncate.AtEnd
		object.BorderSizePixel=0
		object.Parent=parent
		if class=="TextButton" then object.BackgroundColor3=colors.control; round(object,7)
		else object.BackgroundTransparency=1 end
		return object
	end
	local title=control("TextLabel",panel,UDim2.fromOffset(12,8),UDim2.new(1,-82,0,25))
	title.Name="Title"
	title.Font=Enum.Font.BuilderSansBold; title.TextSize=16; title.TextXAlignment=Enum.TextXAlignment.Left
	local localeButton=control("TextButton",panel,UDim2.new(1,-64,0,8),UDim2.fromOffset(52,25))
	localeButton.Name="Language"
	local choose=control("TextButton",panel,UDim2.fromOffset(12,41),UDim2.new(1,-24,0,30))
	choose.Name="ChooseScene"
	local placement=control("TextButton",panel,UDim2.fromOffset(12,78),UDim2.new(1,-24,0,30))
	placement.Name="Placement"
	local mode="Original"
	local actions=Instance.new("Frame")
	actions.Name="Actions"
	actions.Size=UDim2.new(1,-24,0,30); actions.Position=UDim2.fromOffset(12,115)
	actions.BackgroundTransparency=1; actions.Parent=panel
	local playButton=control("TextButton",actions,UDim2.fromScale(0,0),UDim2.new(1/3,-4,1,0))
	playButton.Name="Play"
	playButton.BackgroundColor3=colors.accent
	playButton.TextColor3=colors.panel
	playButton.Font=Enum.Font.BuilderSansBold
	local stopButton=control("TextButton",actions,UDim2.new(1/3,2,0,0),UDim2.new(1/3,-4,1,0))
	local cameraButton=control("TextButton",actions,UDim2.new(2/3,4,0,0),UDim2.new(1/3,-4,1,0))
	local cleanButton=control("TextButton",panel,UDim2.fromOffset(12,152),UDim2.new(1,-24,0,30))
	cleanButton.Name="PlayWithoutUI"
	cleanButton.TextColor3=colors.accent
	cleanButton.Font=Enum.Font.BuilderSansBold
	cleanButton.TextWrapped=true
	statusLabel=control("TextLabel",panel,UDim2.fromOffset(12,187),UDim2.new(1,-24,0,23))
	statusLabel.Name="Status"
	statusLabel.TextSize=13; statusLabel.TextColor3=colors.muted; statusLabel.TextXAlignment=Enum.TextXAlignment.Left
	local selected,selectedName
	local camera=true
	local menu=Instance.new("ScrollingFrame")
	menu.Position=UDim2.fromOffset(0,-181); menu.Size=UDim2.new(1,0,0,173)
	menu.Visible=false; menu.AutomaticCanvasSize=Enum.AutomaticSize.Y; menu.CanvasSize=UDim2.new()
	menu.BackgroundColor3=colors.panel; menu.BorderSizePixel=0; menu.ScrollBarThickness=4
	menu.ScrollBarImageColor3=colors.muted; menu.Parent=panel
	round(menu,10); border(menu)
	local list=Instance.new("UIListLayout")
	list.Padding=UDim.new(0,5); list.SortOrder=Enum.SortOrder.LayoutOrder; list.Parent=menu
	local padding=Instance.new("UIPadding")
	padding.PaddingTop=UDim.new(0,7); padding.PaddingBottom=UDim.new(0,7)
	padding.PaddingLeft=UDim.new(0,7); padding.PaddingRight=UDim.new(0,7); padding.Parent=menu
	local function refreshLabels()
		title.Text=t("Просмотр катсцен","Cutscene preview")
		localeButton.Text=t("RU / EN","EN / RU")
		choose.Text=(selectedName or t("Выбрать катсцену","Choose a cutscene")).." ▾"
		placement.Text=if mode=="Player" then t("Старт у игрока","Start at player")
			elseif mode=="Anchor" then t("Старт у объекта","Start at anchor")
			else t("Старт в исходной точке","Start at scene origin")
		placement.TextColor3=if mode=="Original" then colors.muted else colors.accent
		playButton.Text=t("Пуск","Play")
		cleanButton.Text=t("Пуск без интерфейса  ·  Вернуть по F1","Play without UI  ·  F1 to restore")
		stopButton.Text=t("Стоп","Stop")
		cameraButton.Text=if camera then t("Камера вкл.","Camera on") else t("Камера выкл.","Camera off")
		statusLabel.Text=t(statusRu,statusEn)
	end
	local function scenes()
		local items={}
		local results=root:FindFirstChild("Cinematics")
		for _, object in workspace:GetDescendants() do
			if object:IsA("Model") and object:GetAttribute("RRB_CinematicScene") then
				local result=results and results:FindFirstChild(object:GetAttribute("RRB_LastResult") or "")
				if result then table.insert(items,{id=object:GetAttribute("RRB_SceneId"),name=object.Name}) end
			end
		end
		table.sort(items,function(a,b) return a.name<b.name end)
		return items
	end
	choose.Activated:Connect(function()
		for _, child in menu:GetChildren() do if child:IsA("TextButton") then child:Destroy() end end
		local items=scenes()
		if #items==0 then
			menu.Visible=false
			status("Сначала импортируйте анимацию из Blender","Import an animation from Blender first")
			return
		end
		for index, item in items do
			local entry=control("TextButton",menu,UDim2.new(),UDim2.new(1,-5,0,30))
			entry.Text=item.name; entry.LayoutOrder=index
			entry.Activated:Connect(function()
				selected,selectedName=item.id,item.name
				menu.Visible=false
				refreshLabels()
			end)
		end
		menu.Visible=not menu.Visible
	end)
	local lastId=root:GetAttribute("RRB_TestSceneId")
	for _, item in scenes() do
		if not selected or item.id==lastId then selected,selectedName=item.id,item.name end
	end
	refreshLabels()
	localeButton.Activated:Connect(function()
		language=if language=="ru" then "en" else "ru"
		refreshLabels()
	end)
	placement.Activated:Connect(function()
		mode=if mode=="Original" then "Player" elseif mode=="Player" then "Anchor" else "Original"
		refreshLabels()
	end)
	local function play(clean)
		if not selected then status("Сначала импортируйте анимацию из Blender","Import an animation from Blender first"); return end
		menu.Visible=false
		remote:FireServer("play",selected,camera,mode,clean)
	end
	playButton.Activated:Connect(function() play(false) end)
	cleanButton.Activated:Connect(function() play(true) end)
	stopButton.Activated:Connect(function() remote:FireServer("stop") end)
	cameraButton.Activated:Connect(function()
		camera=not camera
		refreshLabels()
		if active and active.allowCamera then
			active.useCamera=camera
			chooseCamera()
		end
	end)
end
Players.LocalPlayer.CharacterRemoving:Connect(function(character)
	if active and active.restoreUI then active.restoreUI() end
	if active and active.character and active.character==character then stop(active) end
end)
script.Destroying:Connect(function()
	for _,state in sessions do stop(state) end
end)
