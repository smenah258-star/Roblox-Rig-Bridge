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
		local connection = item.Activated:Connect(function()
			if busy then
				deps.log("INFO", t("Дождитесь завершения текущей операции.", "Wait for the current operation to finish."))
				return
			end
			busy = true
			local ok, message = pcall(action)
			busy = false
			if not ok then deps.log("ERROR", tostring(message)) end
			api.Refresh()
		end)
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
	local createRow = row(4)
	local nameInput = Instance.new("TextBox")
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
	button(createRow, "Создать", "Create", function()
		api.CreateScene(if nameInput.Text ~= "" then nameInput.Text else nil)
		nameInput.Text = ""
	end, 0.71, 0.29)

	local categoryRow = row(1, 34, objectCard)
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
	}
	local explanation = label("", nil, 2, objectCard)
	for index, category in categories do
		categoryButtons[category.key] = button(categoryRow, category.ru, category.en, function()
			role = category.key
		end, (index - 1) / #categories, 1 / #categories)
	end
	button(row(3, nil, objectCard), "+  Добавить выделенное", "+  Add selection", function() api.AddSelection(role) end)

	button(row(1, 38, transferCard), "Отправить сцену в Blender  →", "Send scene to Blender  →", function() api.Export() end, 0, 1, true)
	local transferRow = row(2, 36, transferCard)
	local importButton=button(transferRow, "", nil, function() api.PullAnimation() end, 0, 0.55)
	button(transferRow, "Точный OBJ", "Exact OBJ", function() api.ExportExactOBJ() end, 0.55, 0.45)
	button(row(3, 34, transferCard), "Настроить запуск в игре", "Set up in-game trigger", function() api.OpenTrigger() end)
	local playbackSettings = require(script.Parent.PlaybackSettings)(transferCard, 4, colors, locale, true, api.SavePlayback, deps.log)
	local feedback = makeLabel(transferCard, "", Enum.Font.BuilderSans, 14, colors.muted, nil, true)
	feedback.LayoutOrder = 5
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
		local events,start,fps,sounds=api.EventList()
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
		label(hint,nil,1,eventMenu)
		for i=(page-1)*8+1,math.min(#events,page*8) do
			local event=events[i]
			local seconds=(event.frame-start)/fps
			local channel=if event.channel=="SERVER" then t("Сервер","Server")
				elseif event.channel=="VISUAL" then t("Зрители","Viewers") else t("Камера","Camera")
			if event.asset_id then channel=t("Звук","Sound").." · "..channel end
			button(row(i+1,34,eventMenu),string.format("%d · %.3f %s · %s · %s",event.frame,seconds,t("с","s"),channel,event.name),nil,
				function() previewUI.Seek(seconds) end)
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
	button(actions,"Переименовать","Rename",function()
		api.RenameScene(nameInput.Text)
		nameInput.Text=""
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
	local actionHelp=label("Для нового имени или названия копии используйте поле выше.",
		"Use the field above for a new name or a copy name.",7)

	function api.Refresh()
		local current = api.Info()
		local target = current and current.duration and current.scene
		actions.Visible,actionHelp.Visible,duplicate.Visible=current~=nil,current~=nil,target~=nil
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
		sceneInfo.Text = if current then string.format(t("Персонажи %d   ·   Предметы %d   ·   Окружение %d",
			"Actors %d   ·   Props %d   ·   Environment %d"), current.actors, current.props, current.environment)
			else t("Создайте или откройте катсцену.", "Create or open a cutscene.")
		for _, category in categories do
			local active = category.key == role
			categoryButtons[category.key].BackgroundColor3 = if active then colors.selected else colors.cardHover
			categoryButtons[category.key].TextColor3 = if active then colors.accentText else colors.muted
			if active then explanation.Text = t(category.helpRu, category.helpEn) end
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
		api.StopPreview()
		sceneMenu.Visible = false
	end
	function api.PreviewStopped()
		previewUI.Reset()
	end
	function api.Dispose()
		api.ClosePreview()
		previewUI.Destroy()
		for _, connection in connections do connection:Disconnect() end
		connections = {}
	end
	api.Refresh()
	return card
end
