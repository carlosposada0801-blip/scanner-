-- Shows a loading screen while the server builds the neighborhood.
local Players = game:GetService("Players")
local ReplicatedFirst = game:GetService("ReplicatedFirst")

ReplicatedFirst:RemoveDefaultLoadingScreen()

local gui = Instance.new("ScreenGui")
gui.Name = "LoadingScreen"
gui.IgnoreGuiInset = true
gui.DisplayOrder = 100

local bg = Instance.new("Frame")
bg.Size = UDim2.fromScale(1, 1)
bg.BackgroundColor3 = Color3.fromRGB(30, 52, 40)
bg.Parent = gui

local title = Instance.new("TextLabel")
title.Size = UDim2.new(1, 0, 0, 60)
title.Position = UDim2.new(0, 0, 0.4, 0)
title.BackgroundTransparency = 1
title.Font = Enum.Font.GothamBlack
title.TextSize = 44
title.TextColor3 = Color3.new(1, 1, 1)
title.Text = "Lakeland Hills"
title.Parent = bg

local status = Instance.new("TextLabel")
status.Size = UDim2.new(1, 0, 0, 30)
status.Position = UDim2.new(0, 0, 0.4, 70)
status.BackgroundTransparency = 1
status.Font = Enum.Font.Gotham
status.TextSize = 22
status.TextColor3 = Color3.fromRGB(200, 220, 205)
status.Text = "Loading…"
status.Parent = bg

gui.Parent = Players.LocalPlayer:WaitForChild("PlayerGui")

while not workspace:GetAttribute("MapReady") do
	status.Text = workspace:GetAttribute("LoadingStatus") or "Loading…"
	task.wait(0.25)
end
if not Players.LocalPlayer.Character then
	Players.LocalPlayer.CharacterAdded:Wait()
end
gui:Destroy()
