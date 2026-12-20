"""
hub.py - the middle of the integrated system.

* HTTP :8000   serves web/index.html (local integration scripts are added
               on the way out, the file on disk is never edited) and /video (MJPEG).
* WebSocket :8765  the protocol index.html already speaks:
               hub -> page : {"gesture":..} {"status":..} {"pointer":{x,y,hold}} {"user":{..}}
               page -> hub : {"allowed":[..],"risky":bool}
               extra (used by integration.js): camera state, detections, context.
* UDP :5005 / :5006 / :5007 sockets to the camera worker and the Bluetooth service.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import math
import os
import re
import socket
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np
import websockets

import config as C
import arabic_recipes
import regional_recipes

INTEGRATION_TAG = b'<script src="/integration.js"></script>'
HEATMAP_SCRIPT_TAG = b'<script src="/eyegaze/vendor/html2canvas.min.js"></script>'
# Eye Gaze + Adaptive View (Members 4 and 5): scripts served from web/eyegaze/.
EYEGAZE_TAGS = (b'<script src="/eyegaze/gaze-core.js"></script>'
                b'<script src="/eyegaze/gaze-source.js"></script>'
                b'<script src="/eyegaze/adaptive-view.js"></script>'
                b'<script src="/eyegaze/adaptive-layout.js"></script>'
                b'<script src="/eyegaze/study.js"></script>')
INJECT = HEATMAP_SCRIPT_TAG + INTEGRATION_TAG + EYEGAZE_TAGS
EYEGAZE_TYPES = {".js": "application/javascript; charset=utf-8", ".html": "text/html; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".json": "application/json"}
HEATMAP_DIR = Path(os.environ.get("HFR_HEATMAP_DIR", str(C.ROOT / "data" / "heatmaps"))).resolve()
MAX_HEATMAP_BODY_BYTES = 8 * 1024 * 1024


def _safe_heatmap_component(value, fallback):
    if not isinstance(value, str):
        value = fallback
    component = re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_-")[:48]
    return component or fallback


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def save_heatmap(payload):
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object.")

    image_data = payload.get("img")
    prefix = "data:image/jpeg;base64,"
    if not isinstance(image_data, str) or not image_data.startswith(prefix):
        raise ValueError("A base64 JPEG screenshot is required.")
    try:
        jpeg = base64.b64decode(image_data[len(prefix):], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("The screenshot data is not valid base64.") from exc
    if not jpeg or len(jpeg) > MAX_HEATMAP_BODY_BYTES:
        raise ValueError("The screenshot is empty or too large.")

    def dimension(name, maximum):
        value = payload.get(name)
        if not _finite_number(value) or not 1 <= value <= maximum:
            raise ValueError(f"{name} must be a positive number no greater than {maximum}.")
        return float(value)

    page_width = dimension("pw", 20000)
    page_height = dimension("ph", 50000)
    dimension("vw", 20000)
    dimension("vh", 20000)

    points = payload.get("points")
    if not isinstance(points, list) or not 10 <= len(points) <= 30000:
        raise ValueError("Provide between 10 and 30000 gaze points.")

    frame = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("The screenshot could not be decoded as a JPEG.")
    height, width = frame.shape[:2]
    if width > 8000 or height > 20000 or width * height > 20000000:
        raise ValueError("The screenshot dimensions are too large.")

    heat = np.zeros((height, width), dtype=np.float32)
    used = 0
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("Each gaze point must contain x and y coordinates.")
        x, y = point.get("x"), point.get("y")
        if not _finite_number(x) or not _finite_number(y):
            raise ValueError("Gaze point coordinates must be finite numbers.")
        if 0 <= x <= page_width and 0 <= y <= page_height:
            px = min(width - 1, round(x * width / page_width))
            py = min(height - 1, round(y * height / page_height))
            heat[py, px] += 1
            used += 1
    if not used:
        raise ValueError("No gaze points fall within the screenshot.")

    scale = min(width / page_width, height / page_height)
    radius = max(3, min(49, round(28 * scale)))
    kernel = radius * 2 + 1
    heat = cv2.GaussianBlur(heat, (kernel, kernel), sigmaX=max(1, radius / 2))
    heat_u8 = cv2.normalize(heat, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    color = cv2.applyColorMap(heat_u8, cv2.COLORMAP_JET)
    alpha = (heat_u8.astype(np.float32) / 255.0 * 0.55)[:, :, None]
    blended = np.clip(frame * (1.0 - alpha) + color * alpha, 0, 255).astype(np.uint8)
    ok, png = cv2.imencode(".png", blended)
    if not ok:
        raise OSError("OpenCV could not encode the heatmap PNG.")

    user = _safe_heatmap_component(payload.get("user"), "Guest")
    view = _safe_heatmap_component(payload.get("view"), "unknown")
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    output = HEATMAP_DIR / user / timestamp / f"{view}.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(png.tobytes())
    return {
        "saved": str(output.relative_to(HEATMAP_DIR)),
        "points": used,
        "width": width,
        "height": height,
    }


class Hub:
    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set = set()
        self.frame: bytes | None = None
        self.frame_time = 0.0
        self.frame_cond = threading.Condition()
        self.camera_on = False
        self.last_user: dict | None = None
        self.ctrl = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.stats = {"events": 0, "frames": 0, "ws_in": 0}
        self.ctx: dict = {}                    # last screen context from the page (re-sent to the worker)
        self.running = True

    # ---------------- broadcast to every open page ----------------
    def broadcast(self, text: str):
        if self.loop is None:
            return
        self.loop.call_soon_threadsafe(self._send_all, text)

    def _send_all(self, text: str):
        if not self.clients:
            return
        try:
            websockets.broadcast(self.clients, text)
        except Exception:
            pass

    # ---------------- UDP listeners (threads) ----------------
    def _udp_events(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((C.HOST, C.UDP_EVENTS_PORT))
        s.settimeout(0.5)
        while self.running:
            try:
                data, _ = s.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                msg = json.loads(data.decode("utf-8"))
            except ValueError:
                continue
            self.stats["events"] += 1
            if "user" in msg and msg["user"]:
                same = self.last_user and self.last_user.get("address") == msg["user"].get("address")
                self.last_user = msg["user"]
                if same:                       # the service repeats itself: do not log the same phone in twice
                    continue
            self.broadcast(json.dumps(msg))

    def _udp_frames(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((C.HOST, C.UDP_FRAMES_PORT))
        s.settimeout(0.5)
        frame_id = None
        expected_count = 0
        chunks = {}
        while self.running:
            try:
                packet, _ = s.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(packet) <= C.FRAME_HEADER.size:
                continue
            magic, incoming_id, index, count = C.FRAME_HEADER.unpack_from(packet)
            if magic != C.FRAME_MAGIC or not 0 <= index < count <= C.MAX_FRAME_CHUNKS:
                continue
            if frame_id is not None and incoming_id < frame_id:
                continue
            if incoming_id != frame_id:
                frame_id = incoming_id
                expected_count = count
                chunks.clear()
            if count != expected_count:
                continue
            chunks[index] = packet[C.FRAME_HEADER.size:]
            if len(chunks) != count:
                continue
            data = b"".join(chunks[i] for i in range(count))
            chunks.clear()
            self.stats["frames"] += 1
            with self.frame_cond:
                self.frame, self.frame_time = data, time.time()
                self.frame_cond.notify_all()

    def _camera_watch(self):
        """Tell every page when the camera starts or stops delivering frames."""
        last = None
        while self.running:
            on = (time.time() - self.frame_time) < C.CAMERA_TIMEOUT
            if on != last:
                last, self.camera_on = on, on
                self.broadcast(json.dumps({"camera": "on" if on else "off"}))
            time.sleep(0.5)

    def open_signup(self) -> bool:
        """Launch bluetooth/login_gui.py (the team's own window, unchanged). Only one at a time."""
        import subprocess
        import sys
        p = getattr(self, "signup_proc", None)
        if p is not None and p.poll() is None:
            return True
        try:
            self.signup_proc = subprocess.Popen([sys.executable, "login_gui.py"], cwd=C.BLUETOOTH_DIR)
            return True
        except OSError as e:
            print(f"[hub] could not open sign-up window: {e}", flush=True)
            return False

    def to_worker(self, msg: dict):
        for k in ("allowed", "risky", "hover_risky", "view", "ingredients"):    # remember state (not one-shots)
            if k in msg:
                self.ctx[k] = msg[k]
        try:
            self.ctrl.sendto(json.dumps(msg).encode("utf-8"), (C.HOST, C.UDP_CONTROL_PORT))
        except OSError:
            pass

    def _ctx_resend(self):
        """UDP is fire-and-forget: if the worker starts (or restarts) after the page, it would never
        learn the current screen. Repeat the remembered context every 1.5 s - it is idempotent."""
        while self.running:
            time.sleep(1.5)
            if self.ctx:
                try:
                    self.ctrl.sendto(json.dumps(self.ctx).encode("utf-8"), (C.HOST, C.UDP_CONTROL_PORT))
                except OSError:
                    pass

    # ---------------- WebSocket ----------------
    async def ws_handler(self, ws):
        self.clients.add(ws)
        try:
            await ws.send(json.dumps({"camera": "on" if self.camera_on else "off"}))
            if self.last_user:                                 # page reloaded: log the phone in again
                await ws.send(json.dumps({"user": self.last_user}))
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                self.stats["ws_in"] += 1
                self.to_worker(msg)                            # screen context -> camera worker
        except websockets.ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)

    async def run_ws(self):
        self.loop = asyncio.get_running_loop()
        async with websockets.serve(self.ws_handler, C.HOST, C.WS_PORT):
            await asyncio.Future()

    # ---------------- HTTP ----------------
    def make_http(self):
        hub = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype, extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                url = urlsplit(self.path)
                path = url.path
                if path in ("/", "/index.html"):
                    html = (C.WEB_DIR / "index.html").read_bytes()
                    i = html.rfind(b"</body>")
                    html = html[:i] + INJECT + html[i:] if i >= 0 else html + INJECT
                    self._send(200, html, "text/html; charset=utf-8")
                elif path == "/spotify/callback":
                    self._send(200, (C.WEB_DIR / "spotify-callback.html").read_bytes(),
                               "text/html; charset=utf-8", {"Referrer-Policy": "no-referrer"})
                elif path == "/spotify-library.js":
                    self._send(200, (C.WEB_DIR / "spotify-library.js").read_bytes(),
                               "application/javascript; charset=utf-8")
                elif path == "/integration.js":
                    self._send(200, (C.INTEGRATION_DIR / "integration.js").read_bytes(),
                               "application/javascript; charset=utf-8")
                elif path == "/gaze-lab":                      # Member 4's stand-alone calibration and region test page
                    self._send(200, (C.WEB_DIR / "eyegaze" / "gaze-lab.html").read_bytes(), "text/html; charset=utf-8")
                elif path.startswith("/eyegaze/"):             # only web/eyegaze/<file> and web/eyegaze/vendor/<file>
                    rel = path[len("/eyegaze/"):]
                    root = (C.WEB_DIR / "eyegaze").resolve()
                    target = (root / rel).resolve()
                    ok = (re.fullmatch(r"(vendor/)?[A-Za-z0-9._-]+", rel) and target.is_file()
                          and root in target.parents and target.suffix in EYEGAZE_TYPES)
                    if ok:
                        self._send(200, target.read_bytes(), EYEGAZE_TYPES[target.suffix])
                    else:
                        self._send(404, b"not found", "text/plain")
                elif path == "/recipes/step-ar":
                    params = parse_qs(url.query)
                    recipe_id = params.get("id", [""])[0]
                    step = params.get("step", [""])[0]
                    if not (recipe_id.isascii() and recipe_id.isdigit() and len(recipe_id) <= 12
                            and step.isascii() and step.isdigit() and len(step) <= 4):
                        self._send(400, b'{"error":"Invalid recipe step."}', "application/json")
                        return
                    try:
                        translation = regional_recipes.translate_step(recipe_id, int(step))
                    except (OSError, ValueError):
                        self._send(502, b'{"error":"Arabic translation unavailable."}', "application/json")
                        return
                    self._send(200, json.dumps({"text": translation}).encode(), "application/json")
                elif path in ("/recipes/search", "/recipes/catalog", "/recipes/detail"):
                    params = parse_qs(url.query)
                    query = params.get("q", [""])[0].strip()
                    category = params.get("category", ["All"])[0]
                    recipe_id = params.get("id", [""])[0]
                    if path == "/recipes/detail" and not (recipe_id.isascii() and recipe_id.isdigit() and len(recipe_id) <= 12):
                        self._send(400, b'{"error":"Invalid recipe ID."}', "application/json")
                        return
                    if path == "/recipes/search" and not 1 <= len(query) <= 80:
                        self._send(400, b'{"error":"Enter a recipe name (1 to 80 characters)."}', "application/json")
                        return
                    try:
                        if path == "/recipes/search":
                            recipes = regional_recipes.search(query)
                        elif path == "/recipes/detail":
                            recipes = regional_recipes.detail(recipe_id)
                        else:
                            recipes = (arabic_recipes.catalog("All") if params.get("local") == ["1"]
                                       else regional_recipes.catalog(category))
                    except (OSError, ValueError):
                        self._send(502, b'{"error":"Recipe search is unavailable. Try again."}', "application/json")
                        return
                    self._send(200, json.dumps(recipes).encode(), "application/json")
                elif path == "/video":
                    self._mjpeg()
                elif path == "/frame.jpg":                     # ONE frame per request: nothing stays open, nothing leaks
                    f = hub.frame
                    if f is None:
                        self._send(204, b"", "image/jpeg")
                    else:
                        self._send(200, f, "image/jpeg")
                elif path == "/signup":                        # opens the team's sign-up window (login_gui.py)
                    self._send(200, json.dumps({"started": hub.open_signup()}).encode(), "application/json")
                elif path == "/health":
                    body = json.dumps({"camera": hub.camera_on, **hub.stats}).encode()
                    self._send(200, body, "application/json")
                else:
                    self._send(404, b"not found", "text/plain")

            def do_POST(self):
                def reject(code, message):
                    self.close_connection = True
                    body = json.dumps({"error": message}).encode("utf-8")
                    self._send(code, body, "application/json", {"Connection": "close"})

                if urlsplit(self.path).path != "/save_heatmap":
                    reject(404, "Not found.")
                    return
                if self.headers.get_content_type() != "application/json":
                    reject(415, "Expected application/json.")
                    return
                try:
                    length = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    reject(400, "A valid Content-Length header is required.")
                    return
                if not 1 <= length <= MAX_HEATMAP_BODY_BYTES:
                    reject(413, "The heatmap request must be between 1 byte and 8 MiB.")
                    return
                raw = self.rfile.read(length)
                if len(raw) != length:
                    reject(400, "The request body was incomplete.")
                    return
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
                    reject(400, "The request body must be valid UTF-8 JSON.")
                    return
                try:
                    result = save_heatmap(payload)
                except ValueError as exc:
                    reject(400, str(exc))
                    return
                except (OSError, cv2.error) as exc:
                    print(f"[hub] could not save heatmap: {exc}", flush=True)
                    reject(500, "The heatmap PNG could not be saved.")
                    return
                self._send(201, json.dumps(result).encode("utf-8"), "application/json")

            def _mjpeg(self):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                last = None
                try:
                    while hub.running:
                        with hub.frame_cond:
                            hub.frame_cond.wait(timeout=1.0)
                            f = hub.frame
                        if f is None or f is last:
                            continue
                        last = f
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(f)).encode() + b"\r\n\r\n" + f + b"\r\n")
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        return ThreadingHTTPServer((C.HOST, C.HTTP_PORT), H)

    # ---------------- start ----------------
    def start(self):
        for fn in (self._udp_events, self._udp_frames, self._camera_watch, self._ctx_resend):
            threading.Thread(target=fn, daemon=True).start()
        httpd = self.make_http()
        httpd.daemon_threads = True
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        print(f"[hub] website   http://localhost:{C.HTTP_PORT}")
        print(f"[hub] websocket ws://localhost:{C.WS_PORT}   udp {C.UDP_EVENTS_PORT}/{C.UDP_FRAMES_PORT}/{C.UDP_CONTROL_PORT}", flush=True)
        try:
            asyncio.run(self.run_ws())
        except KeyboardInterrupt:
            pass
        finally:
            self.running = False
            httpd.shutdown()


def main():
    Hub().start()


if __name__ == "__main__":
    main()
