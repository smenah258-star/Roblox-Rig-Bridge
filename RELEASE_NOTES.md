# Roblox Rig Bridge 1.2.0 · Timeline Events

Place a marker at the frame where a character pulls a lever. Bind it to a server function that opens a door. If the timing changes, move the marker and send the animation again. The same handler now runs at the new frame.

- **Timeline events** run once per server marker per playback. Local cues can target animation viewers or players using the shot camera. Stopping the scene cancels pending events.
- **Studio preview** lets you jump to a marker without running game code. Playback keeps the hold after the last animation key.
- **Scene management** supports updates, renaming, duplication and deletion with confirmation. Updates preserve the scene ID, settings, trigger code and `Play` RemoteEvent. This release fixes a `Play` conflict on repeated updates of 1.1.0 scenes.

Install both assets below. Use `RobloxRigBridge-1.2.0.rbxmx` in Studio and `roblox_rig_bridge-1.2.0.zip` in Blender. Existing scenes without events still work. To add or retime events, choose **Send animation to Studio** in Blender, then **Update scene** in Studio.

[Installation](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.2.0/README.md) · [API and examples](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.2.0/TIMELINE.md) · [Changelog](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.2.0/CHANGELOG.md)

## Русский

Поставьте маркер на кадре, где персонаж тянет рычаг, и привяжите к нему серверную функцию открытия двери. Если момент изменится, передвиньте маркер и отправьте анимацию заново. Та же функция сработает на новом кадре.

- Каждый **серверный маркер** срабатывает один раз за показ. Локальные эффекты можно включать у зрителей анимации или у игроков с активной камерой сцены. Остановка отменяет оставшиеся события.
- В **предпросмотре Studio** можно перейти к кадру маркера без запуска игрового кода. Пауза после последнего ключа сохраняется.
- Сцены можно переименовывать, дублировать и удалять с подтверждением. **Обновление сцены** сохраняет ID, настройки, код запуска и RemoteEvent `Play`. Исправлен конфликт с `Play` при повторном обновлении сцен из 1.1.0.

Установите оба компонента из файлов ниже. Для Studio нужен `RobloxRigBridge-1.2.0.rbxmx`, для Blender — `roblox_rig_bridge-1.2.0.zip`. Старые сцены без событий продолжают работать. После добавления или переноса маркера нажмите **Отправить анимацию в Studio** в Blender, затем **Обновить сцену** в Studio.

[Установка](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.2.0/README.ru.md) · [API и примеры](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.2.0/TIMELINE.ru.md) · [Список изменений](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.2.0/CHANGELOG.md)
