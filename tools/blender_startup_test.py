"""Use Blender's actual restricted add-on enable context, then restore saved UI."""
from pathlib import Path
import json
import sys
import tempfile

import bpy
import addon_utils
from _bpy_restrict_state import RestrictBlend

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blender_extension
from blender_extension import addon, cinematic_ui


def enable_restricted():
    with RestrictBlend():
        assert not hasattr(bpy.context, "scene")
        blender_extension.register()
        assert addon.RRB_Settings.is_registered
        assert bpy.app.timers.is_registered(addon._process_import_queue)
        assert addon._process_import_queue() == .2


try:
    enable_restricted()
    assert addon._process_import_queue() == .2
    assert not cinematic_ui._ui_restore_pending
    assert bpy.context.scene.rrb_settings.language == "EN"
    register_shortcut = cinematic_ui.cinematic_navigation.register_shortcut
    calls = []
    cinematic_ui.cinematic_navigation.register_shortcut = lambda ctx: calls.append(ctx)
    try:
        for _ in range(25):
            addon._process_import_queue()
        assert not calls, "Idle queue ticks rescanned the keymap"
        cinematic_ui._restore_after_load(None)
        addon._process_import_queue()
        assert len(calls) == 1
    finally:
        cinematic_ui.cinematic_navigation.register_shortcut = register_shortcut
    # Installing updated files can leave the failed version's submodules cached.
    old_class, old_timer, old_listener = addon.RRB_Settings, addon._process_import_queue, addon._LISTENER
    addon.ADDON_VERSION = "stale"
    enable_restricted()
    assert addon.ADDON_VERSION == "1.6.0" and addon.RRB_Settings is not old_class
    assert not bpy.app.timers.is_registered(old_timer)
    if old_listener:
        assert not old_listener.thread.is_alive()
    assert addon._process_import_queue() == .2
    # Registration / RNA callbacks cannot require an active Scene.
    settings = bpy.context.scene.rrb_cinematic_settings
    with RestrictBlend():
        assert cinematic_ui._scene_items(settings, bpy.context) == [
            ("NONE", "No scene", "Import a scene from Studio", 0)]
        assert cinematic_ui._scene_get(settings) == 0
        cinematic_ui._scene_set(settings, 0)

    # Opening .blend while enabled must defer saved pointers until context is ready.
    scene = bpy.context.scene
    camera = bpy.data.objects.new("SavedCamera", bpy.data.cameras.new("SavedCamera"))
    origin = bpy.data.objects.new("SavedScene", None)
    scene.collection.objects.link(camera)
    scene.collection.objects.link(origin)
    origin["rrb_scene_role"], origin["rrb_scene_id"] = "ORIGIN", "startup-test"
    origin["rrb_scene_name"] = "Сохранённая сцена"
    origin["rrb_ui_settings"] = json.dumps({"camera": camera.name})
    scene["rrb_active_cinematic"] = origin["rrb_scene_id"]
    settings.camera = None
    with tempfile.TemporaryDirectory(prefix="rrb-startup-") as temp:
        path = str(Path(temp) / "startup.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        assert cinematic_ui._ui_restore_pending
        assert addon._process_import_queue() == .2
        assert not cinematic_ui._ui_restore_pending
        assert bpy.context.scene.rrb_cinematic_settings.camera.name == "SavedCamera"
        assert bpy.context.scene.camera.name == "SavedCamera"
        # Disable and enable after .blend has loaded: same restricted path.
        blender_extension.unregister()
        enable_restricted()
        assert addon._process_import_queue() == .2
        assert bpy.context.scene.rrb_cinematic_settings.camera.name == "SavedCamera"
    assert sum(handler is cinematic_ui._restore_after_load for handler in bpy.app.handlers.load_post) == 1
    assert bpy.app.handlers.depsgraph_update_post.count(cinematic_ui._sync_ik_selection) == 1
    blender_extension.unregister()
    assert cinematic_ui._restore_after_load not in bpy.app.handlers.load_post
    assert cinematic_ui._sync_ik_selection not in bpy.app.handlers.depsgraph_update_post
    assert not bpy.app.timers.is_registered(addon._process_import_queue)
    enable_restricted()
    assert addon._process_import_queue() == .2
    blender_extension.unregister()
    # Exercise the stock Preferences enable path, including a fresh import.
    for name in list(sys.modules):
        if name == "blender_extension" or name.startswith("blender_extension."):
            del sys.modules[name]
    errors = []
    blender_extension = addon_utils.enable("blender_extension", default_set=True, handle_error=errors.append)
    assert blender_extension is not None and not errors, errors
    addon, cinematic_ui = blender_extension.addon, blender_extension.addon.cinematic_ui
    assert blender_extension.__addon_enabled__
    assert addon._process_import_queue() == .2
    assert bpy.context.scene.rrb_cinematic_settings.camera.name == "SavedCamera"
    settings = bpy.context.scene.rrb_settings
    assert settings.language == "EN" and addon._preferences() is not None
    settings.language = "RU"
    assert bpy.data.scenes.new("LanguageTest").rrb_settings.language == "RU"
    assert addon._preferences().language == "RU"
    settings.language = "EN"
    addon_utils.disable("blender_extension", default_set=True, handle_error=errors.append)
    assert not errors and not addon.RRB_Settings.is_registered
    assert cinematic_ui._restore_after_load not in bpy.app.handlers.load_post
    print("RRB_RESTRICTED_STARTUP_OK: native addon_utils.enable / RestrictBlend, cached update, timer wait, RNA callbacks, .blend load, saved camera, re-enable and cleanup")
finally:
    if blender_extension is not None:
        blender_extension.unregister()
