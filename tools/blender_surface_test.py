"""Isolated Blender test of bridge materials, exact OBJ and skinned meshes."""
import base64
from copy import deepcopy
from pathlib import Path
import sys
import tempfile

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from cinematic_samples import valid_scene
from sample_payloads import valid_rig, skinned_rig
from blender_extension.rig_import import import_rig, decode_metadata, _create_material, _create_embedded_images
from blender_extension.studio_obj_import import replace_proxies_from_studio_obj, _shader, _image_nodes
from blender_extension.cinematic_scene import import_cinematic_scene
from blender_extension.cinematic_obj import replace_scene_geometry
from blender_extension.cinematic_archive import pack_geometry, open_geometry
from blender_extension.protocol import validate_rig_payload
from blender_extension.cinematic_protocol import validate_scene_payload


def pixels(name, rgb):
    raw = bytes([*rgb, 255, 70, 55, 23, 128])
    return dict(id=name, width=1, height=2, rgba_base64=base64.b64encode(raw).decode())


def check_surface(material):
    shader = _shader(material)
    for key in ("Normal", "Metallic", "Roughness"):
        output = shader.inputs[key].links[0].from_node
        if key == "Normal":
            assert output.type == "NORMAL_MAP"
            output = output.inputs["Color"].links[0].from_node
        assert output.image.colorspace_settings.is_data and output.image.packed_file, key


def objfile(folder, identifier, mode):
    root = Path(folder)
    path = root / "export.obj"
    path.write_text(f"mtllib export.mtl\no RRBID_{identifier}\n"
                    "v 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\n"
                    "usemtl Surface\nf 1/1 2/2 3/3\n", encoding="utf-8")
    image = "paint.png" if mode == "valid" else "missing.png"
    (root / "export.mtl").write_text("newmtl Surface\nKd 0.8 0.7 0.6\n"
              + (f"map_Kd {image}\n" if mode != "flat" else ""), encoding="utf-8")
    if mode == "valid":
        # Use Blender's own PNG encoder for a two-pixel test fixture.
        sample = bpy.data.images.new("sample", width=2, height=1, alpha=True)
        sample.pixels.foreach_set([.9, .1, .2, 1, .2, .5, .8, 1])
        sample.filepath_raw = str(root / image)
        sample.file_format = "PNG"
        sample.save()
        bpy.data.images.remove(sample)
    return path


data = valid_rig()
data["textures"] = [pixels("paint", [125, 0, 245]), pixels("normal", [128, 128, 255]),
                    pixels("rough", [84, 84, 84])]
surface = dict(normal_ref="normal", roughness_ref="rough", metalness_ref="paint",
               alpha_mode="Overlay", color=[.5, .5, .5])
part = data["parts"][1]
part.update(texture_ref="paint", surface_appearance=surface, color=[.5, .5, .5],
            geometry=dict(vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0]], faces=[[0, 1, 2]],
                          uvs=[[[0, 1], [1, 1], [0, 0]]]))
invalid = deepcopy(data)
invalid["parts"][1]["surface_appearance"]["normal_ref"] = {}
assert validate_rig_payload(invalid).errors
rig = import_rig(data)
assert "textures" not in decode_metadata(rig)
proxy = next(o for o in rig.children if o.get("rrb_part_id") == "child")
material = proxy.data.materials[0]
check_surface(material)
assert abs(material.diffuse_color[0] - .21404) < .0001
image = material.node_tree.nodes["Roblox Texture"].image
assert image.packed_file and not image.colorspace_settings.is_data
assert abs(image.pixels[0] - 70 / 255) < .005 and abs(image.pixels[4] - 125 / 255) < .005
assert not _shader(material).inputs["Alpha"].is_linked
assert _shader(material).inputs["Base Color"].links[0].from_node.name == "Roblox Overlay"
images = _create_embedded_images(data, None, None)
for mode in ("Opaque", "Transparency", "TintMask"):
    temp = _create_material(dict(part, surface_appearance=dict(surface, alpha_mode=mode)), images)
    assert _shader(temp).inputs["Alpha"].is_linked == (mode == "Transparency")
    check_surface(temp)
print("Bridge colors, alpha modes, vertical orientation, shared color/data, PBR OK")
clothes = valid_rig()
clothes["textures"] = data["textures"][:1]
clothes["parts"][0]["classic_clothing"] = [dict(face="Front", classic_region="Torso", texture_ref="paint"),
                                          dict(face="Front", texture_ref="paint")]
clothes["parts"][1]["classic_clothing"] = [dict(face="Front", classic_region="Right", texture_ref="paint")]
dummy = import_rig(clothes)
for obj in dummy.children:
    torso = obj.get("rrb_part_id") == "root"
    uv = obj.data.uv_layers["RRB_Classic"]
    front = [uv.data[i].uv for p in obj.data.polygons[:2] for i in p.loop_indices]
    x, y = (231, 74) if torso else (217, 355)
    assert abs(min(pt.x for pt in front) * 585 - x - .5) < .001
    assert abs((1 - max(pt.y for pt in front)) * 559 - y - .5) < .001
    assert len(_image_nodes(obj.data.materials[0])) == (2 if torso else 1)
    assert ("RRB_Decal_Front" in obj.data.uv_layers) == torso
with tempfile.TemporaryDirectory() as folder:
    assert replace_proxies_from_studio_obj(dummy, str(objfile(folder, "root", "flat"))) == 1
    torso = next(o for o in dummy.children if o.get("rrb_part_id") == "root")
    assert "RRB_Classic" in torso.data.uv_layers and "RRB_Decal_Front" in torso.data.uv_layers
print("Block clothing, T-shirt layering and exact OBJ projection OK")
for mode in ("flat", "missing", "valid"):
    with tempfile.TemporaryDirectory() as folder:
        obj = objfile(folder, "child", mode)
        assert replace_proxies_from_studio_obj(rig, str(obj)) == 1
    current = proxy.data.materials[0]
    check_surface(current)
    if mode == "valid":
        assert any(n.image.packed_file and n.image.size[0] == 2 for n in _image_nodes(current))
    else:
        assert current == material
    assert proxy.data.uv_layers.active
print("Single-rig OBJ flat, missing and valid MTL OK")

# A reused material name must not give every part the last image from the MTL.
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    obj = objfile(folder, "child", "valid")
    rig2 = import_rig(valid_rig())
    first = obj.read_text()
    second = first.split("\n", 1)[1].replace("RRBID_child", "RRBID_root").replace("f 1/1 2/2 3/3", "f 4/4 5/5 6/6")
    obj.write_text(first + second)
    (root / "RrbidchildDiffuse.png").write_bytes((root / "paint.png").read_bytes())
    (root / "RrbidrootDiffuse.png").write_bytes((root / "paint.png").read_bytes())
    mtl = root / "export.mtl"
    text = "newmtl Surface\nmap_Kd RrbidrootDiffuse.png\nnewmtl Surface\nmap_Kd RrbidchildDiffuse.png\n"
    mtl.write_text(text)
    sources = {o:o.active_material for o in rig2.children if o.type == "MESH"}
    assert replace_proxies_from_studio_obj(rig2, str(obj), geometry_only=True) == 2
    assert all(o.active_material == mat for o, mat in sources.items())
    assert replace_proxies_from_studio_obj(rig2, str(obj)) == 2
    for o in sources:
        image = _image_nodes(o.active_material)[0].image
        assert image.packed_file and image.name.startswith("Rrbid" + o["rrb_part_id"] + "Diffuse")
    assert mtl.read_text() == text and obj.read_text() == first + second
    # One legitimate MTL slot may also have replaced two already known maps.
    distinct = valid_rig()
    distinct["textures"] = [pixels("red", [255, 0, 0]), pixels("blue", [0, 0, 255])]
    for part, texture in zip(distinct["parts"], ("red", "blue")):
        part["texture_ref"] = texture
    rig3 = import_rig(distinct)
    mtl.write_text("newmtl Surface\nmap_Kd paint.png\n")
    assert replace_proxies_from_studio_obj(rig3, str(obj)) == 2
    assert {o.active_material.node_tree.nodes["Roblox Texture"].image["rrb_texture_id"]
            for o in rig3.children if o.type == "MESH"} == {"red", "blue"}
print("RRB_MTL_OK: per-part ID recovery, reversed definitions, packed images and geometry only")

skin = import_rig(skinned_rig())
shell = next(o for o in skin.children if o.get("rrb_part_id") == "shell")
original = shell.data
with tempfile.TemporaryDirectory() as folder:
    assert replace_proxies_from_studio_obj(skin, str(objfile(folder, "shell", "valid"))) == 1
assert shell.data == original and shell.vertex_groups["tip"].weight(0) == .75
assert _image_nodes(shell.data.materials[0])[0].image.packed_file
assert _shader(shell.data.materials[0]).inputs["Alpha"].is_linked
print("Weighted mesh kept geometry, UVs and skin while adding OBJ texture")
scene = valid_scene()
scene["actors"], scene["cameras"], scene["export_camera"] = [], [], False
group = scene["animated_props"][0]
group["textures"] = data["textures"]
node = group["nodes"][0]
node.update(texture_ref="paint", surface_appearance=surface,
            decals=[dict(face="Back", texture_ref="paint")])
invalid = deepcopy(scene)
invalid["animated_props"][0]["nodes"][0]["surface_appearance"] = "invalid"
assert validate_scene_payload(invalid).errors
origin = import_cinematic_scene(scene)
prop = next(o for o in bpy.context.scene.objects if o.get("rrb_part_id") == node["id"])
with tempfile.TemporaryDirectory() as folder:
    pack = pack_geometry(objfile(folder, node["id"], "valid"), Path(folder)/"scene.rrbscene")
    with open_geometry(pack) as (obj, _):
        assert replace_scene_geometry(str(obj), origin) == 1
assert prop.data.uv_layers.get("RRB_Decal_Back")
check_surface(prop.data.materials[0])
assert any(n.label.startswith("Roblox Decal") for n in _image_nodes(prop.data.materials[0]))
name = prop.name
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "test.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
    material = bpy.data.objects[name].data.materials[0]
    check_surface(material)
    assert all(n.image.packed_file and all(n.image.size) for n in _image_nodes(material))
print("RRB_SURFACE_OK: scene OBJ, packed images, decals and PBR survived reload")
