-- Exercise the shipped authoring panel with a simulated asynchronous picker.
local Host = require("./cinematic_host")
local modules = require("../../artifacts/studio_modules")
local world = Host.New()
local instance, signal = world.instance, Host.signal
local widget = instance("DockWidgetPluginGui")
local enabled = signal()
widget.Enabled, widget.WindowFocusReleased = true, signal()
widget.GetPropertyChangedSignal = function() return enabled end
local settings, shortcuts = {Endpoint="http://127.0.0.1:32191"}, {}
world.plugin = {
	GetSetting=function(_,key) return settings[key] end,
	SetSetting=function(_,key,value) settings[key]=value end,
	CreateDockWidgetPluginGuiAsync=function() return widget end,
	CreateToolbar=function()
		return {Destroy=function() table.clear(shortcuts) end, CreateButton=function(_,id,hint,icon,label)
			shortcuts[id]={Click=signal(),SetActive=function() end,Label=label,Hint=hint}
			return shortcuts[id]
		end}
	end,
	Unloading=signal(),
}
local selected, dialog, sent = {}, nil, nil
local selection = {SelectionChanged=signal()}
function selection:Get() return selected end
function selection:Set(items) selected=items; self.SelectionChanged:Fire() end
world.services.Selection = selection
world.services.ChangeHistoryService = {TryBeginRecording=function() return "undo" end, FinishRecording=function() end}
world.services.AssetService, world.services.EncodingService = {}, {}
world.services.UserInputService = {InputEnded=signal()}
local http = world.services.HttpService
local injected, lastUrl, lastUpdate
function http:RequestAsync(options)
	lastUrl=options.Url
	lastUpdate=options.Headers and options.Headers["X-RRB-Scene-Update"]
	if injected then error(injected) end
	return {Success=true,Body="response"}
end
function http:JSONEncode(payload) sent=payload; return "body" end
function http:JSONDecode(body)
	return {protocol_version=1,capabilities={"cinematic_scene_v2","cinematic_retarget","cinematic_named_scenes","geometry_ref","timeline_events_v1","scene_update_v1","terrain_obj_v1","vfx_tracks_v1","light_tracks_v1"}}
end
world.PluginManager = function()
	return {ExportSelection=function(_,path) dialog=path end}
end
world.task = {defer=function(f) f() end,wait=function() end}
world.warn = print
world.Vector3 = Host.Vector3
world.Vector2 = {new=function(x,y) return {X=x,Y=y} end,zero={X=0,Y=0}}
world.UDim = {new=function(s,o) return {Scale=s,Offset=o} end}
local function size(x,a,y,b) return {X=world.UDim.new(x,a),Y=world.UDim.new(y,b)} end
world.UDim2 = {new=size,fromOffset=function(x,y) return size(0,x,0,y) end,fromScale=function(x,y) return size(x,0,y,0) end}
world.Color3 = {fromRGB=function(r,g,b) return {R=r/255,G=g/255,B=b/255} end}
world.DockWidgetPluginGuiInfo = {new=function() return {} end}
setmetatable(world.Enum,{__index=function(enum,key)
	enum[key]=setmetatable({},{__index=function(_,k) return k end})
	return enum[key]
end})
world.Instance.new = function(class)
	local item=instance(class)
	item.Visible=true
	if class=="TextBox" then
		item.FocusLost=signal()
		item.CaptureFocus=function(self) self.focused=true end
		item.IsFocused=function(self) return self.focused end
	end
	if class=="TextButton" then item.Activated,item.InputBegan,item.InputEnded=signal(),signal(),signal() end
	return item
end
local root=instance("Script","RobloxRigBridge.server")
for name in modules do if name~=root.Name then instance("ModuleScript",name,root) end end
local base=getfenv()
local loaded={}
world.require=function(item)
	if not loaded[item] then
		local env=table.clone(world)
		env.script=item
		loaded[item]=modules[item.Name](setmetatable(env,{__index=base}))
	end
	return loaded[item]
end
world.require(root)

local function visible(item)
	while item~=widget do
		if not item or item.Visible==false then return false end
		item=item.Parent
	end
	return true
end
local function button(label)
	for _,item in widget:GetDescendants() do
		if item:IsA("TextButton") and item.Text==label and visible(item) then return item end
	end
end
local function click(label) assert(button(label),"Missing button "..label).Activated:Fire() end
assert(shortcuts.RRB_SendRig.Label=="Send Rig")
assert(button("Cutscene"), "A new installation should start in English")
injected="Тест UTF-8\nSecond line"
click("Check connection")
assert(lastUrl=="http://localhost:32191/v1/health")
local selectError=button("Select error to copy")
assert(selectError)
local summary=selectError.Parent.Diagnostic
assert(summary:IsA("TextBox") and not summary.ClearTextOnFocus and summary.MultiLine)
local saved=summary.Text
assert(string.find(saved,injected,1,true))
selectError.Activated:Fire()
assert(summary:IsFocused() and summary.SelectionStart==1 and summary.CursorPosition==#saved+1)
summary.Text="Accidental edit"
summary.FocusLost:Fire()
assert(summary.Text==saved and not summary.TextEditable)
injected=nil
click("Check connection")
assert(not selectError.Visible)
click("Cutscene")
assert(settings.RigBridgeWorkflow=="cinematic" and not button("Exact OBJ"))
click("RU")
assert(settings.RigBridgeLanguage=="ru" and shortcuts.RRB_SendRig.Label=="Отправить риг")
click("Создать")
local scene=selected[1]
assert(scene and scene:GetAttribute("RRB_CinematicScene"))
local function cutsceneName()
	for _,item in widget:GetDescendants() do
		if item:IsA("TextBox") and item.PlaceholderText=="Название катсцены" then return item end
	end
	error("Missing name input")
end
local input=cutsceneName()
local originalName=scene.Name
click("Переименовать")
assert(input.Text==originalName and input:IsFocused() and input.SelectionStart==1 and input.CursorPosition==#originalName+1,
	"Rename on an empty field must select the current scene name")
input.Text="Ночь"
click("Отмена")
assert(scene.Name==originalName and input.Text=="")
click("Переименовать")
input.Text="  Утро  "
input.FocusLost:Fire(true)
assert(scene.Name=="Утро" and input.Text=="")
input.Text="Sunrise"
click("Переименовать")
assert(scene.Name=="Sunrise" and input.Text=="")
click("Удалить")
assert(button("Да, удалить") and scene.Parent)
click("Отмена")
assert(scene.Parent and not button("Да, удалить"))
-- Configure an existing import without overwriting the developer's trigger.
local bridge=instance("Folder","RobloxRigBridge",world.services.ReplicatedStorage)
local result=instance("Folder","TestResult",instance("Folder","Cinematics",bridge))
result:SetAttribute("Duration",3)
result:SetAttribute("RRB_EventCount",4)
result:SetAttribute("RRB_SceneId",scene:GetAttribute("RRB_SceneId"))
local eventData=instance("ModuleScript","SceneData",result)
local cueBindings=instance("Folder","Bindings",result)
eventData:SetAttribute("RRB_CinematicData",true)
eventData.Module=table.clone(require("../../artifacts/cinematic_events_roundtrip"))
eventData.Module.scene_id=scene:GetAttribute("RRB_SceneId")
loaded[eventData]=eventData.Module
result:SetAttribute("RRB_EventCount",4)
scene:SetAttribute("RRB_LastResult",result.Name)
selection:Set({scene})
assert(button("Дублировать") and button("Обновить сцену"))
click("Выбрать для теста в игре (F5)")
assert(bridge:GetAttribute("RRB_TestSceneId")==scene:GetAttribute("RRB_SceneId"))
assert(string.find(summary.Text,"«Сохранить для игры» перед F5",1,true),summary.Text)
click("События таймлайна  ·  4  ▾")
assert(button("17 · 0.000 с · Сервер · Grab"))
local blast=instance("Model","ImpactFX",world.workspace)
local play=instance("BindableEvent","Искры",blast)
selection:Set({blast})
click("Связать")
local linked=cueBindings:FindFirstChild("RRB_LocalCue_"..eventData.Module.events[3].id)
assert(linked and linked.Value==play and linked:GetAttribute("RRB_LocalCue")=="VISUAL",summary.Text)
click("Отвязать")
assert(not linked.Parent and play.Parent==blast)
selection:Set({instance("RemoteEvent","Play",blast)})
click("Связать")
assert(#cueBindings:GetChildren()==0 and summary.Text:find("BindableEvent",1,true))
selection:Set({scene})
click("События таймлайна  ·  4  ▾")
local function control(name)
	for _,item in widget:GetDescendants() do if item.Name==name and visible(item) then return item end end
	error("Missing playback control "..name)
end
control("Audience").Activated:Fire()
control("AudienceAll").Activated:Fire()
control("Camera").Activated:Fire()
control("CameraPlayer").Activated:Fire()
click("Сохранить для игры")
click("Выбрать для теста в игре (F5)")
assert(string.find(summary.Text,"F1 вернёт интерфейс",1,true),summary.Text)
local cfg=world.services.ServerScriptService.RobloxRigBridgeTriggers:FindFirstChild(scene.Name)
assert(cfg:GetAttribute("RRB_Audience")=="All" and cfg:GetAttribute("RRB_Camera")=="Player")
assert(cfg:GetAttribute("RRB_OffsetMode")==nil and bridge.CinematicPlacement)
control("PlacementAuto").Activated:Fire()
click("Сохранить для игры")
assert(cfg:GetAttribute("RRB_OffsetMode")=="Auto")
control("PlacementDefault").Activated:Fire()
click("Сохранить для игры")
assert(cfg:GetAttribute("RRB_OffsetMode")==nil)
control("PlacementAuto").Activated:Fire()
click("Сохранить для игры")
control("PlacementManual").Activated:Fire()
control("PositionX").Text="-1,5"
control("PositionY").Text="wrong"
click("Сохранить для игры")
assert(cfg:GetAttribute("RRB_OffsetMode")=="Auto" and not cfg:GetAttribute("RRB_OffsetPosition"))
click("Выделить ошибку для копирования")
assert(summary.SelectionStart==1 and summary.CursorPosition==#summary.Text+1)
summary.FocusLost:Fire()
control("PositionY").Text="3.2"
control("PositionZ").Text="2"
control("RotationX").Text="10"
control("RotationY").Text="-90"
control("RotationZ").Text="27.5"
click("Сохранить для игры")
assert(not selectError.Visible)
local p,r=cfg:GetAttribute("RRB_OffsetPosition"),cfg:GetAttribute("RRB_OffsetRotation")
assert(cfg:GetAttribute("RRB_OffsetMode")=="Manual" and p.X==-1.5 and p.Y==3.2 and p.Z==2)
assert(r.X==10 and r.Y==-90 and r.Z==27.5)
cfg.Source="return {Mode='Player'}"
click("EN")
click("Rename")
input.Text="    "
click("Save name")
assert(button("Save name") and scene.Name=="Sunrise" and cfg.Name=="Sunrise")
input.Text="Sunrise 2"
click("Save name")
assert(scene.Name=="Sunrise 2" and cfg.Name==scene.Name and result:GetAttribute("RRB_SceneName")==scene.Name)
assert(scene:GetAttribute("RRB_LastResult")==result.Name and cfg.Source=="return {Mode='Player'}")
assert(input.Text=="" and not button("Save name") and button("Rename"))
click("Rename")
input.Text="Stale edit"
local other=instance("Model","Other",world.workspace)
other:SetAttribute("RRB_CinematicScene",true)
other:SetAttribute("RRB_SceneId","otherScene")
selection:Set({other})
assert(not button("Save name") and input.Text=="" and other.Name=="Other")
selection:Set({scene})
other:Destroy()
assert(button("Manual") and button("Auto") and control("RotationY").Text=="-90")
click("Auto")
click("Save for in-game playback")
assert(cfg:GetAttribute("RRB_OffsetMode")=="Auto" and cfg:GetAttribute("RRB_OffsetRotation").Y==-90)
click("Manual")
control("ResetOffsets").Activated:Fire()
assert(control("PositionY").Text=="0" and control("RotationY").Text=="0")
click("Auto")
control("Audience").Activated:Fire()
control("AudienceGroup").Activated:Fire()
control("AudienceIds").Text="101, bad"
click("Save for in-game playback")
assert(cfg:GetAttribute("RRB_Audience")=="All")
control("AudienceIds").Text="101, 202, 101"
control("Camera").Activated:Fire()
control("CameraOff").Activated:Fire()
click("Save for in-game playback")
assert(cfg:GetAttribute("RRB_Audience")=="101,202" and cfg:GetAttribute("RRB_Camera")=="Off")
assert(cfg.Source=="return {Mode='Player'}" and bridge.RigClip and bridge.CinematicTimeline)
click("RU")
local function part(parent,name,x)
	local item=instance("Part",name,parent)
	item.Size,item.CFrame=Host.Vector3.new(2,2,2),Host.CFrame.new(x,5,2)
	item.Shape,item.Material={Name="Block"},{Name="Wood"}
	item.Color,item.Transparency,item.Reflectance={R=1,G=0,B=0},0,0
	return item
end
local floor=part(world.workspace,"Floor",400)
selection:Set({floor})
assert(not button("+  Создать взрыв"))
click("Эффекты")
assert(not button("☐  Terrain · OBJ"))
assert(button("+  Создать взрыв"))
click("Окружение"); click("+  Добавить выделенное")
click("☐  Terrain · OBJ")
click("Центр Terrain по выделенному")
assert(scene:GetAttribute("RRB_TerrainCenter").X==400)
click("Сбросить центр · 400, 5, 2")
assert(not scene:GetAttribute("RRB_TerrainCenter"))
click("Радиус · 128")
assert(scene:GetAttribute("RRB_TerrainRadius")==192 and button("Радиус · 192"))
assert(not button("+  Создать взрыв"))
local emitters={}
for _,name in {"Dust","Sparks","Smoke","Fire"} do
	local effect=instance("ParticleEmitter",name,floor)
	effect.Enabled,effect.Rate=true,15
	table.insert(emitters,effect)
end
local lamp=instance("PointLight","Headlight",floor)
lamp.Enabled,lamp.Color,lamp.Range,lamp.Brightness,lamp.Shadows=true,floor.Color,8,1,false
local counts=control("CutsceneCounts")
assert(counts.Text:find("VFX 0",1,true))
click("Отправить сцену в Blender  →")
assert(sent and sent.kind=="cinematic_scene" and #sent.environment.nodes==1)
assert(#sent.effects==4 and counts.Text:find("VFX 0",1,true),"Nested VFX inflated the empty folder")
assert(#sent.lights==1 and counts.Text:find("Лампы 0",1,true))
assert(summary.Text:find("VFX 4 (из папки 0, из объектов 4)",1,true),summary.Text)
assert(summary.Text:find("Лампы 1 (из папки 0, из объектов 1)",1,true))
click("Показать записи")
local function hasLog(text)
	for _,item in widget:GetDescendants() do
		if item.Name=="Diagnostic" and item.Visible and item.Text:find(text,1,true) then return true end
	end
end
for _,effect in emitters do assert(hasLog(effect:GetFullName()),"Missing VFX source path") end
click("Скрыть записи")
local ref=instance("ObjectValue","Dust",scene.VFX)
assert(counts.Text:find("VFX 0",1,true),"Null link counted as an effect")
ref.Value=emitters[1]
assert(counts.Text:find("VFX 1",1,true),"Explorer link edit missed")
click("Отправить сцену в Blender  →")
assert(#sent.effects==4 and counts.Text:find("VFX 1",1,true) and summary.Text:find("VFX 4 (из папки 1, из объектов 3)",1,true))
ref.Value=nil
assert(counts.Text:find("VFX 0",1,true))
ref.Value=emitters[1]
ref:Destroy()
assert(counts.Text:find("VFX 0",1,true),"Stale VFX count after Explorer deletion")
click("EN")
assert(counts.Text:find("Folders",1,true) and counts.Text:find("VFX 0",1,true))
click("RU")
for _,effect in emitters do effect:Destroy() end
lamp:Destroy()
assert(sent.terrain_obj)
click("☑  Terrain · OBJ")
assert(not button("Радиус · 192"))
local floorId=sent.environment.nodes[1].id
assert(not lastUpdate and floor:GetAttribute("RRB_VisualId")==floorId)
local oldOrigin=scene:GetAttribute("RRB_VirtualOrigin")
floor.CFrame=Host.CFrame.new(409,5,2)
click("Дополнить или обновить в Blender")
assert(lastUpdate=="1" and sent.environment.nodes[1].id==floorId and scene:GetAttribute("RRB_VirtualOrigin")==oldOrigin)
floor.CFrame=Host.CFrame.new(400,5,2)
assert(sent.scene_version==3 and sent.events[3].name=="Искры" and sent.frame_start==17 and sent.frame_end==97)
click("EN")
assert(button("Actor") and button("Moving prop") and button("Environment") and button("Exact OBJ") and button("Add to or update in Blender"))
assert(not button("Персонаж"))
click("RU")
assert(button("Персонаж") and button("Предмет") and button("Окружение") and button("Освещение") and button("Звуки") and not button("Environment"))
click("Точный OBJ")
assert(dialog=="RobloxRigBridgeSceneExact.obj" and selected[1].Name=="RRB_OBJ_Preview")
assert(not button("Забрать анимацию"))
click("Завершить OBJ")
assert(selected[1]==floor)
do
	local terrain=instance("Terrain","Terrain",world.workspace)
	local grass={Name="Grass"}
	local read,probes,destroyed=0,0,0
	world.Vector3.one=Host.Vector3.new(1,1,1)
	world.Region3={new=function(lo,hi) return {lo=lo,hi=hi} end}
	world.Content={fromObject=function(o) return o end}
	world.Enum.RaycastFilterType.Include="INCLUDE"
	function terrain:ReadVoxelChannels(region,res,channels)
		read+=1
		assert(region.lo.X==364 and region.hi.X==436 and region.lo.Y== -32 and res==4)
		assert(#channels==3 and channels[3]=="LiquidOccupancy")
		local d,m,w={},{},{}
		for x=1,18 do
			d[x],m[x],w[x]={},{},{}
			for y=1,18 do
				d[x][y],m[x][y],w[x][y]=table.create(18,if y<=8 then 1 else 0),table.create(18,grass),table.create(18,0)
			end
		end
		return {SolidMaterial=m,SolidOccupancy=d,LiquidOccupancy=w}
	end
	function terrain:GetMaterialColor(mat) assert(mat==grass) return world.Color3.fromRGB(100,150,100) end
	local cast=world.workspace.Raycast
	function world.workspace:Raycast(start,dir,p)
		assert(p.IgnoreWater and p.FilterDescendantsInstances[1]==terrain and p.FilterType=="INCLUDE")
		assert(start.Y==2.5 and dir.Y== -5)
		probes+=1
		return {Instance=terrain,Position=Host.Vector3.new(start.X,.25,start.Z),Normal=Host.Vector3.new(0,1,0),Material=grass}
	end
	function world.services.AssetService:CreateEditableMesh()
		return {n=0,f=0,AddVertex=function(self,p) self.n+=1 assert(p.Y==0) return self.n end,
			AddTriangle=function(self,a,b,c) assert(a~=b and b~=c and a~=c) self.f+=1 end,
			Destroy=function() destroyed+=1 end}
	end
	local abort=false
	function world.services.AssetService:CreateMeshPartAsync(mesh,options)
		assert(mesh.f==512 and mesh.n==289 and options.CollisionFidelity=="Box")
		if abort then click("Отменить сборку Terrain") end
		return instance("MeshPart")
	end
	selection:Set({terrain})
	click("+  Добавить выделенное")
	click("Радиус · 192")
	click("Радиус · 256")
	assert(button("Радиус · 32"))
	click("Точный OBJ")
	assert(read==1 and probes==289 and #selected[1]:GetChildren()==2 and destroyed==0)
	local patch=selected[1]:FindFirstChildWhichIsA("MeshPart")
	assert(patch.Name:match("^RRBT") and patch.CFrame.Position.Y==.25-oldOrigin.Position.Y)
	click("Завершить OBJ")
	assert(destroyed==1 and selected[1]==terrain)
	abort,dialog=true,nil
	click("Точный OBJ")
	assert(not dialog and destroyed==2 and selected[1]==terrain and not button("Завершить OBJ"))
	click("☑  Terrain · OBJ")
	world.workspace.Raycast=cast
	terrain:Destroy()
end
local wall=part(world.workspace,"Wall",406)
wall:SetAttribute("RRB_VisualId",floorId)
selection:Set({wall})
click("+  Добавить выделенное")
click("Точный OBJ")
assert(#selected[1]:GetChildren()==2 and #sent.environment.nodes==2)
assert(wall:GetAttribute("RRB_VisualId")~=floorId and floor:GetAttribute("RRB_VisualId")==floorId)
click("Завершить OBJ")
click("Риг / камера")
local rig=instance("Model","Puppet",world.workspace)
local a,b=part(rig,"HumanoidRootPart",20),part(rig,"Torso",24)
rig.PrimaryPart=a
local joint=instance("Motor6D","Joint",a)
joint.Part0,joint.Part1,joint.C0,joint.C1=a,b,a.CFrame:ToObjectSpace(b.CFrame),Host.CFrame.identity
local sequence=instance("KeyframeSequence","Wave",instance("Folder","AnimSaves",rig))
sequence.GetKeyframes=function() return {{Time=0},{Time=1}} end
sequence.Changed,sequence.AncestryChanged,sequence.DescendantRemoving=signal(),signal(),signal()
selection:Set({rig})
control("Audience").Activated:Fire()
control("AudienceOne").Activated:Fire()
control("AudienceIds").Text="101"
click("Сохранить для игры")
assert(sequence:GetAttribute("RRB_Audience")=="101" and not sequence:GetAttribute("RRB_Camera"))
click("Отправить риг в Blender  →")
assert(sent.kind=="rig")
a.CFrame,b.CFrame=Host.CFrame.new(320,5,2),Host.CFrame.new(324,5,2)
local obj=button("Точный OBJ")
assert(obj and obj.Active and obj.Interactable and obj.Name=="RigExactOBJ")
local oldUndo=world.services.ChangeHistoryService.TryBeginRecording
world.services.ChangeHistoryService.TryBeginRecording=function() error("Already assigned IDs") end
click("Точный OBJ")
assert(dialog=="RobloxRigBridgeExact.obj" and #selected[1]:GetChildren()==2)
for _,item in selected[1]:GetChildren() do assert(item.CFrame.Position.X<30,"Lost the sent rest position") end
click("Завершить OBJ")
selection:Set({})
click("EN")
dialog=nil
click("Exact OBJ")
assert(dialog=="RobloxRigBridgeExact.obj" and #selected[1]:GetChildren()==2)
click("Finish OBJ")
assert(#selected==0)
selection:Set({floor})
dialog=nil
click("Exact OBJ")
assert(not dialog and selected[1]==floor,"Explicit selection must not export a stale rig")
assert(string.find(summary.Text, "The selected object is outside a Model", 1, true), summary.Text)
world.services.ChangeHistoryService.TryBeginRecording=oldUndo
selection:Set({rig})
shortcuts.RRB_ExactOBJ.Click:Fire()
assert(dialog=="RobloxRigBridgeExact.obj" and selected[1].Name=="RRB_OBJ_Preview")
widget.Enabled=false; enabled:Fire()
assert(selected[1]==rig and not world.workspace:FindFirstChild("RRB_OBJ_Preview"))
shortcuts.RRB_ExactOBJ.Click:Fire()
world.plugin.Unloading:Fire()
assert(selected[1]==rig and not world.workspace:FindFirstChild("RRB_OBJ_Preview"))
for _,event in {scene.VFX.ChildAdded,scene.VFX.ChildRemoved,ref.Changed} do
	for _,listener in event.listeners do assert(not listener.connected,"Folder listener leaked on unload") end
end

-- F5 can expose the Roblox button even after the CoreGui toggles are off.
-- Exercise the plugin's optional, Studio-only top bar handling independently.
world.services.RunService.running,world.services.RunService.client=true,true
local localPlayer=instance("Player","Editor")
local changePlayer=signal()
world.services.Players={LocalPlayer=localPlayer,GetPropertyChangedSignal=function() return changePlayer end}
local core=instance("CoreGui")
world.services.CoreGui=core
local function makeBar(parent)
	local item=instance("ScreenGui","TopBarApp")
	local changed=signal()
	item.Enabled=true
	item.GetPropertyChangedSignal=function(_,key) assert(key=="Enabled");return changed end
	item.Parent=parent
	return item,changed
end
local group=instance("Folder","TopBarApp",core)
local bar,rebuilt=makeBar(group)
local direct=makeBar(core)
local otherGui=instance("ScreenGui","RobloxGui",core)
otherGui.Enabled=true
world.plugin.Unloading=signal()
world.require(root)
localPlayer:SetAttribute("RRB_StudioCleanView",true)
assert(not bar.Enabled,"TopBarApp folder shadowed the nested ScreenGui")
assert(not direct.Enabled and otherGui.Enabled,"F5 must only hide the top bar")
bar.Enabled=true
rebuilt:Fire()
assert(not bar.Enabled,"Top bar came back during clean playback")
localPlayer:SetAttribute("RRB_StudioCleanView",nil)
assert(bar.Enabled and direct.Enabled and otherGui.Enabled)
for _,listener in rebuilt.listeners do assert(not listener.connected,"F1 left the top bar watcher running") end
local protected=makeBar(group)
protected.failProperty="Enabled"
local queried=false
function core:QueryDescendants(selector)
	queried=selector=="ScreenGui"
	return {protected,bar,direct,otherGui}
end
bar.Enabled=false
localPlayer:SetAttribute("RRB_StudioCleanView",true)
assert(queried and protected.Enabled and not direct.Enabled and otherGui.Enabled,"An inaccessible layer blocked other UI handling")
local lateBar=makeBar(group)
assert(not lateBar.Enabled)
world.plugin.Unloading:Fire()
assert(not bar.Enabled and lateBar.Enabled and direct.Enabled,"Unload must restore only top bars hidden by the plugin")
for _,listener in core.DescendantAdded.listeners do assert(not listener.connected,"CoreGui watcher leaked on unload") end
print("RRB_STUDIO_PANEL_OK: localized tabs, new scene, scenery edits, moved rig, OBJ cleanup on close/unload, F5 top bar restore")
