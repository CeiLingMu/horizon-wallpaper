"""Local wallpaper controls and selected image loading."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import secrets
import threading
import time


class Timing:
    def __init__(self):
        self.sync_seconds = 5
        self.quota_minutes = 5
        self.changed = threading.Condition()

    def update(self, values):
        if not isinstance(values, dict):
            raise ValueError("Expected two intervals")
        sync, quota = values.get("syncSeconds"), values.get("quotaMinutes")
        if type(sync) is not int or not 2 <= sync <= 60 or type(quota) is not int or not 1 <= quota <= 60:
            raise ValueError("Interval outside range")
        with self.changed:
            self.sync_seconds, self.quota_minutes = sync, quota
            self.changed.notify_all()

    def wait(self, quota=False, stop=None, maximum=None):
        start = time.monotonic()
        with self.changed:
            while not (stop and stop.exists()):
                interval = self.quota_minutes * 60 if quota else self.sync_seconds
                if maximum is not None:
                    interval = min(interval, maximum)
                remaining = start + interval - time.monotonic()
                if remaining <= 0:
                    return
                self.changed.wait(min(remaining, 1) if stop else remaining)


def start_control(timing):
    token = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def authorized(self):
            return self.path in ("/" + token, "/" + token + "/image") and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def reply(self, code, length=0, mime=None):
            self.send_response(code)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(length))
            if mime:
                self.send_header("Content-Type", mime)
                self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()

        def do_OPTIONS(self):
            self.reply(204 if self.authorized() else 404)

        def do_POST(self):
            if not self.authorized():
                self.reply(404)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                image_request = self.path.endswith("/image")
                if not 0 < length <= (131072 if image_request else 256):
                    raise ValueError("Invalid size")
                self.connection.settimeout(2)
                body = json.loads(self.rfile.read(length))
                if image_request:
                    self.send_image(body)
                    return
                timing.update(body)
            except (ValueError, OSError):
                self.reply(400)
                return
            self.reply(204)

        def send_image(self, filename):
            if not isinstance(filename, str):
                raise ValueError("Expected a local image path")
            path = Path(filename)
            if not path.is_absolute() or len(path.drive) != 2 or path.drive[1] != ":" or ":" in str(path)[2:]:
                raise ValueError("Expected a drive path")
            types = {".png": ("image/png", b"\x89PNG\r\n\x1a\n"), ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
                     ".jpeg": ("image/jpeg", b"\xff\xd8\xff"), ".gif": ("image/gif", b"GIF8"),
                     ".bmp": ("image/bmp", b"BM"), ".webp": ("image/webp", b"RIFF")}
            kind = types.get(path.suffix.lower())
            if not kind or not path.is_file():
                raise ValueError("Unsupported image")
            mime, signature = kind
            with path.open("rb") as image:
                header = image.read(12)
                if not header.startswith(signature) or (mime == "image/webp" and header[8:] != b"WEBP"):
                    raise ValueError("Invalid image")
                image.seek(0)
                self.reply(200, os.fstat(image.fileno()).st_size, mime)
                try:
                    shutil.copyfileobj(image, self.wfile)
                except OSError:
                    pass  # The renderer may have switched to another image.

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return {"port": server.server_port, "token": token}
