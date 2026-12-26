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
local injected, lastUrl
function http:RequestAsync(options)
	lastUrl=options.Url
	if injected then error(injected) end
	return {Success=true,Body="response"}
end
function http:JSONEncode(payload) sent=payload; return "body" end
function http:JSONDecode(body)
	return {protocol_version=1,capabilities={"cinematic_scene_v2","cinematic_retarget","cinematic_named_scenes","geometry_ref","timeline_events_v1"}}
end
world.PluginManager = function()
	return {ExportSelection=function(_,path) dialog=path end}
end
world.task = {defer=function(f) f() end}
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
click("События таймлайна  ·  4  ▾")
assert(button("17 · 0.000 с · Сервер · Grab"))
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
click("Окружение"); click("+  Добавить выделенное")
click("Отправить сцену в Blender  →")
assert(sent and sent.kind=="cinematic_scene" and #sent.environment.nodes==1)
assert(sent.scene_version==3 and sent.events[3].name=="Искры" and sent.frame_start==17 and sent.frame_end==97)
click("EN")
assert(button("Actor") and button("Moving prop") and button("Environment") and button("Exact OBJ"))
assert(not button("Персонаж"))
click("RU")
assert(button("Персонаж") and button("Предмет") and button("Окружение") and not button("Environment"))
click("Точный OBJ")
assert(dialog=="RobloxRigBridgeSceneExact.obj" and selected[1].Name=="RRB_OBJ_Preview")
assert(not button("Забрать анимацию"))
click("Завершить OBJ")
assert(selected[1]==floor)
local wall=part(world.workspace,"Wall",406)
selection:Set({wall})
click("+  Добавить выделенное")
click("Точный OBJ")
assert(#selected[1]:GetChildren()==2 and #sent.environment.nodes==2)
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
print("RRB_STUDIO_PANEL_OK: localized tabs, new scene, scenery edits, moved rig, OBJ cleanup on close/unload")
