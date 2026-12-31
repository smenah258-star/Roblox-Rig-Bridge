"""Local effect lookup and explicit, read-only Roblox Open Cloud delivery.

No bpy, cookies, ambient credentials or connection to the Studio bridge.
Only the initial fixed API endpoint receives the user's temporary API key.
"""
import http.client
import json
from pathlib import Path
import re
import ssl
import time
from urllib.parse import urlsplit

EXTENSIONS = (".ogg", ".wav", ".mp3", ".flac", ".m4a", ".aac")
LIMIT = 20 * 1024 * 1024


def number(asset):
    match = re.fullmatch(r"rbxassetid://([1-9][0-9]{0,18})", asset)
    if not match:
        raise ValueError("Invalid sound ID")
    return match[1]


def lookup(folder, asset):
    if not folder:
        return None
    name = number(asset)
    for suffix in EXTENSIONS:
        item = Path(folder) / (name + suffix)
        if item.is_file() and not item.is_symlink():
            return item
    return None


def _get(host, path, headers, limit):
    client = http.client.HTTPSConnection(host, timeout=12, context=ssl.create_default_context())
    try:
        client.request("GET", path, headers=headers)
        response = client.getresponse()
        if response.status in (401, 403):
            raise PermissionError()
        if response.status != 200:
            raise OSError()
        if response.length is not None and response.length > limit:
            raise ValueError()
        output = bytearray()
        deadline = time.monotonic() + 35
        while len(output) <= limit:
            if time.monotonic() > deadline:
                raise TimeoutError()
            chunk = response.read(min(65536, limit + 1 - len(output)))
            if not chunk:
                if response.length:
                    raise OSError()
                return bytes(output)
            output.extend(chunk)
        raise ValueError()
    finally:
        client.close()


def effect(asset, key):
    # Called only from the Blender confirmation dialog for the user's own SFX.
    identifier = number(asset)
    if not key or not key.isascii() or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise PermissionError()
    data = json.loads(_get("apis.roblox.com", "/asset-delivery-api/v1/assetId/" + identifier,
                           {"x-api-key": key, "Accept": "application/json"}, 65536))
    if not isinstance(data, dict) or data.get("assetTypeId", 3) != 3:
        raise ValueError()
    url = urlsplit(data.get("location", ""))
    if (url.scheme != "https" or not url.hostname or url.port not in (None, 443) or
            url.username is not None or url.password is not None or
            not re.fullmatch(r"[a-z0-9.-]+[.]rbxcdn[.]com", url.hostname) or not url.path.startswith("/")):
        raise ValueError()
    # Never forward a key or follow a redirect from the asset host.
    blob = _get(url.hostname, url.path + ("?" + url.query if url.query else ""), {}, LIMIT)
    if blob.startswith(b"OggS") and (b"vorbis" in blob[:512] or b"OpusHead" in blob[:512]):
        return ".ogg", blob
    if blob.startswith(b"RIFF") and blob[8:12] == b"WAVE":
        return ".wav", blob
    if blob.startswith(b"fLaC"):
        return ".flac", blob
    if blob.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
        return ".mp3", blob
    raise ValueError()
