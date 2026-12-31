-- Execute the production exporter with direct Explorer children and references.
local factory = require("../../artifacts/cinematic_scene_factory")
local checks, instances, serial = 0, {}, 0
local failProperty = nil
local function check(ok, message) assert(ok, message); checks += 1 end
local function cf(x, y, z, angle)
	local c, s = math.cos(angle or 0), math.sin(angle or 0)
	local result = {x,y,z,c,0,s,0,1,0,-s,0,c}
	function result:GetComponents() return table.unpack(self,1,12) end
	function result:ToAxisAngle() return {},0 end -- import checks the identity frame only
	function result:ToObjectSpace(b)
		local out = cf(0,0,0)
		for i=1,3 do
			out[i] = 0
			for k=1,3 do out[i] += self[3+(k-1)*3+i] * (b[k]-self[k]) end
			for j=1,3 do
				local sum=0
				for k=1,3 do sum += self[3+(k-1)*3+i]*b[3+(k-1)*3+j] end
				out[3+(i-1)*3+j]=sum
			end
		end
		return out
	end
	function result:Inverse() return self:ToObjectSpace(cf(0,0,0)) end
	return setmetatable(result, {
		__index=function(self,key)
			if key=="Position" then return {X=self[1],Y=self[2],Z=self[3],Magnitude=math.sqrt(self[1]^2+self[2]^2+self[3]^2)} end
			if key=="Rotation" then local out=cf(0,0,0); for i=4,12 do out[i]=self[i] end; return out end
		end,
		__add=function(self,vector)
			local out=cf(self[1]+vector.X,self[2]+vector.Y,self[3]+vector.Z)
			for i=4,12 do out[i]=self[i] end
			return out
		end,
	})
end
local function instance(class, name, parent)
	local obj = setmetatable({ClassName=class,Name=name,Parent=parent,attrs={}}, {
		__index=function(self,key)
			if key=="Source" and table.find({"ModuleScript","Script","LocalScript"},self.ClassName) then return "" end
		end,
		__newindex=function(self,key,value)
			if key=="Source" or key=="Value" then
				assert(#value<200000,"Provided string length exceeds max length (200000)")
				if failProperty==key then error("injected "..key.." failure") end
			end
			rawset(self,key,value)
		end,
	})
	function obj:IsA(kind) return kind==self.ClassName or (kind=="Light" and self.ClassName:match("Light$")~=nil) or (kind=="BasePart" and (self.ClassName=="Part" or self.ClassName=="MeshPart")) end
	function obj:GetChildren()
		local result={}
		for _, child in instances do if child.Parent==self then table.insert(result,child) end end
		return result
	end
	function obj:GetDescendants()
		local result={}
		for _, child in self:GetChildren() do
			table.insert(result,child)
			for _, descendant in child:GetDescendants() do table.insert(result,descendant) end
		end
		return result
	end
	function obj:IsDescendantOf(other)
		local cursor=self.Parent
		while cursor do if cursor==other then return true end; cursor=cursor.Parent end
		return false
	end
	function obj:FindFirstChild(name)
		for _, child in self:GetChildren() do if child.Name==name then return child end end
		return nil
	end
	function obj:FindFirstChildWhichIsA(kind, recursive)
		for _, child in (if recursive then self:GetDescendants() else self:GetChildren()) do
			if child:IsA(kind) then return child end
		end
		return nil
	end
	function obj:GetAttribute(name) return self.attrs[name] end
	function obj:Destroy()
		for _, child in self:GetChildren() do child:Destroy() end
		self.Parent, self.destroyed = nil,true
	end
	function obj:SetAttribute(name,value) self.attrs[name]=value end
	function obj:GetPivot() return self.WorldPivot end
	function obj:GetFullName() return (if self.Parent then self.Parent:GetFullName().."." else "")..self.Name end
	if obj:IsA("BasePart") then
		obj.CFrame, obj.Size, obj.Color = cf(8300,25,-4200,.7), {X=2,Y=4,Z=1}, {R=.5,G=.4,B=.3}
		obj.Material, obj.Transparency, obj.Reflectance = {Name="Wood"},0,0
		obj.Anchored, obj.CanCollide = true,false
	end
	table.insert(instances,obj)
	return obj
end
local workspace = instance("Workspace","Workspace")
local scene = instance("Model","CinematicScene",workspace)
scene.attrs = {RRB_CinematicScene=true,RRB_SceneVersion=2,RRB_SceneId="testProp-scene",FPS=30,FrameStart=0,FrameEnd=60,EnvironmentMode="INCLUDE_DESCENDANTS"}
scene.WorldPivot=cf(0,0,0)
local actors=instance("Folder","Actors",scene)
local props=instance("Folder","AnimatedProps",scene)
local environment=instance("Folder","Environment",scene)
local testProp=instance("Model","TestProp",props)
testProp.WorldPivot=cf(8300,25,-4200,.7)
local leaf=instance("MeshPart","TestPropLeaf",testProp)
local handle=instance("Part","Handle",testProp)
handle.CFrame=cf(8301,26,-4200,1.2)
local mount=instance("Motor6D","OptionalMount",testProp)
mount.Part0=handle
instance("Script","NeverExport",testProp)
local selected={scene}
local http={UrlEncode=function(_,value) return value end,GenerateGUID=function() serial+=1; return "id"..serial end}
local failSelection = false
local services={HttpService=http,RunService={IsEdit=function() return true end,IsRunning=function() return false end},Selection={Get=function() return selected end,Set=function(_,value)
	assert(not failSelection,"injected selection failure"); selected=value
end},ReplicatedStorage=instance("Folder","ReplicatedStorage"),
	ServerScriptService=instance("ServerScriptService","ServerScriptService"),
	StarterPlayer=instance("StarterPlayer","StarterPlayer")}
instance("StarterPlayerScripts","StarterPlayerScripts",services.StarterPlayer)
local instanceApi={new=function(class) return instance(class,class) end}
local storage=require("../../artifacts/cinematic_storage_factory")(instanceApi)
local game={GetService=function(_,name) return services[name] end}
local legacy=require("../../artifacts/previous_timeline")
local hashes={["return {}"]=string.rep("1",64)}
if legacy.source~="" then hashes[legacy.source]=legacy.hash end
services.EncodingService={ComputeStringHash=function(_,source,algorithm)
	assert(algorithm=="Sha256")
	return hashes[source] or string.rep("e",64)
end}
local install=require("../../artifacts/cinematic_install_factory")(game,instanceApi,{HashAlgorithm={Sha256="Sha256"}})
local dependencies={
	locale={t=function(ru,en) return ru end, get=function() return "ru" end},
	beginRecording=function() end,finishRecording=function() end,
	newVisualBatch=function() return {textures={},read=function(part,data) data.size={part.Size.X,part.Size.Y,part.Size.Z} end} end,
}
local host=require("./cinematic_host")
local sequence={new=function(keys) return {Keypoints=keys} end}
local point={new=function(time,value,envelope) return {Time=time,Value=value,Envelope=envelope} end}
local api=factory({task={spawn=function(fn) fn() end},workspace=workspace,Instance=instanceApi,Storage=storage,Install=install,
	Vector2={new=function(x,y) return {X=x,Y=y} end}, NumberRange={new=function(a,b) return {Min=a,Max=b} end},
	Color3={new=function(r,g,b) return {R=r,G=g,B=b} end}, ColorSequence=sequence,NumberSequence=sequence,
	ColorSequenceKeypoint=point,NumberSequenceKeypoint=point,
	Vector3=host.Vector3, Enum={NormalId={Top="Top",Bottom="Bottom",Right="Right",Left="Left",Front="Front",Back="Back"}},
	require=function(module) return assert(module.Module,"Missing test SceneData") end,
	CFrame={identity=cf(0,0,0),Angles=host.CFrame.Angles,new=function(...) local result=cf(0,0,0); local values={...}; for i=1,12 do result[i]=values[i] or result[i] end; return result end},
	game=game})(dependencies)
local payload=api.Serialize()
check(#payload.studio_rotation==9,"Studio orientation must not include position")
for i=1,9 do check(payload.studio_rotation[i]==testProp.WorldPivot[i+3],"Lost Studio axes") end
check(#payload.actors==0 and #payload.animated_props==1 and #payload.environment.nodes==0,"Prop-only scene omitted direct child")
local prop=payload.animated_props[1]
check(#prop.nodes==3,"Visual hierarchy or Script filtering changed")
for i,value in cf(0,0,0) do if type(i)=="number" then check(math.abs(prop.local_transform[i]-value)<1e-8,"Prop pivot not localized") end end
local expected=testProp.WorldPivot:ToObjectSpace(handle.CFrame)
for _, node in prop.nodes do
	if node.name=="Handle" then for i=1,12 do check(math.abs(node.local_transform[i]-expected[i])<1e-8,"Position/rotation not localized") end end
end
check(leaf.Anchored and not leaf.CanCollide and leaf.Parent==testProp,"Export modified source physics or hierarchy")
check(prop.id==api.Serialize().animated_props[1].id,"Direct child ID is unstable")

-- Only an explicit recovery command may move a physical scene.
do
	local saved=scene.WorldPivot
	scene.attrs.RRB_LastResult="test"
	function scene:PivotTo(frame) self.WorldPivot=frame; testProp.WorldPivot=frame end
	local moved=cf(-550,84,240,1.2)
	scene:PivotTo(moved)
	check(api.Info().displaced and not pcall(api.Serialize),"Displaced sources silently replaced the anchor")
	testProp.WorldPivot=saved
	check(not pcall(api.ConfirmLocation,scene,true) and scene.WorldPivot==moved,"Restored a separately moved source")
	testProp.WorldPivot=moved
	api.ConfirmLocation(scene,true)
	check(scene.WorldPivot==saved and testProp.WorldPivot==saved and not api.Info().displaced,"Explicit recovery failed")
	scene:PivotTo(moved)
	api.ConfirmLocation(scene,false)
	check(scene.attrs.RRB_VirtualOrigin==moved and not api.Info().displaced,"Explicit relocation was lost")
	scene:PivotTo(saved)
	scene.attrs.RRB_VirtualOrigin,scene.attrs.RRB_LastResult=saved,nil
end

-- Direct environment inside CinematicScene must not be blocked by its ancestor.
local floor=instance("Part","Floor",environment)
local result=api.Serialize()
check(#result.environment.nodes==1 and result.environment.nodes[1].name=="Floor","Direct environment excluded")
do
	local function lamp(kind,parent,face)
		local item=instance(kind,"Lamp",parent)
		item.Face,item.Range,item.Angle=face,22,45
		item.Brightness,item.Color=4,{R=.3,G=.4,B=.5}
		item.Enabled,item.Shadows=false,true
		return item
	end
	local original=floor.CFrame
	floor.CFrame=host.CFrame.new(8300,25,-4200)*host.CFrame.Angles(0,.7,0)
	local wall=lamp("SurfaceLight",floor,"Right")
	local mountPoint=instance("Attachment","LightOrigin",handle)
	mountPoint.WorldCFrame=floor.CFrame*host.CFrame.new(2,3,4)
	local beam=lamp("SpotLight",mountPoint,"Top")
	local bulb=lamp("PointLight",handle)
	local result=api.Serialize()
	check(#result.lights==3,"Lights must follow environment and props exactly once")
	local byType={}
	for _,light in result.lights do byType[light.kind]=light end
	local surface=byType.SurfaceLight
	check(surface.source_path==floor:GetFullName() and byType.SpotLight.source_path==mountPoint:GetFullName(),
		"The light picker needs the actual part or attachment path")
	check(not surface.target_id and surface.width==1 and surface.height==4 and not surface.enabled and surface.shadows,
		"Surface face dimensions or flags lost")
	check(math.abs(surface.local_transform[1]-1)<1e-6 and math.abs(surface.local_transform[6]+1)<1e-6,
		"Right face was not exported as local -Z emission")
	check(byType.PointLight.target_id==prop.id and byType.SpotLight.target_id==prop.id)
	check(byType.SpotLight.mount=="Attachment" and byType.PointLight.mount=="Part")
	check(math.abs(byType.SpotLight.local_transform[1]-2)<1e-6 and math.abs(byType.SpotLight.local_transform[9]+1)<1e-6,
		"An Attachment must not acquire a part face offset")
	bulb:SetAttribute("RRB_LightId",beam:GetAttribute("RRB_LightId"))
	result=api.Serialize()
	check(bulb:GetAttribute("RRB_LightId")~=beam:GetAttribute("RRB_LightId"),"Duplicated light IDs")
	check(wall:GetAttribute("RRB_LightId")==surface.id,"Light identity changed across exports")
	local extras=instance("Part","Separate lamp",workspace)
	local extra=lamp("PointLight",extras)
	local other=lamp("SpotLight",extras,"Front")
	local lighting=instance("Lighting","Lighting",workspace)
	lighting.ClockTime,lighting.GlobalShadows=17,false
	local air=instance("Atmosphere","Under any name",lighting)
	air.Color,air.Haze={R=.2,G=.1,B=.6},1.2
	local ignored=instance("Sky","First",lighting)
	local ignored2=instance("Sky","Second",lighting)
	local effects=instance("Folder","Songs",workspace)
	local sound=instance("Sound","Door",effects)
	sound.SoundId,sound.Volume,sound.Looped,sound.PlaybackSpeed="rbxassetid://314",.4,true,1.25
	selected={lighting,extra,bulb}
	api.AddSelection("Lights")
	check(api.Info().lamps==2 and api.Info().globals==2 and api.Info().effects==0,
		"Manually added lamps and world tracks should be counted separately before export")
	selected={effects,sound}
	api.AddSelection("Sounds")
	local bundle=api.Serialize()
	check(#bundle.lights==4 and #bundle.atmosphere==2 and #bundle.sounds==1,"Standalone and nested sources must not duplicate")
	check(bundle.sounds[1].asset_id==sound.SoundId and bundle.sounds[1].volume==.4 and bundle.sounds[1].speed==1.25 and bundle.sounds[1].looped,"Sound transfer")
	check(bundle.atmosphere[1].values.ClockTime==17 and bundle.atmosphere[2].values.Haze==1.2,"Named atmosphere")
	check(ignored.Parent==lighting and ignored2.Parent==lighting and not other:GetAttribute("RRB_LightId"),"Unrelated lighting modified")
	check(testProp.Parent==props and #bundle.animated_props==1 and #bundle.environment.nodes==1,"Media changed geometry roles")
	check(api.Serialize().atmosphere[2].id==bundle.atmosphere[2].id,"Lost atmosphere id")
	local dust=instance("ParticleEmitter","Dust",mountPoint)
	dust.Enabled,dust.Rate=false,27
	dust:SetAttribute("EmitCount",32)
	dust:SetAttribute("EmitDelay",.1)
	dust.Lifetime,dust.Speed={Min=.2,Max=1},{Min=2,Max=7}
	dust.Color={Keypoints={{Time=0,Value={R=1,G=.5,B=0}},{Time=1,Value={R=1,G=0,B=0}}}}
	dust.Size={Keypoints={{Time=0,Value=.7,Envelope=.25},{Time=1,Value=1}}}
	dust.SpreadAngle={X=160,Y=180}
	dust.Rotation,dust.RotSpeed={Min=-30,Max=30},{Min=45,Max=90}
	dust.FlipbookLayout,dust.FlipbookMode={Name="Grid4x4"},{Name="PingPong"}
	dust.FlipbookFramerate,dust.FlipbookStartRandom={Min=12,Max=16},true
	dust.Orientation={Name="VelocityParallel"}
	local endpoint=instance("Attachment","End",floor)
	endpoint.WorldCFrame=floor.CFrame
	local ray=instance("Beam","Ray",testProp)
	ray:SetAttribute("EmitDuration",.2)
	ray.CurveSize0,ray.CurveSize1=1,2
	ray.TextureMode,ray.TextureSpeed,ray.TextureLength={Name="Wrap"},-2,3
	ray.Enabled,ray.Width0,ray.Width1=true,1.2,.4
	ray.Attachment0,ray.Attachment1=mountPoint,endpoint
	local trail=instance("Trail","Streak",floor)
	trail.Enabled,trail.Lifetime=true,.35
	trail.Attachment0,trail.Attachment1=endpoint,mountPoint
	local extraFX=instance("ParticleEmitter","Dust",extras)
	extraFX.Enabled,extraFX.Rate=true,12
	local auto=api.Serialize()
	check(#auto.effects==3,"Automatic VFX under prop, Attachment and Environment")
	local requests={}
	local textured=api.Serialize(nil,requests)
	check(#requests==3 and #textured.effects==3)
	for _,entry in auto.effects do check(not entry.preview.flipbook and not entry.preview.spin,"Older receivers") end
	for _,request in requests do
		local hint=request.preview
		if request.source==dust then
			check(hint.flipbook.columns==4 and hint.flipbook.rows==4 and hint.flipbook.mode=="PingPong")
			check(hint.flipbook.fps[2]==16 and hint.flipbook.random_start and hint.orientation=="VelocityParallel")
			check(hint.rotation[1]==-30 and hint.spin[2]==90)
		elseif request.source==ray then
			check(hint.texture_mode=="Wrap" and hint.texture_speed==-2 and hint.texture_length==3)
		end
	end
	dust.FlipbookLayout,dust.FlipbookSizeX,dust.FlipbookSizeY={Name="Custom"},3,2
	requests={}
	api.Serialize(nil,requests)
	for _,request in requests do
		if request.source==dust then check(request.preview.flipbook.columns==3 and request.preview.flipbook.rows==2) end
	end
	extraFX:SetAttribute("RRB_VFXId",dust:GetAttribute("RRB_VFXId"))
	selected={mountPoint,extras,extraFX}
	api.AddSelection("VFX")
	local manual=api.Serialize()
	check(#manual.effects==4 and #manual.environment.nodes==1 and #manual.animated_props==1)
	check(api.Info().effects==2,"Folder totals include nested effects or duplicate selection")
	local index={}
	for _,effect in manual.effects do
		check(effect.id and not index[effect.id],"VFX duplicated")
		index[effect.id]=effect
	end
	local smoke=index[dust:GetAttribute("RRB_VFXId")]
	check(smoke.rate==27 and smoke.emit_count==32 and not smoke.enabled and smoke.target_id==prop.id)
	check(smoke.preview.life[1]==.2 and smoke.preview.speed[2]==7 and smoke.preview.spread[1]==160)
	check(smoke.preview.color[1][3]==.5 and smoke.preview.size[1][3]==.25)
	local arc=index[ray:GetAttribute("RRB_VFXId")]
	check(arc.group.id==smoke.group.id and smoke.group.count==32 and smoke.group.delay==math.round(.1*manual.fps))
	check(arc.group.duration==math.round(.2*manual.fps) and arc.preview.curve[2]==2)
	check(arc.preview.endpoint.local_transform[1]==index[trail:GetAttribute("RRB_VFXId")].local_transform[1])
	check(index[trail:GetAttribute("RRB_VFXId")].preview.endpoint.target_id==prop.id)
	check(index[extraFX:GetAttribute("RRB_VFXId")].group.id~=smoke.group.id)
	check(index[ray:GetAttribute("RRB_VFXId")].width1==.4)
	check(index[trail:GetAttribute("RRB_VFXId")].lifetime==.35)
	for _,effect in api.Serialize().effects do check(index[effect.id].group.id==effect.group.id,"Unstable effect or group ID") end
	local impact=instance("Folder","Impact",workspace)
	for _,name in {"Flash","Smoke"} do
		local source=instance("Part",name,impact)
		local child=instance("ParticleEmitter",name,source)
		child.Enabled,child.Rate=false,0
	end
	selected={impact}
	api.AddSelection("VFX")
	local grouped=api.Serialize()
	check(#grouped.effects==6 and grouped.effects[5].group.name=="Impact"
		and grouped.effects[5].group.id==grouped.effects[6].group.id,"Folder must fire as one across parts")
	local duplicate=instance("Folder","Impact 2",workspace)
	duplicate:SetAttribute("RRB_VFXGroupId",impact:GetAttribute("RRB_VFXGroupId"))
	local second=instance("ParticleEmitter","Flash",instance("Part","Host",duplicate))
	second.Enabled,second.Rate=false,0
	selected={duplicate}
	api.AddSelection("VFX")
	check(api.Serialize().effects[7].group.id~=grouped.effects[5].group.id,"Copied folders need separate cues")
	duplicate:Destroy()
	impact:Destroy()
	scene:FindFirstChild("VFX"):Destroy()
	dust:Destroy(); trail:Destroy(); ray:Destroy(); endpoint:Destroy()
	selected={handle,extras}
	check(not pcall(api.AddImpact) and not scene:FindFirstChild("VFX"))
	selected={handle}
	api.AddImpact()
	local blast=selected[1]
	check(blast:IsA("Attachment") and blast.Parent==handle and #blast:GetChildren()==4)
	blast.WorldCFrame=handle.CFrame
	local shot=api.Serialize()
	check(#shot.effects==4 and shot.effects[1].group.name=="Взрыв")
	for _,item in shot.effects do
		check(not item.enabled and item.rate==0 and item.group.id==shot.effects[1].group.id)
		check(item.target_id==prop.id and item.preview.locked==false and item.preview.inherit==0)
		check(item.group.delay==(if item.name=="Smoke" then 2 else 0))
		check(#item.preview.color>=2 and #item.preview.size>=2 and #item.preview.alpha>=2)
	end
	check(blast:FindFirstChild("Sparks"):GetAttribute("EmitCount")==210)
	scene:FindFirstChild("VFX"):Destroy()
	blast:Destroy()
	selected={mountPoint}
	api.AddImpact()
	check(selected[1]==mountPoint and #api.Serialize().effects==4 and beam.Parent==mountPoint)
	api.AddImpact()
	local twice=api.Serialize()
	check(#twice.effects==8 and twice.effects[5].group.name=="Взрыв 2"
		and twice.effects[5].group.id~=twice.effects[1].group.id)
	scene:FindFirstChild("VFX"):Destroy()
	for _,obj in mountPoint:GetChildren() do if obj:IsA("ParticleEmitter") then obj:Destroy() end end
	local calls,updates,clears,warnings=0,0,0,0
	sound.IsLoaded=true
	dependencies.log=function(level) if level=="WARNING" then warnings+=1 end end
	dependencies.endpoint="http://127.0.0.1:32191"
	dependencies.request=function(options)
		calls+=1
		check(options.Url:find("scene_id=testProp-scene&session=",1,true) and options.Method=="GET","Missing scene filter")
		local foreign=table.clone(bundle.sounds[1])
		foreign.asset_id="rbxassetid://999"
		return {playing=true,session="session",time=.25,clip={fps=30,frame_start=0,sounds={foreign,bundle.sounds[1]}}}
	end
	dependencies.previewSounds=function(clip,sources)
		check(#clip.sounds==1 and sources[clip.sounds[1].asset_id]==sound,"Accepted an external sound")
		return {Update=function(t) if t>=.25 then updates+=1 end end,Clear=function() clears+=1 end}
	end
	api.AuditionStep(true)
	api.AuditionStep(true)
	api.AuditionStep(false)
	check(calls==1 and updates==1 and clears==1 and warnings==1,"Blender transport did not start/filter/stop correctly")
	dependencies.request,dependencies.previewSounds,dependencies.log=nil,nil,nil
	for _,name in {"Lights","Sounds"} do scene:FindFirstChild(name):Destroy() end
	selected={scene}
	wall.Parent,bulb.Parent,mountPoint.Parent=nil,nil,nil
	floor.CFrame=original
end
local link=instance("ObjectValue","TestPropLink",props); link.Value=testProp
result=api.Serialize()
check(#result.animated_props==1,"Reference plus direct child exported twice")
link.Parent=nil
testProp.Parent=workspace
link.Parent=props
result=api.Serialize()
check(#result.animated_props==1,"Existing external references broke")
link.Parent=nil
floor.Parent=workspace
local ok,message=pcall(api.Serialize)
check(not ok and string.find(message,"освещение или звук",1,true),"Empty scene reported success")
do
	local host=instance("Part","EffectsOnly",workspace)
	local emitter=instance("ParticleEmitter","Sparks",host)
	emitter.Enabled,emitter.Rate=false,0
	selected={emitter}
	api.AddSelection("VFX")
	local shot=api.Serialize()
	check(#shot.effects==1 and #shot.environment.nodes==0 and shot.effects[1].rate==0,"Standalone VFX")
	scene:FindFirstChild("VFX"):Destroy()
	host:Destroy()
end
do
	local sound=instance("Sound","Only",workspace)
	sound.SoundId,sound.Volume="rbxassetid://314",.7
	selected={sound}
	api.AddSelection("Sounds")
	local only=api.Serialize()
	check(#only.sounds==1 and #only.actors==0 and #only.environment.nodes==0,"Sound-only scene required geometry")
	scene:FindFirstChild("Sounds"):Destroy()
	local lighting=instance("Lighting","Lighting",workspace)
	lighting.ClockTime=13
	selected={lighting}
	api.AddSelection("Lights")
	only=api.Serialize()
	check(#only.atmosphere==1 and only.atmosphere[1].kind=="Lighting" and #only.actors==0,"Lighting-only scene required geometry")
	scene:FindFirstChild("Lights"):Destroy()
	selected={scene}
end
link.Parent=props; link.Value=nil
ok,message=pcall(api.Serialize)
check(not ok and string.find(message,"ссылка",1,true),"Deleted source reference ignored")
link.Parent=nil
leaf.Parent=props
local swordLines=instance("Motor6D","AccessoryLines",leaf)
swordLines.Part0=leaf
selected={leaf}
api.AddSelection("AnimatedProps")
selected={scene}
result=api.Serialize()
check(#result.actors==0 and #result.animated_props==1 and #result.animated_props[1].nodes==1,"A MeshPart with an incomplete joint was classified as an actor")
check(result.animated_props[1].id==leaf.attrs.RRB_ObjectId and swordLines.Parent==leaf and swordLines.Part0==leaf,
	"Prop export changed the identity or the mounted joint")
leaf.Parent=actors
ok,message=pcall(api.Serialize)
check(not ok and string.find(message,"Персонажи/TestPropLeaf (MeshPart)",1,true),"Object in the wrong category was not identified")
leaf.Parent=workspace
floor.Parent=environment
result=api.Serialize()
check(#result.actors==0 and #result.animated_props==0 and #result.environment.nodes==1,"Environment-only scene rejected")

-- Match the user's room: only loose parts, alphabetically first a tilted sign.
local billboard=instance("MeshPart","BillboardPart",environment)
billboard.CFrame=cf(8305,28,-4200)
billboard.CFrame[8],billboard.CFrame[9],billboard.CFrame[11],billboard.CFrame[12]=0,-1,1,0
scene.attrs.RRB_OriginReferenceId=nil
scene.attrs.RRB_OriginPolicy=nil -- migrate old stored arbitrary rotation once
scene.WorldPivot=billboard.CFrame
local floorWorld=floor.CFrame
result=api.Serialize()
local frame=api.VirtualOrigin(false)
for i=4,12 do check(math.abs(frame[i]-cf(0,0,0)[i])<1e-8,"Tilted decorative part rotated the whole room") end
check(floor.CFrame==floorWorld,"Origin migration changed source floor")
-- A tilted reference model must not become the horizon in Blender. The
-- original local floor and OBJ coordinates are still relative to that pivot.
do
	local ramp=instance("Model","A_Ramp",environment)
	ramp.WorldPivot=billboard.CFrame
	local marker=instance("Part","RampSurface",ramp)
	marker.CFrame=ramp.WorldPivot
	local savedOrigin,reference=scene.attrs.RRB_VirtualOrigin,scene.attrs.RRB_OriginReferenceId
	scene.attrs.RRB_OriginReferenceId=nil
	local shot=api.Serialize()
	local localFloor
	for _,node in shot.environment.nodes do if node.name=="Floor" then localFloor=node.local_transform end end
	local R=host.CFrame.new(0,0,0,table.unpack(shot.studio_rotation))
	local aligned=R*host.CFrame.new(table.unpack(localFloor))
	for i=4,12 do check(math.abs(aligned[i]-floorWorld[i])<1e-6,"Inclined model tilted the floor") end
	check(shot.studio_rotation[6]==-1 and shot.origin.cframe[9]==0,"Display rotation leaked into playback")
	scene.attrs.RRB_SentToBlender=true
	ramp.WorldPivot=cf(120,50,999)
	check(api.Serialize(true).studio_rotation[6]==-1,"Refresh guessed axes from a moving model")
	scene.attrs.RRB_SentToBlender=nil
	ramp.Parent=nil
	scene.attrs.RRB_VirtualOrigin,scene.attrs.RRB_OriginReferenceId=savedOrigin,reference
end
scene.WorldPivot=cf(100,0,200,1.3)
frame=api.VirtualOrigin(false)
for i=4,12 do check(math.abs(frame[i]-scene.WorldPivot[i])<1e-8,"Deliberate scene rotation was lost") end

-- End the isolated virtual-origin probe before exercising the saved scene.
scene.WorldPivot=scene.attrs.RRB_VirtualOrigin

-- Full production ImportAnimation with real Blender data above the Source cap.
local large=require("../../artifacts/cinematic_large_roundtrip")
local json=require("../../artifacts/cinematic_large_json")
check(#json>200000,"Large Blender regression fixture is too small")
scene.attrs.RRB_SceneId=large.scene_id
local bindings, targetModels = {}, {}
for _, actor in large.actors do
	local model=instance("Model",actor.name,if actor.role=="ANIMATED_PROP" then props else actors)
	model.attrs={RRB_RigId=actor.animation.rig_id,RRB_ObjectId=actor.id}
	local partsById,motorsByChildId={},{}
	for _, binding in actor.part_bindings do
		local part=instance("Part",binding.name,model)
		part.attrs.RRB_PartId=binding.id; partsById[binding.id]=part
	end
	for _, binding in actor.part_bindings do
		if binding.parent_id then
			local joint=instance("Motor6D","Joint",model)
			joint.Part0,joint.Part1=partsById[binding.parent_id],partsById[binding.id]
			joint.C0, joint.C1 = cf(0,0,0), cf(0,0,0)
			motorsByChildId[binding.id]=joint
		end
	end
	bindings[model]={partsById,motorsByChildId}
	targetModels[actor.id]=model
end
local moving=instance("MeshPart","MovingTestProp",props)
moving.attrs.RRB_ObjectId=large.animated_props[1].id
moving.CFrame=cf(2,7,4)
do
	local wheel=instance("Part","Wheel",moving)
	wheel.CFrame, wheel.Anchored, wheel.attrs.RRB_VisualId=cf(4,5,4),false,"vis-wheel-1"
	local still=instance("Part","Wheel",moving)
	still.CFrame, still.Anchored, still.attrs.RRB_VisualId=cf(4,5,6),true,"vis-wheel-2"
end
local unrelatedJoint=instance("Motor6D","AccessoryLines",moving)
unrelatedJoint.Part0=moving
local validation=require("../../roblox_plugin/CinematicValidation")
dependencies.normalizeCinematic,dependencies.validateCinematic=validation.Normalize,validation.Animation
dependencies.inspectRig=function() end
dependencies.bindRig=require("../../artifacts/cinematicplayback_factory")({}).BindRig
dependencies.runtimeSource,dependencies.validationSource,dependencies.timelineSource="return {}","return {}","return {}"
dependencies.playbackSources={}
for _, name in {"CinematicPlayback","CinematicService","CinematicPlacement","CinematicOrigin","CinematicSelection","CinematicServer","CinematicClient","CinematicTrigger"} do
	dependencies.playbackSources[name]="return {}"
end
http.JSONEncode=function() return json end
local failSequence=false
dependencies.createKeyframeSequence=function(model,payload,destination,skeleton)
	local sequence=instance("KeyframeSequence",payload.name,destination)
	assert(not failSequence,"injected sequence failure")
	check(skeleton.partsById[payload.root_part_id]==bindings[model][1][payload.root_part_id],"Wrong actor sequence binding")
	local keys=payload.keyframes
	check(keys[1].frame==large.frame_start and keys[#keys].frame==large.frame_end,"Skeletal track lost its endpoints")
	check(#keys==921 or (#keys==2 and keys[1].poses[1].part_id=="child"),"Moving skeletal frames were dropped")
	return sequence
end
local imported=api.ImportAnimation(large)
do
	local link=imported:FindFirstChild("Bindings"):FindFirstChild(moving.attrs.RRB_ObjectId)
	local rest=link:GetAttribute("RRB_Rest_vis_wheel_1")
	check(rest and rest[1]==2 and rest[2]==-2 and link:GetAttribute("RRB_RestPivot")==moving.CFrame,"Wrong loose part offset")
	check(not link:GetAttribute("RRB_Rest_vis_wheel_2"),"Static part unnecessarily stored")
	link:SetAttribute("RRB_Rest_vis_wheel_1",nil)
	link:SetAttribute("RRB_RestPivot",nil)
	api.SavePlayback(scene,"Player","Player")
	check(link:GetAttribute("RRB_Rest_vis_wheel_1") and link:GetAttribute("RRB_RestPivot")==moving.CFrame,"Save failed to upgrade prop")
end
check(imported.Parent.Name=="Cinematics","Import not committed")
-- A live reference may move while an already exported clip remains at
-- its authored location. Studio must agree with original-position playback.
do
	local oldPivot,oldSaved = scene.WorldPivot,scene.attrs.RRB_VirtualOrigin
	local authored=cf(50,35,-80,1.57)
	scene.attrs.RRB_VirtualOrigin=authored
	scene.WorldPivot=cf(350,-29,950,1.57)
	local originRef=scene.attrs.RRB_OriginReferenceId
	scene.attrs.RRB_OriginReferenceId="shifted"
	check(not pcall(api.ImportAnimation,large) and imported.Parent~=nil,"A misplaced scene was overwritten")
	check(not pcall(api.Preview) and api.Info().displaced,"A displaced whole model must not hide originals")
	check(not pcall(api.VirtualOrigin,true) and scene.attrs.RRB_VirtualOrigin==authored,"Export overwrote the recovery anchor")
	scene.WorldPivot=authored
	local drawn
	dependencies.createPreview=function(_,frame)
		drawn=frame
		return {Destroy=function() end}
	end
	api.Preview()
	check(drawn==authored,"Preview rediscovered a moved reference instead of using the saved frame")
	api.StopPreview()
	scene.WorldPivot,scene.attrs.RRB_VirtualOrigin,scene.attrs.RRB_OriginReferenceId=oldPivot,oldSaved,originRef
end
local configs=services.ServerScriptService:FindFirstChild("RobloxRigBridgeTriggers")
local config=configs:FindFirstChild(scene.Name)
check(config and config:GetAttribute("RRB_SceneId")==large.scene_id,"Missing trigger settings")
config.Source="return {Mode='Player'}"
local opened
dependencies.openScript=function(settings) opened=settings end
check(api.OpenTrigger()==config and opened==config and selected[1]==config,"Trigger shortcut opened the wrong script")
check(config.Source=="return {Mode='Player'}" and scene.attrs.RRB_LastResult==imported.Name,"Setup overwrote game code or animation")
check(imported:FindFirstChild("Bindings"):FindFirstChild(moving.attrs.RRB_ObjectId).Value==moving,
	"A loose joint prevented the moving prop from importing")
local saved=imported:FindFirstChild("SceneData")
check(saved and #saved.Source<2048 and saved.attrs.RRB_ChunkCount>4,"Large scene was not chunked")
local chunks={}
for _, child in saved:GetChildren() do chunks[tonumber(string.match(child.Name,"%d+"))]=child.Value end
check(table.concat(chunks)==json,"Actual Blender data changed in Studio storage")
local previousResult=scene.attrs.RRB_LastResult
local previousDuration=api.Info().duration
local bridge=services.ReplicatedStorage:FindFirstChild("RobloxRigBridge")
local previousTestId=bridge:GetAttribute("RRB_TestSceneId")
local function rejectsImport(message)
	selected={scene}
	local first=#instances+1
	local ok,problem=pcall(api.ImportAnimation,large)
	check(not ok and string.find(tostring(problem),message,1,true),"Import failure not reported: "..tostring(problem))
	for i=first,#instances do check(instances[i].destroyed,"Failed import leaked an Instance") end
	check(scene.attrs.RRB_LastResult==previousResult,"Failure replaced the last successful import")
	check(not imported.destroyed and api.Info().duration==previousDuration,"Failure corrupted previous preview data")
	check(bridge:GetAttribute("RRB_TestSceneId")==previousTestId,"Failure lost the last selected Play Test scene")
end
moving.Parent=workspace
rejectsImport("Подвижный предмет отсутствует")
moving.Parent=props
local firstActor=large.actors[1]
local firstModel=targetModels[firstActor.id]
firstModel.Name="Renamed participant"
firstModel.attrs.RRB_RigId=nil
for _, part in bindings[firstModel][1] do part.attrs.RRB_PartId=nil end
local another=targetModels[large.actors[2].id]
another.attrs.RRB_RigId="stale-rig-id"
for _, part in bindings[another][1] do part.attrs.RRB_PartId="copied-part-id" end
local wrongModel=instance("Model","Duplicate identity",firstModel.Parent)
wrongModel.attrs.RRB_ObjectId=firstActor.id
rejectsImport("Неоднозначная запись")
selected={wrongModel}
api.AddSelection("Actors")
check(wrongModel.attrs.RRB_ObjectId~=firstActor.id and firstModel.attrs.RRB_ObjectId==firstActor.id,
	"Re-adding a copy replaced the original scene ID")
wrongModel:Destroy()
local _, motor=next(bindings[firstModel][2])
local previousParent=motor.Part0
motor.Part0=motor.Part1
rejectsImport("Motor6D")
motor.Part0=previousParent
failProperty="Value"; rejectsImport("injected Value"); failProperty=nil
failSequence=true; rejectsImport("injected sequence"); failSequence=false
failSelection=true; rejectsImport("injected selection"); failSelection=false
local previousClientSource=dependencies.playbackSources.CinematicClient
dependencies.playbackSources.CinematicClient=string.rep("x",200000)
rejectsImport("модуль playback")
dependencies.playbackSources.CinematicClient=previousClientSource
-- A previous release generated a different Timeline. Don't mistake it for a user edit.
local oldTimeline=imported:FindFirstChild("CinematicTimeline")
oldTimeline:SetAttribute("RRB_SourceHash",nil)
oldTimeline.Source=legacy.source.."\n-- Custom change"
rejectsImport("CinematicTimeline")
check(oldTimeline.Parent==imported and not oldTimeline.destroyed,"Lost customized timeline")
oldTimeline.Source=if legacy.source~="" then legacy.source else dependencies.timelineSource
local note=instance("ModuleScript","Custom code",oldTimeline)
rejectsImport("CinematicTimeline")
check(not note.destroyed and note.Parent==oldTimeline,"Lost nested custom code")
note:Destroy()
selected={scene}
local repeated=api.ImportAnimation(large)
check(oldTimeline.destroyed and repeated:FindFirstChild("CinematicTimeline").Source==dependencies.timelineSource,
	"Old generated timeline was not upgraded")
local newTimeline=repeated:FindFirstChild("CinematicTimeline")
check(newTimeline:GetAttribute("RRB_SourceHash")==hashes[dependencies.timelineSource],"Missing baseline after upgrade")
local stored=repeated:FindFirstChild("SceneData")
for _,object in {newTimeline,stored,bridge:FindFirstChild("CinematicService")} do
	local clean=object.Source
	object.Source=clean.."\n-- keep my changes"
	rejectsImport(object.Name)
	check(object.Source~=clean and not object.destroyed and repeated:FindFirstChild("SceneData")==stored,
		"Custom code or last good data changed during failed update")
	object.Source=clean
end
check(#configs:GetChildren()==1 and config.Source=="return {Mode='Player'}","Reimport reset or duplicated trigger settings")
check(repeated==imported and not imported.destroyed and saved.destroyed,"Expected a stable result with fresh data")
check(scene.attrs.RRB_LastResult==repeated.Name,"Repeat import not activated")
check(repeated:FindFirstChild("Bindings"):FindFirstChild(firstActor.id).Value==firstModel,"Recovered actor lost its scene identity")
check(not firstModel.attrs.RRB_RigId and another.attrs.RRB_RigId=="stale-rig-id","Import changed registered rig IDs")
for _, part in bindings[firstModel][1] do check(not part.attrs.RRB_PartId,"Import rewrote missing part IDs") end
for _, part in bindings[another][1] do check(part.attrs.RRB_PartId=="copied-part-id","Import rewrote copied part IDs") end
-- Stable references, event-bearing data and reimport without replacing game code.
local originalPlay=repeated:FindFirstChild("Play")
-- 1.1 made a Play remote without ownership metadata. The first 1.2 import
-- retains it in a result that now has an event count. The next update must work too.
repeated:SetAttribute("RRB_EventCount",nil)
originalPlay:SetAttribute("RRB_Generated",nil)
local extension=instance("ModuleScript","GameIntegration",repeated)
extension.Source="return {Custom=true}"
config:SetAttribute("RRB_Camera","Off")
config:SetAttribute("RRB_Audience","All")
config:SetAttribute("RRB_OffsetMode","Manual")
local cue=table.clone(large)
cue.scene_version=3
cue.events={{id=1,frame=137,name="Grab",channel="SERVER"},{id=2,frame=141,name="Play",channel="VISUAL"}}
cue.sounds={{frame=136,end_frame=165,name="Step",asset_id="rbxassetid://123",channel="VISUAL",volume=1,offset=0}}
cue.effects={{id="fx",name="Smoke",kind="ParticleEmitter",
	group={id="group",name="Impact",include=true,count=21,duration=3,delay=1,frames={136}},
	keyframes={{frame=cue.frame_start,time=0,enabled=false,rate=15}},bursts={{frame=137,count=21,grouped=true}}}}
local encoded
http.JSONEncode=function(_,document)
	encoded=document
	return '{"scene_version":3,"events":[{"id":1,"name":"Grab","channel":"SERVER","frame":'..document.events[1].frame..
		'},{"id":2,"name":"Play","channel":"VISUAL","frame":'..document.events[2].frame..'}]}'
end
local stable=api.ImportAnimation(cue)
check(stable==repeated and stable:FindFirstChild("Play")==originalPlay,"Result or remote was replaced")
check(stable:GetAttribute("RRB_EventCount")==2 and encoded.events[1].frame==137,"Lost event before storage")
local blast=instance("Model","ImpactFX",workspace)
local playCue=instance("BindableEvent","Play",blast)
do
	local events=api.EventList()
	local previous=selected
	selected={blast}
	dependencies.log=function() end
	check(not pcall(api.LinkEvent,events[1]),"Bound a server event to a local effect")
	api.LinkEvent(events[2])
	dependencies.log=nil
	selected=previous
end
check(stable:GetAttribute("RRB_SoundCount")==1 and encoded.sounds[1].frame==136,"Lost sound before storage")
check(stable:GetAttribute("RRB_VFXCount")==1 and encoded.effects[1].bursts[1].count==21,"Lost VFX before storage")
check(encoded.effects[1].group.frames[1]==136 and encoded.effects[1].bursts[1].grouped,"Lost editable group")
local firstData=stable:FindFirstChild("SceneData")
check(firstData:GetChildren()[1].Value:find('"frame":137',1,true),"Stored data lost event")
cue.events[1].frame=138
cue.events[2].frame=143
cue.sounds[1].frame=145
failSelection=true
local swapped,swapError=pcall(api.ImportAnimation,cue)
failSelection=false
check(not swapped and tostring(swapError):find("injected selection failure",1,true),"Legacy Play blocked the swap: "..tostring(swapError))
check(not firstData.destroyed and stable:FindFirstChild("SceneData")==firstData,"Rollback did not restore SceneData")
check(api.EventList()[1].frame==137 and stable:FindFirstChild("Play")==originalPlay,"Rollback lost active cue or remote")
check(select(4,api.EventList())[1].frame==136,"Failed update changed a sound")
api.RenameScene("Renamed")
check(config.Name=="Renamed" and config.Source=="return {Mode='Player'}","Rename lost script")
local triggerConflict=instance("ModuleScript","Occupied",configs)
check(not pcall(api.RenameScene,"Occupied"),"Accepted trigger conflict")
for _,name in {"","   ","bad\nname",string.rep("ю",81)} do
	check(not pcall(api.RenameScene,name),"Invalid name accepted")
end
check(scene.Name=="Renamed" and config.Name=="Renamed" and stable.attrs.RRB_SceneName=="Renamed","Invalid rename changed data")
triggerConflict:Destroy()
-- Actor display names can collide with the runtime objects resolved by name.
cue.actors=table.clone(large.actors)
for i,name in {"Bindings","Play","CinematicTimeline","PlaybackAdapter","CinematicValidation","SceneData"} do
	if not cue.actors[i] then break end
	cue.actors[i]=table.clone(cue.actors[i])
	cue.actors[i].name=name
end
api.ImportAnimation(cue)
check(stable:FindFirstChild("Bindings"):IsA("Folder"),"An actor shadowed Bindings")
check(stable:FindFirstChild("Bindings"):FindFirstChild("RRB_LocalCue_2").Value==playCue,"Lost local cue on update")
check(encoded.actors[1].name=="Bindings" and stable:FindFirstChild("Bindings_2"):GetAttribute("RRB_ActorId")==cue.actors[1].id,
	"Name collision changed the actor or lost its sequence")
check(stable:FindFirstChild("SceneData")~=firstData and firstData.destroyed,"Data not replaced on update")
check(scene.Name=="Renamed" and api.EventList()[1].frame==138 and config.attrs.RRB_Camera=="Off","Reimport lost settings")
check(select(4,api.EventList())[1].frame==145,"Reimport lost audio timing")
check(stable:FindFirstChild("Play")==originalPlay and originalPlay:GetAttribute("RRB_Generated")==nil,"Replaced or claimed an unmarked remote")
for _,class in {"Script","RemoteEvent"} do
	local extra=instance(class,"Play",stable)
	local stored=stable:FindFirstChild("SceneData")
	local success,reason=pcall(api.ImportAnimation,cue)
	check(not success and tostring(reason):find("Play",1,true),"Accepted ambiguous Play: "..class)
	check(stable:FindFirstChild("SceneData")==stored and extra.Parent==stable and originalPlay.Parent==stable,"Play conflict modified the scene")
	extra:Destroy()
end
stable:FindFirstChild("SceneData").Module=encoded
local duplicate=api.DuplicateScene("Another")
check(not pcall(api.RenameScene,"renamed") and not pcall(api.DuplicateScene,"Another"),"Name collision accepted")
local copyId=duplicate:GetAttribute("RRB_SceneId")
local copyOutput=stable.Parent:FindFirstChild(duplicate.attrs.RRB_LastResult)
check(copyId~=large.scene_id and copyOutput~=stable and encoded.scene_id==copyId,"Copy did not get independent IDs")
check(copyOutput:FindFirstChild("Play"):IsA("RemoteEvent"),"An actor shadowed the Play remote")
check(copyOutput:FindFirstChild("Bindings"):FindFirstChild("RRB_LocalCue_2").Value==playCue,"Duplicate lost local cue")
for _,name in {"CinematicTimeline","CinematicValidation","PlaybackAdapter","SceneData"} do
	check(copyOutput:FindFirstChild(name):IsA("ModuleScript"),"An actor shadowed "..name)
end
check(api.EventList()[1].frame==138 and api.PlaybackSettings(duplicate).attrs.RRB_Audience=="All","Copy lost data")
check(select(4,api.EventList())[1].frame==145,"Duplicate lost sounds")
check(copyOutput:FindFirstChild("Bindings"):FindFirstChild(firstActor.id).Value==firstModel,"Copy cloned the source model")
check(not copyOutput:FindFirstChild("GameIntegration"),"Cloned game code")
check(not pcall(api.DeleteScene,scene,large.scene_id),"Stale confirmation deleted a different selection")
check(not pcall(api.DeleteScene,duplicate,"incorrect"),"Foreign ID accepted")
api.DeleteScene(duplicate,copyId)
check(copyOutput.destroyed and duplicate.destroyed and not scene.destroyed,"Deleted unrelated scene")
api.SelectScene(scene)
api.RenameScene(string.rep("я",80))
local automatic=api.DuplicateScene()
check(#automatic.Name<=160 and utf8.len(automatic.Name) and automatic.Name~=scene.Name,"Invalid UTF-8 auto-name for a long name")
api.DeleteScene(automatic,automatic:GetAttribute("RRB_SceneId"))
api.SelectScene(scene)
api.RenameScene("Renamed")
local edited=stable:FindFirstChild("CinematicValidation")
edited.Source="return {custom=true}"
api.DeleteScene(scene,large.scene_id)
check(not edited.destroyed and edited.Parent==stable,"Deleted edited helper")
check(not firstModel.destroyed and not moving.destroyed and not extension.destroyed and not config.destroyed,"Deleted user content")
check(not originalPlay.destroyed,"Deleted an unmarked Play remote")
check(not playCue.destroyed and playCue.Parent==blast,"Deleted a bound effect")
check(not scene.attrs.RRB_CinematicScene and not stable:FindFirstChild("SceneData"),"Managed scene left active")
check(bridge:FindFirstChild("CinematicService")~=nil,"Removed shared runtime")
print("RRB_CINEMATIC_SCENE_OK: "..checks.." checks; prop classification, round-trip, missing/stale IDs and rollback")
