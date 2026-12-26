-- Use an actual Blender export with nonzero start, a trimmed strip, camera
-- cue and a server marker. The fake sound can become ready mid-clip.
local modules=require("../../artifacts/studio_modules")
local Validation=require("../../roblox_plugin/CinematicValidation")
local data=Validation.Normalize(require("../../artifacts/cinematic_sounds_roundtrip"))
assert(data.events[1].channel=="SERVER" and #data.sounds==3)
assert(data.sounds[1].offset==.2 and data.sounds[2].channel=="CAMERA")
local env=setmetatable({},{__index=getfenv()})
local created={}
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
env.game={GetService=function(_,name) assert(name=="SoundService");return {} end}
local timeline=modules.CinematicTimeline(env)
local preview=modules.CinematicPreview(env)({
	timeline=timeline,validation=Validation,connect=function() return {Disconnect=function() end} end,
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
local mixed=timeline.Sounds(data)
mixed.Update(.69,1,true,true)
local shared,private=live("Step"),live("Punch")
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
print("RRB_SOUNDS_PREVIEW_OK: load delay, offsets, speed, pause, seek, loop, stop and invalid payloads")
