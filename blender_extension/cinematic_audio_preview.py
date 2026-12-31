"""Session-local audition of ID markers, independent of Blender strips and export."""
from pathlib import Path
import uuid
from queue import Empty, SimpleQueue
from threading import Thread

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, StringProperty
from . import cinematic_sounds as cues, sound_library
from .ui_language import tr


def directory():
    chosen = bpy.context.window_manager.rrb_effect_folder
    if chosen:
        return Path(bpy.path.abspath(chosen))
    base = bpy.utils.user_resource("DATAFILES")
    return Path(base) / "RobloxRigBridge" / "effects" if base else None


def find_file(asset, folder, linked):
    if asset in (cues.EXAMPLE, cues.LAND):
        from .builtin_assets import content_file
        return content_file(asset[len("rbxasset://"):])
    if not cues.asset_id(asset):
        return None
    return sound_library.lookup(folder, asset) or linked.get(asset)


class Preview:
    """Open each file once per run. Starting mid-shot, looping and seeking work."""
    def __init__(self, scene, origin, device, load, folder):
        self.scene = scene
        self.scene_id = origin["rrb_scene_id"]
        self.device = device
        self.items = []
        self.remote = []
        self.session = uuid.uuid4().hex
        self.active = {}
        self.previous = None
        linked, loaded = {}, {}
        for strip in cues._strips(scene.sequence_editor) if scene.sequence_editor else ():
            if strip.type == "SOUND" and strip.get("rrb_audio_asset") and strip.sound:
                linked[strip["rrb_audio_asset"]] = Path(bpy.path.abspath(strip.sound.filepath))
        for cue in cues.rows(scene, origin):
            if "_marker" not in cue:
                continue  # VSE already handles linked audio.
            asset = cue["asset_id"]
            if asset not in loaded:
                try:
                    path = find_file(asset, folder, linked)
                    loaded[asset] = load(str(path)) if path and path.is_file() else None
                except (OSError, ValueError, RuntimeError):
                    loaded[asset] = None
            if loaded[asset] and device is not None:
                self.items.append((cue, loaded[asset]))
            elif asset.startswith("rbxassetid://") and cue["end_frame"] > cue["frame"] and cue["volume"] > 0:
                # Only timing and IDs. No filenames, keys, Blender references or audio bytes.
                self.remote.append({k: cue[k] for k in cues.FIELDS | cues.EXTRA if k in cue})
        self.clip = dict(sounds=self.remote, frame_start=scene.frame_start, fps=cues.fps(scene))

    def stop(self):
        if self.remote and _state_provider:
            _state_provider().set_audition()
        for handle in self.active.values():
            if handle:
                handle.stop()
        self.active.clear()

    def update(self, frame):
        scene = self.scene
        if scene.get("rrb_active_cinematic") != self.scene_id or not getattr(scene, "use_audio", True):
            self.stop()
            return
        # During real-time playback Blender may skip a few frames to catch
        # up with audio. Restart only for a backwards jump or a larger seek.
        if self.previous is not None and not 0 <= frame - self.previous <= max(1, round(cues.fps(scene) * .09)):
            self.stop()
        self.previous = frame
        if self.remote and _state_provider:
            _state_provider().set_audition(dict(scene_id=self.scene_id, session=self.session,
                time=(frame-scene.frame_start)/self.clip["fps"], clip=self.clip))
        for index, (cue, sound) in enumerate(self.items):
            if not cue["frame"] <= frame < cue["end_frame"]:
                handle = self.active.pop(index, None)
                if handle:
                    handle.stop()
                continue
            if index in self.active:
                continue
            rate = cue.get("speed", 1.)
            start = cue["offset"] + (frame - cue["frame"]) * rate / cues.fps(scene)
            self.active[index] = None
            # Audaspace reports length in samples but limit() takes seconds.
            duration = sound.length / sound.specs[0]
            if duration <= 0:
                continue
            if cue.get("looped"):
                start %= duration
                sound = sound.loop(-1)
            elif start >= duration:
                continue
            try:
                end = start + (cue["end_frame"]-frame)*rate/cues.fps(scene)
                clipped = sound.limit(start, end if cue.get("looped") else min(duration, end))
                handle = self.device.play(clipped if rate == 1 else clipped.pitch(rate))
                self.active[index] = handle
                handle.volume = cue["volume"] * getattr(scene, "audio_volume", 1.)
            except (RuntimeError, ValueError):
                continue


_state_provider = None
_preview = None
_job = None
_message = ""


@persistent
def stop(*_args):
    global _preview
    if _preview:
        _preview.stop()
        _preview = None


@persistent
def start(scene, *_args):
    global _preview
    stop()
    if not scene.get("rrb_active_cinematic") or not bpy.context.window_manager.rrb_audition:
        return
    origin = {"rrb_scene_id": scene["rrb_active_cinematic"]}
    if not scene.get(cues._key(origin)):
        return
    try:
        try:
            import aud
            device, loader = aud.Device(), aud.Sound
        except (ImportError, RuntimeError):
            device, loader = None, lambda _: None
        _preview = Preview(scene, origin, device, loader, directory())
        _preview.update(scene.frame_current)
    except Exception as exc:
        stop()
        print("[Roblox Rig Bridge]", tr("Предпросмотр звука недоступен."), type(exc).__name__)


@persistent
def tick(scene, *_args):
    if _preview and _preview.scene == scene:
        try:
            _preview.update(scene.frame_current)
        except Exception:
            stop()


def _request(queue, asset, key):
    # Worker uses only Python data. Never log signed URLs, keys or response text.
    try:
        queue.put(sound_library.effect(asset, key))
    except PermissionError:
        queue.put("Нет доступа. Проверьте ключ и права на звук.")
    except ValueError:
        queue.put("Нужен поддерживаемый аудиофайл до 20 МБ.")
    except Exception:
        queue.put("Не удалось получить звук из Roblox. Проверьте ID и доступ.")


def _complete():
    global _job, _message
    if not _job:
        return None
    queue, folder, asset = _job
    try:
        result = queue.get_nowait()
    except Empty:
        return .2
    _job = None
    if isinstance(result, str):
        _message = result
    else:
        suffix, data = result
        path = folder / (sound_library.number(asset) + suffix)
        created = False
        try:
            import aud
            folder.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                created = True
                stream.write(data)
            if aud.Sound(str(path)).length <= 0:
                raise ValueError()
            _message = "Звук готов. Запустите воспроизведение в Blender."
        except Exception:
            if created:
                path.unlink(missing_ok=True)
            _message = "Не удалось сохранить или прочитать звуковой эффект."
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
    return None


class RRB_OT_PreviewEffect(bpy.types.Operator):
    bl_idname = "rrb.load_effect_by_id"
    bl_label = "Мой звуковой эффект по ID"
    bl_description = "Загрузить разрешённый звуковой эффект из своей библиотеки Roblox для прослушивания в Blender"
    asset: StringProperty(options={"SKIP_SAVE"})
    own: BoolProperty(default=False, options={"SKIP_SAVE"})

    def invoke(self, context, _event):
        if not self.asset.startswith("rbxassetid://") or self.asset != cues.asset_id(self.asset):
            return {'CANCELLED'}
        if sound_library.lookup(directory(), self.asset):
            self.report({'INFO'}, tr("Звук готов. Запустите воспроизведение в Blender."))
            return {'FINISHED'}
        self.own = False
        context.window_manager.rrb_effect_key = ""
        return context.window_manager.invoke_props_dialog(self, title=tr(self._rrb_label), translate=False, width=440)

    def draw(self, context):
        ui = self.layout
        ui.label(text=self.asset, translate=False, icon='SOUND')
        ui.label(text=tr("Ключ Open Cloud нужен только для загрузки из Roblox."), translate=False)
        ui.prop(context.window_manager, "rrb_effect_key", text=tr("Разовый API-ключ"), translate=False)
        ui.prop(self, "own", text=tr("Это мой эффект, и я разрешаю его загрузку."), translate=False)
        ui.label(text=tr("Файл останется на этом компьютере."), translate=False)
        ui.label(text=str(directory()), translate=False)

    def cancel(self, context):
        context.window_manager.rrb_effect_key = ""

    def execute(self, context):
        global _job, _message
        wm = context.window_manager
        key = wm.rrb_effect_key.strip()
        wm.rrb_effect_key = ""
        folder = directory()
        if not self.own or not key or not folder or self.asset != cues.asset_id(self.asset) or not self.asset.startswith("rbxassetid://"):
            self.report({'ERROR'}, tr("Укажите ключ и подтвердите права на эффект."))
            return {'CANCELLED'}
        if not bpy.app.online_access:
            self.report({'ERROR'}, tr("Для загрузки разрешите Blender доступ к сети."))
            return {'CANCELLED'}
        if _job or sound_library.lookup(folder, self.asset):
            return {'CANCELLED'}
        queue = SimpleQueue()
        _job = queue, folder, self.asset
        _message = "Загрузка звука…"
        Thread(target=_request, args=(queue, self.asset, key), daemon=True).start()
        bpy.app.timers.register(_complete, first_interval=.2, persistent=True)
        return {'FINISHED'}


def draw(box, entries):
    wm = bpy.context.window_manager
    box.label(text=tr("По ID передаётся только маркер."), translate=False, icon="INFO")
    box.prop(wm, "rrb_audition", text=tr("Прослушивать маркеры по ID"), translate=False)
    if wm.rrb_audition:
        box.prop(wm, "rrb_effect_folder", text=tr("Папка звуков"), translate=False)
        if any("_marker" in item and item["asset_id"].startswith("rbxassetid://") for item in entries):
            box.label(text=tr("Пример файла для ID 123 — 123.ogg"), translate=False)
            box.label(text=tr("Без файла звук может играть в Studio."), translate=False)
        if _preview and _preview.remote:
            box.label(text=tr("Запрошено в Studio · {}", len(_preview.remote)), translate=False, icon="SOUND")
        if _message:
            box.label(text=tr(_message), translate=False, icon="INFO")


def button(row, item):
    if (bpy.context.window_manager.rrb_audition and "_marker" in item
            and item["asset_id"].startswith("rbxassetid://")):
        row.operator("rrb.load_effect_by_id", text="", icon="IMPORT", translate=False).asset = item["asset_id"]


def _toggle(wm, _context):
    if not wm.rrb_audition:
        stop()


@persistent
def _before_load(*_args):
    _set_key(None, "")
    stop()


def _handlers():
    h = bpy.app.handlers
    return ((h.animation_playback_pre, start), (h.animation_playback_post, stop),
            (h.frame_change_post, tick), (h.load_pre, _before_load), (h.undo_pre, stop))


# Store the one-shot credential outside RNA/ID properties, so Undo, the .blend
# file and the operator's redo record never contain it.
_key = ""


def _get_key(_self):
    return _key


def _set_key(_self, value):
    global _key
    _key = value


def register(state_provider=None):
    global _state_provider
    _state_provider = state_provider
    wm = bpy.types.WindowManager
    wm.rrb_audition = BoolProperty(default=True, options={"SKIP_SAVE"}, update=_toggle)
    wm.rrb_effect_folder = StringProperty(subtype="DIR_PATH", options={"SKIP_SAVE"})
    wm.rrb_effect_key = StringProperty(subtype="PASSWORD", options={"SKIP_SAVE", "HIDDEN"}, get=_get_key, set=_set_key)
    for handlers, callback in _handlers():
        handlers.append(callback)


def unregister():
    global _job, _message, _state_provider
    stop()
    _state_provider = None
    _job, _message = None, ""
    _set_key(None, "")
    if bpy.app.timers.is_registered(_complete):
        bpy.app.timers.unregister(_complete)
    for handlers, callback in _handlers():
        if callback in handlers:
            handlers.remove(callback)
    for name in ("rrb_effect_key","rrb_effect_folder","rrb_audition"):
        if hasattr(bpy.types.WindowManager, name):
            delattr(bpy.types.WindowManager, name)
