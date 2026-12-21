-- Настройки этой катсцены • Cutscene settings
-- Этот ModuleScript сохраняется при повторном импорте. Игровой код пишите в серверном Script.
-- This file survives reimport. Put game logic in a server Script, outside generated playback code.
--
-- Вызовите один вариант из обработчика события. Pick one call inside your server event handler.
-- local bridge = require(game.ReplicatedStorage.RobloxRigBridge.CinematicService)
-- local shot = bridge.Trigger(player, __RRB_SCENE__)   -- настройки ниже / defaults below
-- bridge.Trigger(player, __RRB_SCENE__, {Mode = "Original"})
-- bridge.Trigger(player, __RRB_SCENE__, {Mode = "Player"})
-- bridge.Trigger(player, __RRB_SCENE__, {Mode = "Anchor", Anchor = anchorPart})
-- bridge.Trigger(player, __RRB_SCENE__, {Mode="Player", Audience="All", Camera=player})
-- bridge.Trigger(player, __RRB_SCENE__, {Audience={player, friend}, Camera=false})
-- shot.Stop()   -- прервать только этот запуск / stop this run only
--
-- Original   Сохранённая точка и поворот сцены. Use the stored scene origin.
-- Player     Первый кадр роли игрока совпадает с корнем его аватара в момент вызова.
--            Без роли игрока в эту точку помещается начало сцены.
--            Without a player role, align the scene origin to HumanoidRootPart.
-- Anchor     Начало сцены совпадает с Part, Attachment, Model или CFrame. Передавайте маркер
--            нужной локации при каждом запуске. Pass the selected marker on each call.
-- OffsetMode По умолчанию Original сохраняет высоту из Blender, Player и Anchor учитывают пол.
--            By default Original preserves authored height. Player and Anchor fit the floor.
--            "Auto" учитывает пол в любом режиме. "Manual" применяет только Offset.
--            Auto fits the floor everywhere. Manual applies only Offset.
--            Omit both options to follow the Studio panel. For exact placement in any mode:
-- bridge.Trigger(player, __RRB_SCENE__, {Mode="Player", OffsetMode="Manual", Offset=CFrame.identity})
-- Offset     Локальный сдвиг и поворот, например CFrame.new(0, 0, -2) * CFrame.Angles(0, math.rad(90), 0).
--            Local offset from the selected frame. Passing Offset alone selects Manual.
-- bridge.Trigger(player, __RRB_SCENE__, {Mode="Player", OffsetMode="Auto"})
-- bridge.Trigger(player, __RRB_SCENE__, {Offset=CFrame.new(1,0,0)*CFrame.fromOrientation(0,math.rad(90),0)})
-- Audience   "Player" = участник / subject, "All" = все / all, Player instance or {p1,p2}.
-- Camera     Те же варианты независимо от Audience. false = без управления камерой.
--            Same selectors, independently. false keeps gameplay cameras.
-- Приоритет / priority: Trigger overrides > plugin attributes > defaults below.
--
-- Сервер вызывает Trigger из обработчика игрового события. Участник видит копию своего
-- персонажа вместо манекена. Игра отвечает за остановку движения и исход события.
-- OnStopped = function(reason) ... end runs once on completion, interruption or timeout.
-- Check player.Character still matches the captured character before applying gameplay effects.
--
-- Необязательный запрос из LocalScript / Optional LocalScript request
-- require(game.ReplicatedStorage.RobloxRigBridge.CinematicService).Request(__RRB_SCENE__)
-- Папка результата также содержит RemoteEvent Play. Оба запроса проходят Authorize на сервере.
-- Both Request and the imported result's Play:FireServer() go through Authorize on the server.
-- Never take a player, hit, scene coordinates or permissions from a client.

return {
	-- Events are matched by exact name. Moving a marker keeps this binding.
	-- Укажите точное имя серверного события. Перенос маркера сохранит привязку.
	Events = {
		-- GrabPlayer = function(context, event)
		--     print(context.Player, context.Token, event.frame, event.time)
		-- end,
	},
	Mode = "Original",
	-- Для «Старт у объекта» укажите свой маркер или функцию поиска при каждом вызове.
	-- For "Start at anchor", set a marker or resolve the anchor each time.
	-- Anchor = function(player) return workspace.CutsceneAnchor end,
	Anchor = nil,
	Offset = CFrame.identity,
	Audience = "Player",
	Camera = true,

	Authorize = function(player)
		-- По умолчанию запросы клиентов выключены. Серверный Trigger работает независимо.
		-- Deny client requests by default. After checking server-owned game state, return
		-- {} to use the defaults, or e.g. {Mode="Anchor", Anchor=anchorPart}.
		-- Пример с одноразовым разрешением, которое заранее выставил сервер
		-- if player:GetAttribute("CanViewIntro") == true then
		--     player:SetAttribute("CanViewIntro", nil)
		--     return {Mode = "Player"}
		-- end
		return nil
	end,
}
