-- Synthetic fixture for server-owned state, timeout and character replacement.
local bridge = require(game:GetService("ReplicatedStorage").RobloxRigBridge.CinematicService)
return function(player, humanoid, state)
    local character = player.Character
    local root = character.HumanoidRootPart
    local pending = false
    return function(amount)
        if pending or state.locked or state.remaining == 0 then return end
        if state.remaining > amount then
            state.remaining -= amount
            return
        end
        local anchored, rotate = root.Anchored, humanoid.AutoRotate
        pending, root.Anchored, humanoid.AutoRotate = true, true, false
        local function finish()
            if not pending then return end
            pending, root.Anchored, humanoid.AutoRotate = false, anchored, rotate
            if character == player.Character then state.remaining = 0 end
        end
        bridge.Trigger(player, "Intro", {
            Mode = "Player", Audience = "All", Camera = player, OnStopped = finish,
        })
    end
end
