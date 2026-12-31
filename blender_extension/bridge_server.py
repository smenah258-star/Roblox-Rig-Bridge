"""Local HTTP transport used by the Blender extension."""

from __future__ import annotations

from .ui_language import tr
from copy import deepcopy
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import gzip
from io import BytesIO
import json
import zlib
from queue import Empty, Full, Queue
import threading
import os
import time
import socket
from urllib.request import urlopen
from urllib.parse import urlsplit, parse_qs
from collections import OrderedDict
from typing import Any, Callable

from .protocol import (
    MAX_GEOMETRY_JSON_BYTES,
    validate_animation_payload,
    validate_camera_animation_payload,
    validate_retarget_animation_payload,
    validate_rig_payload,
)
from .cinematic_protocol import validate_scene_payload, validate_cinematic_animation
from .release_info import ADDON_VERSION, SCENE_VERSION
from .localization import russian


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 32191
MAX_BODY_BYTES = 32 * 1024 * 1024
MAX_PENDING_RIGS = 3

LogCallback = Callable[[str, str, str | None], None]


class BridgeBusyError(RuntimeError):
    pass


class BridgeState:
    def __init__(self, log_callback: LogCallback | None = None) -> None:
        self._rig_queue: Queue[dict[str, Any]] = Queue(MAX_PENDING_RIGS)
        self._animation_lock = threading.Lock()
        self._latest_animation: dict[str, Any] | None = None
        self._camera_lock = threading.Lock()
        self._latest_camera_animation: dict[str, Any] | None = None
        self._log_callback = log_callback
        self._scene_queue: Queue[dict[str, Any]] = Queue(MAX_PENDING_RIGS)
        self._cinematic_lock = threading.Lock()
        self._latest_cinematic: tuple[bytes, int, bool, bool, bool, bool] | None = None
        self._cinematics = OrderedDict()
        self._audition = None

    def set_audition(self, snapshot=None):
        # Main thread passes plain data only. The HTTP worker never calls bpy.
        self._audition = (time.monotonic(), snapshot) if snapshot else None

    def audition(self, scene_id, known):
        current = self._audition
        if not current:
            return {"playing": False}
        stamp, data = current
        age = time.monotonic() - stamp
        if age > 1.25 or not scene_id or scene_id != data["scene_id"]:
            return {"playing": False}
        result = dict(playing=True, session=data["session"], time=data["time"], age=age)
        if known != data["session"]:
            result["clip"] = data["clip"]
        return result

    def queue_scene(self, payload: dict[str, Any], *, _owned: bool = False) -> None:
        validate_scene_payload(payload).require_valid()
        try:
            self._scene_queue.put_nowait(payload if _owned else deepcopy(payload))
        except Full as exc:
            raise BridgeBusyError("Cinematic scene queue is full; import the pending scene first") from exc
        self.log("INFO", f"Queued cinematic {payload['name']!r}", payload.get("correlation_id"))

    def pop_scene_nowait(self, scene_id: str | None = None) -> dict[str, Any] | None:
        if scene_id is not None:
            # Refresh the visible package without dropping queued other scenes.
            # Queue.mutex protects this from the HTTP producer thread.
            with self._scene_queue.mutex:
                matches = [item for item in self._scene_queue.queue if item["scene_id"] == scene_id]
                if not matches:
                    return None
                for item in matches:
                    self._scene_queue.queue.remove(item)
                self._scene_queue.not_full.notify_all()
                return matches[-1]
        try:
            return self._scene_queue.get_nowait()
        except Empty:
            return None

    def publish_cinematic(self, payload: dict[str, Any]) -> None:
        validate_cinematic_animation(payload).require_valid()
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > 30 * 1024 * 1024:
            raise ValueError("Cinematic animation exceeds 30 MiB; increase sample step or shorten the timeline")
        with self._cinematic_lock:
            snapshot = (encoded, payload["scene_version"], bool(payload.get("sounds")), bool(payload.get("lights")),
                        bool(payload.get("atmosphere") or any(set(c) & {"source_id", "looped", "speed"} for c in payload.get("sounds", ()))),
                        bool(payload.get("effects")))
            self._cinematics[payload["scene_id"]] = snapshot
            self._cinematics.move_to_end(payload["scene_id"])
            while len(self._cinematics) > 8 or sum(len(item[0]) for item in self._cinematics.values()) > 96*1024*1024:
                self._cinematics.popitem(last=False)
            self._latest_cinematic = snapshot

    def cinematic_snapshot(self, scene_id: str | None = None) -> tuple[bytes, int, bool, bool, bool, bool] | None:
        # Immutable snapshots can outlive eviction while a request is in flight.
        with self._cinematic_lock:
            return self._latest_cinematic if scene_id is None else self._cinematics.get(scene_id)

    def cinematic_bytes(self, scene_id: str | None = None) -> bytes | None:
        snapshot = self.cinematic_snapshot(scene_id)
        return snapshot[0] if snapshot else None

    def latest_cinematic(self, scene_id: str | None = None) -> dict[str, Any] | None:
        encoded = self.cinematic_bytes(scene_id)
        return json.loads(encoded) if encoded is not None else None

    def log(
        self, level: str, message: str, correlation_id: str | None = None
    ) -> None:
        if self._log_callback:
            self._log_callback(level, message, correlation_id)

    def queue_rig(self, payload: dict[str, Any], *, _owned: bool = False) -> None:
        validation = validate_rig_payload(payload)
        validation.require_valid()
        for warning in validation.warnings:
            self.log("WARNING", warning, payload.get("correlation_id"))
        try:
            self._rig_queue.put_nowait(payload if _owned else deepcopy(payload))
        except Full as exc:
            raise BridgeBusyError(
                "Blender import queue is full; wait for the current import"
            ) from exc
        self.log(
            "INFO",
            f"Queued rig {payload.get('name')!r}",
            payload.get("correlation_id"),
        )

    def pop_rig_nowait(self) -> dict[str, Any] | None:
        try:
            return self._rig_queue.get_nowait()
        except Empty:
            return None

    def publish_animation(self, payload: dict[str, Any]) -> None:
        if payload.get("kind") == "retarget_animation":
            validate_retarget_animation_payload(payload).require_valid()
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(encoded) > MAX_BODY_BYTES:
                raise ValueError(tr('Анимация превышает 32 МиБ. Увеличьте шаг кадров или сократите таймлайн'))
        else:
            validate_animation_payload(payload).require_valid()
        with self._animation_lock:
            self._latest_animation = deepcopy(payload)
        self.log(
            "INFO",
            f"Animation {payload.get('name')!r} is ready for Studio",
            payload.get("correlation_id"),
        )

    def latest_animation(self) -> dict[str, Any] | None:
        with self._animation_lock:
            if self._latest_animation is None:
                return None
            return deepcopy(self._latest_animation)

    def publish_camera_animation(self, payload: dict[str, Any]) -> None:
        validate_camera_animation_payload(payload).require_valid()
        with self._camera_lock:
            self._latest_camera_animation = deepcopy(payload)
        self.log(
            "INFO",
            f"Camera animation {payload.get('name')!r} is ready for Studio",
            payload.get("correlation_id"),
        )

    def latest_camera_animation(self) -> dict[str, Any] | None:
        with self._camera_lock:
            if self._latest_camera_animation is None:
                return None
            return deepcopy(self._latest_camera_animation)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows SO_REUSEADDR permits two live listeners on the same endpoint.
    # Studio could then reach old Blender code despite an updated extension.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(
        self,
        address: tuple[str, int],
        state: BridgeState,
        max_body_bytes: int,
    ) -> None:
        self.bridge_state = state
        self.max_body_bytes = max_body_bytes
        super().__init__(address, _Handler)


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    protocol_version = "HTTP/1.1"
    timeout = 30  # Release idle or abandoned connections, including partial bodies.

    def log_message(self, format_string: str, *args: object) -> None:
        # Structured bridge logs are more useful than BaseHTTPRequestHandler's
        # raw stderr output.
        return

    def _send_json(
        self, status: HTTPStatus | int, payload: dict[str, Any]
    ) -> None:
        payload = dict(payload)
        if self.headers.get("Accept-Language", "").lower().startswith("ru"):
            for field in ("error", "message"):
                if isinstance(payload.get(field), str):
                    payload[field] = russian(payload[field])
            for field in ("details", "warnings"):
                if isinstance(payload.get(field), list):
                    payload[field] = [russian(item) for item in payload[field]]
        encoded = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        self._send_bytes(status, encoded)

    def _send_bytes(self, status: int, encoded: bytes) -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json(self) -> dict[str, Any] | None:
        content_type = self.headers.get("Content-Type", "")
        if "application/json" not in content_type.lower():
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {
                    "ok": False,
                    "error": "Content-Type must be application/json",
                },
            )
            return None
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": "Invalid Content-Length"},
            )
            return None
        if length <= 0:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": "Request body is empty"},
            )
            return None
        if length > self.server.max_body_bytes:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {
                    "ok": False,
                    "error": (
                        f"Request exceeds {self.server.max_body_bytes} byte limit"
                    ),
                },
            )
            return None
        encoding = self.headers.get("Content-Encoding", "identity").strip().lower()
        if encoding not in ("identity", "gzip"):
            self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"ok": False, "error": "Unsupported Content-Encoding"})
            return None
        try:
            raw = self.rfile.read(length)
            if encoding == "gzip":
                limit = min(MAX_GEOMETRY_JSON_BYTES, 2 * self.server.max_body_bytes)
                with gzip.GzipFile(fileobj=BytesIO(raw)) as compressed:
                    raw = compressed.read(limit + 1)
                if len(raw) > limit:
                    self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"ok": False, "error": "Geometry exceeds the decoded size limit"})
                    return None
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, OSError, EOFError, zlib.error) as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": f"Invalid JSON: {exc}"},
            )
            return None
        if not isinstance(decoded, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": "JSON root must be an object"},
            )
            return None
        return decoded

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Allow", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/v1/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "service": "roblox-rig-bridge",
                    "protocol_version": 1,
                    "addon_version": ADDON_VERSION,
                    "scene_version": SCENE_VERSION,
                    "process_id": os.getpid(),
                    "capabilities": ["rig", "skinned_mesh", "shared_skin", "geometry_gzip", "geometry_ref", "surface_maps", "retarget_animation", "camera_animation", "cinematic_scene_v2",
                                     "cinematic_retarget", "cinematic_camera_modes",
                                     "cinematic_named_scenes", "cinematic_player_start", "prop_scale", "timeline_events_v1", "sound_tracks_v1", "light_tracks_v1", "studio_media_v1", "scene_update_v1", "vfx_tracks_v1", "vfx_textures_v1", "terrain_obj_v1"],
                },
            )
            return
        route = urlsplit(self.path)
        if route.path == "/v1/cinematics/audition":
            query = parse_qs(route.query)
            packet = self.server.bridge_state.audition(query.get("scene_id", [None])[0], query.get("session", [None])[0])
            self._send_json(HTTPStatus.OK, packet)
            return
        if route.path == "/v1/cinematics/latest":
            query = parse_qs(route.query)
            scene_id = query.get("scene_id", [None])[0]
            snapshot = self.server.bridge_state.cinematic_snapshot(scene_id)
            if snapshot is not None:
                encoded, version, audio, lights, media, effects = snapshot
                if effects and "1" not in query.get("vfx_tracks", ()):
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": (
                        "Установите сборку плагина Studio 1.6.0 с поддержкой VFX."
                        if self.headers.get("Accept-Language", "").lower().startswith("ru")
                        else "Install the 1.6.0 Studio build with VFX support."
                    )})
                    return
                if media and "1" not in query.get("studio_media", ()):
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": (
                        "Обновите плагин Studio для переноса освещения и звуков."
                        if self.headers.get("Accept-Language", "").lower().startswith("ru")
                        else "Update the Studio plugin to transfer lighting and sounds."
                    )})
                    return
                if lights and "1" not in query.get("light_tracks", ()):
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": (
                        "Для света обновите плагин Studio до версии 1.6.0."
                        if self.headers.get("Accept-Language", "").lower().startswith("ru")
                        else "Update the Studio plugin to 1.6.0 to import lights."
                    )})
                    return
                if audio and "1" not in query.get("sound_tracks", ()):
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": (
                        "Для звуков обновите плагин Studio до версии 1.5.0 или новее."
                        if self.headers.get("Accept-Language", "").lower().startswith("ru")
                        else "Update the Studio plugin to 1.5.0 or later to import sound tracks."
                    )})
                    return
                if version == 3 and "3" not in query.get("scene_version", ()):
                    self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": (
                        "Для событий обновите плагин Studio до версии 1.2.0 или новее."
                        if self.headers.get("Accept-Language", "").lower().startswith("ru")
                        else "Update the Studio plugin to 1.2.0 or later to import timeline events."
                    )})
                    return
                self._send_bytes(HTTPStatus.OK, encoded)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": (
                                "In Blender, select the scene and choose Send animation to Studio. "
                                "There is no animation for this scene yet."
                                if not self.headers.get("Accept-Language", "").lower().startswith("ru")
                                else "В Blender выберите нужную сцену и нажмите «Отправить анимацию в Studio». Для выбранной сцены ещё нет пакета."
                            )})
            return
        if self.path == "/v1/animations/latest":
            animation = self.server.bridge_state.latest_animation()
            if animation is None:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {
                        "ok": False,
                        "error": (
                            "In Blender, choose Send animation to Studio first."
                        ),
                    },
                )
                return
            self._send_json(HTTPStatus.OK, animation)
            return
        if self.path == "/v1/cameras/latest":
            camera_animation = (
                self.server.bridge_state.latest_camera_animation()
            )
            if camera_animation is None:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {
                        "ok": False,
                        "error": (
                            "In Blender, choose Send camera to Studio first."
                        ),
                    },
                )
                return
            self._send_json(HTTPStatus.OK, camera_animation)
            return
        self._send_json(
            HTTPStatus.NOT_FOUND,
            {"ok": False, "error": f"Unknown endpoint {self.path!r}"},
        )

    def do_POST(self) -> None:
        if self.path not in {"/v1/rigs", "/v1/scenes"}:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"ok": False, "error": f"Unknown endpoint {self.path!r}"},
            )
            return
        payload = self._read_json()
        if payload is None:
            return
        # The request owns this decoded tree. Hand it off without a second mesh copy.
        correlation_id = payload.get("correlation_id")
        try:
            if self.path == "/v1/scenes":
                # The transfer intent is local to the queue, never part of saved scene data.
                payload.pop("_rrb_update_only", None)
                if self.headers.get("X-RRB-Scene-Update") == "1":
                    payload["_rrb_update_only"] = True
                self.server.bridge_state.queue_scene(payload, _owned=True)
            else:
                self.server.bridge_state.queue_rig(payload, _owned=True)
        except BridgeBusyError as exc:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {
                    "ok": False,
                    "correlation_id": correlation_id,
                    "error": str(exc),
                },
            )
            return
        except ValueError as exc:
            errors = getattr(exc, "errors", [str(exc)])
            warnings = getattr(exc, "warnings", [])
            self._send_json(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                {
                    "ok": False,
                    "correlation_id": correlation_id,
                    "error": "Scene validation failed" if self.path == "/v1/scenes" else "Rig validation failed",
                    "details": errors,
                    "warnings": warnings,
                },
            )
            return
        except Exception as exc:
            self.server.bridge_state.log(
                "ERROR", f"Failed to queue rig: {exc}", correlation_id
            )
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {
                    "ok": False,
                    "correlation_id": correlation_id,
                    "error": "Internal bridge error while queueing rig",
                },
            )
            return
        self._send_json(
            HTTPStatus.ACCEPTED,
            {
                "ok": True,
                "correlation_id": correlation_id,
                "message": "Scene accepted and queued in Blender" if self.path == "/v1/scenes" else "Rig accepted and queued in Blender",
            },
        )


@dataclass
class Listener:
    server: _Server
    thread: threading.Thread

    @property
    def host(self) -> str:
        return str(self.server.server_address[0])

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        if self.thread.is_alive():
            self.thread.join(timeout=2.0)


def start_listener(
    state: BridgeState,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    max_body_bytes: int = MAX_BODY_BYTES,
) -> Listener:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("For safety, the bridge may only listen on localhost")
    try:
        server = _Server((host, int(port)), state, int(max_body_bytes))
    except OSError as exc:
        diagnostic = ""
        try:
            with urlopen(f"http://{host}:{port}/v1/health", timeout=1) as response:
                health = json.load(response)
            diagnostic = tr(' Отвечает расширение {}; PID {}.', health.get('addon_version', tr('со старым кодом в памяти')), health.get('process_id', '?'))
        except Exception:
            pass
        raise RuntimeError(tr('Порт {} занят другой копией сервера.{} Закройте старый Blender или отключите другую копию Rig Bridge, затем подключитесь снова.', port, diagnostic)) from exc
    thread = threading.Thread(
        target=server.serve_forever,
        name="RobloxRigBridgeHTTP",
        daemon=True,
    )
    thread.start()
    state.log("INFO", f"Listening on {host}:{server.server_address[1]}")
    return Listener(server=server, thread=thread)
