--!nonstrict
-- Builds Lakeland Hills from ServerStorage.MapData (made by tools/build_map.py):
-- hilly terrain, streets that follow the ground, houses, evergreen trees and park/school signs.
-- Players are held at a loading screen until the world is ready.

local Players = game:GetService("Players")
local ServerStorage = game:GetService("ServerStorage")
local Lighting = game:GetService("Lighting")

Players.CharacterAutoLoads = false

local data = require(ServerStorage:WaitForChild("MapData")) :: any
local terrainData = data.terrain
local Terrain = workspace.Terrain

local ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
local GROUND_MATERIALS = {
	[0] = Enum.Material.Grass,
	[1] = Enum.Material.LeafyGrass,
	[2] = Enum.Material.Ground, -- lake bed; water is added on top
	[3] = Enum.Material.Ground,
	[4] = Enum.Material.Concrete,
	[5] = Enum.Material.Grass,
}
local WATER_CODE = 2
local SHELL = 20 -- how deep the ground goes under the surface, in studs

----------------------------------------------------------------- height grid

local cols, rows, cell = terrainData.cols, terrainData.rows, terrainData.cell
local x0, z0 = terrainData.x0, terrainData.z0
local heights = table.create(cols * rows, 0) :: { number }
local materials = table.create(cols * rows, 0) :: { number }
do
	local lookup = {}
	for i = 1, #ALPHABET do
		lookup[string.byte(ALPHABET, i)] = i - 1
	end
	local hs, ms = terrainData.heights, terrainData.materials
	for i = 1, cols * rows do
		local hi, lo = string.byte(hs, i * 2 - 1, i * 2)
		heights[i] = (lookup[hi] * 64 + lookup[lo]) / 2
		materials[i] = string.byte(ms, i) - 48
	end
end

local function clamp(v: number, lo: number, hi: number): number
	return math.max(lo, math.min(hi, v))
end

-- Ground height (studs) at a world X/Z, smoothly interpolated.
local function heightAt(x: number, z: number): number
	local fx = clamp((x - x0) / cell, 0, cols - 1.001)
	local fz = clamp((z - z0) / cell, 0, rows - 1.001)
	local c, r = math.floor(fx), math.floor(fz)
	local ax, az = fx - c, fz - r
	local i = r * cols + c + 1
	local a = heights[i] * (1 - ax) + heights[i + 1] * ax
	local b = heights[i + cols] * (1 - ax) + heights[i + cols + 1] * ax
	return a * (1 - az) + b * az
end

local function materialAt(x: number, z: number): number
	local c = clamp(math.floor((x - x0) / cell + 0.5), 0, cols - 1)
	local r = clamp(math.floor((z - z0) / cell + 0.5), 0, rows - 1)
	return materials[r * cols + c + 1]
end

----------------------------------------------------------------- terrain

local function buildTerrain()
	Terrain:Clear()
	local VOX = 4
	local CHUNK = 32 -- voxels per side
	local xEnd = x0 + (cols - 1) * cell
	local zEnd = z0 + (rows - 1) * cell
	local startX = math.floor(x0 / VOX) * VOX
	local startZ = math.floor(z0 / VOX) * VOX

	local cx = startX
	while cx < xEnd do
		local cz = startZ
		while cz < zEnd do
			-- Column heights and the vertical range this chunk needs.
			local colH, colM = {}, {}
			local lo, hi = math.huge, -math.huge
			for i = 1, CHUNK do
				colH[i], colM[i] = {}, {}
				for k = 1, CHUNK do
					local px, pz = cx + (i - 0.5) * VOX, cz + (k - 0.5) * VOX
					local h, m = heightAt(px, pz), materialAt(px, pz)
					colH[i][k], colM[i][k] = h, m
					lo, hi = math.min(lo, h), math.max(hi, h)
				end
			end
			local y0 = math.floor((lo - SHELL - 8) / VOX) * VOX
			local ny = math.ceil((hi + VOX - y0) / VOX)

			local mats, occ = table.create(CHUNK), table.create(CHUNK)
			for i = 1, CHUNK do
				local mi, oi = table.create(ny), table.create(ny)
				mats[i], occ[i] = mi, oi
				for j = 1, ny do
					mi[j], oi[j] = table.create(CHUNK, Enum.Material.Air), table.create(CHUNK, 0)
				end
				for k = 1, CHUNK do
					local h, m = colH[i][k], colM[i][k]
					local isWater = m == WATER_CODE
					local ground = isWater and h - 6 or h
					local groundMat = GROUND_MATERIALS[m] or Enum.Material.Grass
					for j = 1, ny do
						local vy = y0 + (j - 1) * VOX
						local solid = clamp((ground - vy) / VOX, 0, 1)
						if solid > 0 and vy > ground - SHELL then
							mi[j][k] = if vy + VOX < ground then Enum.Material.Ground else groundMat
							oi[j][k] = solid
						elseif isWater and vy < h then
							mi[j][k] = Enum.Material.Water
							oi[j][k] = 1
						end
					end
				end
			end
			local region =
				Region3.new(Vector3.new(cx, y0, cz), Vector3.new(cx + CHUNK * VOX, y0 + ny * VOX, cz + CHUNK * VOX))
			Terrain:WriteVoxels(region, VOX, mats, occ)
			cz += CHUNK * VOX
		end
		cx += CHUNK * VOX
		task.wait()
	end
end

----------------------------------------------------------------- roads

local world = Instance.new("Folder")
world.Name = "LakelandHills"

local function newPart(props: { [string]: any }, parent: Instance): Part
	local p = Instance.new("Part")
	p.Anchored = true
	p.TopSurface = Enum.SurfaceType.Smooth
	p.BottomSurface = Enum.SurfaceType.Smooth
	for k, v in props do
		(p :: any)[k] = v
	end
	p.Parent = parent
	return p
end

local function buildRoads()
	local folder = Instance.new("Folder")
	folder.Name = "Streets"
	folder.Parent = world
	local MAX_SEG = 12
	for n, road in data.roads do
		local isPath = road.kind == "path"
		local color = if isPath then Color3.fromRGB(196, 178, 140) else Color3.fromRGB(58, 60, 64)
		local material = if isPath then Enum.Material.Slate else Enum.Material.Asphalt
		local width = road.width
		local thick = 1.2
		local street = Instance.new("Model")
		street.Name = if road.name ~= "" then road.name else (if isPath then "Path" else "Road")
		street:SetAttribute("Street", road.name)
		local pts = road.pts
		local prev: Vector3? = nil
		for i = 1, #pts - 1 do
			local ax, az, bx, bz = pts[i][1], pts[i][2], pts[i + 1][1], pts[i + 1][2]
			local steps = math.max(1, math.ceil(math.sqrt((bx - ax) ^ 2 + (bz - az) ^ 2) / MAX_SEG))
			for sIdx = 0, steps do
				local t = sIdx / steps
				local x, z = ax + (bx - ax) * t, az + (bz - az) * t
				local here = Vector3.new(x, heightAt(x, z) + 0.6, z)
				if prev and (here - prev).Magnitude > 0.05 then
					local len = (here - prev).Magnitude
					newPart({
						Name = "Segment",
						Size = Vector3.new(width, thick, len + 0.2),
						CFrame = CFrame.lookAt((prev + here) / 2, here) * CFrame.new(0, -thick / 2, 0),
						Color = color,
						Material = material,
					}, street)
				end
				prev = here
			end
			-- Round joint so corners have no gaps.
			local corner = prev :: Vector3
			newPart({
				Name = "Joint",
				Shape = Enum.PartType.Cylinder,
				Size = Vector3.new(thick, width, width),
				CFrame = CFrame.new(corner - Vector3.new(0, thick / 2, 0)) * CFrame.Angles(0, 0, math.rad(90)),
				Color = color,
				Material = material,
			}, street)
		end
		street.Parent = folder
		if n % 50 == 0 then
			task.wait()
		end
	end
end

----------------------------------------------------------------- buildings

local WALL_COLORS = {
	Color3.fromRGB(226, 220, 206),
	Color3.fromRGB(190, 196, 186),
	Color3.fromRGB(168, 176, 182),
	Color3.fromRGB(214, 200, 172),
	Color3.fromRGB(150, 160, 150),
	Color3.fromRGB(236, 236, 230),
	Color3.fromRGB(122, 136, 150),
	Color3.fromRGB(200, 184, 160),
}
local ROOF_COLORS = { Color3.fromRGB(64, 64, 68), Color3.fromRGB(92, 80, 72), Color3.fromRGB(54, 58, 66) }

local function buildBuildings()
	local folder = Instance.new("Folder")
	folder.Name = "Buildings"
	folder.Parent = world
	local rng = Random.new(42)
	for n, b in data.buildings do
		local cx, cz, w, d, angle, h = b[1], b[2], b[3], b[4], b[5], b[6]
		local ground = math.min(
			heightAt(cx, cz),
			heightAt(cx + w / 2, cz + d / 2),
			heightAt(cx - w / 2, cz - d / 2),
			heightAt(cx + w / 2, cz - d / 2),
			heightAt(cx - w / 2, cz + d / 2)
		)
		-- Footprint angle is measured in the X/Z plane; Roblox Y rotation turns the other way.
		local rot = CFrame.Angles(0, -math.rad(angle), 0)
		local model = Instance.new("Model")
		model.Name = "Building"
		local wallH = h + 2 -- sink 2 studs into the slope
		newPart({
			Name = "Walls",
			Size = Vector3.new(w, wallH, d),
			CFrame = CFrame.new(cx, ground - 2 + wallH / 2, cz) * rot,
			Color = WALL_COLORS[rng:NextInteger(1, #WALL_COLORS)],
			Material = Enum.Material.SmoothPlastic,
		}, model)
		-- Simple gable roof from two wedges along the long side.
		local roofColor = ROOF_COLORS[rng:NextInteger(1, #ROOF_COLORS)]
		local long, short = math.max(w, d), math.min(w, d)
		local roofH = math.min(short * 0.35, 10)
		local along = if d > w then CFrame.Angles(0, math.rad(90), 0) else CFrame.identity
		local top = CFrame.new(cx, ground + h + roofH / 2, cz) * rot * along
		for side = -1, 1, 2 do
			local wedge = Instance.new("WedgePart")
			wedge.Anchored = true
			wedge.Size = Vector3.new(long + 1, roofH, short / 2 + 0.5)
			wedge.CFrame = top
				* CFrame.new(0, 0, side * (short / 4 + 0.25))
				* CFrame.Angles(0, if side > 0 then math.pi else 0, 0)
			wedge.Color = roofColor
			wedge.Material = Enum.Material.Slate
			wedge.Parent = model
		end
		model.Parent = folder
		if n % 200 == 0 then
			task.wait()
		end
	end
end

----------------------------------------------------------------- trees and signs

local function buildTrees()
	local folder = Instance.new("Folder")
	folder.Name = "Trees"
	folder.Parent = world
	for n, t in data.trees do
		local x, z, s = t[1], t[2], t[3]
		local y = heightAt(x, z)
		local model = Instance.new("Model")
		model.Name = "Fir"
		newPart({
			Name = "Trunk",
			Size = Vector3.new(2 * s, 10 * s, 2 * s),
			CFrame = CFrame.new(x, y + 5 * s - 1, z),
			Color = Color3.fromRGB(92, 64, 46),
			Material = Enum.Material.Wood,
		}, model)
		for layer = 0, 2 do
			local size = (16 - layer * 4) * s
			newPart({
				Name = "Needles",
				Shape = Enum.PartType.Ball,
				Size = Vector3.new(size, size * 1.3, size),
				CFrame = CFrame.new(x, y + (12 + layer * 8) * s, z),
				Color = Color3.fromRGB(38, 82 + layer * 8, 50),
				Material = Enum.Material.Grass,
				CanCollide = layer == 0,
			}, model)
		end
		model.Parent = folder
		if n % 300 == 0 then
			task.wait()
		end
	end
end

local function buildSigns()
	local folder = Instance.new("Folder")
	folder.Name = "Signs"
	folder.Parent = world
	for _, place in data.places do
		local y = heightAt(place.x, place.z)
		local post = newPart({
			Name = place.name,
			Size = Vector3.new(14, 7, 1),
			CFrame = CFrame.new(place.x, y + 6, place.z),
			Color = Color3.fromRGB(44, 92, 60),
			Material = Enum.Material.Wood,
		}, folder)
		for _, face in { Enum.NormalId.Front, Enum.NormalId.Back } do
			local gui = Instance.new("SurfaceGui")
			gui.Face = face
			gui.PixelsPerStud = 40
			local label = Instance.new("TextLabel")
			label.Size = UDim2.fromScale(1, 1)
			label.BackgroundTransparency = 1
			label.TextScaled = true
			label.Font = Enum.Font.GothamBold
			label.TextColor3 = Color3.new(1, 1, 1)
			label.Text = place.name
			label.Parent = gui
			gui.Parent = post
		end
		newPart(
			{
				Name = "Leg",
				Size = Vector3.new(1, 6, 1),
				CFrame = CFrame.new(place.x, y + 1, place.z),
				Color = Color3.fromRGB(70, 50, 36),
			},
			folder
		)
	end
end

----------------------------------------------------------------- spawn, lighting, players

local function pickSpawn(): Vector3
	-- Spawn on Lakeland Hills Way if the map has it, otherwise the middle of the map.
	for _, road in data.roads do
		if string.find(string.lower(road.name), "lakeland hills") then
			local p = road.pts[math.max(1, #road.pts // 2)]
			return Vector3.new(p[1], heightAt(p[1], p[2]), p[2])
		end
	end
	return Vector3.new(0, heightAt(0, 0), 0)
end

local function setupLighting()
	Lighting.ClockTime = 14.5
	Lighting.Brightness = 2
	Lighting.OutdoorAmbient = Color3.fromRGB(140, 140, 150)
	local atmosphere = Lighting:FindFirstChildOfClass("Atmosphere") or Instance.new("Atmosphere")
	atmosphere.Density = 0.32
	atmosphere.Haze = 1.4
	atmosphere.Color = Color3.fromRGB(200, 210, 220)
	atmosphere.Parent = Lighting
	Terrain.WaterColor = Color3.fromRGB(46, 84, 96)
	Terrain:SetMaterialColor(Enum.Material.Grass, Color3.fromRGB(86, 124, 66))
	Terrain:SetMaterialColor(Enum.Material.LeafyGrass, Color3.fromRGB(62, 98, 52))
end

local function build()
	workspace:SetAttribute("LoadingStatus", "Shaping the hills…")
	buildTerrain()
	workspace:SetAttribute("LoadingStatus", "Paving the streets…")
	buildRoads()
	workspace:SetAttribute("LoadingStatus", "Building houses…")
	buildBuildings()
	workspace:SetAttribute("LoadingStatus", "Planting trees…")
	buildTrees()
	buildSigns()
	world.Parent = workspace

	local spawnPoint = pickSpawn()
	local spawn = Instance.new("SpawnLocation")
	spawn.Anchored = true
	spawn.Size = Vector3.new(6, 1, 6)
	spawn.Transparency = 1
	spawn.CanCollide = false
	spawn.Neutral = true
	spawn.Position = spawnPoint + Vector3.new(0, 4, 0)
	spawn.Parent = workspace
	workspace.FallenPartsDestroyHeight = -500
end

local existing = workspace:FindFirstChild("LakelandHills")
if not existing then
	setupLighting()
	build()
end
workspace:SetAttribute("MapReady", true)

Players.CharacterAutoLoads = true
for _, player in Players:GetPlayers() do
	if not player.Character then
		player:LoadCharacter()
	end
end
