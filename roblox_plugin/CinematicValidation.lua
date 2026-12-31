--!strict
local function bridgeText(ru: string, en: string): string
	local owner = script and script.Parent
	return if owner and owner:GetAttribute("RRB_Language") == "ru" then ru else en
end
-- Pure contract checks used before Studio import or playback mutations.
local Validation = {}

-- Only these existing Studio properties can be read or animated.
Validation.AtmosphereFields = {
	Lighting={
		ClockTime={0,24},
		Brightness={0,100},
		ExposureCompensation={-5,5},
		Ambient="color",
		OutdoorAmbient="color",
		GlobalShadows="flag",
		ShadowSoftness={0,1},
		EnvironmentDiffuseScale={0,1},
		EnvironmentSpecularScale={0,1},
		FogColor="color",
		FogStart={0,10000000},
		FogEnd={0,10000000},
	},
	Atmosphere={
		Density={0,1},
		Offset={-1,1},
		Color="color",
		Decay="color",
		Haze={0,10},
		Glare={0,10},
		StartDistance={0,10000000},
	},
}

local function finite(value: any): boolean
	return typeof(value) == "number" and value == value and math.abs(value) < math.huge
end
type Translator = (string, string) -> string

function Validation.Animation(data: any, translate: Translator?)
	local t: Translator = translate or bridgeText
	local function stringValue(value: any, label: string)
		assert(typeof(value) == "string" and value ~= "", label .. t(": требуется непустая строка", ": expected a non-empty string"))
	end
	local function array(value: any, label: string, maximum: number): any
		assert(typeof(value) == "table" and #value <= maximum, label .. t(": неверный массив / превышен лимит", ": invalid array or length limit exceeded"))
		for index, _ in value do
			assert(typeof(index) == "number" and index % 1 == 0 and index >= 1 and index <= #value,
				label .. t(": требуется последовательный массив", ": expected an array with contiguous indices"))
		end
		return value
	end
	local function cf(value: any, label: string)
		array(value, label, 12)
		assert(#value == 12, label .. t(": ожидаются 12 компонентов CFrame", ": expected 12 CFrame components"))
		for _, component in value do assert(finite(component), label .. t(": нечисловой / бесконечный компонент", ": a component is not finite")) end
		local r = { {value[4],value[5],value[6]}, {value[7],value[8],value[9]}, {value[10],value[11],value[12]} }
		for i = 1, 3 do
			for j = 1, 3 do
				local dot = 0
				for k = 1, 3 do dot += r[k][i]*r[k][j] end
				assert(math.abs(dot - (if i == j then 1 else 0)) < 1e-4, label .. t(": масштабирование и скос не поддерживаются", ": scale and shear are unsupported"))
			end
		end
		local a, b, c = r[1], r[2], r[3]
		local determinant = a[1]*(b[2]*c[3]-b[3]*c[2])-a[2]*(b[1]*c[3]-b[3]*c[1])+a[3]*(b[1]*c[2]-b[2]*c[1])
		assert(math.abs(determinant-1) < 1e-4, label .. t(": отражение не поддерживается", ": reflections are unsupported"))
	end

	assert(typeof(data) == "table" and data.kind == "cinematic_animation"
		and data.protocol_version == 1 and (data.scene_version == 2 or data.scene_version == 3)
		and data.coordinate_space == "SCENE_LOCAL", t("Неподдерживаемый формат катсцены или система координат", "Unsupported cutscene metadata format or coordinate space."))
	stringValue(data.scene_id, "scene_id")
	stringValue(data.name, "name")
	stringValue(data.correlation_id, "correlation_id")
	assert(finite(data.fps) and data.fps > 0 and data.fps <= 240, t("Общая частота кадров должна быть больше 0 и не выше 240", "FPS must be greater than 0 and at most 240."))
	assert(finite(data.frame_start) and finite(data.frame_end)
		and data.frame_start % 1 == 0 and data.frame_end % 1 == 0 and data.frame_end >= data.frame_start,
		t("Некорректный общий диапазон кадров", "Invalid frame range."))
	assert(finite(data.duration) and data.duration >= 0, t("Неверная длительность катсцены", "Invalid duration."))
	if data.scene_version==3 then
		local duration=(data.frame_end-data.frame_start)/data.fps
		assert(math.abs(data.duration-duration)<1e-6, t("Длительность не совпадает с диапазоном кадров","Duration does not match the frame range"))
		local events=array(data.events,t("События","Events"),4096)
		assert(#events>0,t("Нет событий в пакете v3","Missing events in v3 data"))
		local seen,previous={},nil
		for i,event in events do
			local label=t("Событие ","Event ")..i
			assert(type(event)=="table",label)
			for key in event do
				assert(key=="id" or key=="name" or key=="frame" or key=="channel",
					label..t(" · неизвестное поле"," · unexpected field"))
			end
			local id,name,frame=event.id,event.name,event.frame
			assert(finite(id) and id%1==0 and id>0 and id<=2147483647 and not seen[id],
				label..t(" · неверный или повторный ID"," · invalid or duplicate ID"))
			assert(type(name)=="string" and #name>0 and #name<=32 and utf8.len(name)
				and not name:find("%c") and not name:find("^ ") and not name:find(" $")
				and not name:find("[RB:",1,true),label..t(" · неверное имя"," · invalid name"))
			assert(event.channel=="SERVER" or event.channel=="VISUAL" or event.channel=="CAMERA",
				label.." "..name..t(" · неверный канал"," · invalid channel"))
			assert(finite(frame) and frame%1==0 and frame>=data.frame_start and frame<=data.frame_end,
				label.." "..name..t(" · кадр вне сцены"," · frame outside the scene"))
			assert(not previous or frame>previous.frame or (frame==previous.frame and id>previous.id),
				label..t(" · нарушен порядок кадров или ID"," · expected frame and ID order"))
			seen[id],previous=true,event
		end
	else
		assert(data.events==nil,t("События требуют формат v3","Events require scene format v3"))
	end
	if data.sounds ~= nil then
		local sounds=array(data.sounds,t("Звуки","Sounds"),256)
		assert(#sounds>0,t("Пустой список звуков","Empty sound list"))
		local previous=data.frame_start
		local fields={name=true,asset_id=true,channel=true,frame=true,end_frame=true,volume=true,offset=true,looped=true,speed=true,source_id=true}
		for index,cue in sounds do
			local label=t("Звук ","Sound ")..index
			assert(type(cue)=="table",label)
			for key in cue do assert(fields[key],label..t(" · неизвестное поле"," · unexpected field")) end
			local id,name=cue.asset_id,cue.name
			assert(type(id)=="string" and ((#id<=32 and id:match("^rbxassetid://[1-9]%d*$"))
				or id=="rbxasset://sounds/action_jump.mp3" or id=="rbxasset://sounds/action_jump_land.mp3"),
				label..t(" · неверный ID аудио"," · invalid audio ID"))
			assert(type(name)=="string" and #name<=36 and utf8.len(name) and name:find("%S")
				and not name:find("%c") and not name:find("[RS:",1,true),label..t(" · неверное имя"," · invalid name"))
			assert(cue.channel=="VISUAL" or cue.channel=="CAMERA",label..t(" · неверный канал"," · invalid channel"))
			assert(finite(cue.frame) and finite(cue.end_frame) and cue.frame%1==0 and cue.end_frame%1==0
				and previous<=cue.frame and cue.frame<cue.end_frame and cue.end_frame<=data.frame_end,
				label..t(" · неверное время звука"," · invalid sound range"))
			assert(finite(cue.volume) and cue.volume>=0 and cue.volume<=10 and finite(cue.offset)
				and cue.offset>=0 and cue.offset<=86400,label..t(" · неверная громкость или смещение"," · invalid volume or offset"))
			assert(cue.speed==nil or (finite(cue.speed) and cue.speed>0 and cue.speed<=20),label.." PlaybackSpeed")
			assert(cue.looped==nil or typeof(cue.looped)=="boolean",label.." Looped")
			if cue.source_id~=nil then stringValue(cue.source_id,label.." source_id") end
			previous=cue.frame
		end
	end
	assert(typeof(data.origin) == "table", t("Отсутствует начало координат катсцены", "The SceneOrigin metadata is missing."))
	stringValue(data.origin.id, "origin.id")
	cf(data.origin.cframe, "SceneOrigin")
	local identity = {0,0,0,1,0,0,0,1,0,0,0,1}
	for index, component in data.origin.cframe do
		assert(math.abs(component-identity[index]) < 1e-6, t("Начало координат катсцены должно быть без смещения и поворота", "The animation SceneOrigin must be an identity transform."))
	end
	assert(data.environment == nil, t("Окружение нельзя включать в экспорт анимации", "The animation export must omit the environment."))
	assert(data.world_cframe == nil and data.source_world_cframe == nil and data.world_transform == nil,
		t("Положение в мировых координатах нельзя включать в данные анимации", "The animation data must omit world placement."))
	local ids, rigIds = {}, {}
	local trackCount = 0
	local function track(value: any, label: string, camera: boolean, prop: boolean?): any
		assert(typeof(value) == "table", label .. t(": нет дорожки", ": track is missing"))
		local keys = array(value.keyframes, label .. ".keyframes", 10000)
		assert(#keys > 0, label .. t(": нет кадров", ": no animation samples"))
		local previous = -1
		for index, key in keys do
			assert(typeof(key) == "table" and finite(key.time) and finite(key.frame)
				and key.frame % 1 == 0 and key.time >= 0 and key.time > previous, label .. t(": кадры должны идти по порядку", ": samples must be strictly ordered"))
			previous = key.time
			assert((data.scene_version==2 or key.frame<=data.frame_end) and math.abs(key.time-(key.frame-data.frame_start)/data.fps) < 1e-6, label .. t(": кадр или время отличаются от общей сцены", ": frame and timestamp differ from the cutscene timeline"))
			cf(key.cframe, label .. ".cframe")
			if key.scale ~= nil then
				local where = label .. " [" .. tostring(key.frame) .. "]"
				assert(prop, where .. t(" — масштаб допустим только у обычного предмета", " — only rigid props support scale"))
				local factors = array(key.scale, where .. ".scale", 3)
				assert(#factors == 3, where .. t(" — укажите масштаб по трём осям", " — expected scale on three axes"))
				for _, factor in factors do
					assert(finite(factor) and factor > 0 and factor < 3.4e38, where .. t(" — масштаб должен быть положительным", " — scale must be positive"))
				end
			end
			if camera then assert(finite(key.field_of_view) and key.field_of_view >= 1 and key.field_of_view <= 120, t("Угол обзора камеры должен быть от 1 до 120 градусов", "Camera FOV must be between 1 and 120.")) end
			if key.cut ~= nil then assert(camera and typeof(key.cut) == "boolean", t("Для переключения камеры нужно логическое значение", "Camera cut must be a boolean.")) end
			if key.player_actor_id~=nil then assert(camera and typeof(key.player_actor_id)=="string",t("Привязка к игроку допустима только у камеры", "Player binding is only supported on camera tracks.")) end
		end
		return keys
	end
	for _, group in {"actors", "animated_props", "cameras"} do
		for _, item in array(data[group], group, 64) do
			trackCount += 1
			assert(typeof(item) == "table", group .. t(": неверный объект", ": invalid object"))
			stringValue(item.id, group .. ".id")
			stringValue(item.name, group .. ".name")
			assert(not ids[item.id], t("Повторяется идентификатор персонажа / предмета / камеры: ", "Duplicate actor, prop, or camera ID: ") .. item.id)
			ids[item.id] = true
			if group == "actors" then
				assert(table.find({"ACTOR","PLAYER_PLACEHOLDER","ANIMATED_PROP"}, item.role), t("Неподдерживаемая роль персонажа", "Unsupported actor role."))
				local keys = track(item.root_motion, item.name, false)
				local animation = item.animation
				assert(typeof(animation) == "table" and animation.kind == "animation" and animation.protocol_version == 1,
					item.name .. t(": нет анимации суставов", ": missing Motor6D animation"))
				stringValue(animation.rig_id, item.name .. ".rig_id")
				assert(not rigIds[animation.rig_id], t("Повторяется идентификатор рига", "Duplicate rig ID."))
				rigIds[animation.rig_id] = true
				assert(animation.fps == data.fps and animation.root_part_id == item.root_motion.root_part_id, t("Участник и сцена используют разные частоты кадров или корневые узлы", "The actor FPS or root ID differs from the cutscene."))
				stringValue(animation.root_part_id, "root_part_id")
				local poses = array(animation.keyframes, item.name .. ".poses", 10000)
				assert(#poses > 0, t("В анимации участника нет поз", "The actor animation contains no poses."))
				local byId = nil
				if item.part_bindings then
					byId = {}
					local bindings = array(item.part_bindings, "part_bindings", 2000)
					local hasRest = false
					for _, binding in bindings do
						if typeof(binding) == "table" and (binding.rest_transform or binding.size) then hasRest = true end
					end
					for _, binding in bindings do
						assert(typeof(binding) == "table", t("Для привязки частей укажите имена и родителей", "part_bindings: expected a name and parent binding"))
						stringValue(binding.id, "binding.id")
						stringValue(binding.name, "binding.name")
						if hasRest then
							cf(binding.rest_transform, "rest_transform")
							array(binding.size, "size", 3)
							assert(#binding.size == 3, t("Размер части должен содержать три компонента", "Part size must have three components."))
							for _, dimension in binding.size do assert(finite(dimension) and dimension > 0, t("Размер части должен быть положительным", "Part size must be positive.")) end
							if binding.parent_id then cf(binding.joint_c0, "joint_c0"); cf(binding.joint_c1, "joint_c1") end
						end
						assert(not byId[binding.id], t("Повторяется идентификатор привязки части", "Duplicate part binding ID."))
						byId[binding.id] = binding
					end
					assert(byId[animation.root_part_id] and not byId[animation.root_part_id].parent_id, t("Укажите корневую часть без родителя", "The root binding is missing or has a parent."))
					for _, binding in item.part_bindings do
						local parent, visited = binding.parent_id, {[binding.id] = true}
						while parent do
							assert(byId[parent] and not visited[parent], t("В привязках частей нет родителя или обнаружен цикл", "The part bindings have a missing parent or a cycle."))
							visited[parent] = true
							parent = byId[parent].parent_id
						end
					end
				end
				local previousPoseTime = -1
				for index, poseKey in poses do
					assert(typeof(poseKey) == "table", item.name .. t(": требуется ключевой кадр позы", ": expected a pose keyframe"))
					assert(finite(poseKey.frame) and finite(poseKey.time) and poseKey.time >= 0
						and (data.scene_version==2 or poseKey.frame<=data.frame_end) and math.abs(poseKey.time-(poseKey.frame-data.frame_start)/data.fps) < 1e-6, t("Кадр или время участника отличаются от общей сцены", "The actor frame and timestamp differ from the cutscene timeline."))
					assert(poseKey.frame % 1 == 0 and poseKey.time > previousPoseTime, t("Время поз участника должно возрастать", "Actor pose timestamps must increase."))
					previousPoseTime = poseKey.time
					local poseIds = {}
					for _, pose in array(poseKey.poses, item.name .. ".poses", 2000) do
						assert(typeof(pose) == "table", item.name .. t(": требуется поза сустава", ": expected a Motor6D pose"))
						stringValue(pose.part_id, "pose.part_id")
						if byId then assert(byId[pose.part_id] and byId[pose.part_id].parent_id, t("Поза не соответствует привязке части", "Pose does not match a part binding.")) end
						assert(not poseIds[pose.part_id], t("Повторяется поза части", "Duplicate part pose."))
						poseIds[pose.part_id] = true
						cf(pose.transform, "Motor6D.Transform")
					end
				end
			else
				track(item, item.name, group == "cameras", group == "animated_props")
			end
		end
	end
	if data.atmosphere then
		local entries=array(data.atmosphere,"Lighting",32)
		assert(#entries>0,"Lighting")
		local global=false
		for _,entry in entries do
			stringValue(entry.id,"Lighting ID")
			stringValue(entry.name,"Lighting name")
			local fields: any=(Validation.AtmosphereFields :: any)[entry.kind]
			assert(fields and not ids[entry.id] and not (global and entry.kind=="Lighting"),"Lighting ID / class")
			ids[entry.id]=true
			if entry.kind=="Lighting" then global=true end
			local keys=array(entry.keyframes,entry.name,10000)
			assert(#keys>0 and keys[1].frame==data.frame_start,entry.name)
			local previous=-1
			for _,key in keys do
				assert(finite(key.time) and finite(key.frame) and key.frame%1==0 and key.frame<=data.frame_end
					and key.time>previous and math.abs(key.time-(key.frame-data.frame_start)/data.fps)<1e-6,entry.name)
				previous=key.time
				assert(type(key.values)=="table" and next(key.values)~=nil,entry.name)
				for name,value in key.values do
					local rule=fields[name]
					assert(rule and keys[1].values[name]~=nil,entry.name)
					if rule=="color" then
						assert(#array(value,name,3)==3,name)
						for _,c in value do assert(finite(c) and c>=0 and c<=1,name) end
					elseif rule=="flag" then assert(typeof(value)=="boolean",name)
					else assert(finite(value) and value>=rule[1] and value<=rule[2],name) end
				end
				for name in keys[1].values do assert(key.values[name]~=nil,entry.name) end
			end
			trackCount+=1
		end
	end
	if data.sounds then trackCount+=1 end
	if data.effects~=nil then
		local effects=array(data.effects,"VFX",256)
		assert(#effects>0,"VFX")
		local fields:any={ParticleEmitter={"rate"},Beam={"width0","width1"},Trail={"lifetime"}}
		for _,effect in effects do
			assert(type(effect)=="table","VFX")
			stringValue(effect.id,"VFX ID")
			stringValue(effect.name,"VFX name")
			local label="VFX · "..effect.name
			assert(not ids[effect.id] and fields[effect.kind],label.." · ID / class")
			ids[effect.id]=true
			if effect.group~=nil then
				local group=effect.group
				assert(type(group)=="table" and type(group.include)=="boolean",label)
				stringValue(group.id,label.." group ID")
				stringValue(group.name,label.." group")
				for _,key in {"count","delay","duration"} do
					local value=group[key]
					assert(finite(value) and value%1==0 and value>=(if key=="delay" then 0 else 1)
						and value<=(if key=="count" then 1000 else 10000),label.." · "..key)
				end
				local last=data.frame_start-1
				if group.frames~=nil then
					for _,frame in array(group.frames,label,1024) do
						assert(finite(frame) and frame%1==0 and frame>last and frame<=data.frame_end,label.." group")
						last=frame
					end
				end
			end
			local keys=array(effect.keyframes,label,10000)
			assert(#keys>0 and keys[1].frame==data.frame_start,label)
			local previous=data.frame_start-1
			for _,key in keys do
				assert(finite(key.frame) and key.frame%1==0 and previous<key.frame and key.frame<=data.frame_end
					and finite(key.time) and math.abs(key.time-(key.frame-data.frame_start)/data.fps)<1e-6,label)
				previous=key.frame
				assert(type(key.enabled)=="boolean",label.." · Enabled")
				assert(key.base_enabled==nil or type(key.base_enabled)=="boolean",label)
				for _,field in fields[effect.kind] do
					assert(finite(key[field]) and key[field]>=0 and key[field]<=1e6,label.." · "..field)
				end
			end
			if effect.bursts~=nil then
				assert(effect.kind=="ParticleEmitter",label.." · Emit")
				previous=data.frame_start-1
				for _,burst in array(effect.bursts,label,1024) do
					assert(burst.grouped==nil or type(burst.grouped)=="boolean",label)
					assert(finite(burst.frame) and burst.frame%1==0 and previous<burst.frame and burst.frame<=data.frame_end
						and finite(burst.count) and burst.count%1==0 and burst.count>=1 and burst.count<=1000,label.." · Emit")
					previous=burst.frame
				end
			end
			trackCount+=1
		end
	end
	if data.lights ~= nil then
		local lights = array(data.lights, t("Свет","Lights"), 128)
		assert(#lights>0, t("Нет источников света","Empty light list"))
		for _,light in lights do
			assert(typeof(light)=="table", t("Некорректный источник света","Invalid light"))
			stringValue(light.id,"light.id")
			stringValue(light.name,"light.name")
			assert(not ids[light.id], t("Повторяется ID света ","Duplicate light ID ")..light.name)
			ids[light.id]=true
			assert(light.kind=="PointLight" or light.kind=="SpotLight" or light.kind=="SurfaceLight",
				t("Неизвестный тип света ","Unknown light type ")..light.name)
			assert(light.on_attachment==nil or (light.kind=="SurfaceLight" and typeof(light.on_attachment)=="boolean"), light.name.." Attachment")
			local keys=track(light,light.name,false)
			assert(keys[1].frame==data.frame_start and keys[#keys].frame<=data.frame_end,
				light.name..t(" — неверный диапазон света"," — invalid light frame range"))
			for _,key in keys do
				local function check(value: any, lo: number, hi: number, field: string)
					assert(finite(value) and value>=lo and value<=hi,light.name.." ["..key.frame.."] "..field)
				end
				assert(typeof(key.enabled)=="boolean" and typeof(key.shadows)=="boolean", light.name.." Enabled / Shadows")
				assert(#array(key.color,light.name..".color",3)==3,light.name..".color")
				for _,v in key.color do check(v,0,1,"Color") end
				check(key.brightness,0,3.4e38,"Brightness")
				check(key.range,0,120,"Range")
				if light.kind~="PointLight" then check(key.angle,0,180,"Angle") end
				if light.kind=="SurfaceLight" then
					check(key.width,0.001,2048,"Width")
					check(key.height,0.001,2048,"Height")
				end
			end
			trackCount+=1
		end
	end
	assert(typeof(data.export_camera) == "boolean", t("Для экспорта камеры нужно логическое значение", "export_camera must be a boolean."))
	assert(not data.export_camera or #data.cameras > 0, t("Экспорт камеры включён, но камера не выбрана", "Camera export is enabled but the camera is missing."))
	assert(trackCount > 0, t("Нет анимации для импорта: экспортируйте персонажа, подвижный предмет или камеру. Окружение обратно не экспортируется.", "No animation to import. Export an actor, moving prop, or camera from Blender."))
	local players={}
	for _, actor in data.actors do if actor.role=="PLAYER_PLACEHOLDER" then table.insert(players,actor) end end
	assert(#players<=1,t("В катсцене можно назначить одного игрока. Добавьте остальные риги как персонажей", "A cutscene can contain one player rig. Use the other rigs as NPCs."))
	if data.player_start~=nil then
		assert(typeof(data.player_start)=="table",t("Неверная точка старта игрока", "Invalid player start."))
		assert(#players==1 and data.player_start.actor_id==players[1].id,t("Точка старта должна ссылаться на риг игрока", "The player start must reference the player rig."))
		cf(data.player_start.cframe,t("Точка старта игрока", "Player start"))
	end
	for _, camera in data.cameras do
		for _, key in camera.keyframes do
			if key.player_actor_id~=nil then assert(#players==1 and key.player_actor_id==players[1].id,t("Камера ссылается на неизвестного игрока", "The camera references an unknown player rig.")) end
		end
	end
end

function Validation.Normalize(data: any, translate: Translator?): any
	Validation.Animation(data, translate)
	local function copy(value: any): any
		if typeof(value) ~= "table" then return value end
		local result = {}
		for key, item in value do result[key] = copy(item) end
		return result
	end
	local result = {}
	for _, key in {"protocol_version","scene_version","kind","coordinate_space","correlation_id",
		"scene_id","name","fps","frame_start","frame_end","duration","origin","export_camera",
		"actors","animated_props","cameras","player_start","events","sounds","lights","atmosphere","effects"} do result[key] = copy(data[key]) end
	local duration = (data.frame_end-data.frame_start)/data.fps
	local function include(track: any) duration = math.max(duration, track.keyframes[#track.keyframes].time) end
	for _, actor in result.actors do include(actor.animation); include(actor.root_motion) end
	for _, prop in result.animated_props do include(prop) end
	for _, camera in result.cameras do include(camera) end
	-- Keep the authored hold even if all motion has already stopped.
	local span = math.max(data.frame_end-data.frame_start, math.ceil(duration*data.fps-1e-6))
	result.frame_end = result.frame_start + span
	result.duration = span/data.fps
	return result
end

return Validation
