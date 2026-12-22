"""
camera_worker.py - MediaPipe hand skeleton + DollarPy circle, sent over sockets.

Re-uses the gesture team's code:
    gesture_app.HandCamera   (webcam + MediaPipe Hands, 21 landmarks)
    gesture_logic.GestureEngine (all 8 gesture rules, DollarPy $P for Circle)
    gesture_app.Output / EventLog / handle_events (their JSON messages + event_log.csv)

What this file adds (the integration):
    * every JSON message of the engine -> UDP :15205 -> hub -> browser
    * pointer position + pinch-hold progress ({"pointer":{x,y,hold}}) -> same path
    * the camera picture WITH the hand skeleton drawn on it -> UDP :15206 (JPEG)
    * the screen context from the page (allowed gestures, risky hold, current screen)
      arrives on UDP :15207 and is applied to engine.allowed / engine.risky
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
from ingredient_tracker import IngredientTracker      # noqa: E402
from quadrant_gaze import QuadrantGaze                    # noqa: E402
import db as database                                       # noqa: E402  (SQLite: faces, profiles, action log)
from vision_extras import ExtraVision                       # noqa: E402  (face ID + $1 actions)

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
    "CIRCLE_MAX_TIME": 4.0,
    "CIRCLE_POSE_GRACE": 0.35,
    "CIRCLE_SPEED_WINDOW": 0.22,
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
        if args.demo:
            from ingredient_detector import IngredientDetector
            self.detector = IngredientDetector(colour_only=True)
        else:
            self.detector = IngredientTracker()
        self.center_zoom = False
        self.scanning = False
        self.pending_xai = None
        try:
            self.extra = ExtraVision(database.Database(), face=not args.no_face, yolo=args.yolo, pose=args.pose)
        except Exception as e:                                      # noqa: BLE001 - the worker must start without them
            print(f"[extras] face ID / actions are off: {e}", flush=True)
            self.extra = None
        self.quad = QuadrantGaze()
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
            self.quad.control(msg, time.monotonic())
            if self.extra is not None:                              # who is logged in, enrol / cancel / reload faces
                for out in self.extra.control(msg, time.time()):
                    self.send(out)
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
            if "centerZoom" in msg:
                self.center_zoom = bool(msg["centerZoom"])
            if "explainTrack" in msg and not self.args.demo and self.view in ("ingredients","checkRecipes","cook"):
                self.pending_xai = msg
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
        self.detector.reset()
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

            result = engine.update(points, now)                     # <- MediaPipe landmarks -> gestures
            ga.handle_events(result, self.out, self.log, self.flash, now)   # JSON -> UDP -> hub

            # Report actionable rejection reasons only where circle is a valid command.
            if self.view in ("tutorial", "ingredients", "cook") and not result.paused:
                for event in result.events:
                    if event.get("name") == "circle" and event.get("type") == "rejected":
                        self.send({"circleHint": event["detail"], "hintView": self.view})
            # pointer + pinch-hold ring for the page
            if result.pointer is not None:
                self.last_ptr = result.pointer
                self.send({"pointer": {"x": round(result.pointer[0], 4), "y": round(result.pointer[1], 4),
                                       "hold": round(result.pinch_progress, 3)}})
                self.had_pointer = True
            elif self.had_pointer:                                  # clear the ring once
                self.send({"pointer": {"x": self.last_ptr[0], "y": self.last_ptr[1], "ended": True, "hold": 0}})
                self.had_pointer = False

            try:                                                    # quadrant gaze, raw frame
                for out in self.quad.step(frame, time.monotonic()):
                    self.send(out)
            except Exception as error:                              # noqa: BLE001 - must not stop the camera
                self.quad.reset()
                self.send({"quad_error": str(error)})

            # Share the raw frame. No hand, face or tracking graphics enter inference.
            active = self.view in ("checkRecipes", "ingredients", "cook") and not result.paused
            if active != self.scanning:
                self.detector.reset()
                self.scanning = active
                self.last_det_send = 0
            if active:
                if self.args.demo:
                    self.detector.scan(frame,self.wanted,self.hand_box(points),now)
                else:
                    if self.pending_xai:
                        request,self.pending_xai=self.pending_xai,None
                        import ingredient_focus
                        try:
                            info=ingredient_focus.explain(self.detector,int(request["explainTrack"]))
                        except Exception as error:
                            print("[explain]", error, flush=True)
                            info={"error":"Explanation unavailable. Try another item."}
                        self.send({"explanation":info,"requestId":request.get("requestId")})
                    region = (.48,.54,.52,.58) if self.center_zoom else self.hand_box(points)
                    self.detector.scan(frame,now,region)
                if now-self.last_det_send >= .2:
                    self.last_det_send = now
                    self.send({"detections":self.detector.statuses(self.wanted),
                               "backend":self.detector.backend, "scanView":self.view, "handFocus":getattr(self.detector,"focus",False),
                               "tracks":getattr(self.detector,'visible',[])[:18]})

            # face ID (login screens) and $1 actions (cooking screen)
            if self.extra is not None:
                if any(e.get("type") == "fired" for e in result.events):
                    self.extra.note_gesture_fired(now)
                for out in self.extra.step_face(frame, now):
                    self.send(out)
                wrist = points[0] if points else None
                free_hand = wrist is not None and result.pose != "point" and not result.pinching
                for out in self.extra.step_actions(frame, now, w / h, wrist, free_hand):
                    self.send(out)
                    self.flash(f"ACTION: {out['action']['name']} ({out['action']['source']})", GREEN, now, 1.5)
                for (bx, by, bw, bh) in self.extra.face_boxes:
                    cv2.rectangle(frame, (bx, by), (bx + bw, by + bh), GREEN, 3)

            # picture for the browser: skeleton + (Ingredient Check) boxes
            if active:
                self.detector.draw(frame)
            if hand is not None:
                cam.draw_landmarks(frame, hand)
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
            self.log.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Camera worker: hand tracking + gestures -> sockets")
    ap.add_argument("--camera", type=int, default=cfg.CAMERA_INDEX)
    ap.add_argument("--demo", action="store_true", help="scripted fake hand instead of a webcam")
    ap.add_argument("--no-face", action="store_true", help="switch face identification off")
    ap.add_argument("--yolo", action="store_true", help="YOLO11 object tracking for the $1 'object' actions (needs ultralytics)")
    ap.add_argument("--pose", action="store_true", help="YOLO11-pose wrist as a second $1 'skeleton' source (needs ultralytics)")
    ap.add_argument("--seconds", type=float, default=0, help="stop by itself (0 = until Ctrl+C)")
    Worker(ap.parse_args(argv)).run()


if __name__ == "__main__":
    main()
