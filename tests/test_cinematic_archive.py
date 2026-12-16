import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from blender_extension.cinematic_archive import pack_geometry, open_geometry, obj_assets
from cinematic_samples import valid_scene


class GeometryPackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "images").mkdir()
        (self.root / "images/wood texture.png").write_bytes(b"example pixels")
        self.obj = self.root / "Room.obj"
        self.obj.write_text('mtllib "Room materials.mtl"\no RRB_P_foo\nv 0 0 0\n', encoding="utf-8")
        (self.root / "Room materials.mtl").write_text('newmtl Wood\nmap_Kd -s 1 1 1 "images/wood texture.png"\n', encoding="utf-8")

    def test_one_file_preserves_materials_textures_and_bones_metadata(self):
        package = self.root / "Room.rrbscene"
        payload = valid_scene()
        pack_geometry(self.obj, package, payload)
        with open_geometry(package) as (obj, restored):
            self.assertEqual(payload, restored)
            self.assertEqual(self.obj.read_bytes(), obj.read_bytes())
            self.assertEqual(3, len(obj_assets(obj)[1]))
            extracted = obj.parent
        self.assertFalse(extracted.exists())
        self.assertTrue(self.obj.exists())
        with zipfile.ZipFile(package) as archive:
            self.assertEqual(5, len(archive.namelist()))

    def test_plain_obj_does_not_require_a_bundle(self):
        with open_geometry(self.obj) as (obj, scene):
            self.assertEqual(self.obj, obj)
            self.assertIsNone(scene)

    def test_missing_material_is_readable_and_keeps_prior_output(self):
        package = self.root / "Room.rrbscene"
        package.write_bytes(b"prior output")
        (self.root / "Room materials.mtl").unlink()
        with self.assertRaisesRegex(ValueError, "Missing companion"):
            pack_geometry(self.obj, package)
        self.assertEqual(b"prior output", package.read_bytes())

    def test_rejects_source_traversal_and_non_visual_files(self):
        self.obj.write_text("mtllib ../private.mtl")
        with self.assertRaisesRegex(ValueError, "Invalid path"):
            pack_geometry(self.obj, self.root / "bad.zip")
        self.obj.write_text('mtllib "Room materials.mtl"')
        (self.root / "Room materials.mtl").write_text("map_Kd logic.lua")
        (self.root / "logic.lua").write_text("do not include scripts")
        with self.assertRaisesRegex(ValueError, "unsupported"):
            pack_geometry(self.obj, self.root / "bad.zip")

    def test_rejects_archive_traversal_duplicates_and_size(self):
        path = self.root / "bad.rrbscene"
        # Synthetic archive entries with traversal, drive and POSIX roots.
        filename = "bad.obj"
        for invalid in ("../" + filename, "X:" + "/" + filename, "/" + filename):
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(invalid, "x")
            with self.assertRaises(ValueError), open_geometry(path):
                self.fail("unsafe archive opened")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("a.obj", "x")
            archive.writestr("A.OBJ", "x")
        with self.assertRaises(ValueError), open_geometry(path):
            self.fail("ambiguous archive opened")
        pack_geometry(self.obj, path)
        with patch("blender_extension.cinematic_archive.MAX_TOTAL", 1):
            with self.assertRaises(ValueError), open_geometry(path):
                self.fail("oversize archive opened")

    def test_rejects_non_bridge_zip_and_invalid_scene(self):
        path = self.root / "other.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("my.obj", "v 0 0 0")
        with self.assertRaisesRegex(ValueError, "not a Rig Bridge"), open_geometry(path):
            self.fail("arbitrary ZIP opened")
        payload = valid_scene()
        payload["origin"]["cframe"][0] = 999
        with self.assertRaises(ValueError):
            pack_geometry(self.obj, self.root / "invalid.rrbscene", payload)


if __name__ == "__main__":
    unittest.main()
