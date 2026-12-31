--!nonstrict
-- One dual vertex per surface cell. Read a one-sample halo around each tile:
-- boundaries between tiles share vertices, and cropping never caps the map.
local TerrainOBJ = {}
local STEP, TILE, MAX_TRIANGLES = 4, 32, 300000
local edges = {
	{1,2}, {3,4}, {5,6}, {7,8}, {1,3}, {2,4}, {5,7}, {6,8}, {1,5}, {2,6}, {3,7}, {4,8},
}
local dx, dy, dz = {0,1,0,1,0,1,0,1}, {0,0,1,1,0,0,1,1}, {0,0,0,0,1,1,1,1}

-- read() and project() are the only queries against the live world.
function TerrainOBJ.Sample(center, radius, env)
	assert(radius==32 or (type(radius)=="number" and radius>=64 and radius<=256 and radius%64==0), "Invalid Terrain radius")
	local count = 2*radius/STEP
	local stride = count+2
	local function first(v) return math.round(v/STEP) - count/2 end
	local x0,y0,z0 = first(center.X),first(center.Y),first(center.Z)
	local caches, batches = {{},{}}, {}
	local triangles, vertices = 0, 0
	local function triangle(material, a,b,c)
		local cross = (b-a):Cross(c-a)
		if cross:Dot(cross) < 1e-12 then return end
		triangles += 1
		if triangles > MAX_TRIANGLES then error(env.tooLarge,0) end
		local list = batches[material]
		if not list then list = {} batches[material] = list end
		local n = #list
		list[n+1],list[n+2],list[n+3] = a,b,c
	end

	local function sampleTile(tx,ty,tz, size)
		local ox,oy,oz = x0+tx-1,y0+ty-1,z0+tz-1
		local solid,material,water = env.read(ox,oy,oz,size+2)
		local d = table.create(8)
		local function vertex(x,y,z,wet)
			local key = ((tx+x)*stride+ty+y)*stride+tz+z
			local cache = caches[if wet then 2 else 1]
			if cache[key] then return cache[key] end
			for i=1,8 do
				local u,v,w = x+dx[i],y+dy[i],z+dz[i]
				d[i] = solid[u][v][w]
				if wet then d[i] = math.min(1,d[i]+water[u][v][w]) end
			end
			local sx,sy,sz,n = 0,0,0,0
			for _,edge in edges do
				local i,j = edge[1],edge[2]
				local a,b = d[i],d[j]
				if (a>=.5) ~= (b>=.5) then
					-- Occupancy is a volume fraction, sampled at voxel centres.
					local f = math.clamp(a+b-.5,.005,.995)
					if a<.5 then f=1-f end
					sx += dx[i]+(dx[j]-dx[i])*f
					sy += dy[i]+(dy[j]-dy[i])*f
					sz += dz[i]+(dz[j]-dz[i])*f
					n += 1
				end
			end
			local p = env.vector((ox+x-.5+sx/n)*STEP,(oy+y-.5+sy/n)*STEP,(oz+z-.5+sz/n)*STEP)
			-- Estimate outward normal from opposite faces of the cell. A short
			-- probe along it also works under overhangs and inside caves.
			local normal = env.vector(
				d[1]+d[3]+d[5]+d[7]-d[2]-d[4]-d[6]-d[8],
				d[1]+d[2]+d[5]+d[6]-d[3]-d[4]-d[7]-d[8],
				d[1]+d[2]+d[3]+d[4]-d[5]-d[6]-d[7]-d[8])
			if normal.Magnitude > 1e-4 then
				normal = normal.Unit
				local hit = env.project(p,normal,wet)
				if hit and (hit-p).Magnitude<=2.5 then p=hit end
			end
			cache[key] = p
			vertices += 1
			return p
		end
		local function face(x,y,z,axis,positive,mat,wet)
			local a = vertex(x,y,z,wet)
			local b,c,e
			if axis==1 then
				b,c,e = vertex(x,y-1,z,wet),vertex(x,y-1,z-1,wet),vertex(x,y,z-1,wet)
			elseif axis==2 then
				b,c,e = vertex(x,y,z-1,wet),vertex(x-1,y,z-1,wet),vertex(x-1,y,z,wet)
			else
				b,c,e = vertex(x-1,y,z,wet),vertex(x-1,y-1,z,wet),vertex(x,y-1,z,wet)
			end
			if not positive then b,e=e,b end
			if (c-a).Magnitude > (e-b).Magnitude then a,b,c,e=b,c,e,a end
			triangle(mat,a,b,c)
			triangle(mat,a,c,e)
		end
		for x=2,size+1 do
			for y=2,size+1 do
				local line,across,above = solid[x][y],solid[x+1][y],solid[x][y+1]
				local wet,over = water[x][y],water[x][y+1]
				for z=2,size+1 do
					local inside = line[z]>=.5
					if inside ~= (across[z]>=.5) then
						face(x,y,z,1,inside, material[if inside then x else x+1][y][z],false)
					end
					if inside ~= (above[z]>=.5) then
						face(x,y,z,2,inside, material[x][if inside then y else y+1][z],false)
					end
					if inside ~= (line[z+1]>=.5) then
						face(x,y,z,3,inside, material[x][y][if inside then z else z+1],false)
					end
					-- Only the free surface. Never duplicate a lake bed as water.
					if wet[z]>0 and line[z]+wet[z]>=.5 and above[z]+over[z]<.5 then
						face(x,y,z,2,true,env.water,true)
					end
				end
			end
			env.checkpoint()
		end
	end

	local done,total=0,math.ceil(count/TILE)^3
	for x=0,count-1,TILE do
		for y=0,count-1,TILE do
			for z=0,count-1,TILE do
				sampleTile(x,y,z,math.min(TILE,count-x,count-y,count-z))
				done+=1
				if env.progress then env.progress(math.floor(75*done/total)) end
			end
		end
	end
	return batches, triangles, vertices
end

local LIMIT = 18000*3
local function byte(x) return math.round(math.clamp(x,0,1)*255) end
function TerrainOBJ.Token(id,i,total,count,mat,color,alpha)
	-- Keep the header short enough for Blender's object-name limit, even
	-- with Studio's numeric suffix. No dependency on MTL names or textures.
	local hash=0
	for n=1,#id do hash=(hash*33+id:byte(n))%4294967296 end
	return string.format("RRBT%08X%04d%04d%05d%02X%02X%02X%02X%sZT",
		hash,i,total,count,byte(color.R),byte(color.G),byte(color.B),byte(alpha),mat.Name)
end

function TerrainOBJ.Emit(batches,config,host)
	local total,index=0,0
	local materials={}
	for mat,points in batches do
		total+=math.ceil(#points/LIMIT)
		table.insert(materials,mat)
	end
	table.sort(materials,function(a,b) return a.Name<b.Name end)
	for _,mat in materials do
		local points=batches[mat]
		local color,alpha=host.color(mat)
		for first=1,#points,LIMIT do
			index+=1
			local last=math.min(first+LIMIT-1,#points)
			local low,high=points[first],points[first]
			for i=first,last do
				low,high=low:Min(points[i]), high:Max(points[i])
			end
			local center=(low+high)*.5
			local mesh=host.create()
			local ids={}
			local function vertex(p)
				if not ids[p] then ids[p]=mesh:AddVertex(p-center) end
				return ids[p]
			end
			for i=first,last,3 do
				mesh:AddTriangle(vertex(points[i]),vertex(points[i+1]),vertex(points[i+2]))
				if (i-first)%3072==0 then host.checkpoint() end
			end
			local token=TerrainOBJ.Token(config.sceneId,index,total,(last-first+1)/3,mat,color,alpha)
			host.attach(mesh,center,color,token)
			if host.progress then host.progress(75+math.floor(25*index/total)) end
		end
		batches[mat]=nil
	end
	return total
end

function TerrainOBJ.Build(config,model,resources,active,t,log,progress)
	local terrain=workspace.Terrain
	local water=Enum.Material.Water
	local assets=game:GetService("AssetService")
	local last=os.clock()
	local function check() assert(active(),t("Экспорт OBJ отменён.","OBJ export cancelled.")) end
	local function checkpoint()
		if os.clock()-last>.025 then task.wait() last=os.clock() end
		check()
	end
	local params=RaycastParams.new()
	params.FilterType=Enum.RaycastFilterType.Include
	params.FilterDescendantsInstances={terrain}
	local function project(p,n,wet)
		params.IgnoreWater=not wet
		local hit=workspace:Raycast(p+n*2.5,n*(-5),params)
		if hit and hit.Instance==terrain and (hit.Material==water)==wet and hit.Normal:Dot(n)>.1 then
			return hit.Position
		end
	end
	local function read(x,y,z,size)
		local low=Vector3.new(x,y,z)*STEP
		local region=Region3.new(low,low+Vector3.one*(size*STEP))
		local data=terrain:ReadVoxelChannels(region,STEP,{"SolidMaterial","SolidOccupancy","LiquidOccupancy"})
		return data.SolidOccupancy,data.SolidMaterial,data.LiquidOccupancy
	end
	local smaller=t("Уменьшите радиус Terrain и повторите экспорт.","Reduce the Terrain radius and retry.")
	log("INFO",t("Сборка Terrain · радиус ","Building Terrain · radius ")..config.radius)
	local batches,triangles=TerrainOBJ.Sample(config.center or config.origin.Position,config.radius,{
		vector=Vector3.new,water=water,read=read,project=project,checkpoint=checkpoint,progress=progress,
		tooLarge=t("Terrain превышает 300 000 треугольников. ","Terrain exceeds 300,000 triangles. ")..smaller,
	})
	if triangles==0 then return 0 end
	local count=TerrainOBJ.Emit(batches,config,{
		checkpoint=checkpoint,progress=progress,
		color=function(mat)
			if mat==water then return terrain.WaterColor,math.clamp(1-terrain.WaterTransparency,.12,.8) end
			return terrain:GetMaterialColor(mat),1
		end,
		create=function()
			check()
			local mesh=assets:CreateEditableMesh()
			assert(mesh,t("Не хватило памяти для Terrain. ","Insufficient memory for Terrain. ")..smaller)
			table.insert(resources,mesh)
			return mesh
		end,
		attach=function(mesh,center,color,token)
			local part=assets:CreateMeshPartAsync(Content.fromObject(mesh),{
				CollisionFidelity=Enum.CollisionFidelity.Box, RenderFidelity=Enum.RenderFidelity.Precise,
			})
			if not active() then part:Destroy() check() end
			part.Parent=model
			part.Name,part.Color,part.Material=token,color,Enum.Material.SmoothPlastic
			part.Anchored,part.CanCollide,part.CanTouch,part.CanQuery=true,false,false,false
			part.CastShadow=false
			part.CFrame=config.origin:ToObjectSpace(CFrame.new(center))
		end,
	})
	log("INFO",string.format(t("Terrain · %d треугольников · %d фрагментов","Terrain · %d triangles · %d chunks"),triangles,count))
	return count
end

return TerrainOBJ
