-- Small executable Roblox host for testing production modules outside Studio.
local Host={}
local vectorMethods={}
local function vector(x,y,z)
	return setmetatable({X=x,Y=y,Z=z,Magnitude=math.sqrt(x*x+y*y+z*z)},{
		__index=function(self,key)
			if key=="Unit" then return self*(1/self.Magnitude) end
			return vectorMethods[key]
		end,
		__add=function(a,b) return vector(a.X+b.X,a.Y+b.Y,a.Z+b.Z) end,
		__sub=function(a,b) return vector(a.X-b.X,a.Y-b.Y,a.Z-b.Z) end,
		__mul=function(a,b)
			if type(b)=="table" then return vector(a.X*b.X,a.Y*b.Y,a.Z*b.Z) end
			return vector(a.X*b,a.Y*b,a.Z*b)
		end,
	})
end
function vectorMethods:Dot(b) return self.X*b.X+self.Y*b.Y+self.Z*b.Z end
function vectorMethods:Min(b) return vector(math.min(self.X,b.X),math.min(self.Y,b.Y),math.min(self.Z,b.Z)) end
function vectorMethods:Max(b) return vector(math.max(self.X,b.X),math.max(self.Y,b.Y),math.max(self.Z,b.Z)) end
function vectorMethods:Cross(b)
	return vector(self.Y*b.Z-self.Z*b.Y,self.Z*b.X-self.X*b.Z,self.X*b.Y-self.Y*b.X)
end
Host.Vector3={zero=vector(0,0,0),new=vector}
local frame={}
local cf
local function quaternion(m)
	local r00,r01,r02,r10,r11,r12,r20,r21,r22=table.unpack(m,4,12)
	local trace=r00+r11+r22
	local x,y,z,w
	if trace>0 then
		local s=math.sqrt(trace+1)*2
		w=s/4; x=(r21-r12)/s; y=(r02-r20)/s; z=(r10-r01)/s
	elseif r00>r11 and r00>r22 then
		local s=math.sqrt(1+r00-r11-r22)*2
		w=(r21-r12)/s; x=s/4; y=(r01+r10)/s; z=(r02+r20)/s
	elseif r11>r22 then
		local s=math.sqrt(1+r11-r00-r22)*2
		w=(r02-r20)/s; x=(r01+r10)/s; y=s/4; z=(r12+r21)/s
	else
		local s=math.sqrt(1+r22-r00-r11)*2
		w=(r10-r01)/s; x=(r02+r20)/s; y=(r12+r21)/s; z=s/4
	end
	return {x,y,z,w}
end
local meta={
	__index=function(self,key)
		if key=="Position" then return vector(self[1],self[2],self[3]) end
		if key=="Rotation" then return cf(0,0,0,table.unpack(self,4,12)) end
		return frame[key]
	end,
	__add=function(self,v) return cf(self[1]+v.X,self[2]+v.Y,self[3]+v.Z,table.unpack(self,4,12)) end,
	__mul=function(a,b)
		local out=cf(0,0,0)
		for i=1,3 do
			out[i]=a[i]
			for k=1,3 do out[i]+=a[3+(i-1)*3+k]*b[k] end
			for j=1,3 do
				out[3+(i-1)*3+j]=0
				for k=1,3 do out[3+(i-1)*3+j]+=a[3+(i-1)*3+k]*b[3+(k-1)*3+j] end
			end
		end
		return out
	end,
}
cf=function(x,y,z,...)
	local values={...}
	if type(x)=="table" then x,y,z=x.X,x.Y,x.Z end
	local out={x or 0,y or 0,z or 0}
	for index,value in {1,0,0,0,1,0,0,0,1} do out[index+3]=if #values==9 then values[index] else value end
	return setmetatable(out,meta)
end
function frame:GetComponents() return table.unpack(self,1,12) end
function frame:Inverse()
	local out=cf(0,0,0)
	for i=1,3 do
		for j=1,3 do out[3+(i-1)*3+j]=self[3+(j-1)*3+i] end
		for k=1,3 do out[i]-=out[3+(i-1)*3+k]*self[k] end
	end
	return out
end
function frame:ToObjectSpace(other) return self:Inverse()*other end
function frame:VectorToWorldSpace(v) return (self.Rotation*cf(v)).Position end
function frame:VectorToObjectSpace(v) return self.Rotation:Inverse():VectorToWorldSpace(v) end
function frame:ToAxisAngle()
	local q=quaternion(self)
	return vector(q[1],q[2],q[3]),2*math.acos(math.clamp(q[4],-1,1))
end
function frame:Lerp(b,t)
	local aQ,bQ=quaternion(self),quaternion(b)
	local dot=0
	for i=1,4 do dot+=aQ[i]*bQ[i] end
	if dot<0 then for i=1,4 do bQ[i]=-bQ[i] end; dot=-dot end
	local fa,fb=1-t,t
	if dot<.9995 then
		local angle=math.acos(math.clamp(dot,-1,1))
		fa,fb=math.sin((1-t)*angle)/math.sin(angle),math.sin(t*angle)/math.sin(angle)
	end
	local q,magnitude={},0
	for i=1,4 do q[i]=fa*aQ[i]+fb*bQ[i]; magnitude+=q[i]^2 end
	for i=1,4 do q[i]/=math.sqrt(magnitude) end
	local x,y,z,w=table.unpack(q)
	return cf(self[1]+(b[1]-self[1])*t,self[2]+(b[2]-self[2])*t,self[3]+(b[3]-self[3])*t,
		1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w),
		2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w),
		2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y))
end
Host.CFrame={new=cf,identity=cf()}
function Host.CFrame.fromMatrix(p,x,y,z)
	return cf(p.X,p.Y,p.Z,x.X,y.X,z.X,x.Y,y.Y,z.Y,x.Z,y.Z,z.Z)
end
function Host.CFrame.Angles(x,y,z)
	local cx,sx,cy,sy,cz,sz=math.cos(x),math.sin(x),math.cos(y),math.sin(y),math.cos(z),math.sin(z)
	return cf(0,0,0,1,0,0,0,cx,-sx,0,sx,cx)*cf(0,0,0,cy,0,sy,0,1,0,-sy,0,cy)*cf(0,0,0,cz,-sz,0,sz,cz,0,0,0,1)
end
function Host.CFrame.fromOrientation(x,y,z)
	return Host.CFrame.Angles(0,y,0)*Host.CFrame.Angles(x,0,z)
end
function Host.signal()
	local signal={listeners={}}
	function signal:Connect(callback)
		local connection={callback=callback,connected=true}
		function connection:Disconnect() self.connected=false end
		table.insert(self.listeners,connection)
		return connection
	end
	function signal:Fire(...)
		for _, connection in table.clone(self.listeners) do if connection.connected then connection.callback(...) end end
	end
	return signal
end
function Host.New()
	local world={instances={},time=0,messages={},count=0}
	local methods={}
	function methods:IsA(kind)
		return (kind=="LuaSourceContainer" and table.find({"Script","LocalScript","ModuleScript"},self.ClassName)~=nil)
			or (kind=="DataModelMesh" and table.find({"SpecialMesh","BlockMesh","FileMesh"},self.ClassName)~=nil)
			or (kind=="BaseScript" and table.find({"Script","LocalScript"},self.ClassName)~=nil)
			or (kind=="GuiButton" and table.find({"ImageButton","TextButton"},self.ClassName)~=nil)
			or (kind=="Light" and table.find({"PointLight","SpotLight","SurfaceLight"},self.ClassName)~=nil)
			or (kind=="Constraint" and table.find({"AlignOrientation","AlignPosition","RigidConstraint"},self.ClassName)~=nil)
			or kind==self.ClassName or kind=="Instance" or kind=="BasePart" and table.find({"Part","MeshPart"},self.ClassName)~=nil
	end
	function methods:GetChildren()
		local children={}
		for _, instance in world.instances do if instance.Parent==self then table.insert(children,instance) end end
		return children
	end
	function methods:GetDescendants()
		local out={}
		for _, child in self:GetChildren() do table.insert(out,child); for _, nested in child:GetDescendants() do table.insert(out,nested) end end
		return out
	end
	function methods:FindFirstChild(name,recursive)
		for _, child in (if recursive then self:GetDescendants() else self:GetChildren()) do if child.Name==name then return child end end
	end
	function methods:FindFirstAncestorOfClass(kind)
		local parent = self.Parent
		while parent do
			if parent.ClassName == kind then return parent end
			parent = parent.Parent
		end
		return nil
	end
	function methods:WaitForChild(name) return assert(self:FindFirstChild(name),"Missing child "..name) end
	function methods:FindFirstChildWhichIsA(kind)
		for _, child in self:GetChildren() do if child:IsA(kind) then return child end end
	end
	function methods:FindFirstChildOfClass(kind) return self:FindFirstChildWhichIsA(kind) end
	function methods:FindFirstAncestorWhichIsA(kind)
		local parent=self.Parent
		while parent do
			if parent:IsA(kind) then return parent end
			parent=parent.Parent
		end
	end
	function methods:GetAttribute(key) return self.attrs[key] end
	function methods:SetAttribute(key,value)
		self.attrs[key]=value
		if self.attrSignals and self.attrSignals[key] then self.attrSignals[key]:Fire() end
	end
	function methods:GetAttributeChangedSignal(key)
		self.attrSignals=self.attrSignals or {}
		self.attrSignals[key]=self.attrSignals[key] or Host.signal()
		return self.attrSignals[key]
	end
	function methods:IsDescendantOf(other)
		local cursor=self.Parent
		while cursor do if cursor==other then return true end; cursor=cursor.Parent end
		return false
	end
	function methods:GetFullName() return (if self.Parent then self.Parent:GetFullName().."." else "")..self.Name end
	function methods:GetPivot()
		if self:IsA("Model") and self.PrimaryPart then return self.PrimaryPart.CFrame*(self.PrimaryPart.PivotOffset or cf()) end
		return self.WorldPivot or self.CFrame
	end
	function methods:PivotTo(target)
		local current=self:GetPivot()
		local delta=target*current:Inverse()
		for _, object in self:GetDescendants() do
			if object:IsA("BasePart") then object.CFrame=delta*object.CFrame
			elseif object:IsA("Model") and object.WorldPivot then object.WorldPivot=delta*object.WorldPivot end
		end
		self.WorldPivot=target
	end
	function methods:Clone()
		if self.failClone then error("injected Clone failure") end
		if not self.Archivable then return nil end
		local originals=self:GetDescendants(); table.insert(originals,1,self)
		local copies={}
		for _, object in originals do
			if object.Archivable and (object==self or copies[object.Parent]) then copies[object]=world.instance(object.ClassName,object.Name) end
		end
		for _, object in originals do
			local copy=copies[object]
			if not copy then continue end
			for key,value in object.props do
				if key~="Parent" then copy[key]=copies[value] or value end
			end
			copy.attrs=table.clone(object.attrs)
			if object~=self then copy.Parent=copies[object.Parent] end
		end
		return copies[self]
	end
	function methods:GetServerTimeNow() return world.time end
	function methods:FireClient(player,...)
		table.insert(world.messages,{player,...})
		if world.sendClient then return world.sendClient(player,...) end
		local run=world.services.RunService
		local previous=run.client
		if world.deliverAsClient then run.client=true end
		self.OnClientEvent:Fire(...)
		run.client=previous
	end
	function methods:FireServer(...)
		if world.sendServer then return world.sendServer(...) end
		local run=world.services.RunService
		local previous=run.client
		run.client=false
		self.OnServerEvent:Fire(world.localPlayer,...)
		run.client=previous
	end
	function methods:ClearAllChildren()
		for _, child in self:GetChildren() do child:Destroy() end
	end
	function methods:Destroy()
		self.Destroying:Fire()
		for _, child in self:GetChildren() do child:Destroy() end
		self.Parent=nil; self.destroyed=true
	end
	function world.instance(class,name,parent)
		local object=setmetatable({props={ClassName=class,Name=name or class},attrs={},ChildAdded=Host.signal(),ChildRemoved=Host.signal(),DescendantAdded=Host.signal(),Destroying=Host.signal()},{
			__index=function(self,key)
				if methods[key] then return methods[key] end
				if self.props[key]~=nil then return self.props[key] end
				if key=="Parent" or key=="failProperty" then return nil end
				if key=="Source" then return "" end
				return methods.FindFirstChild(self,key)
			end,
			__newindex=function(self,key,value)
				if self.failProperty==key then error("injected "..key.." failure") end
				if key=="Source" then assert(type(value)=="string" and #value<200000,"Source limit") end
				local old=self.props[key]
				self.props[key]=value
				if key=="Parent" and old and old~=value then old.ChildRemoved:Fire(self) end
				if key=="Value" and class=="ObjectValue" and value~=old then self.Changed:Fire(value) end
				if key=="Parent" and value then
					value.ChildAdded:Fire(self)
					local ancestor=value
					while ancestor do ancestor.DescendantAdded:Fire(self); ancestor=ancestor.Parent end
				end
			end,
		})
		table.insert(world.instances,object)
		if class=="ObjectValue" then object.Changed=Host.signal() end
		object.Archivable=true
		if object:IsA("BasePart") then object.CFrame=cf(); object.Anchored=false; object.CanCollide=true; object.CanTouch=true; object.CanQuery=true; object.LocalTransparencyModifier=0; object.CastShadow=true end
		if class=="Motor6D" then object.Transform=cf(); object.Enabled=true end
		if class=="Humanoid" then object.RequiresNeck=true; object.DisplayDistanceType="VIEWER" end
		if class=="Weld" or class=="WeldConstraint" then object.Enabled=true end
		if class=="RemoteEvent" then object.OnServerEvent=Host.signal(); object.OnClientEvent=Host.signal() end
		object.Parent=parent
		return object
	end
	world.Instance={new=function(class) return world.instance(class) end}
	world.workspace=world.instance("Workspace","Workspace")
	local run={PreSimulation=Host.signal(),RenderStepped=Host.signal(),Heartbeat=Host.signal(),studio=true}
	function run:IsServer() return not self.client end
	function run:IsClient() return self.client==true end
	function run:IsStudio() return self.studio end
	function run:IsRunning() return self.running == true and not self.paused end
	function run:IsEdit() return self.studio and not self.running and not self.paused end
	run.renderBindings={}
	function run:BindToRenderStep(name,_,callback) self.renderBindings[name]=callback end
	function run:UnbindFromRenderStep(name) self.renderBindings[name]=nil end
	local players={PlayerRemoving=Host.signal()}
	function players:GetPlayers() return if self.LocalPlayer then {self.LocalPlayer} else {} end
	function world.workspace:Raycast() return nil end
	world.services={RunService=run,Players=players,ReplicatedStorage=world.instance("ReplicatedStorage"),
		ServerScriptService=world.instance("ServerScriptService"),StarterPlayer=world.instance("StarterPlayer"),
		HttpService={GenerateGUID=function() world.count+=1; return "token-"..world.count end}}
	world.instance("StarterPlayerScripts","StarterPlayerScripts",world.services.StarterPlayer)
	world.game={GetService=function(_,name) return assert(world.services[name],"No service "..name) end}
	world.typeof=function(value)
		if getmetatable(value)==meta then return "CFrame" end
		if type(value)=="table" and rawget(value,"props") then return "Instance" end
		return type(value)
	end
	world.Enum={CameraType={Scriptable="SCRIPTABLE"},FieldOfViewMode={Vertical="VERTICAL"},RenderPriority={Last={Value=2000}},HumanoidDisplayDistanceType={None="NONE"}}
	world.NumberSequence={new=function(value) return {value=value} end}
	world.CFrame=Host.CFrame
	world.Vector3=Host.Vector3
	world.RaycastParams={new=function() return {} end}
	world.Enum.RaycastFilterType={Exclude="EXCLUDE"}
	world.Enum.MeshType={Head="HEAD",FileMesh="FILE"}
	world.Enum.PartType={Ball="BALL"}
	world.require=function(object) return assert(object.Module,"Mock ModuleScript has no value: "..object.Name) end
	return world
end
return Host
