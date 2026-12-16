-- Copied automatically to ServerScriptService after a cinematic import.
-- Скрипт обновляется автоматически. Меняйте настройки в RobloxRigBridgeTriggers/<имя сцены>.
-- Call CinematicService.Trigger(player, sceneName, options) from your server event handler.
-- See ServerScriptService/RobloxRigBridgeTriggers/<scene> for all three modes and RemoteEvent examples.
local root=game:GetService("ReplicatedStorage"):WaitForChild("RobloxRigBridge")
require(root:WaitForChild("CinematicService")).Init()
