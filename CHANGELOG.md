# Changelog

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
