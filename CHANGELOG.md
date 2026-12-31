# Changelog

## 1.6.0 · Lighting & VFX Update

[Release notes](RELEASE_NOTES.md) · [All changes](CHANGES_1.6.0.md) · [Все изменения](CHANGES_1.6.0.ru.md) · [First shot](FIRST_SHOT.md) · [Первый эффект](FIRST_SHOT.ru.md)

> [!WARNING]
> Version 1.6.0 may still have many bugs. Start with a small test scene and back up your files. В 1.6.0 ещё может быть много ошибок. Сохраните копии файлов и начните с небольшой сцены.

- Keep BillboardGui and SurfaceGui effects attached to the active camera visible during **Play without UI**. Show timed event names alongside the Edit preview clock without running game scripts.
- Preserve the pivot of animated models across replication in F5. Capture loose part offsets on import or when upgrading an existing result with **Save for in-game playback**. Apply them only to private display copies.
- Link individual Viewers and Camera markers to local BindableEvents in Studio. Preserve links on retiming and prevent slow initial setup from swallowing early cues.
- Keep Blender object properties and standard animation channel names in English in both interface languages.
- Show current folder counts in Studio. Report automatically included lamps and effects separately on transfer and list the first six nested VFX paths in the log.
- Speed up viewport navigation with the Roblox sidebar open. Reuse scene lookups and particle positions on a stationary frame while beams and trails continue to follow the view.
- Keep the Studio horizon automatically when the reference model is tilted or turned. **Update** also corrects unmodified scene origins. Authored local tracks and gameplay placement keep their original coordinate system.
- Include a bounded Terrain surface in Exact OBJ. Set the area around the shot or a selected point, preview the ground and water separately in Blender and refresh the meshes without duplicating them.

- Load accessible Studio effect images into Blender automatically and pack them into the saved file. Preview flipbooks, spinning particles, additive blending, scrolling beams and textured trails. Keep procedural previews for unavailable images.
- Scrub approximate particles, beams and trails directly in Blender. Refresh motion for constraints or IK when needed. The viewport toggle leaves exports unchanged.
- Create an editable four-emitter impact in Studio. Trigger groups with one Blender marker, stagger layers, set counts and durations, or override a single burst. Returning takes preserve group markers and individual keys.
- Animate ParticleEmitter, Beam and Trail timing in Blender. Place one-shot bursts with Timeline markers and animate rate, beam widths or trail lifetime with native keys. Studio keeps the original visual settings and attachment endpoints.
- Move a newly imported light relative to its Attachment or Bone with G and R. Alt-G and Alt-R reset its local offset. A lamp can move independently of other effects on the same mount.

- Select animated objects at the top of the cutscene panel. Use Blender transforms and keying for props. Studio and Blender distinguish lamps from global Lighting and Atmosphere.
- Add and edit ID cues through the Dope Sheet marker menu. Click a cue's frame to select its marker or linked strip.
- Preserve hard camera cuts on isolated adjacent keys and Constant interpolation in cutscenes and single-rig camera exports.
- Resolve duplicate MTL names using part IDs when possible. Both OBJ importers offer options to retain Blender materials and move a flat export into its own folder.
- The Blender cutscene panel follows the selected light, atmosphere, prop or camera. Organize light channels without inserting keyframes and key one field with **I**. The sound panel explains which app plays ID markers.

- Choose **Play without UI** in the Studio F5 panel to hide the interface for your own preview. Press **F1** to restore it during playback, or let the shot finish.
- Update saved cutscenes from older releases without mistaking a previous version of the timeline for user code. Preserve edited modules and nested content. Actor names no longer hide playback objects such as `Bindings` or `Play`.
- Click **Rename** with an empty field to edit the current name. Confirm with **Enter** or **Save name**. Long names now leave room for the copy suffix.
- R6 IK hands can stay in place or follow the torso. Select both ends to move and rotate a bent limb together. Use **Update R6 controls** on a rig generated with 1.5.0.
- Studio now plays cutscene preview sounds through the plugin window in Edit mode. In-game audio still uses SoundService.
- Toggle relationship lines in the current Blender viewport. Playing a cutscene from a paused Studio preview now preserves face decal transparency.
- Choose **Add to or update in Blender** in Studio, then **Add missing** or **Update** on the matching Blender shot. Existing animation is preserved. Sources keep stable visual IDs between Studio sessions.
- [Lighting and Sounds](LIGHTING.md) are separate Studio categories. Add imported lamps, existing Lighting and Atmosphere settings and sound markers to an open Blender cutscene while preserving its animation. Create lamps in Studio and animate their properties and attachments in Blender.
- [Timeline audio](TIMELINE.md#hear-an-id-marker-in-blender) uses local files first. For missing files, Studio can play selected, loaded Sounds in sync with Blender. The bridge sends timing and cue metadata. Audio files, file paths and keys stay out of the cutscene package.
- Studio detects a shifted cutscene model before updating or previewing it. Finishing a preview or losing its temporary copy restores the originals. Reloading the plugin recovers saved visibility values from surviving preview folders.

### Русский

- Панель кат-сцены в Blender показывает настройки выбранной лампы, атмосферы, предмета или камеры. Каналы света можно открыть без записи ключей. Для ключа одного параметра нажмите **I** над полем. В панели звука указано, где можно услышать маркер по ID.

- В панели F5 появилась кнопка **Пуск без интерфейса**. Интерфейс скрывается только у вас. Нажмите **F1**, чтобы вернуть его во время просмотра, или дождитесь конца сцены.
- При обновлении кат-сцены из старой версии плагин распознаёт прежние служебные модули и сохраняет ручные изменения. Имена персонажей больше не перекрывают служебные объекты `Bindings` и `Play`.
- Нажмите **Переименовать** с пустым полем, введите новое имя и нажмите **Enter** или **Сохранить имя**. При дублировании длинного названия остаётся место для номера копии.
- Кисти IK на R6 можно оставить на месте или двигать за торсом. Выделите обе рамки, чтобы переместить или повернуть согнутую конечность целиком. Для рига из 1.5.0 нажмите **Обновить контроллеры R6**.
- В режиме редактирования Studio звук предпросмотра теперь воспроизводится через окно плагина. В игре по-прежнему используется SoundService.
- В Blender можно скрыть пунктирные линии связей в текущем окне 3D. При запуске игры из приостановленного предпросмотра Studio сохраняется исходная прозрачность лица.
- В Studio нажмите **Дополнить или обновить в Blender**. В той же сцене Blender можно добавить забытые объекты или заодно обновить статичные детали. Анимация сохраняется, идентификаторы деталей переживают перезапуск Studio.
- В Studio появились категории [Освещение и Звуки](LIGHTING.ru.md). В уже открытую кат-сцену Blender можно добавить лампы, настройки Lighting и Atmosphere и звуковые маркеры с сохранением анимации. Лампы создаются в Studio, их параметры и привязки анимируются в Blender.
- [Звук на таймлайне](TIMELINE.ru.md#как-услышать-маркер-по-id-в-blender) работает с локальными файлами. Если файла нет, Studio может воспроизвести выбранный загруженный Sound по таймлайну Blender. Мост передаёт время и параметры маркеров. Аудиофайлы, пути и ключи доступа в пакет сцены не попадают.
- Studio обнаруживает сдвиг модели до обновления и предпросмотра. При завершении показа и удалении временной копии плагин возвращает видимость оригиналов. При перезагрузке он восстанавливает её из уцелевших временных папок.

## 1.5.0 · Automatic Control Rig & Timeline Sounds

This release follows 1.3.0 directly.

- Generate Blender controls for standard R6 and R15 imports. Switch IK/FK per limb, adjust both ends of an R6 limb and twist it around its length. R15 controls account for sideways shoulder offsets and keep the elbow and knee hinges aligned. IK hands can stay put or follow the torso.
- Change an attached prop's grip directly in the viewport. IK controls resolve to the exported body part so attachments survive IK/FK switches, handoffs and release.
- Transfer available SurfaceAppearance maps and classic clothing on supported R6 blocks. Pack available OBJ material images and retain bridge textures when the OBJ has no usable image.
- Schedule up to 256 sounds per cutscene using Roblox audio IDs, timeline markers or linked Blender sound strips. Choose the animation or camera audience, adjust volume, trim and offset. Preview and game playback handle seeking and cleanup. Local audio files and paths stay on the author’s computer.
- Install both 1.5.0 components. Refresh the generated playback scripts for saved scenes. [Control rig guide](CONTROLS.md) · [Timeline sounds](TIMELINE.md#timeline-sounds).

### Русский

Версия 1.5.0 выходит сразу после 1.3.0.

- В Blender появились контроллеры для стандартных R6 и R15. Режим IK/FK выбирается для каждой конечности. На R6 можно двигать обе рамки и поворачивать блок вокруг его оси. На R15 учтено смещение плеч, выровнены оси локтей и коленей. Кисти IK можно оставить на месте или двигать вместе с торсом.
- Хват прикреплённого предмета можно подгонять прямо в окне 3D. Мост связывает контроллер с частью тела Roblox, поэтому предмет остаётся в руке при смене IK/FK. Можно передать предмет и отпустить его на нужном кадре.
- Улучшена передача доступных карт SurfaceAppearance и классической одежды для поддерживаемых блочных R6. При импорте OBJ доступные изображения упаковываются в проект. Если у OBJ нет подходящей картинки, сохраняется текстура из моста.
- В кат-сцену можно добавить до 256 звуков через ID Roblox, маркеры и связанные аудиоклипы Blender. Настраиваются зрители, громкость, обрезка и смещение. Воспроизведение учитывает перемотку и остановку. Файлы и пути к ним остаются на компьютере автора.
- Установите обе части 1.5.0. Для сохранённых сцен обновите игровые скрипты. [Контроллеры](CONTROLS.ru.md) · [Звуки](TIMELINE.ru.md#звуки-на-таймлайне).

## 1.3.0 · Performance & Optimization

- Keep both ends of identical holds while sampling cutscenes. Preserve the shared grid at sparse camera cuts, attachment changes and scale keys. Moving samples retain their precision.
- Blender can evaluate up to 36,001 scene samples if each resulting track fits 10,000 keys and the package fits 30 MiB. These limits still apply to dense motion.
- Reuse bind matrices during export and share the sampled tracks between the client animation and camera passes.
- Keep shared skeletons connected across MeshParts in edit previews, standalone clips and client playback. Update the in-game scripts for a saved cutscene with **Set up in-game trigger**.
- Give **Exact OBJ** its own single-rig button and reuse the sent rest pose. Standalone rigs and cameras now compact identical holds. Imported rigs can use animated external controls or NLA without a local Action.
- Reduce scene updates during free camera navigation. Keep equivalent Euler and quaternion rotations continuous when recording a new pose. Standalone camera export restores the original subframe.
- В Blender сокращены повторы внутри пауз. Сохранены границы движения, переключения камеры, привязки и события. Если после сокращения каждая дорожка укладывается в 10 000 ключей, доступен расчёт до 36 001 отсчёта на сцену. Лимит пакета остаётся 30 МиБ.
- Проигрыватель использует один расчёт дорожек для персонажей и камеры. [Измерения и ограничения](PERFORMANCE.ru.md).
- Общий скелет нескольких MeshPart остаётся связанным в предпросмотре и игре. Для сохранённой кат-сцены обновите игровые скрипты кнопкой **Настроить запуск в игре**.
- В режиме одного рига у **Точного OBJ** появилась отдельная кнопка. Сохраняется поза на момент отправки. Можно экспортировать движение с внешнего контроллера или из NLA без активного Action на риге. При экспорте рига и камеры убираются повторы внутри пауз.
- Сокращено число пересчётов при управлении свободной камерой. При записи новой позы учитываются эквивалентные углы и знаки кватернионов. Экспорт отдельной камеры восстанавливает исходный подкадр.

## 1.2.0 · Timeline Events

### Added

- Blender timeline markers with stable IDs, repeatable names, per-scene isolation and server, animation-viewer and camera channels. Studio shows marker times and seeks in preview without calling game code.
- Server-side `Events` handlers, `OnClientEvent` subscriptions and explicit late admission through `shot.AddViewer`. Each run owns its cursor and token. [English guide](TIMELINE.md).
- In-place scene updates, duplication, renaming, deletion with confirmation and a shortcut for selecting an imported scene in Play Test.

### Fixed

- Keep the final hold and dispatch events after the last motion key. Validate and store event-bearing scenes as v3, preserve v2 compatibility and report outdated importers before transfer.
- Preserve the scene ID, result folder, `Play` RemoteEvent, trigger code and bindings on update. Restore the previous version if an import fails.
- Fix the `Name conflict with user content: Play` error on repeated updates of scenes imported with 1.1.0. A single legacy remote is reused without taking ownership of it. Conflicting scripts and duplicate remotes still block the update.

### Изменения в 1.2.0

- Маркеры Blender запускают серверные обработчики или локальные эффекты для зрителей анимации и камеры. В Studio можно перейти к кадру события без вызова игрового кода. Зрителя можно подключить во время показа.
- При обновлении сохраняются ID, настройки, привязки и код запуска. Если импорт прерван ошибкой, прежняя версия остаётся доступной. Добавлены дублирование и удаление с подтверждением, упрощены переименование и выбор сцены для теста.
- Исправлен конфликт с `Play` при повторном обновлении сцен из 1.1.0. Сохраняется прежний RemoteEvent. Если имя занято скриптом или найдено несколько таких событий, обновление останавливается.
- Восстановлена пауза после последнего ключа. Сцены без событий используют формат v2, с событиями — v3. [Руководство на русском](TIMELINE.ru.md).

## 1.1.0

### Added

- Animate positive XYZ scale on rigid props in Blender, including held and released items. Preserve explicit scale keys at larger export steps. Scale part sizes, offsets and attachment positions around the original pivot during Studio preview and in-game playback.
- Select complete Studio error messages from the activity log and copy them with Ctrl+C or Cmd+C.

### Fixed

- Connect through `http://localhost:32191` when Studio blocks the previous numeric loopback address. Existing custom endpoints are preserved.
- Prevent Blender from translating Rig Bridge captions and menu entries a second time. Keep user-provided object and bone names intact when switching languages.

### Compatibility

Update both components and reimport clips with prop size keys. The optional `scale` field defaults to the original size. Floor fitting accounts for changing dimensions. Import checks unsupported shear and part sizes before replacing the previous animation.

### Что изменилось в 1.1.0

- Добавлены ключи масштаба предметов без скелета и выделение полного текста ошибок Studio для копирования.
- Исправлены подключение через локальный адрес и повторный перевод английских элементов интерфейса аддона.
- Для воспроизведения новых ключей масштаба обновите обе части моста и заново импортируйте анимацию в Studio.

## 1.0.0

Initial public release package.

- Transfer Motor6D rigs, supported skinned geometry and scene references between Studio and Blender over a local HTTP connection.
- Export rig animation, camera motion and multi-actor cutscenes with animated props, attachments, field of view and root motion.
- Preview imported results and use the server-side Luau playback API with original, player-relative or anchor-relative placement, automatic floor clearance or manual offsets.
- Preserve authored height at the original location by default. Exclude fully submerged tracks from floor fitting and keep nested prop parts aligned during editing and playback.
- Configure animation and camera recipients separately. Reuse the same shot with different runtime anchors.
- Default to English, support Russian and keep user-provided names intact.
- Retain encoded cinematic snapshots for repeated HTTP requests, avoid copying request-owned geometry twice and check the Blender keymap on registration and file load.
- Ship public source, neutral fixtures, bilingual setup instructions and verified Studio and Blender installers. The transport remains version 1 and the cinematic schema remains version 2.
