"""Background Blender test for a local scene transfer and a split Studio OBJ."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from urllib.request import Request, urlopen

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from cinematic_samples import valid_scene, visual_node
from sample_payloads import valid_rig, skinned_rig
import blender_extension
from blender_extension import addon, cinematic_ui, cinematic_scene, cinematic_lights
from blender_extension.cinematic_scene import cached_scene, scene_origin
from blender_extension.rig_import import import_rig, decode_metadata
from blender_extension.studio_obj_import import replace_proxies_from_studio_obj


class Layout:
    """Exercise draw paths against real RNA properties without opening windows."""
    def __init__(self, opened):
        self.opened = opened
        self.operators = []
        self.texts = []

    def row(self, **kwargs):
        return self

    column = box = row

    def record_text(self, kwargs, context="*"):
        text = kwargs.get("text")
        if text and kwargs.get("translate", True):
            text = bpy.app.translations.pgettext_iface(text, context)
        self.texts.append(text)

    def label(self, **kwargs):
        assert isinstance(kwargs["text"], str)
        self.record_text(kwargs)

    def panel(self, name, **kwargs):
        assert "panel" in bpy.types.UILayout.bl_rna.functions
        return self, self if self.opened else None

    def prop(self, owner, name, *args, **kwargs):
        self.record_text(kwargs)
        if not name.startswith("["):
            assert hasattr(owner, name), name

    prop_search = prop

    def operator(self, name, **kwargs):
        self.record_text(kwargs, "Operator")
        namespace, op = name.split(".")
        getattr(getattr(bpy.ops, namespace), op).get_rna_type()
        self.operators.append(name)
        return SimpleNamespace()


def check_layout(panel, operator):
    for opened in (False, True):
        layout = Layout(opened)
        panel.draw(SimpleNamespace(layout=layout), bpy.context)
        if opened:
            assert operator in layout.operators, layout.operators
    return layout.texts


addon.DEFAULT_PORT = 0
blender_extension.register()
try:
    address = f"http://127.0.0.1:{addon._LISTENER.port}"
    with urlopen(address + "/v1/health", timeout=3) as response:
        assert {"geometry_ref", "shared_skin", "surface_maps"} <= set(json.load(response)["capabilities"])
    scene = valid_scene()
    group = scene["environment"]
    mesh = skinned_rig()["parts"][0]["geometry"]
    del mesh["skin"]
    exact = visual_node("asset", "Tile", "room")
    exact.update(geometry=mesh, class_name="MeshPart")
    repeated = visual_node("copy", "Tile", "room")
    repeated.update(geometry_ref="asset", class_name="MeshPart")
    repeated["local_transform"][0] = 8
    group["nodes"].extend([repeated, exact])
    group["textures"].append({"id": "pattern", "width": 1, "height": 1, "rgba_base64": "/wD//w=="})
    group["nodes"][0]["decals"] = [{"face": "Top", "texture_ref": "pattern", "tile": [3, 2, 1, -2]}]
    prop = scene["animated_props"][0]
    prop["textures"] = deepcopy(group["textures"])
    prop["nodes"][0].update(shape="Cylinder", decals=[{"face": "Right", "texture_ref": "pattern"}])
    check_layout(cinematic_ui.RRB_PT_Cinematic, "rrb.attach_scene_obj")
    request = Request(address + "/v1/scenes", data=gzip.compress(json.dumps(scene).encode()),
                      headers={"Content-Type": "application/json", "Content-Encoding": "gzip"})
    with urlopen(request, timeout=3) as response:
        assert response.status == 202
    assert cinematic_ui.process_queue()
    check_layout(cinematic_ui.RRB_PT_Cinematic, "rrb.import_cinematic")
    assert bpy.ops.rrb.import_cinematic() == {"FINISHED"}
    assert cached_scene(bpy.context.scene) == scene
    settings = bpy.context.scene.rrb_settings
    settings.workflow = "CINEMATIC"
    # Check the bridge in a Russian host, including dropdown values which
    # Blender translates separately from their captions.
    view = bpy.context.preferences.view
    if bpy.app.build_options.international:
        view.language = "ru_RU"
        view.use_translate_interface = True
    host_language = view.language
    controls = bpy.context.scene.rrb_cinematic_settings
    prop_control, = cinematic_scene.role_objects(scene_origin(), "PROP")
    controls.attachment_prop = prop_control
    saved_name = prop_control.name
    prop_control.name = "Head"
    atmosphere = bpy.data.objects.new("Air", None)
    atmosphere["rrb_scene_role"] = "ATMOSPHERE"
    atmosphere["rrb_light_kind"] = "Atmosphere"
    names = {"Density", "Offset", "Color", "Decay", "Haze", "Glare"}
    for field in names:
        atmosphere[cinematic_lights.PREFIX + field] = 0.5
    for code in ("EN", "RU", "EN"):
        settings.language = code
        fields = Layout(True)
        context = SimpleNamespace(scene=bpy.context.scene, active_object=atmosphere)
        cinematic_lights.draw(fields, context, scene_origin())
        assert names.issubset(fields.texts), fields.texts
        captions = check_layout(cinematic_ui.RRB_PT_Cinematic, "rrb.export_cinematic")
        expected = ("Advanced", "Camera", "Rigs and bones · 2") if code == "EN" else ("Дополнительно", "Камера", "Риги и кости · 2")
        assert all(label in captions for label in (*expected, "Head")), captions
        assert captions.index("Head") < captions.index("Timeline sounds" if code == "EN" else "Звуки таймлайна")
        assert not set(captions).intersection({"Scale", "Масштаб", "Exact coordinates", "Точные координаты"})
        assert settings.workflow == "CINEMATIC" and view.language == host_language
        for owner, field, key, label in (
                (controls, "camera_view", "FOLLOW", "Follow" if code == "EN" else "За персонажем"),
                (settings, "camera_mode", "WORLD", "World" if code == "EN" else "Мировое"),
                (settings, "priority", "Action", "Action" if code == "EN" else "Действие")):
            assert bpy.types.UILayout.enum_item_name(owner, field, key) == label
        assert settings.bl_rna.properties["camera_mode"].translation_context == "RobloxRigBridge"
        tooltip = addon.RRB_OT_StartServer.description(bpy.context, None)
        assert tooltip.startswith("Start a local" if code == "EN" else "Запустить")
    bpy.data.objects.remove(atmosphere)
    prop_control.name = saved_name
    controls.attachment_prop = None
    # One validation per unique rig, not per enum, frame or redraw.
    origin = scene_origin()
    cinematic_scene.clear_panel_cache()
    bpy.context.scene.rrb_cinematic_members = True
    check_layout(cinematic_ui.RRB_PT_Cinematic, "rrb.export_cinematic")
    cold = cinematic_scene._panel_metadata.cache_info()
    assert cold.misses > 0
    # Navigating a static view must reuse one index including the RNA dropdowns.
    display = cinematic_scene._display_cache
    assert display and all(isinstance(name, str) and isinstance(key, int)
                           for name, key, role in display.names)
    for _ in range(3):
        check_layout(cinematic_ui.RRB_PT_Cinematic, "rrb.export_cinematic")
        assert cinematic_scene._display_cache is display
    assert cinematic_ui.cinematic_vfx_preview._preview_sources(bpy.context.scene) == (None, None)
    assert cinematic_scene._display_cache is display
    # A rename, a duplicate, re-tagging and deletion must all be visible immediately.
    clone = prop_control.copy()
    bpy.context.scene.collection.objects.link(clone)
    with cinematic_scene.panel_snapshot():
        assert len(cinematic_scene.role_objects(origin, "PROP")) == 2
    clone.name = "Temporary duplicate"
    assert clone.name in check_layout(cinematic_ui.RRB_PT_Cinematic, "rrb.export_cinematic")
    clone["rrb_scene_id"] = "other"
    assert clone.name not in check_layout(cinematic_ui.RRB_PT_Cinematic, "rrb.export_cinematic")
    clone["rrb_scene_id"] = origin["rrb_scene_id"]
    clone["rrb_geometry_source"] = "bounds"
    clone.update_tag()
    bpy.context.view_layer.update()
    assert cinematic_scene.panel_counts(bpy.context.scene).bounds[origin["rrb_scene_id"]] == (
        display.bounds.get(origin["rrb_scene_id"], 0) + 1)
    bpy.data.objects.remove(clone, do_unlink=True)
    with cinematic_scene.panel_snapshot():
        assert cinematic_scene.role_objects(origin, "PROP") == [prop_control]
        assert cinematic_scene.panel_counts(bpy.context.scene).bounds == display.bounds
    for frame in (1, 12, 2):
        bpy.context.scene.frame_set(frame)
        check_layout(cinematic_ui.RRB_PT_Cinematic, "rrb.export_cinematic")
    assert cinematic_scene._panel_metadata.cache_info().misses == cold.misses
    assert cinematic_scene._panel_entries is None
    rig = cinematic_scene.role_objects(origin, "ACTOR")[0]
    saved = rig["rrb_metadata_zlib_b64"]
    rig["rrb_metadata_zlib_b64"] = "broken"
    with cinematic_scene.panel_snapshot():
        assert any(e["error"] for e in cinematic_scene.actor_entries(origin))
    rig["rrb_metadata_zlib_b64"] = saved
    with cinematic_scene.panel_snapshot():
        assert not any(e["error"] for e in cinematic_scene.actor_entries(origin))
    assert not hasattr(bpy.types, "RRB_OT_cinematic_jump_key")
    objects = {obj["rrb_part_id"]: obj for obj in bpy.context.scene.objects
               if obj.type == "MESH" and obj.get("rrb_scene_id") == scene_origin()["rrb_scene_id"]}
    a, b = objects["asset"], objects["copy"]
    assert a.data != b.data and len(a.data.polygons) == len(b.data.polygons) == 2
    assert a.matrix_world.translation != b.matrix_world.translation
    assert b.data.has_custom_normals and b.data.uv_layers and b.data.color_attributes
    floor = objects["floor"]
    assert floor.data.uv_layers.get("RRB_Decal_Top")
    nodes = floor.active_material.node_tree.nodes
    image = next(node for node in nodes if node.type == "TEX_IMAGE")
    assert image.extension == "REPEAT" and image.image.packed_file
    mapping = image.inputs["Vector"].links[0].from_node
    assert mapping.operation == "MULTIPLY_ADD" and tuple(mapping.inputs[1].default_value) == (4., 8., 1.)
    testProp = objects["testProp-mesh"]
    assert testProp.data.uv_layers.get("RRB_Decal_Right")
    assert {face.use_smooth for face in testProp.data.polygons} == {True, False}

    # A welded mesh on a separate rig must keep following Child after OBJ repair.
    raw = valid_rig()
    accessory = {**raw["parts"][1], "class_name": "MeshPart", "name": "Hat",
                 "id": "hat", "rigid_parent_id": "child"}
    raw["parts"].append(accessory)
    raw["parts"][0]["geometry"] = mesh
    raw["parts"][1]["geometry_ref"] = "root"
    rig = import_rig(raw, stud_scale=.5, move_to_origin=True)
    assert all("geometry_ref" not in p for p in decode_metadata(rig)["parts"])
    hat = next(obj for obj in rig.children if obj["rrb_part_id"] == "hat")
    assert hat["rrb_geometry_source"] == "bounds" and hat.vertex_groups[0].name == "Child"
    bpy.context.scene.rrb_settings.workflow = "LEGACY"
    for code, text in (("EN", "Studio geometry"), ("RU", "Геометрия из Studio")):
        settings.language = code
        captions = check_layout(addon.RRB_PT_MainPanel, "rrb.attach_studio_obj")
        assert text in captions
        assert ("Start" if code == "EN" else "Начало") in captions
        assert ("Language" if code == "EN" else "Язык") in captions
        assert settings.workflow == "LEGACY"
    bpy.ops.object.mode_set(mode="POSE")
    with tempfile.TemporaryDirectory() as folder:
        obj = Path(folder) / "rig.obj"
        obj.write_text("o RRBID_hat_material_0\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
                       "o RRBID_hat_material_1\nv 0 0 1\nv 1 0 1\nv 0 1 1\nf 4 5 6\n")
        assert replace_proxies_from_studio_obj(rig, str(obj)) == 1
        assert hat.vertex_groups[0].name == "Child" and len(hat.data.polygons) == 2
        assert hat.vertex_groups[0].weight(4) == 1 and hat["rrb_geometry_source"] == "studio_obj"
        assert rig.mode == "POSE" and bpy.context.active_object == rig
        previous = hat.data
        before = set(bpy.data.meshes)
        obj.write_text(obj.read_text().replace("RRBID_hat", "RRBID_hatbox"))
        try:
            replace_proxies_from_studio_obj(rig, str(obj))
        except ValueError:
            pass
        else:
            raise AssertionError("An unrelated ID with the same prefix was accepted")
        assert hat.data == previous and before == set(bpy.data.meshes) and rig.mode == "POSE"
    print("RRB_GEOMETRY_OK: gzip HTTP, shared meshes, tile mapping, cylinder caps, welded split OBJ, pose mode, panel branches")
finally:
    blender_extension.unregister()
