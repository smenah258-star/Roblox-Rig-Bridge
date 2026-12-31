from __future__ import annotations

import gzip
import json
from copy import deepcopy
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from blender_extension.bridge_server import BridgeState, start_listener
from blender_extension.release_info import ADDON_VERSION
from sample_payloads import skinned_rig, valid_animation, valid_camera_animation, valid_rig
from cinematic_samples import valid_scene, valid_cinematic_animation


class BridgeServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = BridgeState()
        self.listener = start_listener(self.state, port=0)
        self.base_url = f"http://127.0.0.1:{self.listener.port}"

    def tearDown(self) -> None:
        self.listener.stop()

    def request(
        self, path: str, *, method: str = "GET", payload: dict | None = None,
        language: str | None = None, compressed: bool = False,
    ) -> tuple[int, dict]:
        data = None
        headers = {"Accept": "application/json"}
        if language is not None:
            headers["Accept-Language"] = language
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
            if compressed:
                data = gzip.compress(data)
                headers["Content-Encoding"] = "gzip"
        request = Request(
            self.base_url + path, data=data, headers=headers, method=method
        )
        try:
            with urlopen(request, timeout=2.0) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_default_english_and_localized_errors(self):
        path = "/v1/cinematics/latest?scene_id=missing"
        self.assertEqual(self.request(path), self.request(path, language="en"))
        payload = valid_scene()
        payload["origin"] = None
        for language, pattern in (("en", "Virtual scene frame"), ("ru", "Виртуальное начало")):
            status, body = self.request("/v1/scenes", method="POST", payload=payload, language=language)
            self.assertEqual(status, 422)
            self.assertIn(pattern, " ".join(body["details"]))

    def test_immutable_encoded_snapshot(self):
        payload = valid_cinematic_animation()
        payload["name"] = "Test {A} · Пример"
        expected = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        self.state.publish_cinematic(payload)
        payload["name"] = "Overwritten"
        snapshot = self.state.cinematic_bytes()
        self.assertEqual(snapshot, expected)
        self.assertIs(snapshot, self.state.cinematic_bytes(payload["scene_id"]))
        for language in ("en", "ru"):
            request = Request(self.base_url + "/v1/cinematics/latest",
                              headers={"Accept-Language": language})
            with urlopen(request, timeout=2) as response:
                self.assertEqual(response.read(), expected)

    def test_health(self) -> None:
        status, body = self.request("/v1/health")
        self.assertEqual(200, status)
        self.assertTrue(body["ok"])
        self.assertNotIn("module_path", body)
        self.assertEqual(1, body["protocol_version"])
        self.assertEqual(ADDON_VERSION, body["addon_version"])
        self.assertEqual(2, body["scene_version"])
        self.assertIn("cinematic_retarget", body["capabilities"])
        self.assertIn("skinned_mesh", body["capabilities"])
        self.assertIn("geometry_gzip", body["capabilities"])
        self.assertIn("geometry_ref", body["capabilities"])
        self.assertIn("terrain_obj_v1", body["capabilities"])
        self.assertIn("cinematic_camera_modes", body["capabilities"])
        self.assertIn("cinematic_named_scenes", body["capabilities"])
        self.assertIn("cinematic_player_start", body["capabilities"])
        self.assertIn("retarget_animation", body["capabilities"])
        self.assertGreater(body["process_id"], 0)

    def test_compressed_scene_with_referenced_geometry_and_decals(self):
        scene = valid_scene()
        nodes = scene["environment"]["nodes"]
        mesh = skinned_rig()["parts"][0]["geometry"]
        del mesh["skin"]
        nodes[0]["geometry"] = mesh
        nodes[0]["decals"] = [{"texture_ref": "test", "face": "Top", "tile": [2, 3, -1, .1]}]
        repeated = {**nodes[0], "id": "floor2", "geometry_ref": "floor"}
        del repeated["geometry"]
        nodes.append(repeated)
        self.assertEqual(202, self.request("/v1/scenes", method="POST", payload=scene, compressed=True)[0])
        self.assertEqual(scene, self.state.pop_scene_nowait())
        for ref in ("missing", "floor2", "room", "testProp-mesh", [], None):
            repeated["geometry_ref"] = ref
            self.assertEqual(422, self.request("/v1/scenes", method="POST", payload=scene)[0])
        repeated["geometry_ref"] = "floor"
        repeated["decals"][0]["tile"][0] = 0
        self.assertEqual(422, self.request("/v1/scenes", method="POST", payload=scene)[0])
        self.assertIsNone(self.state.pop_scene_nowait())

    def test_skinned_mesh_transfer_and_invalid_skin(self):
        rig = skinned_rig()
        self.assertEqual(self.request("/v1/rigs", method="POST", payload=rig, compressed=True)[0], 202)
        self.assertEqual(self.state.pop_rig_nowait(), rig)
        skin = rig["parts"][0]["geometry"]["skin"]
        skin["bones"][0] = "other_mesh_bone"
        self.assertEqual(self.request("/v1/rigs", method="POST", payload=rig)[0], 422)
        skin["bones"][0] = "stem"
        skin["weights"][0][0][1] = -1
        self.assertEqual(self.request("/v1/rigs", method="POST", payload=rig)[0], 422)
        self.assertIsNone(self.state.pop_rig_nowait())

    def test_compressed_scene_limit_precedes_queueing(self):
        scene = valid_scene()
        self.assertEqual(self.request("/v1/scenes", method="POST", payload=scene, compressed=True)[0], 202)
        self.assertEqual(self.state.pop_scene_nowait(), scene)
        self.listener.server.max_body_bytes = 2048
        scene["environment"]["warnings"] = ["a" * 8192]
        self.assertEqual(self.request("/v1/scenes", method="POST", payload=scene, compressed=True)[0], 413)
        self.assertIsNone(self.state.pop_scene_nowait())

    def test_occupied_port_reports_active_addon_version(self):
        with self.assertRaisesRegex(RuntimeError, ADDON_VERSION):
            start_listener(BridgeState(), port=self.listener.port)

    def test_rig_is_queued(self) -> None:
        status, body = self.request(
            "/v1/rigs", method="POST", payload=valid_rig()
        )
        self.assertEqual(202, status)
        self.assertTrue(body["ok"])
        self.assertNotIn("module_path", body)
        queued = self.state.pop_rig_nowait()
        self.assertIsNotNone(queued)
        self.assertEqual("test-rig", queued["rig_id"])

    def test_invalid_rig_returns_422(self) -> None:
        payload = valid_rig()
        payload["motors"][0]["part1_id"] = "missing"
        status, body = self.request(
            "/v1/rigs", method="POST", payload=payload
        )
        self.assertEqual(422, status)
        self.assertFalse(body["ok"])
        self.assertIn("details", body)

    def test_animation_is_returned(self) -> None:
        self.state.publish_animation(valid_animation())
        status, body = self.request("/v1/animations/latest")
        self.assertEqual(200, status)
        self.assertEqual("animation", body["kind"])
        self.assertEqual("Wave", body["name"])

    def test_missing_animation_returns_404(self) -> None:
        status, body = self.request("/v1/animations/latest")
        self.assertEqual(404, status)
        self.assertFalse(body["ok"])

    def test_missing_cutscene_responds_in_the_studio_language(self) -> None:
        path = "/v1/cinematics/latest?scene_id=empty"
        russian_status, russian_body = self.request(path, language="ru")
        english_status, english_body = self.request(path, language="en")
        self.assertEqual((404, 404), (russian_status, english_status))
        self.assertIn("выберите нужную сцену", russian_body["error"])
        self.assertIn("select the scene", english_body["error"])

    def test_retarget_clip_reaches_studio_without_a_target_rig_id(self) -> None:
        clip = valid_animation()
        clip["kind"] = "retarget_animation"
        del clip["rig_id"]
        del clip["root_part_id"]
        clip["bones"] = [
            {"name": pose["part_id"], "deform": True, "rest": pose["transform"]}
            for pose in clip["keyframes"][0]["poses"]
        ]
        self.state.publish_animation(clip)
        status, body = self.request("/v1/animations/latest")
        self.assertEqual(200, status)
        self.assertEqual(clip, body)

        clip["keyframes"][0]["poses"][0]["part_id"] = "other-bone"
        with self.assertRaisesRegex(ValueError, "one pose for each source bone"):
            self.state.publish_animation(clip)

    def test_camera_animation_is_returned(self) -> None:
        self.state.publish_camera_animation(valid_camera_animation())
        status, body = self.request("/v1/cameras/latest")
        self.assertEqual(200, status)
        self.assertEqual("camera_animation", body["kind"])
        self.assertEqual("IntroShot", body["name"])

    def test_missing_camera_animation_returns_404(self) -> None:
        status, body = self.request("/v1/cameras/latest")
        self.assertEqual(404, status)
        self.assertFalse(body["ok"])

    def test_cinematic_queue_is_independent_from_legacy_rigs(self):
        self.state.queue_rig(valid_rig())
        status, body = self.request("/v1/scenes", method="POST", payload=valid_scene())
        self.assertEqual(202, status)
        self.assertEqual("cinematic-test", self.state.pop_scene_nowait()["scene_id"])
        self.assertEqual("test-rig", self.state.pop_rig_nowait()["rig_id"])

    def test_invalid_scene_returns_readable_422(self):
        payload = valid_scene()
        payload.pop("origin")
        status, body = self.request("/v1/scenes", method="POST", payload=payload, language="ru")
        self.assertEqual(422, status)
        self.assertIn("Виртуальное начало координат", " ".join(body["details"]))
        self.assertIsNone(self.state.pop_scene_nowait())

    def test_scene_queue_limit_and_payload_copy(self):
        payload = valid_scene()
        self.state.queue_scene(payload)
        payload["name"] = "changed"
        self.assertEqual("CinematicScene", self.state.pop_scene_nowait()["name"])
        for _ in range(3):
            self.state.queue_scene(valid_scene())
        status, body = self.request("/v1/scenes", method="POST", payload=valid_scene())
        self.assertEqual(503, status)
        self.assertFalse(body["ok"])

    def test_refresh_pending_scene_keeps_latest_and_other_scenes(self):
        first, other, latest = valid_scene(), valid_scene(), valid_scene()
        first["correlation_id"], latest["correlation_id"] = "old", "new"
        other["scene_id"] = "other-scene"
        for payload in (first, other, latest):
            self.state.queue_scene(payload)
        self.assertEqual("new", self.state.pop_scene_nowait(first["scene_id"])["correlation_id"])
        self.assertIsNone(self.state.pop_scene_nowait(first["scene_id"]))
        self.assertEqual("other-scene", self.state.pop_scene_nowait()["scene_id"])
        self.assertIsNone(self.state.pop_scene_nowait())

    def test_update_flag_is_only_set_by_studio_transfer_header(self):
        self.assertIn("scene_update_v1", self.request("/v1/health")[1]["capabilities"])
        payload = valid_scene()
        req = Request(self.base_url + "/v1/scenes", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "X-RRB-Scene-Update": "1"})
        with urlopen(req, timeout=2) as response:
            self.assertEqual(response.status, 202)
        received = self.state.pop_scene_nowait()
        self.assertTrue(received.pop("_rrb_update_only"))
        self.assertEqual(received, payload)
        payload["_rrb_update_only"] = True
        self.assertEqual(self.request("/v1/scenes", method="POST", payload=payload)[0], 202)
        self.assertNotIn("_rrb_update_only", self.state.pop_scene_nowait())

    def test_prop_only_scene_http_roundtrip(self):
        payload = valid_scene()
        payload["actors"], payload["cameras"], payload["export_camera"] = [], [], False
        payload["environment"]["nodes"] = []
        status, body = self.request("/v1/scenes", method="POST", payload=payload)
        self.assertEqual(202, status)
        received = self.state.pop_scene_nowait()
        self.assertEqual([], received["actors"])
        self.assertEqual("TestProp", received["animated_props"][0]["name"])

    def test_audition_clock_is_scoped_and_expires(self):
        from unittest.mock import patch
        endpoint = "/v1/cinematics/audition?scene_id=shot"
        self.assertFalse(self.request(endpoint)[1]["playing"])
        packet = dict(scene_id="shot", time=2.25, session="run1", clip={"sounds": [{"asset_id": "rbxassetid://99"}]})
        self.state.set_audition(packet)
        self.assertFalse(self.request(endpoint+"2")[1]["playing"])
        reply = self.request(endpoint)[1]
        self.assertEqual(reply["clip"], packet["clip"])
        self.assertEqual(reply["time"], 2.25)
        self.assertNotIn("clip", self.request(endpoint+"&session=run1")[1])
        with patch("blender_extension.bridge_server.time.monotonic", return_value=self.state._audition[0]+2):
            self.assertFalse(self.state.audition("shot",None)["playing"])
        self.state.set_audition()
        self.assertFalse(self.request(endpoint)[1]["playing"])

    def test_studio_media_protocol(self):
        p = valid_cinematic_animation()
        p.update(actors=[], cameras=[], animated_props=[], export_camera=False,
            atmosphere=[dict(kind="Atmosphere", id="h", name="Sky",
                keyframes=[dict(frame=p["frame_start"], time=0, values=dict(Haze=1.2,Density=.4))])])
        self.assertIn("studio_media_v1", self.request("/v1/health")[1]["capabilities"])
        self.state.publish_cinematic(p)
        url="/v1/cinematics/latest?scene_id="+p["scene_id"]
        self.assertEqual(self.request(url)[0],409)
        self.assertEqual(self.request(url+"&studio_media=1"), (200,p))
        for change in (dict(Density=1.1),dict(Name="x"),dict(Color=[0,2,.3]),dict(ClockTime=12)):
            bad=deepcopy(p)
            bad["atmosphere"][0]["keyframes"][0]["values"]=change
            with self.assertRaises(ValueError):
                self.state.publish_cinematic(bad)

    def test_vfx_group_and_viewport_data(self):
        p = valid_scene()
        frame = [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]
        group = dict(id="g", name="Impact", include=True, count=16, delay=0, duration=4, frames=[5, 15])
        preview = dict(endpoint=dict(local_transform=frame), color=[[0, 1, .5, 0], [1, 1, .1, .2]], curve=[2, 2])
        p["effects"] = [dict(kind="Beam", id="ray", name="Ray", local_transform=frame, enabled=False,
                             width0=.1, width1=.3, group=group, preview=preview)]
        self.assertEqual(self.request("/v1/scenes", method="POST", payload=p)[0], 202)
        self.assertEqual(self.state.pop_scene_nowait(), p)
        for key, change in (("group", dict(count=0)), ("group", dict(include=1)), ("group", dict(delay=-1)),
                            ("group", dict(frames=[15, 5])), ("group", dict(frames=[5, 5])),
                            ("preview", dict(endpoint={"local_transform": frame[:3]})),
                            ("preview", dict(size=[[1, 1]])), ("preview", dict(color=[[0, 1, 0, 0]]*33)),
                            ("preview", dict(speed=[5, 0])), ("preview", dict(curve=[0]))):
            bad = deepcopy(p)
            bad["effects"][0][key].update(change)
            self.assertEqual(self.request("/v1/scenes", method="POST", payload=bad)[0], 422)

    def test_terrain_only_scene(self):
        scene = valid_scene()
        scene.update(actors=[], animated_props=[], cameras=[], export_camera=False, terrain_obj=True)
        scene["environment"]["nodes"] = []
        self.assertEqual(self.request("/v1/scenes", method="POST", payload=scene)[0], 202)
        self.assertEqual(self.state.pop_scene_nowait(), scene)
        scene["terrain_obj"] = "true"
        self.assertEqual(self.request("/v1/scenes", method="POST", payload=scene)[0], 422)

    def test_vfx_atlas_transfer_and_limits(self):
        self.assertIn("vfx_textures_v1", self.request("/v1/health")[1]["capabilities"])
        p = valid_scene()
        p["vfx_textures"] = [dict(id="atlas", width=2, height=2, rgba_base64="AAAAAAAAAAAAAAAAAAAAAA==")]
        atlas = dict(columns=2, rows=2, fps=[5, 10], mode="OneShot", random_start=True)
        preview = dict(texture_ref="atlas", flipbook=atlas, spin=[-20, 20], rotation=[0, 360],
                       orientation="FacingCamera", squash=[[0, .2, 0]], offset=-.1)
        p["effects"] = [dict(id="shock", name="Shock", kind="ParticleEmitter", enabled=False, rate=0,
                             preview=preview, local_transform=[0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1])]
        for mode in ("Loop", "OneShot", "Random", "PingPong"):
            atlas["mode"] = mode
            self.assertEqual(self.request("/v1/scenes", method="POST", payload=p)[0], 202)
            self.assertEqual(self.state.pop_scene_nowait(), p)
        for value in (dict(columns=0), dict(rows=True), dict(mode="??"), dict(fps=[10, 5]),
                      dict(fps=[-1, 5]), dict(random_start=1)):
            bad = deepcopy(p)
            bad["effects"][0]["preview"]["flipbook"].update(value)
            self.assertEqual(self.request("/v1/scenes", method="POST", payload=bad)[0], 422)
        for change in (dict(width=1025), dict(height=0), dict(rgba_base64=[])):
            bad = deepcopy(p)
            bad["vfx_textures"][0].update(change)
            self.assertEqual(self.request("/v1/scenes", method="POST", payload=bad)[0], 422)
        p["vfx_textures"] *= 2
        self.assertEqual(self.request("/v1/scenes", method="POST", payload=p)[0], 422)

    def test_vfx_transport_and_older_receivers(self):
        p = valid_cinematic_animation()
        key = dict(frame=p["frame_start"], time=0, enabled=False, rate=0)
        p.update(actors=[], cameras=[], animated_props=[], export_camera=False,
                 effects=[dict(kind="ParticleEmitter", id="fx", name="Dust", keyframes=[key],
                               bursts=[dict(frame=4, count=12)])])
        self.assertIn("vfx_tracks_v1", self.request("/v1/health")[1]["capabilities"])
        self.state.publish_cinematic(p)
        url = "/v1/cinematics/latest?scene_id=" + p["scene_id"]
        self.assertEqual(self.request(url)[0], 409)
        self.assertEqual(self.request(url+"&vfx_tracks=1"), (200, p))
        for change in (dict(enabled=1), dict(base_enabled=3), dict(rate=-1), dict(rate=float("nan")), dict(time=1.0)):
            bad = deepcopy(p)
            bad["effects"][0]["keyframes"][0].update(change)
            with self.assertRaises(ValueError):
                self.state.publish_cinematic(bad)
        for change in (dict(grouped=0), dict(count=True), dict(count=0), dict(count=1001), dict(frame=31), dict(frame=.5)):
            bad = deepcopy(p)
            bad["effects"][0]["bursts"][0].update(change)
            with self.assertRaises(ValueError):
                self.state.publish_cinematic(bad)
        self.assertEqual(self.state.latest_cinematic(), p)

    def test_light_transport_and_older_receivers(self):
        p = valid_cinematic_animation()
        key = dict(p["actors"][0]["root_motion"]["keyframes"][0],
                   brightness=1, enabled=True, shadows=False, color=[.1, .2, .3], range=16, angle=45)
        p.update(actors=[], cameras=[], animated_props=[], export_camera=False,
                 lights=[dict(kind="SpotLight", id="lamp1", name="Lamp", keyframes=[key])])
        self.assertIn("light_tracks_v1", self.request("/v1/health")[1]["capabilities"])
        self.state.publish_cinematic(p)
        url = "/v1/cinematics/latest?scene_id=" + p["scene_id"]
        self.assertEqual(self.request(url)[0], 409)
        self.assertEqual(self.request(url+"&light_tracks=1"), (200, p))
        for change in (dict(enabled=1), dict(range=130), dict(color=[1, 2, 3]), dict(angle=-1),
                       dict(shadows="true"), dict(brightness=-3), dict(time=1.0)):
            bad = deepcopy(p)
            bad["lights"][0]["keyframes"][0].update(change)
            with self.assertRaises(ValueError):
                self.state.publish_cinematic(bad)
        self.assertEqual(self.state.latest_cinematic(), p)

    def test_sound_transport_and_older_receivers(self):
        payload = valid_cinematic_animation()
        first = payload["frame_start"]
        payload.update(frame_end=first+60, duration=60/payload["fps"], sounds=[
            dict(name="Step", frame=first+4, end_frame=first+22, asset_id="rbxassetid://123",
                 volume=.7, offset=.05, channel="VISUAL")])
        self.assertIn("sound_tracks_v1", self.request("/v1/health")[1]["capabilities"])
        url = "/v1/cinematics/latest?scene_id=" + payload["scene_id"]
        self.state.publish_cinematic(payload)
        self.assertEqual(self.request(url)[0], 409)
        self.assertEqual(self.request(url+"&sound_tracks=1"), (200, payload))
        for patch in (dict(channel="SERVER"), dict(asset_id="https://example.com/file.wav"),
                      dict(asset_id=""), dict(asset_id="rbxassetid://0"), dict(volume=11),
                      dict(offset=-1), dict(name=""), dict(frame=False), dict(local_file="private"),
                      dict(end_frame=first+4), dict(end_frame=first+61)):
            bad = deepcopy(payload)
            bad["sounds"][0].update(patch)
            with self.assertRaises(ValueError):
                self.state.publish_cinematic(bad)
        self.assertEqual(self.state.latest_cinematic(), payload)

    def test_event_transport_and_reimport(self):
        payload = valid_cinematic_animation()
        first, last = payload["frame_start"], payload["frame_end"] + 30
        payload.update(scene_version=3, frame_end=last, duration=(last-first)/payload["fps"],
                       events=[dict(id=1, name="Grab", frame=first, channel="SERVER"),
                               dict(id=2, name="Grab", frame=last, channel="SERVER")])
        self.assertIn("timeline_events_v1", self.request("/v1/health")[1]["capabilities"])
        url = "/v1/cinematics/latest?scene_id=" + payload["scene_id"] + "&scene_version=3"
        for frame in (first, first + 3):
            payload["events"][0]["frame"] = frame
            self.state.publish_cinematic(payload)
            self.assertEqual(self.request(url), (200, payload))
        self.assertEqual(self.request("/v1/cinematics/latest")[0], 409)
        self.assertIn("обновите", self.request("/v1/cinematics/latest", language="ru")[1]["error"])
        for patch in (dict(id=1), dict(frame=last+1), dict(name=" "), dict(channel="ALL"),
                      dict(frame=True), dict(name="я"*17), dict(code="print(1)")):
            bad = deepcopy(payload)
            bad["events"][1].update(patch)
            with self.assertRaises(ValueError):
                self.state.publish_cinematic(bad)
        for patch in (dict(scene_version=2), dict(duration=0), dict(events=[]),
                      dict(events=list(reversed(payload["events"])))):
            with self.assertRaises(ValueError):
                self.state.publish_cinematic({**payload, **patch})
        self.assertEqual(self.request(url), (200, payload))

    def test_cinematic_publication_does_not_replace_legacy_animation(self):
        self.state.publish_animation(valid_animation())
        self.state.publish_cinematic(valid_cinematic_animation())
        status, body = self.request("/v1/cinematics/latest")
        self.assertEqual(200, status)
        self.assertEqual("cinematic_animation", body["kind"])
        self.assertNotIn("environment", body)
        self.assertEqual("Wave", self.state.latest_animation()["name"])
        body["name"] = "changed"
        self.assertEqual("CinematicScene", self.state.latest_cinematic()["name"])

    def test_missing_cinematic_returns_404(self):
        status, body = self.request("/v1/cinematics/latest")
        self.assertEqual(404, status)

    def test_named_scenes_keep_independent_exports(self):
        first, second = valid_cinematic_animation(), valid_cinematic_animation()
        first["scene_id"], first["name"] = "hall", "Коридор"
        second["scene_id"], second["name"] = "testProp", "Объект"
        self.state.publish_cinematic(first)
        self.state.publish_cinematic(second)
        for payload in (first, second):
            status, body = self.request("/v1/cinematics/latest?scene_id=" + payload["scene_id"])
            self.assertEqual(200, status)
            self.assertEqual(payload, body)
        status, body = self.request("/v1/cinematics/latest?scene_id=unknown")
        self.assertEqual(404, status)
        self.assertEqual(second, self.state.latest_cinematic())
        self.state.latest_cinematic("hall")["name"] = "mutated"
        self.assertEqual("Коридор", self.state.latest_cinematic("hall")["name"])

    def test_scene_export_cache_has_bounded_retention(self):
        for index in range(10):
            payload = valid_cinematic_animation()
            payload["scene_id"] = "scene-" + str(index)
            self.state.publish_cinematic(payload)
        self.assertIsNone(self.state.latest_cinematic("scene-0"))
        self.assertIsNone(self.state.latest_cinematic("scene-1"))
        self.assertIsNotNone(self.state.latest_cinematic("scene-2"))
        self.assertIsNotNone(self.state.latest_cinematic("scene-9"))

    def test_large_cinematic_http_and_failed_publication_preserve_previous(self):
        payload = valid_cinematic_animation()
        template = payload["cameras"][0]["keyframes"][0]
        payload["cameras"][0]["keyframes"] = [
            {**deepcopy(template), "frame": frame, "time": frame / 30}
            for frame in range(2500)]
        payload["name"] = "Объект и игрок 😀"
        payload["frame_end"], payload["duration"] = 2499, 2499 / 30
        self.assertGreater(len(json.dumps(payload, separators=(",", ":"))), 200_000)
        self.state.publish_cinematic(payload)
        status, body = self.request("/v1/cinematics/latest")
        self.assertEqual(200, status)
        self.assertEqual(payload, body)
        invalid = deepcopy(payload)
        invalid["cameras"][0]["keyframes"][30]["field_of_view"] = 999
        with self.assertRaises(ValueError):
            self.state.publish_cinematic(invalid)
        self.assertEqual(payload, self.state.latest_cinematic())


if __name__ == "__main__":
    unittest.main()
