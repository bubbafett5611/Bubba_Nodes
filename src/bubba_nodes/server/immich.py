from __future__ import annotations

import hashlib
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid

from ..compat.paths import get_user_directory
from ..compat.routes import route_table
from .staging import publish_directory, staging_name, write_json_atomic

_route_registered = False
_lock = threading.RLock()


def _root():
    return get_user_directory() / "bubba_nodes" / "immich"


def _config():
    path = _root() / "settings.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def save_settings(url, api_key):
    url = str(url or "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Enter an HTTP or HTTPS Immich server URL without credentials or query parameters.")
    if not url.endswith("/api"):
        url += "/api"
    key = str(api_key or "").strip()
    with _lock:
        if not key:
            old = _config()
            if old.get("url") == url:
                key = old.get("api_key", "")
        if not key or any(ord(char) < 32 for char in key):
            raise ValueError("Enter an Immich API key.")
        write_json_atomic(_root() / "settings.json", {"url": url, "api_key": key})


def staging_directory(staging_id):
    return _root() / "staged" / staging_name(staging_id, "Invalid Immich capture ID.")


def stage_images(staging_id, images, metadata):
    from datetime import datetime, timezone
    import shutil
    from PIL.PngImagePlugin import PngInfo
    from ..utils.image_ops import tensor_sample_to_pil

    target = staging_directory(staging_id)
    with _lock:
        temporary = target.parent / uuid.uuid4().hex
        temporary.mkdir(parents=True)
        try:
            names = []
            pnginfo = PngInfo()
            pnginfo.add_text("bubba_metadata", metadata.to_json(pretty=False))
            for index, sample in enumerate(images):
                name = f"bubba_{index + 1:03d}.png"
                tensor_sample_to_pil(sample.detach()).save(temporary / name, pnginfo=pnginfo)
                names.append(name)
            if not names:
                raise ValueError("Immich received an empty image batch.")
            write_json_atomic(
                temporary / "manifest.json",
                {
                    "images": names,
                    "captured_at": datetime.now(timezone.utc).isoformat(),
                    "uploaded": {},
                },
            )
            publish_directory(temporary, target)
            return len(names)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _upload(config, path, captured_at):
    data = path.read_bytes()
    boundary = "Bubba" + uuid.uuid4().hex
    # Legacy Immich versions require device identifiers; newer versions ignore them.
    fields = {
        "deviceAssetId": hashlib.sha256(data).hexdigest(),
        "deviceId": "bubba-nodes",
        "fileCreatedAt": captured_at,
        "fileModifiedAt": captured_at,
    }
    chunks = []
    for name, value in fields.items():
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    chunks.extend(
        [
            f'--{boundary}\r\nContent-Disposition: form-data; name="assetData"; filename="{path.name}"\r\nContent-Type: image/png\r\n\r\n'.encode(),
            data,
            f"\r\n--{boundary}--\r\n".encode(),
        ]
    )
    request = urllib.request.Request(
        config["url"] + "/assets",
        data=b"".join(chunks),
        method="POST",
        headers={"x-api-key": config["api_key"], "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=120) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Immich returned HTTP {error.code}. Check the server URL and API key upload permission.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("Could not reach Immich. Check the server URL and connection.") from None
    if not isinstance(result, dict) or not result.get("id"):
        raise RuntimeError("Immich returned an invalid upload response.")
    return str(result["id"])


def send_staged_payload(staging_id):
    with _lock:
        target = staging_directory(staging_id)
        manifest_path = target / "manifest.json"
        if not manifest_path.is_file():
            raise ValueError("Run the workflow once to capture images before uploading.")
        config = _config()
        if not config.get("api_key") or not config.get("url"):
            raise ValueError("Configure the Immich server URL and API key in Bubba settings first.")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        destination = hashlib.sha256((config["url"] + "\n" + config["api_key"]).encode()).hexdigest()
        if manifest.get("destination") != destination:
            manifest["uploaded"] = {}
            manifest["destination"] = destination
        uploaded = manifest.setdefault("uploaded", {})
        for name in manifest["images"]:
            path = target / name
            if path.resolve().parent != target.resolve() or not path.is_file():
                raise ValueError("Captured image is missing or invalid. Run the workflow again.")
            # Persist each success so retrying a partial batch does not resend it.
            if name not in uploaded:
                uploaded[name] = _upload(config, path, manifest["captured_at"])
                write_json_atomic(manifest_path, manifest)
        return {"status": "sent", "image_count": len(uploaded), "asset_ids": list(uploaded.values())}


def register_immich_routes():
    global _route_registered
    if _route_registered:
        return
    import asyncio
    from aiohttp import web

    routes = route_table()
    if routes is None:
        return

    @routes.get("/bubba/immich/settings")
    async def settings_get(request):
        config = _config()
        return web.json_response({"url": config.get("url", ""), "configured": bool(config.get("api_key"))})

    @routes.post("/bubba/immich/settings")
    async def settings_post(request):
        try:
            payload = await request.json()
            await asyncio.to_thread(save_settings, payload.get("url"), payload.get("api_key"))
            return web.json_response({"status": "saved"})
        except ValueError as error:
            return web.json_response({"error": str(error)}, status=400)
        except Exception:
            return web.json_response({"error": "Could not save Immich settings."}, status=500)

    @routes.post("/bubba/immich/send-staged")
    async def send(request):
        try:
            payload = await request.json()
            return web.json_response(await asyncio.to_thread(send_staged_payload, payload.get("staging_id")))
        except (ValueError, RuntimeError) as error:
            return web.json_response({"error": str(error)}, status=400)
        except Exception:
            return web.json_response({"error": "Immich upload failed; captured images remain available."}, status=502)

    @routes.post("/bubba/immich/clear-staged")
    async def clear(request):
        import shutil

        try:
            payload = await request.json()
            target = staging_directory(payload.get("staging_id"))

            def remove():
                with _lock:
                    if target.exists():
                        shutil.rmtree(target)

            await asyncio.to_thread(remove)
            return web.json_response({"status": "cleared"})
        except ValueError as error:
            return web.json_response({"error": str(error)}, status=400)

    _route_registered = True
