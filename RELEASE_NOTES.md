# Roblox Rig Bridge 1.1.0

[English guide and features](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.1.0/README.md) · [Возможности и установка на русском](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.1.0/README.ru.md)

Roblox Rig Bridge connects Roblox Studio and Blender for realistic cutscenes and character animation. **Blender is the animation editor.** The bridge helps you stage shots, transfer data, preview the result and play it in game. It has no standalone animation editor.

## What changed in 1.1.0

### Added

- **Prop size keyframes.** In Blender, choose **Moving props → Animate**. Use **S** and **Key pose**, or edit **Scale** to key individual axes. Rigid props keep their size animation when picked up, passed between hands or released. Studio preview and game playback scale the parts around their shared pivot.
- **Copyable Studio errors.** Choose **Connection and activity → Select error to copy** and press **Ctrl+C** or **Cmd+C** to copy all lines.

### Fixed

- **Studio connection.** The plugin now uses `http://localhost:32191` for versions of Studio that reject the numeric loopback address. The connection stays on your computer.
- **Blender language.** Selecting English keeps Rig Bridge labels and dropdowns in English even when Blender is in Russian. Object and bone names such as `Head` stay as entered.

## What you can build

- **Studio** — Set up rigs, props and scenery. Preview individual animations or complete cutscenes.
- **Blender** — Animate multiple characters, attach a prop to a bone, pass it to a second character and key camera modes and field of view.
- **In game** — Reuse a shot at the original location, at a player or at a marker. Choose animation and camera viewers separately. Playback uses the Luau scripts saved in your place.

## Install or update

Download both installers under **Assets**. The source archives contain the repository.

| File | How to use it |
| --- | --- |
| `RobloxRigBridge-1.1.0.rbxmx` | Replace the old copy in Studio’s local Plugins Folder and restart Studio. |
| `roblox_rig_bridge-1.1.0.zip` | Choose **Install from Disk** in Blender 4.2 or later. Keep the ZIP intact and restart Blender. |
| `SHA256SUMS` | Verify both downloads against the SHA-256 checksums. |

Reimport animations with size keys to update the playback scripts. Existing clips without size keys keep their original dimensions. Use positive scale on props without a skeleton. Use uniform scale if rotated parts would shear.

Background checks ran on Blender 5.3.1. Luau tests simulate multiplayer clients. Check the result in your own Studio place before shipping.

## Что изменилось в 1.1.0

**Roblox Rig Bridge помогает создавать реалистичные кат-сцены.** Полноценным редактором анимации служит Blender. Мост связывает его с Roblox Studio, помогает поставить сцену и переносит результат в игру.

- **Масштаб предметов.** У предметов без скелета можно анимировать размер, в том числе в руке и после отпускания. Выберите **Подвижные предметы → Анимировать**, нажмите **S** и запишите **Ключ позы**. Поле **Масштаб** ставит ключ автоматически.
- **Копирование ошибок.** В Studio нажмите **Связь и журнал → Выделить ошибку для копирования**, затем **Ctrl+C** или **Cmd+C**.
- **Подключение.** Studio обращается к Blender через `localhost`. Это исправляет ошибку на версиях Studio, которые блокируют числовой адрес локального сервера.
- **Английский интерфейс.** Исправлен повторный перевод подписей и списков при русском интерфейсе Blender. Названия объектов и костей остаются исходными.

Обновите обе части моста и перезапустите обе программы. Анимации с ключами масштаба заново импортируйте в Studio, чтобы обновить скрипты воспроизведения.

[Full changelog / Все изменения](https://github.com/smenah258-star/Roblox-Rig-Bridge/compare/v1.0.0...v1.1.0)
