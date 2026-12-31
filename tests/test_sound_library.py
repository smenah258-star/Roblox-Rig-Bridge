"""No requests to Roblox. The mock verifies exactly where a credential would go."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from blender_extension import sound_library as library


class Effects(unittest.TestCase):
    def test_authorized_delivery(self):
        signed = "https://t1.rbxcdn.com/a/test?value=one"
        metadata = json.dumps(dict(assetTypeId=3, location=signed)).encode()
        content = b"OggS" + bytes(40) + b"vorbis"
        with patch.object(library, "_get", side_effect=[metadata, content]) as get:
            self.assertEqual(library.effect("rbxassetid://900", "sample-key"), (".ogg", content))
            first, second = [r.args for r in get.call_args_list]
            self.assertEqual(first[:2], ("apis.roblox.com", "/asset-delivery-api/v1/assetId/900"))
            self.assertEqual(first[2]["x-api-key"], "sample-key")
            self.assertEqual(second[:3], ("t1.rbxcdn.com", "/a/test?value=one", {}))

    def test_foreign_locations_wrong_types_and_missing_authorization(self):
        for url in ("http://test.rbxcdn.com/file", "https://127.0.0.1/a",
                    "https://t1.rbxcdn.com:9000/test", "https://t1.rbxcdn.com@other.invalid/a",
                    "https://t1.rbxcdn.com.invalid/a"):
            with patch.object(library, "_get", return_value=json.dumps(dict(location=url))) as get:
                with self.assertRaises(ValueError):
                    library.effect("rbxassetid://100", "sample-key")
                self.assertEqual(get.call_count, 1)
        with patch.object(library, "_get") as get:
            with self.assertRaises(PermissionError):
                library.effect("rbxassetid://100", "")
            with self.assertRaises(ValueError):
                library.effect("rbxassetid://20/../1", "sample-key")
            self.assertFalse(get.called)
        for blob in (b"<html>", b"binary", b"RIFF----OTHER", b"OggS--other"):
            with patch.object(library, "_get", side_effect=[
                    '{"location":"https://t1.rbxcdn.com/a"}', blob]):
                with self.assertRaises(ValueError):
                    library.effect("rbxassetid://100", "sample-key")

    def test_id_lookup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"417.ogg"
            path.touch()
            self.assertEqual(library.lookup(folder, "rbxassetid://417"), path)
            self.assertIsNone(library.lookup(folder, "rbxassetid://41"))
            with self.assertRaises(ValueError):
                library.lookup(folder, "rbxassetid://../417")
