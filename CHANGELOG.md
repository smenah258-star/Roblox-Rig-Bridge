# Changelog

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
