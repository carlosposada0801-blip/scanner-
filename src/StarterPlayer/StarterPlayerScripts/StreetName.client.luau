-- Shows the name of the street you're standing on, like a sign at the top of the screen.
local Players = game:GetService("Players")

local player = Players.LocalPlayer

local gui = Instance.new("ScreenGui")
gui.Name = "StreetName"
gui.ResetOnSpawn = false

local label = Instance.new("TextLabel")
label.AnchorPoint = Vector2.new(0.5, 0)
label.Position = UDim2.new(0.5, 0, 0, 12)
label.Size = UDim2.fromOffset(360, 40)
label.BackgroundColor3 = Color3.fromRGB(28, 104, 60) -- street-sign green
label.BorderSizePixel = 0
label.Font = Enum.Font.GothamBold
label.TextSize = 22
label.TextColor3 = Color3.new(1, 1, 1)
label.Visible = false
label.Parent = gui
local corner = Instance.new("UICorner")
corner.CornerRadius = UDim.new(0, 6)
corner.Parent = label
local stroke = Instance.new("UIStroke")
stroke.Color = Color3.new(1, 1, 1)
stroke.Thickness = 2
stroke.ApplyStrokeMode = Enum.ApplyStrokeMode.Border
stroke.Parent = label

-- Map data credit (required by the OpenStreetMap license).
local credit = Instance.new("TextLabel")
credit.AnchorPoint = Vector2.new(1, 1)
credit.Position = UDim2.new(1, -8, 1, -4)
credit.Size = UDim2.fromOffset(300, 16)
credit.BackgroundTransparency = 1
credit.Font = Enum.Font.Gotham
credit.TextSize = 12
credit.TextXAlignment = Enum.TextXAlignment.Right
credit.TextColor3 = Color3.new(1, 1, 1)
credit.TextTransparency = 0.3
credit.Text = "Map data © OpenStreetMap contributors"
credit.Parent = gui

gui.Parent = player:WaitForChild("PlayerGui")

local params = RaycastParams.new()
params.FilterType = Enum.RaycastFilterType.Exclude

while true do
	task.wait(0.3)
	local character = player.Character
	local root = character and character:FindFirstChild("HumanoidRootPart")
	local name = nil
	if root then
		params.FilterDescendantsInstances = { character }
		local hit = workspace:Raycast(root.Position, Vector3.new(0, -12, 0), params)
		local street = hit and hit.Instance.Parent
		if street then
			local attr = street:GetAttribute("Street")
			if attr and attr ~= "" then
				name = attr
			end
		end
	end
	if name then
		label.Text = name
		label.Visible = true
	end
	-- Keep the last street showing while on grass or in a driveway; hide only off the map.
	if not root then
		label.Visible = false
	end
end
