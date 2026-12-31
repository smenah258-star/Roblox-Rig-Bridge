--!strict
-- Shared edit-mode transport for cutscenes and individual rig animations.
local RunService = game:GetService("RunService")
local UserInputService = game:GetService("UserInputService")

return function(parent: GuiObject, options: any): any
	local colors = options.colors
	local t = options.locale.t
	local widget = parent:FindFirstAncestorWhichIsA("DockWidgetPluginGui")
	local connections: { RBXScriptConnection } = {}
	local frame = Instance.new("Frame")
	frame.Name = "PreviewControls"
	frame.BackgroundTransparency = 1
	frame.AutomaticSize = Enum.AutomaticSize.Y
	frame.Size = UDim2.new(1, 0, 0, 0)
	frame.LayoutOrder = options.layoutOrder or 1
	frame.Parent = parent

	local layout = Instance.new("UIListLayout")
	layout.Padding = UDim.new(0, 6)
	layout.SortOrder = Enum.SortOrder.LayoutOrder
	layout.Parent = frame

	local controller: any = nil
	local duration: number? = nil
	local camera, loop = false, false
	local speeds, speedIndex = { 1, 0.5, 0.25 }, 1
	local dragging, busy = false, false
	local function preview(): any
		local current = options.getController()
		if not current then return nil end
		if controller ~= current then
			current.loop = loop
			current.SetSpeed(speeds[speedIndex])
			if options.showCamera then current.SetCamera(camera) end
			controller = current
		end
		return current
	end

	local function row(order: number, height: number): Frame
		local result = Instance.new("Frame")
		result.BackgroundTransparency = 1
		result.Size = UDim2.new(1, 0, 0, height)
		result.LayoutOrder = order
		result.Parent = frame
		return result
	end

	local function round(gui: GuiObject, radius: number)
		local corner = Instance.new("UICorner")
		corner.CornerRadius = UDim.new(0, radius)
		corner.Parent = gui
	end

	local redraw: () -> ()
	local function button(container: Frame, start: number, width: number, action: (any) -> (), primary: boolean?, withoutController: boolean?): TextButton
		local result = Instance.new("TextButton")
		result.Font = Enum.Font.BuilderSansBold
		result.TextSize = 13
		result.TextColor3 = if primary then colors.ink else colors.text
		result.BackgroundColor3 = if primary then colors.accent else colors.cardHover
		result.BorderSizePixel = 0
		result.Position = UDim2.fromScale(start, 0)
		result.Size = UDim2.new(width, if start + width >= 1 then 0 else -5, 1, 0)
		result.Parent = container
		round(result, 6)
		table.insert(connections, result.Activated:Connect(function()
			if busy or (options.isBusy and options.isBusy()) then return end
			busy = true
			local ok, message = pcall(function()
				local current = if withoutController then controller else preview()
				if withoutController or current then action(current) end
			end)
			busy = false
			if not ok then options.log("ERROR", tostring(message)) end
			redraw()
		end))
		return result
	end

	local transport = row(1, 32)
	local firstButton = button(transport, 0, 0.18, function(current) current.Seek(0) end)
	local playButton = button(transport, 0.18, 0.37, function(current)
		if current.state == "PLAYING" then current.Pause() else current.Play() end
	end, true)
	local stopButton = button(transport, 0.55, 0.27, function()
		options.stop()
		controller, dragging = nil, false
	end, false, true)
	local endButton = button(transport, 0.82, 0.18, function(current)
		current.Seek(current.duration)
	end)
	firstButton.Text, endButton.Text = "|‹", "›|"

	local clock = Instance.new("TextLabel")
	clock.BackgroundTransparency = 1
	clock.Font, clock.TextSize = Enum.Font.Code, 12
	clock.TextColor3 = colors.muted
	clock.TextXAlignment = Enum.TextXAlignment.Left
	clock.TextWrapped = true
	clock.AutomaticSize = Enum.AutomaticSize.Y
	clock.Size = UDim2.new(1, 0, 0, 0)
	clock.LayoutOrder = 2
	clock.Parent = frame

	local sliderRow = row(3, 19)
	local slider = Instance.new("TextButton")
	slider.Text, slider.AutoButtonColor = "", false
	slider.Size, slider.Position = UDim2.new(1, -12, 1, 0), UDim2.fromOffset(6, 0)
	slider.BackgroundTransparency, slider.BorderSizePixel = 1, 0
	slider.Parent = sliderRow
	local rail = Instance.new("Frame")
	rail.Size, rail.Position = UDim2.new(1, 0, 0, 5), UDim2.new(0, 0, 0.5, -2)
	rail.BackgroundColor3, rail.BorderSizePixel, rail.Parent = colors.cardHover, 0, slider
	round(rail, 3)
	local fill = Instance.new("Frame")
	fill.BackgroundColor3, fill.BorderSizePixel, fill.Parent = colors.accent, 0, rail
	round(fill, 3)
	local thumb = Instance.new("Frame")
	thumb.Size, thumb.AnchorPoint = UDim2.fromOffset(12, 12), Vector2.new(0.5, 0.5)
	thumb.BackgroundColor3 = colors.accentText
	thumb.BorderSizePixel, thumb.Parent = 0, slider
	round(thumb, 6)

	local toggles = row(4, 29)
	local cameraButton = if options.showCamera then button(toggles, 0, 0.41, function(current)
		camera = not camera
		current.SetCamera(camera)
	end) else nil
	local loopStart = if options.showCamera then 0.41 else 0
	local loopWidth = if options.showCamera then 0.36 else 0.6
	local loopButton = button(toggles, loopStart, loopWidth, function(current)
		loop = not loop
		current.loop = loop
	end)
	local speedStart = loopStart + loopWidth
	local speedButton = button(toggles, speedStart, 1 - speedStart, function(current)
		speedIndex = speedIndex % #speeds + 1
		current.SetSpeed(speeds[speedIndex])
	end)

	redraw = function()
		local length = if controller then controller.duration else duration
		local time = if controller then controller.time else 0
		local progress = if length and length > 0 then math.clamp(time / length, 0, 1) else 0
		local caption = if length then string.format(t("%.2f с / %.2f с", "%.2f s / %.2f s"), time, length)
			else t("Импортируйте анимацию для просмотра.", "Import an animation to preview.")
		local marker = controller and controller.EventLabel and controller.EventLabel()
		clock.TextWrapped = not marker
		clock.TextTruncate = if marker then Enum.TextTruncate.AtEnd else Enum.TextTruncate.None
		clock.Text = if marker then caption.."  ·  F5 · "..marker else caption
		playButton.Text = if controller and controller.state == "PLAYING" then t("Ⅱ Пауза", "Ⅱ Pause") else t("▶ Пуск", "▶ Play")
		stopButton.Text = t("■ Стоп", "■ Stop")
		loopButton.Text = if loop then t("Повтор: вкл", "Loop: on") else t("Повтор: выкл", "Loop: off")
		loopButton.BackgroundColor3 = if loop then colors.selected else colors.cardHover
		loopButton.TextColor3 = if loop then colors.accentText else colors.muted
		if cameraButton then
			cameraButton.Text = if camera then t("Камера: вкл", "Camera: on") else t("Камера: выкл", "Camera: off")
			cameraButton.BackgroundColor3 = if camera then colors.selected else colors.cardHover
			cameraButton.TextColor3 = if camera then colors.accentText else colors.muted
		end
		speedButton.Text = tostring(speeds[speedIndex]) .. "×"
		fill.Size = UDim2.fromScale(progress, 1)
		thumb.Position = UDim2.fromScale(progress, 0.5)
	end

	local function scrub()
		local x = if widget then widget:GetRelativeMousePosition().X else UserInputService:GetMouseLocation().X
		local current = preview()
		if current then
			current.SeekFraction((x - slider.AbsolutePosition.X) / math.max(slider.AbsoluteSize.X, 1))
		else
			dragging = false
		end
	end
	local function attemptScrub()
		local ok, message = pcall(scrub)
		if not ok then
			dragging = false
			options.stop()
			controller = nil
			options.log("ERROR", tostring(message))
		end
	end

	local function released(input: InputObject)
		if input.UserInputType == Enum.UserInputType.MouseButton1 then dragging = false end
	end
	table.insert(connections, slider.InputBegan:Connect(function(input: InputObject)
		if input.UserInputType == Enum.UserInputType.MouseButton1 and not (options.isBusy and options.isBusy()) then
			dragging = true
			attemptScrub()
			redraw()
		end
	end))
	table.insert(connections, slider.InputEnded:Connect(released))
	table.insert(connections, UserInputService.InputEnded:Connect(released))
	if widget then
		table.insert(connections, widget.WindowFocusReleased:Connect(function() dragging = false end))
	end

	local elapsed = 0
	table.insert(connections, RunService.Heartbeat:Connect(function(delta: number)
		if (options.isVisible and not options.isVisible()) or (options.isBusy and options.isBusy()) then
			dragging = false
			return
		end
		if dragging then attemptScrub() end
		elapsed += delta
		if elapsed >= 1 / 15 then
			elapsed = 0
			redraw()
		end
	end))

	redraw()
	return {
		Refresh = redraw,
		Seek = function(seconds: number) preview().Seek(seconds); redraw() end,
		SetDuration = function(value: number?)
			duration = value
			redraw()
		end,
		Reset = function()
			controller, dragging = nil, false
			redraw()
		end,
		Destroy = function()
			for _, connection in connections do connection:Disconnect() end
			frame:Destroy()
		end,
	}
end
