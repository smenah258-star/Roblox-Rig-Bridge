# Roblox Rig Bridge 1.3.0 · Performance & Optimization

Rig Bridge now keeps the first and last keys of an unchanged pose. A character can stay still while another moves, and the static track takes up less space. The same optimization applies to standalone rigs and cameras.

In our reference cutscene, the animation package shrank from **841,335 to 472,348 bytes (43.9%)**. With 16 rigs in continuous motion, the reduction was **13.9%**. Results depend on the scene.

- **Longer timelines.** Blender can evaluate up to 36,001 samples. Each track must still fit 10,000 keys after removing duplicates, and the package must fit 30 MiB. We tested a three-minute scene at 60 FPS with a long hold.
- **Camera.** Free navigation in Blender needs fewer scene updates. Recording a pose handles equivalent rotations to avoid unintended spins. Existing keys stay unchanged.
- **Rig transfer.** The Studio panel has a dedicated **Exact OBJ** button. An imported output rig can use animated external controls or NLA without its own active Action.
- **Playback.** MeshParts sharing a skeleton stay connected in previews and client playback. Camera and animation now reuse the same sampled frame.

### Upgrade

Install both `RobloxRigBridge-1.3.0.rbxmx` and `roblox_rig_bridge-1.3.0.zip`. In Studio, select a saved cutscene and choose **Set up in-game trigger** to refresh the generated gameplay scripts. To shrink its saved animation data, send the animation again from Blender and choose **Update scene** in Studio.

[Installation](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.3.0/README.md#install-130) · [API and examples](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.3.0/TIMELINE.md) · [Changelog](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.3.0/CHANGELOG.md)

## Русский

Если поза не меняется, Rig Bridge оставляет ключи в начале и конце паузы. Пока один персонаж движется, дорожка неподвижного персонажа занимает меньше места. Оптимизация также работает для отдельного рига и камеры.

В контрольной кат-сцене размер пакета анимации сократился **с 841 335 до 472 348 байт (на 43,9%)**. В сцене с 16 непрерывно движущимися ригами экономия составила **13,9%**.

- **Длинные сцены.** Blender может рассчитать до 36 001 отсчёта. После удаления повторов на каждой дорожке должно остаться до 10 000 ключей, размер пакета ограничен 30 МиБ. Проверили трёхминутную сцену с длинной паузой при 60 FPS.
- **Камера.** Свободная навигация в Blender требует меньше пересчётов сцены. При записи новой позы учитываются эквивалентные углы поворота, чтобы избежать лишних оборотов. Уже поставленные ключи сохраняются.
- **Перенос ригов.** В Studio появилась отдельная кнопка **Точный OBJ**. Импортированный риг можно экспортировать с анимацией от внешнего контроллера или из NLA без собственного активного Action.
- **Воспроизведение.** Несколько MeshPart с общим скелетом сохраняют связь в предпросмотре и в игре. Камера и анимация используют общий расчёт кадра.

### Как обновить

Установите оба файла из релиза. Чтобы обновить игровые скрипты для сохранённой кат-сцены, выберите её в Studio и нажмите **Настроить запуск в игре**. Если хотите уменьшить объём сохранённых данных, заново отправьте анимацию из Blender и нажмите **Обновить сцену** в Studio.

[Установка](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.3.0/README.ru.md#установка-130) · [API и примеры](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.3.0/TIMELINE.ru.md) · [Замеры и ограничения](https://github.com/smenah258-star/Roblox-Rig-Bridge/blob/v1.3.0/PERFORMANCE.ru.md)
