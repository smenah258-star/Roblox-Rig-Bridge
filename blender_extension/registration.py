"""Own Blender registrations across re-enable, partial failure and module reload."""
from .ui_language import tr
import sys
import bpy

OWNER_KEY = "_roblox_rig_bridge_registration"


def registered(cls):
    return "bl_rna" in cls.__dict__


def equivalent(cls):
    if registered(cls):
        return cls
    identifier = getattr(cls, "bl_idname", "")
    operator_name = identifier.replace(".", "_OT_", 1) if "." in identifier else ""
    if operator_name:
        head, tail = operator_name.split("_OT_", 1)
        operator_name = head.upper() + "_OT_" + tail
    for base in cls.__bases__:
        lookup = getattr(base, "bl_rna_get_subclass_py", None)
        if not lookup:
            continue
        for name in (cls.__name__, identifier, operator_name):
            if name:
                found = lookup(name, None)
                if found:
                    return found
    return None


def classes(module):
    return (*module._CLASSES, *module.cinematic_ui.CLASSES)


def claim(module):
    setattr(bpy, OWNER_KEY, {"module": module, "classes": classes(module),
        "timer": module._process_import_queue, "listener": module._LISTENER,
        "load_handler": getattr(module, "_on_blend_load", None)})


def owned_elsewhere(module):
    owner = getattr(bpy, OWNER_KEY, None)
    return owner is not None and owner["module"] is not module


def complete(module):
    return (all(registered(cls) for cls in classes(module))
        and hasattr(bpy.types.Scene, "rrb_settings")
        and hasattr(bpy.types.Scene, "rrb_cinematic_settings")
        and hasattr(bpy.types.Object, "rrb_cinematic_camera_style")
        and hasattr(bpy.types.Object, "rrb_prop_attached")
        and hasattr(bpy.types.Object, "rrb_prop_segment")
        and bpy.app.timers.is_registered(module._process_import_queue))


def unregister_classes(items):
    for cls in reversed(items):
        actual = equivalent(cls)
        # A stale class can outlive a reload, but belongs to this package only.
        if actual and actual.__module__.rsplit(".", 1)[0] == cls.__module__.rsplit(".", 1)[0]:
            bpy.utils.unregister_class(actual)


def dispose(module):
    """Dispose resource references before reload can lose their Python globals."""
    owner = getattr(bpy, OWNER_KEY, None)
    existing = equivalent(module.RRB_Settings)
    previous = owner["module"] if owner else (sys.modules.get(existing.__module__) if existing else module)
    if previous and not (hasattr(previous, "_CLASSES") and hasattr(previous, "_process_import_queue")):
        raise RuntimeError(tr('Класс RRB_Settings занят другим расширением; отключите другую копию Rig Bridge'))
    old_classes = owner["classes"] if owner else classes(previous or module)
    if owner:
        listener = owner.get("listener")
        if listener:
            listener.stop()
        timer = owner.get("timer")
        if timer and bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
        load_handler = owner.get("load_handler")
        if load_handler in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.remove(load_handler)
    if previous:
        try:
            previous.unregister()
        except (RuntimeError, AttributeError):
            # A partial registration fails before unregister's final steps.
            # Remove only its own leftover properties/classes below.
            pass
        previous._TIMER_REGISTERED = False
    for name in ("rrb_settings", "rrb_cinematic_settings", "rrb_cinematic_help", "rrb_cinematic_advanced"):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
    module.cinematic_ui.cinematic_camera.unregister()
    unregister_classes(old_classes)
    if hasattr(bpy, OWNER_KEY):
        delattr(bpy, OWNER_KEY)


def release(module):
    owner = getattr(bpy, OWNER_KEY, None)
    if owner and owner["module"] is module:
        delattr(bpy, OWNER_KEY)
