-- Optional diagnostic LocalScript. Use only in StarterPlayerScripts in a disposable test place.
local RunService = game:GetService("RunService")
if not RunService:IsStudio() or not RunService:IsClient() then return end
local Stats = game:GetService("Stats")
local Players = game:GetService("Players")
local remote = game:GetService("ReplicatedStorage"):WaitForChild("RobloxRigBridge"):WaitForChild("PlayCinematic")
local active = {}

local function memory()
    local ok, value = pcall(Stats.GetTotalMemoryUsageMb, Stats)
    return if ok then string.format("%.1f MB", value) else "unavailable"
end

local function finish(token, reason)
    local run = active[token]
    if not run then return end
    active[token] = nil
    run.connection:Disconnect()
    local fps = "no complete frame intervals"
    if run.frames > 1 and run.last > run.first then
        fps = string.format("%.2f FPS", (run.frames - 1) / (run.last - run.first))
    end
    print(("[RRB profiler] %s | %s | %s | %d frames | %s | process memory %s -> %s"):format(
        Players.LocalPlayer.Name, run.name, tostring(reason), run.frames, fps, run.before, memory()))
end

remote.OnClientEvent:Connect(function(command, result, anchor, start, token)
    if command == "stop" then
        finish(result, start)
    elseif command == "start" and not active[token] then
        local run = {name = if result then result.Name else "Clip", frames = 0, before = memory()}
        active[token] = run
        run.connection = RunService.RenderStepped:Connect(function()
            if run.frames == 0 and workspace:GetServerTimeNow() < start then return end
            local now = os.clock()
            run.first = run.first or now
            run.last = now
            run.frames += 1
        end)
    end
end)
script.Destroying:Connect(function()
    for token in active do finish(token, "Profiler removed") end
end)
print("[RRB profiler] Ready. Play a cutscene in Studio.")
