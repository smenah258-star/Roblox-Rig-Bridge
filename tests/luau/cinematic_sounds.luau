-- Use an actual Blender export with nonzero start, a trimmed strip, camera
-- cue and a server marker. The fake sound can become ready mid-clip.
local modules=require("../../artifacts/studio_modules")
local Validation=require("../../roblox_plugin/CinematicValidation")
local data=Validation.Normalize(require("../../artifacts/cinematic_sounds_roundtrip"))
assert(data.events[1].channel=="SERVER" and #data.sounds==3)
assert(data.sounds[1].offset==.2 and data.sounds[2].channel=="CAMERA")
local env=setmetatable({},{__index=getfenv()})
local created={}
local widget, soundService = {ClassName="DockWidgetPluginGui"}, {ClassName="SoundService"}
local function create(kind)
	assert(kind=="Sound")
	local s={TimeLength=5,IsLoaded=false,plays=0}
	function s:Play() self.Playing=true; self.plays+=1 end
	function s:Stop() self.Playing=false end
	function s:Destroy() self.deleted=true; self.Parent=nil end
	table.insert(created,s)
	return s
end
env.Instance={new=create}
env.game={GetService=function(_,name) assert(name=="SoundService");return soundService end}
local timeline=modules.CinematicTimeline(env)
local preview=modules.CinematicPreview(env)({
	timeline=timeline,validation=Validation,soundParent=widget,connect=function() return {Disconnect=function() end} end,
	session=function() return {Begin=function() end,Apply=function() end,Restore=function() end} end,
})
local function clean()
	for _,sound in created do assert(sound.deleted and not sound.Playing) end
end
local function close(x,y) assert(math.abs(x-y)<1e-6) end
local function live(name)
	for _,s in created do if not s.deleted and s.Name=="RRB · "..name then return s end end
	error("Missing "..name)
end
local player=preview.New(data,nil,{},error)
player.Play()
assert(#created==2 and not created[1].Playing)
for _,sound in created do assert(sound.Parent==widget,"Edit sounds must live under the plugin widget") end
player.Tick(.55)
assert(not created[1].Playing)
local step=live("Step")
step.IsLoaded=true
player.Tick(.05)
assert(step.plays==1)
close(step.TimePosition,.6-14/30+.2)
player.SetSpeed(.5)
close(step.PlaybackSpeed,.5)
player.Pause()
clean()
player.Seek(.71)
clean()
local count=#created
player.Play()
assert(#created==count+2)
assert(created[count+1].Parent==widget and created[count+2].Parent==widget)
created[count+1].IsLoaded=true
created[count+2].IsLoaded=true
player.Tick(.02)
close(live("Punch").TimePosition,.72-20/30+.33)
player.Seek(1.7)
clean()
player.Play()
player.Stop()
clean()
player.loop=true
player.Seek(2.99)
player.Play()
player.Tick(.1)
assert(player.time<.1)
player.Destroy()
clean()
local cue={frame=704,end_frame=1400,asset_id="rbxassetid://42",name="Door",channel="VISUAL",volume=.35,offset=.25,speed=1.5,looped=true}
local cut={sounds={cue},fps=30,frame_start=0}
local missing=timeline.Sounds(cut,widget,{})
local before=#created
missing.Update(704/30,1,true,true)
assert(#created==before,"Unlinked ID was used in the editor")
local source={Parent={},IsLoaded=true,SoundId=cue.asset_id}
local watch=timeline.Sounds(cut,widget,{[cue.asset_id]=source})
watch.Update(703/30,1,true,true)
local target=live("Door")
assert(target.Parent==widget and target.SoundId==source.SoundId and not target.Playing)
target.IsLoaded=true
watch.Update(704/30+.2,1,true,true)
assert(target.Playing and target.Looped and target.PlaybackSpeed==1.5)
close(target.TimePosition,.55)
watch.Update(704/30+4,1,true,true)
close(target.TimePosition,1.25)
watch.Clear()
clean()
local mixed=timeline.Sounds(data)
mixed.Update(.69,1,true,true)
local shared,private=live("Step"),live("Punch")
assert(shared.Parent==soundService and private.Parent==soundService,"Game audio must stay in SoundService")
shared.IsLoaded,private.IsLoaded=true,true
mixed.Update(.7,1,true,true)
mixed.Update(.75,1,true,false)
assert(private.deleted and shared.Playing and shared.plays==1)
mixed.Update(.79,1,true,true)
assert(live("Punch")~=private and live("Step")==shared and shared.plays==1)
mixed.Clear()
clean()
for _,patch in {{asset_id="file:///x"}, {asset_id="123"}, {offset=-1}, {volume=11},
		{channel="SERVER"}, {frame=1000}, {end_frame=0}, {path="private"}} do
	local invalid=Validation.Normalize(data)
	for k,v in patch do invalid.sounds[1][k]=v end
	assert(not pcall(Validation.Normalize,invalid))
end
print("RRB_SOUNDS_PREVIEW_OK: Studio widget vs game SoundService, load delay, offsets, speed, pause, seek, loop, stop and invalid payloads")
