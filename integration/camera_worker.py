"""
camera_worker.py - MediaPipe hand skeleton + DollarPy circle, sent over sockets.

Re-uses the gesture team's code:
    gesture_app.HandCamera   (webcam + MediaPipe Hands, 21 landmarks)
    gesture_logic.GestureEngine (all 8 gesture rules, DollarPy $P for Circle)
    gesture_app.Output / EventLog / handle_events (their JSON messages + event_log.csv)

What this file adds (the integration):
    * every JSON message of the engine -> UDP :5005 -> hub -> browser
    * pointer position + pinch-hold progress ({"pointer":{x,y,hold}}) -> same path
    * the camera picture WITH the hand skeleton drawn on it -> UDP :5006 (JPEG)
    * the screen context from the page (allowed gestures, risky hold, current screen)
      arrives on UDP :5007 and is applied to engine.allowed / engine.risky
    * Ingredient Check: while the page is on that screen, objects are detected
      and boxed on the picture, and statuses are sent back to the page.
    * retries the camera every 3 s if it is missing (screen S15 behaviour)

    python camera_worker.py                 # real webcam
    python camera_worker.py --demo          # scripted fake hand, no webcam needed
"""
from __future__ import annotations

import argparse
import json
import math
import os
import socket
import sys
import time

import cv2
import numpy as np

import config as C

# make the gesture team's folder importable and use it as the working folder
# (their log / template files are relative to it)
sys.path.insert(0, str(C.GESTURES_DIR))
os.chdir(C.GESTURES_DIR)

import gesture_app as ga                         # noqa: E402  (shared camera implementation)
import gesture_config as cfg                     # noqa: E402
from gesture_logic import DOLLARPY_OK, GestureEngine   # noqa: E402

sys.path.insert(0, str(C.INTEGRATION_DIR))
from ingredient_detector import IngredientDetector      # noqa: E402

GREEN, AMBER = (80, 175, 76), (0, 170, 255)

# Runtime tuning for a laptop webcam at arm's length (the gesture team's files are NOT edited;
# these override their gesture_config values in memory when the worker starts).
TUNING = {
    "SWIPE_DIST_HANDS": 1.5,      # was 2.5: easier to complete a swipe
    "SWIPE_WINDOW": 0.8,          # was 0.5: allow a slightly slower sweep
    "MAX_VERTICAL_RATIO": 0.8,    # was 0.6: forgive a bit of up/down drift
    "OPEN_FRACTION": 0.6,         # was 0.8: hand need not be perfectly flat all the way
    "CIRCLE_START_SPEED": 0.7,    # was 1.0
    "CIRCLE_MIN_TURN": 250,       # was 290
    "CIRCLE_MIN_CONSISTENCY": 0.70,   # was 0.80
    "CIRCLE_MAX_GAP": 0.8,        # was 0.5: loop need not close perfectly
    "CIRCLE_MIN_SCORE": 0.66,     # was 0.76
    "CIRCLE_MIN_ASPECT": 0.4,     # was 0.5
    "CIRCLE_MAX_TIME": 3.0,       # was 2.5
}
for _k, _v in TUNING.items():
    if hasattr(cfg, _k):
        setattr(cfg, _k, _v)


# ----------------------------------------------------------------------
# Demo camera (no hardware): a scripted hand, so the whole system can be tried
# on a computer without a webcam. Same read() contract as HandCamera.
# ----------------------------------------------------------------------
class SynthCamera:
    CONN = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
            (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]

    def __init__(self, width=960, height=540):
        sys.path.insert(0, str(C.GESTURES_DIR))
        import simhand as sh
        self.sh, self.w, self.h = sh, width, height
        self.opened, self.t0, self.last = True, time.time(), 0.0

    def _script(self, t):
        sh = self.sh
        t = t % 16.0
        if t < 3.0:   return sh.point_hand_tip(0.55 + 0.25 * t, 0.40 + 0.05 * math.sin(t * 2))
        if t < 4.4:   return sh.pinch_hand(0.55 + 0.75 - 0.04, 0.45 + 0.25)
        if t < 5.2:   return None
        if t < 5.6:   return sh.open_hand(0.5 + 2.0 * (t - 5.2), 0.55)
        if t < 7.5:   return None
        if t < 10.0:  return sh.point_hand_tip(1.1 - 0.2 * (t - 7.5), 0.45)
        if t < 11.4:  return sh.pinch_hand(0.6 - 0.04, 0.45 + 0.25)
        if t < 12.2:  return None
        if t < 12.6:  return sh.open_hand(1.4 - 2.0 * (t - 12.2), 0.55)
        return None

    def read(self):
        time.sleep(max(0.0, 1 / 30 - (time.time() - self.last)))
        self.last = time.time()
        frame = np.full((self.h, self.w, 3), (52, 60, 56), np.uint8)
        cv2.putText(frame, "DEMO CAMERA (scripted hand)", (20, self.h - 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 2, cv2.LINE_AA)
        iso = self._script(time.time() - self.t0)
        if not iso:
            return frame, None, None
        pts = self.sh.norm(iso)
        return frame, pts, pts

    def draw_landmarks(self, frame, hand):
        if hand is None:
            return
        h, w = frame.shape[:2]
        px = [(int(x * w), int(y * h)) for x, y in hand]
        for a, b in self.CONN:
            cv2.line(frame, px[a], px[b], (255, 255, 255), 2, cv2.LINE_AA)
        for p in px:
            cv2.circle(frame, p, 4, (0, 120, 255), -1)

    def close(self):
        pass


# ----------------------------------------------------------------------
# Iris-ratio gaze for the page (same webcam, same frames as the hand loop).
#
# The page's gaze code expects this on the websocket it already has, relayed by the hub:
#     {"gaze": {"x": <raw iris ratio>, "y": <raw iris ratio>, "valid": true}}
#     {"gaze": {"valid": false}}                     # no face / no eyes
# x and y are RAW ratios, not screen pixels: x runs 0 at one corner of the eye to 1 at the
# other, y runs 0 at the upper lid to 1 at the lower lid, averaged over both eyes. The page's
# 5-point calibration fits the affine map from these ratios to the screen, so the numbers here
# only have to be monotonic and stable, not calibrated.
try:
    import mediapipe as mp
except Exception:                                    # mediapipe missing -> gaze off, hands still work
    mp = None


class GazeFace:
    """Lightweight iris-ratio estimator. Calibration and screen mapping happen in JS.

    This is a webcam approximation, not a precision eye tracker. We reject unstable
    eye pairs and send a confidence score so the browser can discard weak samples.
    """

    LEFT = (33, 133, 159, 145, 468)
    RIGHT = (263, 362, 386, 374, 473)
    HZ = 20.0
    MIN_CONF = 0.60

    def __init__(self, send, width=640):
        self.send = send
        self.ready = mp is not None
        self.face = None
        self.last_sent = 0.0
        self.last_invalid = 0.0
        self.width = width
        self.prev = None
        self.iod_ema = None
        self.raw_ema = None
        if not self.ready:
            print("[gaze] mediapipe unavailable - gaze disabled; hand gestures remain active", flush=True)
            return
        try:
            self.face = mp.solutions.face_mesh.FaceMesh(
                max_num_faces=1,
                refine_landmarks=True,
                static_image_mode=False,
                min_detection_confidence=self.MIN_CONF,
                min_tracking_confidence=self.MIN_CONF,
            )
            print("[gaze] FaceMesh iris tracking enabled", flush=True)
        except Exception as exc:
            self.ready = False
            print("[gaze] FaceMesh could not start:", exc, flush=True)

    @staticmethod
    def _eye(lm, idx):
        outer_i, inner_i, upper_i, lower_i, iris_i = idx
        outer, inner = lm[outer_i], lm[inner_i]
        upper, lower, iris = lm[upper_i], lm[lower_i], lm[iris_i]
        eye_w = math.hypot(inner.x - outer.x, inner.y - outer.y)
        eye_h = abs(lower.y - upper.y)
        if eye_w < 0.012 or eye_h < 0.003:
            return None
        # Normalize iris position by eye geometry. Keep horizontal direction consistent
        # regardless of which side of the face is being measured.
        x_left, x_right = sorted((outer.x, inner.x))
        y_top, y_bottom = sorted((upper.y, lower.y))
        if abs(x_right - x_left) < 1e-5 or abs(y_bottom - y_top) < 1e-5:
            return None
        # Always use image-left to image-right. The anatomical outer/inner
        # corner order is reversed between the two eyes.
        rx = (iris.x - x_left) / (x_right - x_left)
        ry = (iris.y - y_top) / (y_bottom - y_top)
        if not (-0.15 <= rx <= 1.15 and -0.25 <= ry <= 1.25):
            return None
        return float(rx), float(ry), float(eye_w), float(eye_h)

    @staticmethod
    def _clamp(v, lo=0.0, hi=1.0):
        return max(lo, min(hi, v))

    def step(self, frame, now):
        if not self.ready or self.face is None or now - self.last_sent < 1.0 / self.HZ:
            return
        self.last_sent = now
        try:
            h, w = frame.shape[:2]
            scale = self.width / float(w) if w > self.width else 1.0
            small = cv2.resize(frame, (int(w * scale), int(h * scale))) if scale < 1.0 else frame
            rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            rgb.flags.writeable = False
            result = self.face.process(rgb)
            rgb.flags.writeable = True
            if not result.multi_face_landmarks:
                self._no_face(now)
                return

            lm = result.multi_face_landmarks[0].landmark
            if len(lm) < 478:
                self._no_face(now)
                return

            left = self._eye(lm, self.LEFT)
            right = self._eye(lm, self.RIGHT)
            if left is None or right is None:
                self._no_face(now)
                return

            # Large disagreement between eyes often means a blink, occlusion or bad iris fit.
            disagreement = math.hypot(left[0] - right[0], left[1] - right[1])
            if disagreement > 0.42:
                self._no_face(now)
                return

            rx = (left[0] + right[0]) * 0.5
            ry = (left[1] + right[1]) * 0.5
            iod = math.hypot(lm[33].x - lm[263].x, lm[33].y - lm[263].y)
            if iod < 0.08:
                self._no_face(now)
                return
            if self.iod_ema is None:
                self.iod_ema = iod
            self.iod_ema = 0.94 * self.iod_ema + 0.06 * iod
            head_stability = self._clamp(1.0 - abs(iod - self.iod_ema) / max(0.12 * self.iod_ema, 1e-4))
            eye_agreement = self._clamp(1.0 - disagreement / 0.42)
            confidence = 0.55 * eye_agreement + 0.45 * head_stability
            if confidence < 0.35:
                self._no_face(now)
                return

            # A little EMA removes single-frame landmark jitter. Calibration uses the
            # resulting raw values; no screen coordinates are fabricated in Python.
            if self.raw_ema is None:
                self.raw_ema = (rx, ry)
            else:
                self.raw_ema = (0.35 * rx + 0.65 * self.raw_ema[0],
                                0.35 * ry + 0.65 * self.raw_ema[1])
            self.send({"gaze": {
                "x": round(self.raw_ema[0], 5),
                "y": round(self.raw_ema[1], 5),
                "valid": True,
                "confidence": round(confidence, 3),
            }})
        except Exception as exc:
            # Gaze must never interrupt the hand-gesture loop.
            if now - self.last_invalid > 2.0:
                print("[gaze] sample error:", exc, flush=True)
                self.last_invalid = now

    def _no_face(self, now):
        if now - self.last_invalid < 0.35:
            return
        self.last_invalid = now
        self.raw_ema = None
        self.send({"gaze": {"valid": False}})

    def close(self):
        try:
            if self.face is not None:
                self.face.close()
        except Exception:
            pass


# ----------------------------------------------------------------------
class Worker:
    def __init__(self, args):
        self.args = args
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ctrl = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ctrl.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ctrl.bind((C.HOST, C.UDP_CONTROL_PORT))
        self.ctrl.setblocking(False)
        self.events = (C.HOST, C.UDP_EVENTS_PORT)
        self.frames = (C.HOST, C.UDP_FRAMES_PORT)
        self.out = ga.Output(f"{C.HOST}:{C.UDP_EVENTS_PORT}")      # their class: prints + UDP
        self.log = ga.EventLog(ga.LOG_FILE)                         # their class: event_log.csv
        self.detector = IngredientDetector()
        self.gaze = None if getattr(args, "no_gaze", False) else GazeFace(self.send)
        self.engine = None
        self.ui_risky = self.hover_risky = False
        self.view, self.wanted = "", []
        self.flash_text, self.flash_until = "", 0.0
        self.had_pointer, self.last_ptr = False, (0.5, 0.5)
        self.last_scan = self.last_det_send = self.last_frame = 0.0

    # ---- helpers ----
    def send(self, obj):
        try:
            self.sock.sendto(json.dumps(obj).encode("utf-8"), self.events)
        except OSError:
            pass

    def flash(self, text, colour, now, seconds=1.2):                # signature used by handle_events
        self.flash_text, self.flash_until = text, now + seconds

    def poll_control(self):
        """Screen context from the page (through the hub)."""
        while True:
            try:
                data, _ = self.ctrl.recvfrom(65535)
                msg = json.loads(data.decode("utf-8"))
            except (BlockingIOError, ValueError):
                return
            except OSError:
                return
            if "allowed" in msg and self.engine is not None:
                self.engine.allowed = set(msg["allowed"]) | {"open_palm"}
                self.ui_risky = bool(msg.get("risky"))
            if "hover_risky" in msg:
                self.hover_risky = bool(msg["hover_risky"])
            if "view" in msg:
                if msg["view"] != self.view or msg.get("ingredients") != self.wanted:
                    self.detector.reset()
                self.view, self.wanted = msg["view"], list(msg.get("ingredients") or [])
            if msg.get("force_resume") and self.engine is not None and self.engine.paused:
                self.engine.paused = False                          # escape hatch: click the banner / press R
                self.engine.palm.reset()
                self.send({"status": "gestures_resumed"})
            if msg.get("scan_reset"):
                self.detector.reset()
            if self.engine is not None:
                self.engine.risky = self.ui_risky or self.hover_risky

    def hand_box(self, points):
        if not points:
            return None
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        return (min(xs) - .05, min(ys) - .05, max(xs) + .05, max(ys) + .05)

    def push_frame(self, frame, now):
        if now - self.last_frame < 1 / C.VIDEO_FPS:
            return
        self.last_frame = now
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (C.VIDEO_WIDTH, int(h * C.VIDEO_WIDTH / w)))
        ok, buffer = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, C.JPEG_QUALITY])
        if not ok:
            return
        jpeg = buffer.tobytes()
        chunk_size = C.FRAME_CHUNK_BYTES
        count = (len(jpeg) + chunk_size - 1) // chunk_size
        if count > C.MAX_FRAME_CHUNKS:
            return
        frame_id = time.monotonic_ns()
        for index in range(count):
            header = C.FRAME_HEADER.pack(C.FRAME_MAGIC, frame_id, index, count)
            start = index * chunk_size
            try:
                self.sock.sendto(header + jpeg[start:start + chunk_size], self.frames)
            except OSError:
                return

    # ---- one open camera, until it fails ----
    def run_camera(self, cam):
        engine = None
        prev = time.time()
        while True:
            frame, points, hand = cam.read()
            if frame is None:
                return                                              # camera lost -> caller retries
            h, w = frame.shape[:2]
            if engine is None:
                engine = self.engine = GestureEngine(aspect=w / h, allowed=cfg.DEFAULT_ALLOWED,
                                                     user_templates=ga.load_templates())
                engine.allowed = set(engine.allowed) | {"open_palm"}
            now = time.time()
            self.poll_control()
            if self.gaze is not None:
                self.gaze.step(frame, now)

            result = engine.update(points, now)                     # <- MediaPipe landmarks -> gestures
            ga.handle_events(result, self.out, self.log, self.flash, now)   # JSON -> UDP -> hub

            # pointer + pinch-hold ring for the page
            if result.pointer is not None:
                self.last_ptr = result.pointer
                self.send({"pointer": {"x": round(result.pointer[0], 4), "y": round(result.pointer[1], 4),
                                       "hold": round(result.pinch_progress, 3)}})
                self.had_pointer = True
            elif self.had_pointer:                                  # clear the ring once
                self.send({"pointer": {"x": self.last_ptr[0], "y": self.last_ptr[1], "hold": 0}})
                self.had_pointer = False

            # picture for the browser: skeleton + (Ingredient Check) boxes
            if hand is not None:
                cam.draw_landmarks(frame, hand)
            if self.view == "ingredients" and self.wanted:
                if now - self.last_scan > 0.35 and not result.paused:
                    self.last_scan = now
                    self.detector.scan(frame, self.wanted, self.hand_box(points), now)
                self.detector.draw(frame)
                if now - self.last_det_send > 0.5:
                    self.last_det_send = now
                    self.send({"detections": self.detector.statuses(self.wanted),
                               "backend": self.detector.backend})
            if now < self.flash_until:
                cv2.putText(frame, self.flash_text, (20, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                            GREEN, 2, cv2.LINE_AA)
            if result.paused:
                cv2.rectangle(frame, (0, 0), (w - 1, h - 1), (255, 140, 30), 8)
            self.push_frame(frame, now)

            if self.args.seconds and now - self.t_start >= self.args.seconds:
                raise KeyboardInterrupt

    def run(self):
        self.t_start = time.time()
        if not DOLLARPY_OK:
            print("WARNING: dollarpy is not installed, so Circle is disabled (pip install dollarpy)")
        try:
            while True:
                cam = SynthCamera() if self.args.demo else ga.HandCamera(index=self.args.camera, native_resolution=sys.platform == "darwin")
                if not cam.opened:
                    print("[camera] not available - retrying in 3 s (check cable / other apps / permission)",
                          flush=True)
                    try:
                        cam.close()
                    except Exception:                               # noqa: BLE001
                        pass
                    time.sleep(3)
                    continue
                print("[camera] running", flush=True)
                try:
                    self.run_camera(cam)
                finally:
                    cam.close()
                print("[camera] lost - retrying in 3 s", flush=True)
                time.sleep(3)
        except KeyboardInterrupt:
            pass
        finally:
            if self.gaze is not None:
                self.gaze.close()
            self.log.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Camera worker: hand tracking + gestures -> sockets")
    ap.add_argument("--camera", type=int, default=cfg.CAMERA_INDEX)
    ap.add_argument("--demo", action="store_true", help="scripted fake hand instead of a webcam")
    ap.add_argument("--seconds", type=float, default=0, help="stop by itself (0 = until Ctrl+C)")
    ap.add_argument("--no-gaze", action="store_true", help="do not send iris-ratio gaze samples to the page")
    Worker(ap.parse_args(argv)).run()


if __name__ == "__main__":
    main()
