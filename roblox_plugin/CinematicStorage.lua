--!strict
-- Keep require(SceneData) compatible without putting the animation in Source.
-- Chunk values stay well below Studio's per-property string limit. The storage
-- version is independent of scene_version: the decoded scene contract is unchanged.
local Storage = {}
Storage.ChunkBytes = 48 * 1024
Storage.MaxBytes = 30 * 1024 * 1024

local LOADER = [==[
-- Generated cinematic data loader. Copy this ModuleScript with all its children.
local function bridgeText(ru, en)
	return if script:GetAttribute("RRB_Language") == "ru" then ru else en
end
local HttpService = game:GetService("HttpService")
local count, expectedBytes = %d, %d
local chunks = table.create(count)
for index = 1, count do
	local name = string.format("Chunk_%%04d", index)
	local child = script:FindFirstChild(name) or script:WaitForChild(name, 10)
	assert(child and child:IsA("StringValue"), bridgeText("Данные катсцены повреждены: отсутствует ", "Damaged cutscene data. Missing ") .. name .. bridgeText(". Импортируйте анимацию повторно.", ". Import the animation again."))
	chunks[index] = child.Value
end
local json = table.concat(chunks)
assert(#json == expectedBytes, bridgeText("Данные катсцены неполные. Импортируйте анимацию повторно.", "Incomplete cutscene data. Import the animation again."))
local ok, data = pcall(HttpService.JSONDecode, HttpService, json)
assert(ok and typeof(data) == "table", bridgeText("Не удалось прочитать данные катсцены. Импортируйте анимацию повторно.", "Could not read cutscene data. Import the animation again."))
return data
]==]

function Storage.IsLoader(item: ModuleScript): boolean
	local count,bytes=item:GetAttribute("RRB_ChunkCount"),item:GetAttribute("RRB_JsonBytes")
	return type(count)=="number" and type(bytes)=="number" and item.Source==string.format(LOADER,count,bytes)
end

function Storage.Create(json: string, language: string?): ModuleScript
	local function bridgeText(ru: string, en: string): string
		return if language == "ru" then ru else en
	end
	assert(typeof(json) == "string" and #json > 0, bridgeText("Нет данных анимации для сохранения", "No animation data to save"))
	assert(#json <= Storage.MaxBytes, bridgeText("Анимация превышает 30 MiB: увеличьте шаг выборки кадров в Blender", "Animation exceeds 30 MiB. Increase the sample step in Blender."))
	assert(utf8.len(json) ~= nil, bridgeText("Данные анимации содержат повреждённый UTF-8", "Animation data contains invalid UTF-8"))
	local data = Instance.new("ModuleScript")
	local ok, message = pcall(function()
		data.Name = "SceneData"
		data:SetAttribute("RRB_Language", language or "en")
		local start, count = 1, 0
		while start <= #json do
			local finish = math.min(start + Storage.ChunkBytes - 1, #json)
			-- Keep each StringValue valid UTF-8, including Cyrillic and emoji at
			-- a boundary, so saving a place cannot replace incomplete characters.
			while finish < #json do
				local nextByte = string.byte(json, finish + 1)
				if nextByte < 128 or nextByte >= 192 then break end
				finish -= 1
			end
			count += 1
			local chunk = Instance.new("StringValue")
			chunk.Name = string.format("Chunk_%04d", count)
			chunk.Parent = data -- owned before assigning Value, including on failure
			chunk.Value = string.sub(json, start, finish)
			start = finish + 1
		end
		data.Source = string.format(LOADER, count, #json)
		data:SetAttribute("RRB_CinematicData", true)
		data:SetAttribute("RRB_StorageVersion", 1)
		data:SetAttribute("RRB_ChunkCount", count)
		data:SetAttribute("RRB_JsonBytes", #json)
	end)
	if not ok then data:Destroy(); error(message, 0) end
	return data
end

return Storage
