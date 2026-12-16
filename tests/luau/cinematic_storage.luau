-- Execute the actual writer and generated loader with Studio's property limit.
local storageFactory = require("../../artifacts/cinematic_storage_factory")
local checks, allocated, failAt = 0, {}, nil
local function check(ok, message) assert(ok, message); checks += 1 end
local function new(class)
	local values = {ClassName=class, attrs={}}
	local self = setmetatable({}, {
		__index=values,
		__newindex=function(_, key, value)
			if key=="Source" or key=="Value" then
				assert(#value < 200000, "Provided string length exceeds max length (200000)")
				if failAt and key=="Value" and values.Name==failAt then error("injected write failure") end
			end
			values[key]=value
		end,
	})
	function self:IsA(kind) return self.ClassName==kind end
	function self:GetChildren()
		local children={}
		for _, object in allocated do if object.Parent==self then table.insert(children,object) end end
		return children
	end
	function self:FindFirstChild(name)
		for _, child in self:GetChildren() do if child.Name==name then return child end end
		return nil
	end
	function self:WaitForChild(name) return self:FindFirstChild(name) end
	function self:SetAttribute(key,value) self.attrs[key]=value end
	function self:GetAttribute(key) return self.attrs[key] end
	function self:Destroy()
		for _, child in self:GetChildren() do child:Destroy() end
		self.Parent, self.destroyed = nil,true
	end
	table.insert(allocated,self)
	return self
end
local Storage=storageFactory({new=new})
local function load(data, expected)
	local sentinel = {actors={"unchanged"},cameras={field_of_view=77},duration=8.4}
	local compiled, message=loadstring("return function(game,script)\n"..data.Source.."\nend")
	assert(compiled,message)
	local result=compiled()({GetService=function()
		return {JSONDecode=function(_, json)
			assert(json==expected,"Stored JSON changed")
			return sentinel
		end}
	end},data)
	check(result==sentinel,"Loader changed decoded scene contract")
end
-- The old implementation fails on this exact path before any preview is possible.
local old=new("ModuleScript")
check(not pcall(function() old.Source=string.rep("x",279255) end),"Regression did not reproduce Source limit")
old:Destroy()
for _, length in {279255,288827,2*1024*1024,Storage.MaxBytes} do
	local json='{"name":"'..string.rep("a",length-11)..'"}'
	local data=Storage.Create(json)
	check(#data.Source<2048,"SceneData Source is unexpectedly large")
	check(data:GetAttribute("RRB_JsonBytes")==#json,"Wrong byte manifest")
	check(#data:GetChildren()==math.ceil(#json/Storage.ChunkBytes),"Missing chunks")
	load(data,json)
	data:Destroy()
end
for _, offset in {1,2,3,4} do
	local json=string.rep("a",Storage.ChunkBytes-offset)..'Игрок😀\\"\n'..string.rep("Объект",10000)
	local data=Storage.Create(json)
	for _, child in data:GetChildren() do
		check(#child.Value<=Storage.ChunkBytes and utf8.len(child.Value)~=nil,"UTF-8 split inside a codepoint")
	end
	load(data,json)
	local first=data:FindFirstChild("Chunk_0001")
	first.Value=string.sub(first.Value,1,-2)
	check(not pcall(load,data,json),"Truncated data silently accepted")
	data:Destroy()
end
local data=Storage.Create(string.rep("x",100000))
data:FindFirstChild("Chunk_0002"):Destroy()
check(not pcall(load,data,""),"Missing chunk silently accepted")
data:Destroy()
local before=#allocated
failAt="Chunk_0002"
check(not pcall(Storage.Create,string.rep("x",288827)),"Injected failure ignored")
for i=before+1,#allocated do check(allocated[i].destroyed,"Partial data leaked after write failure") end
failAt=nil
check(not pcall(Storage.Create,""),"Empty input accepted")
check(not pcall(Storage.Create,string.char(255)),"Invalid UTF-8 accepted")
before=#allocated
check(not pcall(Storage.Create,string.rep("x",Storage.MaxBytes+1)),"Size cap ignored")
check(#allocated==before,"Oversized data created Instances before validation")
print("RRB_CINEMATIC_STORAGE_OK: "..checks.." checks; 200000 repro, 30 MiB round-trip, Unicode, corruption, cleanup")
