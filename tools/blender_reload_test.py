"""Re-enable after a disk update: dispose old listener/classes, reload modules."""
from pathlib import Path
import sys
import json
import importlib
import importlib.util
import tempfile
from urllib.request import urlopen
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blender_extension
from blender_extension import addon

blender_extension.register()
old_class = addon.RRB_Settings
listener, timer = addon._LISTENER, addon._process_import_queue
for _ in range(3):
    blender_extension.register()
    assert addon._LISTENER is listener and addon._process_import_queue is timer
assert addon.RRB_Settings.is_registered
# Mimic cached Python code from the previous extension version.
addon.ADDON_VERSION = "stale"
try:
    blender_extension.register()
    from blender_extension import addon as fresh
    assert fresh.ADDON_VERSION == "1.0.0" and fresh.RRB_Settings != old_class
    old_listener, old_timer = fresh._LISTENER, fresh._process_import_queue
    fresh = importlib.reload(fresh)
    blender_extension.register()
    assert not bpy.app.timers.is_registered(old_timer)
    if old_listener:
        assert not old_listener.thread.is_alive()
    assert fresh.RRB_Settings.is_registered
    for _ in range(2):
        blender_extension.unregister()
        blender_extension.unregister()
        blender_extension.register()
    # A failure halfway through register must roll back all our classes.
    blender_extension.unregister()
    real_register = bpy.utils.register_class
    def injected(cls):
        if cls.__name__ == "RRB_OT_UseCinematicCamera":
            raise RuntimeError("injected partial register failure")
        return real_register(cls)
    bpy.utils.register_class = injected
    try:
        try:
            blender_extension.register()
            raise AssertionError("Partial register failure was swallowed")
        except RuntimeError as error:
            assert "injected" in str(error), error
    finally:
        bpy.utils.register_class = real_register
    assert not fresh.RRB_Settings.is_registered and not hasattr(bpy.types.Scene, "rrb_settings")
    blender_extension.register()
    # Reproduce an already-registered class with no owner record or timer.
    from blender_extension import registration
    registration.release(fresh)
    bpy.app.timers.unregister(fresh._process_import_queue)
    fresh._TIMER_REGISTERED = False
    blender_extension.register()
    assert fresh.RRB_Settings.is_registered
    # A second installed package alias disposes this package's listener/UI.
    package = Path(blender_extension.__file__).parent
    alias_name = "rrb_duplicate_test"
    spec = importlib.util.spec_from_file_location(alias_name, package / "__init__.py", submodule_search_locations=[str(package)])
    alias = importlib.util.module_from_spec(spec)
    sys.modules[alias_name] = alias
    spec.loader.exec_module(alias)
    original_listener = fresh._LISTENER
    alias.register()
    assert not fresh.RRB_Settings.is_registered
    if original_listener:
        assert not original_listener.thread.is_alive()
    blender_extension.unregister()  # obsolete alias must not destroy the active one
    assert alias.addon.RRB_Settings.is_registered
    alias.unregister()
    blender_extension.register()
    for name in list(sys.modules):
        if name == alias_name or name.startswith(alias_name + "."):
            del sys.modules[name]
    bpy.context.scene.rrb_settings.sample_step = 3
    with tempfile.TemporaryDirectory(prefix="rrb-register-") as temp:
        path = str(Path(temp) / "registration.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
        blender_extension.register()
        assert bpy.context.scene.rrb_settings.sample_step == 3
    assert bpy.context.scene.rrb_settings.workflow == "CINEMATIC"
    assert bpy.ops.rrb.export_cinematic.get_rna_type().name == "Export animation to Studio"
    from blender_extension.bridge_server import BridgeState, start_listener
    listener = start_listener(BridgeState(),port=0)
    try:
        with urlopen(f"http://127.0.0.1:{listener.port}/v1/health",timeout=2) as response:
            health = json.load(response)
        assert health["addon_version"] == "1.0.0" and "geometry_ref" in health["capabilities"] and "cinematic_retarget" in health["capabilities"]
    finally:
        listener.stop()
    print("RRB_HOT_RELOAD_OK: repeated enable/disable, partial failure/retry, lost owner, module reload, duplicate package, blend reload, UI and health")
finally:
    blender_extension.unregister()
