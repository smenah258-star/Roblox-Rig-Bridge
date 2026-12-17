--!strict
-- Shared by the selected KeyframeSequence and the per-scene server settings.
return function(parent: Instance, order: number, colors: any, locale: any, withCamera: boolean, save: any, log: any)
	local t=locale.t
	local fields={}
	local selected: Instance?=nil
	local function stack(container: Instance, index: number)
		local box=Instance.new("Frame")
		box.AutomaticSize=Enum.AutomaticSize.Y
		box.Size=UDim2.new(1,0,0,0)
		box.BackgroundTransparency,box.LayoutOrder,box.Parent=1,index,container
		local layout=Instance.new("UIListLayout")
		layout.Padding,layout.SortOrder,layout.Parent=UDim.new(0,5),Enum.SortOrder.LayoutOrder,box
		return box
	end
	local box=stack(parent,order)
	box.Name,box.Visible="PlaybackSettings",false
	local function style(item: any,container: Instance,index: number)
		item.AutoLocalize=false
		item.Size=UDim2.new(1,0,0,30)
		item.Font,item.TextSize=Enum.Font.BuilderSans,14
		item.BackgroundColor3,item.TextColor3=colors.cardHover,colors.text
		item.BorderSizePixel,item.LayoutOrder,item.Parent=0,index,container
		local corner=Instance.new("UICorner")
		corner.CornerRadius,corner.Parent=UDim.new(0,6),item
	end
	local feedback=Instance.new("TextBox")
	feedback.ClearTextOnFocus,feedback.MultiLine,feedback.TextEditable=false,true,false
	style(feedback,box,12)
	feedback.BackgroundTransparency,feedback.TextWrapped,feedback.Visible=1,true,false
	feedback.AutomaticSize=Enum.AutomaticSize.Y
	local labels={
		Code={"Из кода","From code"}, Player={"Участник","Subject player"}, All={"Все игроки","All players"},
		One={"Один по UserId","One by UserId"}, Group={"Группа по UserId","Group by UserId"}, Off={"Выключена","Off"},
	}
	local function field(key: string,index: number)
		local toggle=Instance.new("TextButton")
		style(toggle,box,index)
		toggle.Name=key
		local menu=stack(box,index+1)
		menu.Visible=false
		local ids=Instance.new("TextBox")
		style(ids,box,index+2)
		ids.Name,ids.ClearTextOnFocus,ids.Text=key.."Ids",false,""
		local current="Code"
		local function update()
			local label=labels[current]
			local title=if key=="Camera" then t("Камера","Camera") else t("Анимация","Animation")
			toggle.Text=title.."   ·   "..t(label[1],label[2]).."  ▾"
			ids.Visible=current=="One" or current=="Group"
			ids.PlaceholderText=if current=="One" then "UserId" else t("UserId через запятую","Comma-separated UserIds")
		end
		toggle.Activated:Connect(function() menu.Visible=not menu.Visible end)
		for n,choice in {"Code","Player","All","One","Group","Off"} do
			if choice=="Off" and key~="Camera" then continue end
			local item=Instance.new("TextButton")
			style(item,menu,n)
			item.Name=key..choice
			local label=labels[choice]
			locale.bind(item,"Text",label[1],label[2])
			item.Activated:Connect(function()
				current=choice
				menu.Visible,feedback.Visible=false,false
				update()
			end)
		end
		fields[key]={
			load=function(source: Instance?)
				local value=source and source:GetAttribute("RRB_"..key)
				current=if not value then "Code" elseif labels[value] then value elseif string.find(value,",") then "Group" else "One"
				ids.Text=if current=="One" or current=="Group" then value else ""
				menu.Visible=false
			end,
			update=update,
			value=function()
				if current=="Code" then return nil end
				if not ids.Visible then return current end
				local unique,list={},{}
				for word in string.gmatch(ids.Text,"[^,%s]+") do
					assert(string.match(word,"^%-?%d+$") and tonumber(word)~=0,t("Введите числовой UserId","Enter a numeric UserId"))
					if not unique[word] then unique[word]=true; table.insert(list,word) end
				end
				if current=="One" then assert(#list==1,t("Укажите один UserId","Enter one UserId"))
				else assert(#list>=2,t("Укажите хотя бы два разных UserId","Enter at least two different UserIds")) end
				return table.concat(list,",")
			end,
		}
	end
	field("Audience",1)
	local placement: any=nil
	if withCamera then
		field("Camera",4)
		local function caption(parentBox: Frame, row: number, ru: string, en: string)
			local label=Instance.new("TextLabel")
			style(label,parentBox,row)
			label.Size=UDim2.new(1,0,0,19)
			label.BackgroundTransparency,label.TextColor3=1,colors.muted
			label.TextXAlignment=Enum.TextXAlignment.Left
			locale.bind(label,"Text",ru,en)
		end
		caption(box,7,"Размещение сцены","Scene placement")
		local switches=Instance.new("Frame")
		switches.Size,switches.BackgroundTransparency=UDim2.new(1,0,0,31),1
		switches.LayoutOrder,switches.Parent=8,box
		local manual=stack(box,9)
		local hint=Instance.new("TextLabel")
		style(hint,box,10)
		hint.BackgroundTransparency,hint.TextWrapped,hint.TextColor3=1,true,colors.muted
		hint.AutomaticSize,hint.TextSize=Enum.AutomaticSize.Y,12
		locale.bind(hint,"Text","В исходной точке сохраняется высота из Blender. У игрока и объекта включается подстройка под пол.",
			"Keep the authored height at the original location. Fit the floor at a player or anchor.")
		local autoHint=hint:Clone()
		autoHint.Parent=box
		locale.bind(autoHint,"Text","Подстройка под пол во всех режимах. При расчёте высоты пропускаются персонажи и предметы, которые целиком уходят под пол.",
			"Fit the floor in every mode. Actors and props that go completely below the floor are excluded from the height calculation.")

		local mode="Default"
		local buttons: any={}
		local function selectMode(nextMode: string)
			mode=nextMode
			manual.Visible,hint.Visible,autoHint.Visible=mode=="Manual",mode=="Default",mode=="Auto"
			for key,item in buttons do
				item.BackgroundColor3=if mode==key then colors.selected else colors.cardHover
				item.TextColor3=if mode==key then colors.accentText else colors.muted
			end
			feedback.Visible=false
		end
		for i,key in {"Default","Auto","Manual"} do
			local button=Instance.new("TextButton")
			style(button,switches,0)
			button.Name="Placement"..key
			button.Size=UDim2.new(1/3,-4,1,0)
			button.Position=UDim2.new((i-1)/3,2,0,0)
			locale.bind(button,"Text",if key=="Default" then "По режиму" elseif key=="Auto" then "Авто" else "Вручную",key)
			button.Activated:Connect(function() selectMode(key) end)
			buttons[key]=button
		end
		local function triple(key: string, index: number, ru: string, en: string)
			caption(manual,index,ru,en)
			local row=Instance.new("Frame")
			row.Size,row.BackgroundTransparency=UDim2.new(1,0,0,31),1
			row.LayoutOrder,row.Parent=index+1,manual
			local inputs: any={}
			for i,axis in {"X","Y","Z"} do
				local cell=Instance.new("Frame")
				cell.Size,cell.Position=UDim2.new(1/3,-4,1,0),UDim2.new((i-1)/3,2,0,0)
				cell.BackgroundTransparency,cell.Parent=1,row
				local label=Instance.new("TextLabel")
				style(label,cell,0)
				label.Text,label.TextSize,label.TextColor3=axis,12,colors.accentText
				label.Size,label.BackgroundTransparency=UDim2.new(0,17,1,0),1
				local input=Instance.new("TextBox")
				style(input,cell,0)
				input.Size,input.Position=UDim2.new(1,-18,1,0),UDim2.fromOffset(18,0)
				input.Name,input.Text,input.PlaceholderText=key..axis,"0","0"
				input.ClearTextOnFocus,input.TextSize=false,13
				inputs[i]=input
			end
			local function read(): Vector3
				local values={}
				for i,input in inputs do
					local raw=input.Text:match("^%s*(.-)%s*$") or ""
					local v=if raw=="" then 0 else tonumber((raw:gsub(",",".")))
					assert(v and math.abs(v)<3.4e38, t("Введите число в поле ","Enter a number for ")..t(ru,en).." · "..({"X","Y","Z"})[i])
					values[i]=v
				end
				return Vector3.new(values[1],values[2],values[3])
			end
			return {
				read=read,
				set=function(value: Vector3?)
					local v=value or Vector3.zero
					for i,n in {v.X,v.Y,v.Z} do inputs[i].Text=string.format("%.8g",n) end
				end,
			}
		end
		local position=triple("Position",1,"Смещение, studs","Offset, studs")
		local rotation=triple("Rotation",3,"Поворот, °","Rotation, °")
		local reset=Instance.new("TextButton")
		style(reset,manual,5)
		reset.Name="ResetOffsets"
		locale.bind(reset,"Text","Обнулить смещение и поворот","Reset position and rotation")
		reset.Activated:Connect(function()
			position.set(nil)
			rotation.set(nil)
			feedback.Visible=false
		end)
		placement={
			load=function(source: Instance?)
				position.set(source and source:GetAttribute("RRB_OffsetPosition"))
				rotation.set(source and source:GetAttribute("RRB_OffsetRotation"))
				selectMode((source and source:GetAttribute("RRB_OffsetMode")) or "Default")
			end,
			read=function()
				if mode=="Manual" then return {mode=mode,position=position.read(),rotation=rotation.read()} end
				return {mode=if mode=="Default" then nil else mode}
			end,
		}
	end
	local apply=Instance.new("TextButton")
	style(apply,box,11)
	apply.Name="SavePlayback"
	apply.BackgroundColor3,apply.TextColor3=colors.selected,colors.accentText
	locale.bind(apply,"Text","Сохранить для игры","Save for in-game playback")
	apply.Activated:Connect(function()
		if not selected then return end
		local ok,message=pcall(function()
			save(selected,fields.Audience.value(),if withCamera then fields.Camera.value() else nil,if placement then placement.read() else nil)
		end)
		feedback.Text=if ok then t("Сохранено для игры","Saved for in-game playback") else tostring(message)
		feedback.TextColor3=if ok then colors.good else colors.error
		feedback.Visible=true
		if log then log(if ok then "INFO" else "ERROR",feedback.Text) end
	end)
	return function(target: Instance?,source: Instance?)
		box.Visible=target~=nil
		for _,control in fields do
			if target~=selected then control.load(source) end
			control.update()
		end
		if target~=selected then
			feedback.Visible=false
			if placement then placement.load(source) end
		end
		selected=target
	end
end
