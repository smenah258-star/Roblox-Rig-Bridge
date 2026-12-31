-- Exercise the production surface sampler and OBJ chunk builder on known fields.
local T=require("../../roblox_plugin/StudioTerrain")
local v=require("./cinematic_host").Vector3.new
local grass,rock,water={Name="Grass"},{Name="Rock"},{Name="Water"}
local reads,probes,steps=0,0,0
local function sample(radius,field,project)
	reads,probes,steps=0,0,0
	return T.Sample(v(400,0,-80),radius,{
		vector=v,water=water,tooLarge="budget",checkpoint=function() steps+=1 end,
		read=function(ox,oy,oz,n)
			assert(n<=34)
			reads+=1
			local a,b,c={},{},{}
			for x=1,n do
				a[x],b[x],c[x]={},{},{}
				for y=1,n do
					a[x][y],b[x][y],c[x][y]={},{},{}
					for z=1,n do
						a[x][y][z],b[x][y][z],c[x][y][z]=field(ox+x-101,oy+y-1,oz+z+19)
					end
				end
			end
			return a,b,c
		end,
		project=function(p,n,wet)
			probes+=1
			if project then return project(p,n,wet) end
		end,
	})
end
local function flat(x,y,z) return if y<0 then 1 else 0, if x>=0 then grass else rock,0 end
if (...)=="--stress" then
	local _,faces,vertices=sample(256,flat)
	assert(reads==64 and faces==32768 and vertices==129^2 and probes==vertices)
	print("RRB_TERRAIN_LARGE_OK",reads,faces,probes)
	local ok,why=pcall(sample,128,function(x,y,z) return y%2,rock,0 end)
	assert(not ok and tostring(why):find("budget"))
	print("RRB_TERRAIN_BUDGET_OK")
	return
end
local out,n,verts=sample(128,flat,function(p,normal,wet)
	assert(normal.Y==1 and not wet and p.Y==0)
	return p+v(0,.35,0)
end)
assert(reads==8 and probes==65*65 and verts==probes and n==64*64*2 and steps>0)
local seen={}
for mat,points in out do
	assert(#points==n*3/2)
	for i=1,#points,3 do
		local a,b,c=points[i],points[i+1],points[i+2]
		assert((b-a):Cross(c-a).Y>0 and a.Y==.35)
		for _,p in {a,b,c} do
			assert(math.abs(p.X-400)<=128 and math.abs(p.Z+80)<=128)
			local k=p.X..":"..p.Z
			assert(not seen[k] or seen[k]==p,"tile/material seam")
			seen[k]=p
		end
	end
end
local cave,count=sample(32,function(x,y,z) return if y>=2 or y< -2 then 1 else 0, rock,0 end)
assert(count==16*16*4)
for i=1,#cave[rock],3 do
	local a,b,c=cave[rock][i],cave[rock][i+1],cave[rock][i+2]
	assert(math.abs(a.Y)==8 and (b-a):Cross(c-a).Y*a.Y<0)
end
local slope=sample(32,function(x,y,z) return if 2*y<x then 1 else 0,grass,0 end,
	function(p,normal)
		local t=(.5*(p.X-400)-p.Y)/(normal.Y-.5*normal.X)
		return p+normal*t
	end)
for _,p in slope[grass] do assert(math.abs((p.X-400)*.5-p.Y)<1e-4) end
local lake,faces=sample(32,function(x,y,z)
	return if y< -2 then 1 else 0, if x>=0 then grass else rock, if y>=-2 and y<0 then 1 else 0
end)
assert(faces==16*16*4 and #lake[water]==16*16*6)
for _,p in lake[water] do assert(p.Y==0) end
local _,empty=sample(32,function() return 1,grass,0 end)
assert(empty==0 and probes==0)
assert(not pcall(sample,512,flat))
local dump=(...)=="--obj"
local made,parts,offset=0,0,0
local host={
	checkpoint=function() end,
	color=function(mat) return {R=1,G=.5,B=.25}, if mat==water then .5 else 1 end,
	create=function()
		made+=1
		local mesh={vertices={},faces={}}
		function mesh:AddVertex(p) table.insert(self.vertices,p) return #self.vertices end
		function mesh:AddTriangle(a,b,c) table.insert(self.faces,{a,b,c}) end
		return mesh
	end,
	attach=function(mesh,center,color,token)
		parts+=1
		assert(#mesh.faces<=18000 and #mesh.vertices<60000 and #token<=51 and token:match("^RRBT%x+%a+ZT$"))
		if dump then
			print("o "..token.."1")
			for _,p in mesh.vertices do
				local q=p+center-v(400,0,-80)
				print(string.format("v %.6f %.6f %.6f",q.X,q.Y,q.Z))
			end
			for _,face in mesh.faces do print(string.format("f %d %d %d",face[1]+offset,face[2]+offset,face[3]+offset)) end
			offset+=#mesh.vertices
		end
	end,
}
local config={sceneId="cinematic-test"}
assert(T.Emit(lake,config,host)==3 and made==3 and parts==3)
if dump then return end
local points=out[grass]
local large={}
for i=1,18001*3 do large[i]=points[(i-1)%#points+1] end
assert(T.Emit({[grass]=large},config,host)==2 and made==5)
print("RRB_TERRAIN_OK: aligned tiles, heights, normals, cave, slope, lake, crop, chunk budget")
