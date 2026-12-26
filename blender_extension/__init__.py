bl_info = {
    "name": "Roblox Rig Bridge",
    "author": "Roblox Rig Bridge contributors",
    "version": (1, 5, 0),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar > Roblox",
    "description": "Transfer rigs, animations and cutscenes between Roblox Studio and Blender",
    "category": "Import-Export",
}

try:
    import bpy  # type: ignore
except ModuleNotFoundError:
    bpy = None

if bpy is not None:
    import importlib
    import sys
    from . import addon, registration

    def register():
        # Blender may update files while keeping old Python submodules cached.
        # Reload only our package, after disposing its own previous listener/UI.
        global addon
        if getattr(addon, "ADDON_VERSION", None) != "1.5.0":
            registration.dispose(addon)
            for name in (
                "registration", "release_info", "localization", "matrix_codec", "protocol", "cinematic_events", "cinematic_sounds", "cinematic_protocol", "builtin_assets",
                "ui_language", "geometry", "skin_weights", "rig_import", "cinematic_sampling", "animation_export", "camera_export",
                "studio_obj_import", "player_placeholder", "bridge_server",
                "cinematic_retarget", "cinematic_binding", "cinematic_camera", "cinematic_props", "cinematic_rigid_props", "cinematic_navigation", "cinematic_lifecycle", "cinematic_scene",
                "control_rig", "control_rig_r15", "cinematic_obj", "cinematic_archive", "cinematic_ui", "addon",
            ):
                module = sys.modules.get(__name__ + "." + name)
                if module is not None:
                    importlib.reload(module)
            addon = importlib.import_module(__name__ + ".addon")
        addon.register()

    def unregister():
        addon.unregister()
else:
    # Keeps pure protocol/transport modules importable in normal Python tests.
    def register() -> None:
        raise RuntimeError("Roblox Rig Bridge must be registered inside Blender")

    def unregister() -> None:
        return
