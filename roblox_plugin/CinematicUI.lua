--!strict
-- Edit-mode cutscene authoring and preview.
return function(api: any, deps: any, parent: Instance, makeCard: any, makeLabel: any, colors: any, locale: any): Frame
	local Selection = game:GetService("Selection")
	local t = locale.t
	local card = Instance.new("Frame")
	card.Name = "Cutscene"
	card.Size, card.AutomaticSize = UDim2.fromScale(1, 0), Enum.AutomaticSize.Y
	card.BackgroundTransparency, card.LayoutOrder, card.Parent = 1, 55, parent
	local stack = Instance.new("UIListLayout")
	stack.Padding, stack.SortOrder, stack.Parent = UDim.new(0, 10), Enum.SortOrder.LayoutOrder, card
	local sceneCard = makeCard(card, "Катсцена", 1, "Cutscene")
	local objectCard = makeCard(card, "Участники и окружение", 2, "Cast and scenery")
	local transferCard = makeCard(card, "Перенос", 3, "Transfer")
	local previewCard = makeCard(card, "Предпросмотр", 4, "Preview")
	local toolsCard = makeCard(card, "Инструменты", 5, "Tools")
	local widget = parent:FindFirstAncestorWhichIsA("DockWidgetPluginGui")
	local connections: { RBXScriptConnection } = {}
	local role = "Environment"
	local busy = false
	local sceneMenu: Frame

	local function label(ru: string, en: string?, order: number, container: Instance?, emphasis: boolean?): TextLabel
		local item = makeLabel(container or sceneCard, ru, if emphasis then Enum.Font.BuilderSansBold else Enum.Font.BuilderSans,
			14, if emphasis then colors.text else colors.muted, en)
		item.LayoutOrder = order
		return item
	end

	local function row(order: number, height: number?, container: Instance?): Frame
		local item = Instance.new("Frame")
		item.BackgroundTransparency = 1
		item.Size = UDim2.new(1, 0, 0, height or 34)
		item.LayoutOrder = order
		item.Parent = container or sceneCard
		return item
	end

	local function round(item: GuiObject, radius: number)
		local corner = Instance.new("UICorner")
		corner.CornerRadius = UDim.new(0, radius)
		corner.Parent = item
	end

	local function run(action: () -> ())
		if busy then
			deps.log("INFO", t("Дождитесь завершения текущей операции.", "Wait for the current operation to finish."))
			return
		end
		busy = true
		local ok, message = pcall(action)
		busy = false
		if not ok then deps.log("ERROR", tostring(message)) end
		api.Refresh()
	end

	local function button(container: Frame, ru: string, en: string?, action: () -> (), start: number?, width: number?, primary: boolean?): TextButton
		local from, span = start or 0, width or 1
		local item = Instance.new("TextButton")
		item.Font, item.TextSize = Enum.Font.BuilderSansBold, 14
		item.TextColor3 = if primary then colors.ink else colors.text
		item.BackgroundColor3 = if primary then colors.accent else colors.cardHover
		item.AutoLocalize = false
		item.TextWrapped = true
		if not en then item.TextTruncate = Enum.TextTruncate.AtEnd end
		item.BorderSizePixel = 0
		item.Position = UDim2.fromScale(from, 0)
		item.Size = UDim2.new(span, if from + span >= 1 then 0 else -6, 1, 0)
		item.Parent = container
		round(item, 6)
		if en then locale.bind(item, "Text", ru, en) else item.Text = ru end
		local connection = item.Activated:Connect(function() run(action) end)
		-- Dynamic scene entries disconnect when their rows are removed.
		if container.Parent ~= sceneMenu and container.Parent.Name~="EventRows" then table.insert(connections, connection) end
		return item
	end

	local function list(order: number, visible: boolean, container: Instance?): Frame
		local item = Instance.new("Frame")
		item.AutomaticSize, item.Size = Enum.AutomaticSize.Y, UDim2.new(1, 0, 0, 0)
		item.BackgroundTransparency, item.LayoutOrder = 1, order
		item.Visible, item.Parent = visible, container or sceneCard
		local layout = Instance.new("UIListLayout")
		layout.Padding, layout.SortOrder = UDim.new(0, 6), Enum.SortOrder.LayoutOrder
		layout.Parent = item
		return item
	end

	sceneMenu = list(2, false)
	local scenePicker = button(row(1), "", nil, function()
		sceneMenu.Visible = not sceneMenu.Visible
		if not sceneMenu.Visible then return end
		for _, child in sceneMenu:GetChildren() do
			if child:IsA("GuiObject") then child:Destroy() end
		end
		local scenes = api.Scenes()
		if #scenes == 0 then label(t("Сохранённых катсцен пока нет.", "No saved cutscenes yet."), nil, 1, sceneMenu) end
		for index, scene in scenes do
			local suffix=if scene:GetAttribute("RRB_LastResult") then t("   ·   Импортирована","   ·   Imported") else ""
			button(row(index, 32, sceneMenu), scene.Name..suffix, nil, function()
				api.SelectScene(scene)
				sceneMenu.Visible = false
			end)
		end
	end)
	local sceneInfo = label("", nil, 3)
	sceneInfo.Name = "CutsceneCounts"
	local function showCounts(scene: Model, counts: any)
		sceneInfo.Text = string.format(t("Персонажи %d  ·  Предметы %d  ·  Окружение %d",
			"Actors %d  ·  Props %d  ·  Environment %d"), counts.actors, counts.props, counts.environment)
			..(if api.TerrainOptions(scene) then " + Terrain" else "")
			..string.format(t("\nВ папках  ·  Лампы %d  ·  Мир %d  ·  Звуки %d  ·  VFX %d",
				"\nFolders  ·  Lamps %d  ·  World %d  ·  Sounds %d  ·  VFX %d"),
				counts.lamps, counts.globals, counts.sounds, counts.effects)
	end
	-- Explorer can change the contents without changing the selection. Watch
	-- only the folder level and the links, never all parts of a map.
	local watched: Model? = nil
	local watches: {RBXScriptConnection} = {}
	local function watchFolders(scene: Model?)
		if watched==scene then return end
		for _, connection in watches do connection:Disconnect() end
		table.clear(watches)
		watched=scene
		if not scene then return end
		local queued=false
		local function changed()
			if queued then return end
			queued=true
			task.defer(function()
				if watched~=scene then return end
				watchFolders(nil)
				watchFolders(scene)
				showCounts(scene,api.FolderCounts(scene))
			end)
		end
		local function watch(parent: Instance)
			table.insert(watches,parent.ChildAdded:Connect(changed))
			table.insert(watches,parent.ChildRemoved:Connect(changed))
		end
		watch(scene)
		for _, category in {"Actors","AnimatedProps","Environment","Lights","Sounds","VFX"} do
			local folder=scene:FindFirstChild(category)
			if not folder then continue end
			watch(folder)
			for _, link in folder:GetChildren() do
				if link:IsA("ObjectValue") then table.insert(watches,link.Changed:Connect(changed)) end
			end
		end
	end
	local createRow = row(4)
	local nameInput = Instance.new("TextBox")
	nameInput.Name = "CutsceneName"
	nameInput.Text = ""
	nameInput.ClearTextOnFocus = false
	nameInput.Font, nameInput.TextSize = Enum.Font.BuilderSans, 13
	nameInput.TextXAlignment = Enum.TextXAlignment.Left
	nameInput.TextColor3, nameInput.PlaceholderColor3 = colors.text, colors.muted
	nameInput.BackgroundColor3, nameInput.BorderSizePixel = colors.background, 0
	nameInput.Size = UDim2.new(0.71, -6, 1, 0)
	nameInput.Parent = createRow
	locale.bind(nameInput, "PlaceholderText", "Название катсцены", "Cutscene name")
	round(nameInput, 6)
	local inputPadding = Instance.new("UIPadding")
	inputPadding.PaddingLeft, inputPadding.PaddingRight = UDim.new(0, 9), UDim.new(0, 9)
	inputPadding.Parent = nameInput
	local inputStroke = Instance.new("UIStroke")
	inputStroke.Color, inputStroke.Transparency = colors.border, 0.1
	inputStroke.ApplyStrokeMode = Enum.ApplyStrokeMode.Border
	inputStroke.Parent = nameInput
	local createButton=button(createRow, "Создать", "Create", function()
		api.CreateScene(if nameInput.Text ~= "" then nameInput.Text else nil)
		nameInput.Text = ""
	end, 0.71, 0.29)

	local moved=label("Модель сдвинута относительно сохранённого положения. Выберите место для катсцены.",
		"The model moved from its saved location. Choose the cutscene position.",8)
	local location=row(9,38)
	local movedScene: Model?=nil
	local function confirm(restore)
		if movedScene then api.ConfirmLocation(movedScene,restore) end
	end
	button(location,"Вернуть на место","Restore position",function() confirm(true) end,0,.5)
	button(location,"Оставить здесь","Use this position",function() confirm(false) end,.5,.5)
	local categoryRow = row(1, 34, objectCard)
	local secondRow = row(2, 34, objectCard)
	local categoryButtons = {}
	local categories = {
		{ key = "Actors", ru = "Персонаж", en = "Actor",
			helpRu = "Выберите риг с суставами Motor6D или модель с костями.",
			helpEn = "Select a Motor6D rig or a MeshPart with bones." },
		{ key = "AnimatedProps", ru = "Предмет", en = "Moving prop",
			helpRu = "Выберите объект для анимации.",
			helpEn = "Select an object to animate." },
		{ key = "Environment", ru = "Окружение", en = "Environment",
			helpRu = "Выберите декорации для постановки сцены в Blender.",
			helpEn = "Select static scenery to frame the shot in Blender." },
		{ key="Lights",ru="Освещение",en="Lighting",
			helpRu="Лампы внутри моделей попадут в пакет автоматически. Мир — Lighting и Atmosphere.",
			helpEn="Lamps inside scene objects are included automatically. World includes Lighting and Atmosphere." },
		{ key="Sounds",ru="Звуки",en="Sounds",
			helpRu="Добавьте Sound или папку. Оставьте эту панель открытой для звука с таймлайна Blender.",
			helpEn="Add a Sound or folder. Keep this panel open to hear the Blender timeline." },
		{ key="VFX",ru="Эффекты",en="VFX",
			helpRu="Эффекты внутри объектов отправятся автоматически. Сюда можно добавить отдельный эффект или папку. Для взрыва выберите деталь или Attachment.",
			helpEn="Effects inside scene objects transfer automatically. Add separate effects or a whole folder here. For an impact, select a part or Attachment." },
	}
	local explanation = label("", nil, 3, objectCard)
	for index, category in categories do
		local media=index>3
		local count=3
		categoryButtons[category.key] = button(if media then secondRow else categoryRow, category.ru, category.en, function()
			role = category.key
		end, (index - (if media then 4 else 1)) / count, 1 / count)
	end
	button(row(4, nil, objectCard), "+  Добавить выделенное", "+  Add selection", function() api.AddSelection(role) end)

	local listen=true
	local terrainRow=row(5,34,objectCard)
	local terrainToggle=button(terrainRow,"",nil,function() api.ConfigureTerrain(false) end,0,.58)
	local terrainRadius=button(terrainRow,"",nil,function() api.ConfigureTerrain(true) end,.58,.42)
	local centerRow=row(6,30,objectCard)
	local terrainCenter=button(centerRow,"",nil,function() api.TerrainCenter() end)
	local impactRow=row(5,nil,objectCard)
	impactRow.Visible=false
	button(impactRow,"+  Создать взрыв","+  Create impact",function() api.AddImpact() end)
	local monitorRow=row(7,nil,objectCard)
	local monitor: TextButton
	monitor=button(monitorRow,"",nil,function()
		listen=not listen
		if not listen then api.StopAudition() end
	end)
	local audioState="idle"
	local function updateMonitor()
		monitor.Text=if not listen then t("Звук из Blender · выкл","Blender audio · off")
			elseif audioState=="offline" then t("Звук из Blender · нет связи","Blender audio · offline")
			elseif audioState=="missing" then t("Звук из Blender · проверьте ID","Blender audio · check IDs")
			elseif audioState=="playing" then t("Звук из Blender · играет","Blender audio · playing")
			else t("Звук из Blender · вкл","Blender audio · on")
	end
	function api.AudioState(state)
		if state~=audioState then audioState=state; updateMonitor() end
	end
	local runService=game:GetService("RunService")
	table.insert(connections,runService.Heartbeat:Connect(function()
		api.AuditionStep(listen and monitorRow.Visible and widget~=nil and widget.Enabled and card.Visible and runService:IsEdit())
	end))

	button(row(1, 38, transferCard), "Отправить сцену в Blender  →", "Send scene to Blender  →", function() api.Export() end, 0, 1, true)
	button(row(2, 34, transferCard), "Дополнить или обновить в Blender", "Add to or update in Blender", function() api.Export(true) end)
	local transferRow = row(3, 36, transferCard)
	local importButton=button(transferRow, "", nil, function() api.PullAnimation() end, 0, 0.55)
	button(transferRow, "Точный OBJ", "Exact OBJ", function() api.ExportExactOBJ() end, 0.55, 0.45)
	button(row(4, 34, transferCard), "Настроить запуск в игре", "Set up in-game trigger", function() api.OpenTrigger() end)
	local playbackSettings = require(script.Parent.PlaybackSettings)(transferCard, 5, colors, locale, true, api.SavePlayback, deps.log)
	local feedback = makeLabel(transferCard, "", Enum.Font.BuilderSans, 14, colors.muted, nil, true)
	feedback.LayoutOrder = 6
	feedback.Visible = false
	function api.Status(message: string, color: Color3)
		feedback.Text, feedback.TextColor3, feedback.Visible = message, color, message ~= ""
	end
	local previewUI = require(script.Parent.PreviewControls)(previewCard, {
		colors = colors, locale = locale, log = deps.log, layoutOrder = 1, showCamera = true,
		isVisible = function() return card.Visible and (not widget or widget.Enabled) end,
		isBusy = function() return busy end,
		getController = api.Preview, stop = api.StopPreview,
	})

	local eventMenu=list(3,false,previewCard)
	eventMenu.Name="EventRows"
	local page=1
	local showing=nil
	local function showEvents(index)
		local events,start,fps,sounds,bindings=api.EventList()
		if sounds then
			events=table.clone(events)
			for _,sound in sounds do table.insert(events,sound) end
			table.sort(events,function(a,b) return a.frame<b.frame end)
		end
		for _,child in eventMenu:GetChildren() do
			if child:IsA("GuiObject") then child:Destroy() end
		end
		page=math.clamp(index,1,math.max(1,math.ceil(#events/8)))
		local hint=if #events==0 then t("В этой сцене нет событий.","This scene has no events.")
			else t("Выберите событие для перехода. Игровой код не запускается.","Select an event to seek. Preview never runs game code.")
		for _,event in events do
			if not event.asset_id and event.channel~="SERVER" then
				hint=t("Предпросмотр показывает отметку. Эффект запускается в F5. Выберите BindableEvent или его модель и нажмите «Связать».",
					"Preview shows the marker. The effect runs in F5. Select a BindableEvent or its model and click Link.")
				break
			end
		end
		label(hint,nil,1,eventMenu)
		for i=(page-1)*8+1,math.min(#events,page*8) do
			local event=events[i]
			local seconds=(event.frame-start)/fps
			local channel=if event.channel=="SERVER" then t("Сервер","Server")
				elseif event.channel=="VISUAL" then t("Зрители","Viewers") else t("Камера","Camera")
			if event.asset_id then channel=t("Звук","Sound").." · "..channel end
			local canLink=not event.asset_id and event.channel~="SERVER" and bindings~=nil
			local target=canLink and api.EventTarget(bindings,event)
			local entry=row(i+1,if target then 54 else 34,eventMenu)
			local caption=string.format("%d · %.3f %s · %s · %s",event.frame,seconds,t("с","s"),channel,event.name)
			if target then caption..="\n→ "..target end
			button(entry,caption,nil,function() previewUI.Seek(seconds) end,0,if canLink then .73 else 1)
			if canLink then
				button(entry,if target then t("Отвязать","Unlink") else t("Связать","Link"),nil,function()
					api.LinkEvent(event,target~=nil)
					showEvents(page)
				end,.73,.27)
			end
		end
		if #events>8 then
			local pages=row(#events+2,30,eventMenu)
			button(pages,"‹",nil,function() showEvents(page-1) end,0,0.25)
			button(pages,page.." / "..math.ceil(#events/8),nil,function() showEvents(1) end,0.25,0.5)
			button(pages,"›",nil,function() showEvents(page+1) end,0.75,0.25)
		end
		eventMenu.Visible=true
	end
	local eventsButton=button(row(2,34,previewCard),"",nil,function()
		if eventMenu.Visible then eventMenu.Visible=false else showEvents(1) end
	end)
	button(row(4,34,previewCard),"Выбрать для теста в игре (F5)","Select for in-game test (F5)",function() api.TestScene() end)

	local help = list(13, false, toolsCard)
	label(
		"«Настроить запуск в игре» открывает серверные настройки и примеры для трёх точек старта — исходной, у игрока или у выбранного объекта.",
		"Set up in-game trigger opens server settings and examples for the original position, the player or a selected anchor.",
		3, help
	)
	label(
		"Создайте катсцену и добавьте объекты. Отправьте её в Blender и импортируйте на вкладке Roblox. При необходимости выберите риг игрока и камеру. После отправки анимации из Blender нажмите «Забрать анимацию».",
		"Create a cutscene and add the objects it needs. Send it to Blender and import the scene from the Roblox tab. Choose a player rig and camera as needed. After exporting the animation from Blender, return here and click Import animation.",
		1, help
	)
	label(
		"Во время тестового запуска используйте панель катсцен, чтобы запустить импортированную сцену в игре.",
		"In Play Test, use the cutscene panel to play the imported scene in game.",
		2, help
	)
	button(row(12, nil, toolsCard), "Как создать катсцену", "Cutscene guide", function() help.Visible = not help.Visible end)

	local advanced = list(15, false, toolsCard)
	button(row(14, nil, toolsCard), "Дополнительно", "Advanced", function() advanced.Visible = not advanced.Visible end)
	button(row(1, nil, advanced), "Проверить сцену", "Validate scene", function()
		local result = api.Validate()
		assert(#result.errors == 0, table.concat(result.errors, "\n"))
		deps.log("INFO", if #result.warnings > 0 then table.concat(result.warnings, "\n")
			else t("Катсцена прошла проверку.", "Cutscene validation passed."))
	end)
	label("«Старт у игрока» совмещает роль игрока с аватаром. Без такой роли к аватару привязывается начало сцены.",
		"Start at player aligns the player role to the avatar. Without that role, it aligns the scene origin.", 2, advanced)
	label("В Blender выберите .obj. Оставьте .mtl и текстуры в той же папке.",
		"In Blender, choose the .obj file. Keep the .mtl and textures in the same folder.", 3, advanced)
	button(row(4, nil, advanced), "Режим сбора окружения", "Cycle environment scope", function() api.CycleEnvironmentMode() end)
	local actions=row(5)
	local confirmation=list(6,false)
	local question=label("",nil,1,confirmation,true)
	local pendingDelete:any=nil
	local confirmRow=row(2,34,confirmation)
	button(confirmRow,"Да, удалить","Yes, delete",function()
		local pending=pendingDelete
		pendingDelete=nil
		confirmation.Visible=false
		if pending then api.DeleteScene(pending.scene,pending.id) end
	end,0,0.5)
	button(confirmRow,"Отмена","Cancel",function()
		pendingDelete=nil
		confirmation.Visible=false
	end,0.5,0.5)
	local renameRow=row(5)
	local renaming: Model?=nil
	local function cancelRename()
		renaming=nil
		nameInput.Text=""
	end
	local function saveName()
		local current=api.Info()
		assert(renaming and current and current.scene==renaming, t("Сцена изменилась","The selection changed"))
		api.RenameScene(nameInput.Text)
		cancelRename()
	end
	button(renameRow,"Сохранить имя","Save name",saveName,0,0.6,true)
	button(renameRow,"Отмена","Cancel",cancelRename,0.6,0.4)
	table.insert(connections,nameInput.FocusLost:Connect(function(enterPressed)
		if enterPressed and renaming then run(saveName) end
	end))
	button(actions,"Переименовать","Rename",function()
		local scene=api.Info().scene
		pendingDelete=nil
		renaming=scene
		if nameInput.Text:find("%S") then
			saveName()
		else
			nameInput.Text=scene.Name
			nameInput:CaptureFocus()
			nameInput.CursorPosition=#nameInput.Text+1
			nameInput.SelectionStart=1
		end
	end,0,0.4)
	local duplicate=button(actions,"Дублировать","Duplicate",function()
		api.DuplicateScene(nameInput.Text)
		nameInput.Text=""
	end,0.4,0.35)
	button(actions,"Удалить","Delete",function()
		local scene=api.Info().scene
		pendingDelete={scene=scene,id=scene:GetAttribute("RRB_SceneId")}
		confirmation.Visible=true
	end,0.75,0.25)
	local actionHelp=label("Нажмите «Переименовать», чтобы изменить имя. Для копии можно заранее ввести новое имя.",
		"Click Rename to edit the name. To name a copy, enter its name before clicking Duplicate.",7)

	function api.Refresh()
		local current = api.Info()
		local target = current and current.duration and current.scene
		movedScene=if current and current.displaced then current.scene else nil
		moved.Visible,location.Visible=movedScene~=nil,movedScene~=nil
		monitorRow.Visible=current~=nil and (current.sounds or 0)>0
		impactRow.Visible=current~=nil and role=="VFX"
		terrainRow.Visible=current~=nil and role=="Environment"
		local showTerrain=false
		if terrainRow.Visible then
			local enabled,radius=api.TerrainOptions(current.scene)
			showTerrain=enabled
			terrainToggle.Text=(if enabled then "☑  " else "☐  ").."Terrain · OBJ"
			terrainToggle.Size=if enabled then UDim2.new(.58,-6,1,0) else UDim2.new(1,0,1,0)
			terrainRadius.Visible=enabled
			terrainRadius.Text=t("Радиус · ","Radius · ")..radius
			local center=current.scene:GetAttribute("RRB_TerrainCenter")
			terrainCenter.Text=if center then string.format(t("Сбросить центр · %.0f, %.0f, %.0f","Reset centre · %.0f, %.0f, %.0f"),
				center.X,center.Y,center.Z) else t("Центр Terrain по выделенному","Centre Terrain on selection")
		end
		centerRow.Visible=showTerrain
		updateMonitor()
		if renaming and (not current or current.scene~=renaming) then cancelRename() end
		renameRow.Visible,createButton.Visible=renaming~=nil,renaming==nil
		nameInput.Size=if renaming then UDim2.new(1,0,1,0) else UDim2.new(0.71,-6,1,0)
		actions.Visible=current~=nil and not renaming
		actionHelp.Visible,duplicate.Visible=actions.Visible,target~=nil
		if pendingDelete and (not current or current.scene~=pendingDelete.scene) then pendingDelete=nil end
		confirmation.Visible=pendingDelete~=nil
		if pendingDelete then
			question.Text=string.format(t("Удалить «%s» и её анимации? Исходные модели останутся.","Delete “%s” and its animations? Source models will be kept."),pendingDelete.scene.Name)
		end
		importButton.Text=if target then t("Обновить сцену","Update scene") else t("Забрать анимацию","Import animation")
		local version=current and current.data
		if version~=showing then showing=version; eventMenu.Visible=false end
		local hasSounds = current and (current.soundCount or 0)>0
		eventsButton.Text=if hasSounds then t("События и звуки","Events and sounds").."  ·  "..((current.count or 0)+current.soundCount).."  ▾"
			else t("События таймлайна","Timeline events")..(if current and current.count then "  ·  "..current.count else "").."  ▾"
		playbackSettings(target, target and api.PlaybackSettings(target))
		previewUI.SetDuration(current and current.duration)
		previewCard.Visible = current ~= nil and current.duration ~= nil
		transferCard.Visible, objectCard.Visible = current ~= nil, current ~= nil
		scenePicker.Text = if current then current.scene.Name .. " ▾" else t("Выбрать катсцену ▾", "Select a cutscene ▾")
		watchFolders(current and current.scene)
		if current then showCounts(current.scene,current)
		else sceneInfo.Text=t("Создайте или откройте катсцену.", "Create or open a cutscene.") end
		for _, category in categories do
			local active = category.key == role
			categoryButtons[category.key].BackgroundColor3 = if active then colors.selected else colors.cardHover
			categoryButtons[category.key].TextColor3 = if active then colors.accentText else colors.muted
			if active then
				explanation.Text = if showTerrain then t(
					"«Точный OBJ» захватит рельеф. По умолчанию центр совпадает с началом сцены. Нажмите на радиус, чтобы изменить его в студах.",
					"Exact OBJ includes terrain. The centre defaults to the scene origin. Click the radius to change the size in studs.")
					else t(category.helpRu, category.helpEn)
			end
		end
		if sceneMenu.Visible then
			for _, child in sceneMenu:GetChildren() do
				if child:IsA("TextLabel") then child.Text = t("Сохранённых катсцен пока нет.", "No saved cutscenes yet.") end
			end
		end
	end
	table.insert(connections, Selection.SelectionChanged:Connect(function()
		if card.Visible then api.Refresh() end
	end))
	function api.ClosePreview()
		api.StopAudition()
		api.StopPreview()
		sceneMenu.Visible = false
		if renaming then cancelRename() end
		pendingDelete=nil
		confirmation.Visible=false
	end
	function api.PreviewStopped()
		previewUI.Reset()
	end
	function api.Dispose()
		api.ClosePreview()
		previewUI.Destroy()
		for _, connection in connections do connection:Disconnect() end
		connections = {}
		watchFolders(nil)
	end
	api.Refresh()
	return card
end
