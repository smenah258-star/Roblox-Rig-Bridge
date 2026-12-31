--!strict
-- ExportSelection queues the native file dialog. Its return is neither a
-- completion event nor confirmation that the user chose a file.
return function(deps: any)
	local selection, t = deps.selection, deps.t
	local pending: any = nil
	local api: any = {}

	function api.Active(): boolean
		return pending ~= nil
	end

	function api.Finish()
		local state = pending
		if not state then return end
		pending = nil
		local selected = selection:Get()
		local restore = #selected == 1 and selected[1] == state.model
		state.model:Destroy()
		for _,mesh in state.resources do mesh:Destroy() end
		if restore then
			local live = {}
			for _, object in state.before do
				if object.Parent then table.insert(live, object) end
			end
			selection:Set(live)
		end
		deps.onChange(false, 0)
	end

	local function copyVisual(source: BasePart, parent: Model)
		local archivable = source.Archivable
		if not archivable then source.Archivable = true end
		local ok, part = pcall(function() return source:Clone() end)
		if not archivable then source.Archivable = false end
		assert(ok and part, t("Не удалось скопировать деталь ", "Could not copy part ") .. source.Name)
		-- Strip all code, joints, links and nested parts before entering Workspace.
		part.Parent = parent
		for _, child in part:GetChildren() do
			if child:IsA("DataModelMesh") or child:IsA("SurfaceAppearance") or child:IsA("Decal") then
				child:ClearAllChildren()
			else
				child:Destroy()
			end
		end
		part.Anchored, part.CanCollide, part.CanTouch, part.CanQuery = true, false, false, false
		part.CastShadow = false
		return part
	end

	function api.Start(entries: {any}, filename: string, terrain: any?)
		assert(not pending, t("Сначала завершите предыдущий экспорт OBJ.", "Finish the previous OBJ export first."))
		assert(#entries > 0 or terrain, t("Нет деталей для OBJ.", "No parts to export."))
		local model = deps.newModel()
		model.Name, model.Archivable = "RRB_OBJ_Preview", false
		model:SetAttribute("RRB_ReferenceHelper", true)
		local state = {model = model, before = selection:Get(), resources = {}}
		pending = state
		local ok, problem = pcall(function()
			local seen = {}
			for _, entry in entries do
				assert(entry.source.Parent and entry.frame and entry.id,
					t("Состав сцены изменился. Повторите отправку в Blender.", "Scene changed. Send it to Blender again."))
				local name = deps.token(entry.id)
				assert(not seen[name], t("Повторяется идентификатор OBJ ", "Duplicate OBJ ID ") .. name)
				seen[name] = true
				local part = copyVisual(entry.source, model)
				part.Name, part.CFrame = name, entry.frame
			end
			local chunks=0
			if terrain then
				local function active() return pending==state end
				local function progress(percent: number)
					if active() then deps.onChange(true,0,percent) end
				end
				progress(0)
				chunks=deps.buildTerrain(terrain,model,state.resources,active,progress)
				assert(active(),t("Экспорт OBJ отменён.","OBJ export cancelled."))
				if chunks==0 then
					local message=t("В области нет поверхности Terrain. Проверьте начало сцены и радиус.",
						"No Terrain surface in this area. Check the scene origin and radius.")
					assert(#entries>0,message)
					deps.warn(message)
				end
			end
			model.Parent = deps.workspace
			selection:Set({model})
			deps.onChange(true, #entries+chunks)
			deps.export(filename)
		end)
		if pending~=state then return false end
		if not ok then
			api.Finish()
			error(problem, 0)
		end
		return true
	end

	return api
end
