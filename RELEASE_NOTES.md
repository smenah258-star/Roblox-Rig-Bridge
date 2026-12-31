# Roblox Rig Bridge 1.6.0 · Lighting & VFX

[English guide](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/FIRST_SHOT.md) · [Руководство на русском](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/FIRST_SHOT.ru.md) · [All changes](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/CHANGES_1.6.0.md) · [Все изменения](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/CHANGES_1.6.0.ru.md)

> [!WARNING]
> **1.6.0 may still contain many bugs.** Small, less demanding cutscenes are generally less likely to run into issues. Save copies of your Studio place and Blender file before upgrading. Check a short section in F5 before committing to a long recording.
>
> **В 1.6.0 ещё может быть много ошибок.** В небольших и менее требовательных кат-сценах вероятность проблем обычно ниже. Сохраните копии плейса и файла Blender перед обновлением. Проверьте короткий фрагмент в F5 до записи всей сцены.

## Downloads · Скачать

| Application | File | Installation |
| --- | --- | --- |
| Roblox Studio | [RobloxRigBridge-1.6.0.rbxmx](https://github.com/smenah258-star/Roblox-Rig-Bridge/releases/download/v1.6.0/RobloxRigBridge-1.6.0.rbxmx) | Plugins → Plugins Folder |
| Blender 4.2+ | [roblox_rig_bridge-1.6.0.zip](https://github.com/smenah258-star/Roblox-Rig-Bridge/releases/download/v1.6.0/roblox_rig_bridge-1.6.0.zip) | Edit → Preferences → Install from Disk |
| SHA-256 | [SHA256SUMS](https://github.com/smenah258-star/Roblox-Rig-Bridge/releases/download/v1.6.0/SHA256SUMS) | Optional file verification · Проверка файлов |

## What you can do now

- **Time an impact with one marker.** Select a part or Attachment in Studio and choose **VFX → + Create impact**. Send the scene to Blender, open **Animated objects → VFX** and press **▶** at the contact frame. Scrub the result, adjust smoke delay and edit each emitter. [Groups, Beam, Trail, texture previews and flipbooks](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/LIGHTING.md#vfx).
- **Light the shot.** Animate PointLight, SpotLight, SurfaceLight, Lighting and Atmosphere. Use **G** and **R** for a lamp on an Attachment or Bone. Hover over **Brightness** and press **I** to key just that field. [Lighting guide](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/LIGHTING.md).
- **Bring in just the terrain you need.** Choose the area around the action, export **Exact OBJ** and attach it in Blender. Ground and water are separate references. You can also organize the OBJ and textures in their own folder. [Terrain walkthrough](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/TERRAIN.md).
- **Link a marker to an existing effect.** In Studio, select its BindableEvent and click **Link** next to a Viewers or Camera event. Edit mode shows the cue by the clock. F5 runs the client effect. **Play without UI** keeps camera-local sprite layers visible. Press **F1** to restore the HUD. [Events and audio ID preview](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/TIMELINE.md).
- **Keep animating while the scene changes.** Add missing objects to an existing shot, choose animated objects at the top of the sidebar and edit sound markers in the Dope Sheet. [Update a shot](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/README.md#add-to-an-existing-blender-cutscene-from-studio) · [R6 and R15 IK hands](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/CONTROLS.md).

Fixes include camera cuts, vehicle placement in F5, scene orientation, OBJ materials, preview cleanup, older project upgrades, first-frame events and Blender viewport responsiveness.

### Upgrading

1. Install both files above. Keep one copy of the Studio plugin and install the Blender ZIP as downloaded. Restart both apps.
2. For a saved cutscene, stop Play mode and click **Save for in-game playback** in Studio. To include new tracks or camera cuts, send the animation again and choose **Update scene**.
3. Blender approximates Roblox VFX and uses procedural previews when textures are unavailable. An audio ID alone does not provide audio in Blender. Use a local file or a loaded Sound in Studio. Test the final result in F5.

## Что нового

- **Взрыв одним маркером.** Выделите деталь или Attachment в Studio и нажмите **Эффекты → + Создать взрыв**. Отправьте сцену в Blender. На кадре попадания откройте **Анимируемые объекты → VFX** и нажмите **▶** у группы. Перемотайте таймлайн, настройте задержку дыма и отдельные слои. [Частицы, Beam, Trail, текстуры и Flipbook](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/LIGHTING.ru.md#vfx).
- **Свет и атмосфера.** Анимируйте PointLight, SpotLight, SurfaceLight, Lighting и Atmosphere. Лампу на Attachment или Bone можно перемещать и вращать через **G** и **R**. Нажмите **I** над **Brightness**, чтобы поставить ключ только на яркость. [Руководство по свету](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/LIGHTING.ru.md).
- **Рельеф вокруг места действия.** Выберите участок, нажмите **Точный OBJ** и подключите файл в Blender. Земля и вода переносятся отдельно. OBJ и текстуры можно собрать в одну папку. [Инструкция по Terrain](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/TERRAIN.ru.md).
- **Готовые эффекты по маркеру.** В Studio выделите BindableEvent и нажмите **Связать** у события канала «Зрители» или «Камера». В редакторе у часов появится отметка. В F5 запустится клиентский эффект. При **Пуске без интерфейса** графика внутри камеры остаётся видимой. Клавиша **F1** возвращает интерфейс. [События и прослушивание звуков по ID](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/TIMELINE.ru.md).
- **Обновление без повторного импорта всей сцены.** Добавляйте объекты в начатую анимацию, выбирайте их вверху панели, редактируйте звуковые маркеры в Dope Sheet. [Дополнение сцены](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/README.ru.md#как-дополнить-открытую-сцену-из-studio) · [Кисти IK для R6 и R15](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.6.0/CONTROLS.ru.md).

Среди исправлений — склейки камеры, положение машин в F5, ориентация сцены, материалы OBJ, восстановление объектов после предпросмотра, обновление старых проектов, события первых кадров и задержки при вращении вида в Blender.

### Как обновиться

1. Установите оба файла из таблицы. Оставьте одну копию плагина в Studio. В Blender выберите ZIP без распаковки. Перезапустите обе программы.
2. Для сохранённой кат-сцены завершите F5 и нажмите **Сохранить для игры** в Studio. Чтобы добавить новые дорожки или склейки, отправьте анимацию повторно и выберите **Обновить сцену**.
3. Blender показывает приближённый вид VFX. Если текстура недоступна, остаётся имитация. Для прослушивания звука по ID понадобится локальный файл или загруженный Sound в Studio. Проверьте результат в F5.

[Report a bug · Сообщить об ошибке](https://github.com/smenah258-star/Roblox-Rig-Bridge/issues/new?template=bug_report.md) · [1.5.0 → 1.6.0](https://github.com/smenah258-star/Roblox-Rig-Bridge/compare/v1.5.0...v1.6.0)
