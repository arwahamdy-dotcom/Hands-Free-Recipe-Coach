"""
gesture_app.py - webcam window for the Hands-Free Recipe Coach gestures.

HANDS ONLY: this program reads no keyboard and no mouse. Everything is done
with the hand in front of the camera.

    pip install opencv-python "mediapipe==0.10.14" dollarpy
    python gesture_app.py                         # look and test
    python gesture_app.py --send 127.0.0.1:5005   # also send each message by UDP
    python gesture_app.py --seconds 60            # stop by itself after 60 s

To stop it, press Ctrl+C in the terminal (the program itself has no key).

Which gestures the "screen" offers (the context filter) is set by the website
through engine.allowed. In this standalone test ALL gestures are allowed
(see ALLOWED_ON_START in gesture_config.py), so thumbs work at any time.

Messages sent to the rest of the system (one JSON object each):
  {"gesture": "select", "risky": false}   {"gesture": "swipe_right"}   {"gesture": "swipe_left"}
  {"gesture": "thumbs_up"}  {"gesture": "thumbs_down"}  {"gesture": "circle"}
  {"status": "hand_tracked" | "hand_lost" | "hand_lost_long"}
  {"status": "gestures_paused" | "gestures_resumed"}
Every fired gesture, blocked gesture, rejected attempt (with the reason) and
status change is also written to event_log.csv with time and confidence.
"""
import argparse
import csv
import json
import socket
import time
import sys

import cv2
import mediapipe as mp

import gesture_config as cfg
from gesture_logic import DOLLARPY_OK, GestureEngine

LOG_FILE = "event_log.csv"

# BGR colours
GREEN = (80, 175, 76)
AMBER = (0, 170, 255)
BLUE = (255, 140, 30)
RED = (60, 60, 220)
WHITE = (255, 255, 255)
DARK = (30, 30, 30)


# ----------------------------------------------------------------------
# Camera + MediaPipe (shared with gesture_eval.py)
# ----------------------------------------------------------------------
def _open_capture(index):
    """On Windows try the DirectShow backend first (more reliable than the default MSMF)."""
    if sys.platform == "win32":
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
        cap.release()
    return cv2.VideoCapture(index)

class HandCamera:
    """Reads the webcam, mirrors the frame and finds ONE hand.
    read() -> (frame, points, hand) ; points = 21 (x, y) in 0..1 or None."""

    def __init__(self, index=cfg.CAMERA_INDEX, width=cfg.FRAME_WIDTH,
                 height=cfg.FRAME_HEIGHT, *, native_resolution=False):
        self.cap = _open_capture(index)
        if not native_resolution:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.opened = self.cap.isOpened()
        self.mp_draw = mp.solutions.drawing_utils
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            max_num_hands=1,
            min_detection_confidence=cfg.MIN_DETECTION_CONFIDENCE,
            min_tracking_confidence=cfg.MIN_TRACKING_CONFIDENCE)

    def read(self):
        ok, frame = self.cap.read()
        if not ok:
            return None, None, None
        frame = cv2.flip(frame, 1)                   # mirror view
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        res = self.hands.process(rgb)
        if res.multi_hand_landmarks:
            hand = res.multi_hand_landmarks[0]
            return frame, [(p.x, p.y) for p in hand.landmark], hand
        return frame, None, None

    def draw_landmarks(self, frame, hand):
        if hand is not None:
            self.mp_draw.draw_landmarks(frame, hand,
                                        self.mp_hands.HAND_CONNECTIONS)

    def close(self):
        self.hands.close()
        self.cap.release()


# ----------------------------------------------------------------------
# Output, log, template file
# ----------------------------------------------------------------------
class Output:
    """The ONLY thing other parts of the project need from this program.
    Prints every message as JSON and (optionally) sends it by UDP."""

    def __init__(self, send_to=None):
        self.sock = None
        self.addr = None
        if send_to:
            host, port = send_to.rsplit(":", 1)
            self.addr = (host, int(port))
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def emit(self, message):
        text = json.dumps(message)
        print(text, flush=True)
        if self.sock:
            try:
                self.sock.sendto(text.encode("utf-8"), self.addr)
            except OSError:
                pass            # a missing receiver must never stop the camera


class EventLog:
    COLUMNS = ["time", "event", "detail", "confidence"]

    def __init__(self, path):
        self.file = open(path, "a", newline="", encoding="utf-8")
        self.writer = csv.writer(self.file)
        if self.file.tell() == 0:
            self.writer.writerow(self.COLUMNS)

    def write(self, event, detail="", confidence=None):
        conf = "" if confidence is None else f"{confidence:.2f}"
        self.writer.writerow([time.strftime("%H:%M:%S"), event, detail, conf])
        self.file.flush()

    def close(self):
        self.file.close()


def load_templates(path=cfg.USER_TEMPLATE_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            return [[tuple(p) for p in tpl] for tpl in json.load(f)]
    except (OSError, ValueError):
        return []


# ----------------------------------------------------------------------
# Drawing helpers
# ----------------------------------------------------------------------
def draw_chip(frame, text, colour, x=10, y=10, w=240):
    cv2.rectangle(frame, (x, y), (x + w, y + 40), colour, -1)
    cv2.putText(frame, text, (x + 12, y + 28), cv2.FONT_HERSHEY_SIMPLEX,
                0.7, WHITE, 2, cv2.LINE_AA)


def draw_banner(frame, text):
    h, w = frame.shape[:2]
    cv2.rectangle(frame, (0, h - 60), (w, h), AMBER, -1)
    cv2.putText(frame, text, (20, h - 20), cv2.FONT_HERSHEY_SIMPLEX,
                0.9, DARK, 2, cv2.LINE_AA)


def draw_text(frame, lines, x=14, y=110, colour=WHITE):
    for line in lines:
        cv2.putText(frame, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX,
                    0.55, colour, 1, cv2.LINE_AA)
        y += 24


def draw_zone(frame):
    h, w = frame.shape[:2]
    p1 = (int(cfg.ZONE[0] * w), int(cfg.ZONE[1] * h))
    p2 = (int(cfg.ZONE[2] * w), int(cfg.ZONE[3] * h))
    cv2.rectangle(frame, p1, p2, (200, 200, 200), 1)


def zone_to_pixels(frame, pos):
    h, w = frame.shape[:2]
    z = cfg.ZONE
    return (int((z[0] + pos[0] * (z[2] - z[0])) * w),
            int((z[1] + pos[1] * (z[3] - z[1])) * h))


def draw_pointer(frame, pos_px, progress, colour):
    cv2.circle(frame, pos_px, 14, colour, 2)
    cv2.circle(frame, pos_px, 4, colour, -1)
    if progress > 0:
        cv2.ellipse(frame, pos_px, (24, 24), -90, 0, 360 * progress, GREEN, 4)


def draw_mini_screen(frame, screen_pos, progress, active):
    h, w = frame.shape[:2]
    mw, mh = 240, 135
    x0, y0 = w - mw - 10, 10
    cv2.rectangle(frame, (x0, y0), (x0 + mw, y0 + mh), (40, 40, 40), -1)
    cv2.rectangle(frame, (x0, y0), (x0 + mw, y0 + mh), WHITE, 1)
    cv2.putText(frame, "screen", (x0 + 6, y0 + 16),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (180, 180, 180), 1)
    if screen_pos is not None:
        cx = int(x0 + screen_pos[0] * mw)
        cy = int(y0 + screen_pos[1] * mh)
        cv2.circle(frame, (cx, cy), 8, BLUE if active else (200, 200, 200), 2)
        if progress > 0:
            cv2.ellipse(frame, (cx, cy), (14, 14), -90, 0, 360 * progress,
                        GREEN, 3)


def draw_trail(frame, trail, colour=AMBER):
    h, w = frame.shape[:2]
    pts = [(int(x * w), int(y * h)) for x, y in trail]
    for a, b in zip(pts, pts[1:]):
        cv2.line(frame, a, b, colour, 3, cv2.LINE_AA)


def draw_bar(frame, label, frac, row=0):
    h, w = frame.shape[:2]
    x, y, bw, bh = 14, h - 120 - row * 40, 220, 14
    frac = min(max(frac, 0.0), 1.0)
    cv2.putText(frame, label, (x, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                WHITE, 1, cv2.LINE_AA)
    cv2.rectangle(frame, (x, y), (x + bw, y + bh), (90, 90, 90), 1)
    cv2.rectangle(frame, (x, y), (x + int(bw * frac), y + bh),
                  GREEN if frac >= 1.0 else AMBER, -1)


def handle_events(result, out, log, flash, now):
    """Turn engine events into messages, log lines and on-screen flashes."""
    template_to_save = None
    for e in result.events:
        kind, name = e["type"], e["name"]
        detail = e.get("detail", "")
        conf = e.get("confidence")
        if kind in ("fired", "status"):
            out.emit(e["message"])
        if kind == "fired":
            log.write(name, detail, conf)
            msg = e.get("message", {})
            if name == "open_palm":
                paused = msg.get("status") == "gestures_paused"
                flash("GESTURES PAUSED" if paused else "GESTURES RESUMED",
                      BLUE if paused else GREEN, now, 1.5)
            else:
                flash(f"FIRED: {name}", GREEN, now)
        elif kind == "status":
            log.write("status", name)
        elif kind == "blocked":
            log.write("blocked", detail)
            flash(f"ignored: {detail}", AMBER, now)
        elif kind == "rejected":
            log.write("rejected", detail, conf)
            flash(f"not sure: {detail}", RED, now)
        elif kind == "cancelled":
            log.write("cancelled", f"{name}: {detail}")
            flash(f"cancelled {name}", AMBER, now)
        elif kind == "template":
            template_to_save = e["points"]
            log.write("template", "circle template recorded")
    return template_to_save


# ----------------------------------------------------------------------
# Main loop
# ----------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Hands-Free Recipe Coach gestures")
    ap.add_argument("--send", metavar="HOST:PORT",
                    help="also send every message to this UDP address")
    ap.add_argument("--camera", type=int, default=cfg.CAMERA_INDEX)
    ap.add_argument("--seconds", type=float, default=0,
                    help="stop by itself after this many seconds (0 = run until Ctrl+C)")
    args = ap.parse_args(argv)

    if not DOLLARPY_OK:
        print("WARNING: dollarpy is not installed, so Circle is disabled.\n"
              "         pip install dollarpy")

    cam = HandCamera(index=args.camera)
    if not cam.opened:
        print("Camera not available. Check the cable, other apps using it, "
              "or use --camera 1.")
        return

    out = Output(args.send)
    log = EventLog(LOG_FILE)
    engine = None
    started = time.time()
    flash_text, flash_until, flash_colour = "", 0.0, GREEN
    prev_time, fps = time.time(), 0.0

    def flash(text, colour, now, seconds=1.2):
        nonlocal flash_text, flash_colour, flash_until
        flash_text, flash_colour, flash_until = text, colour, now + seconds

    try:
        while True:
            frame, points, hand = cam.read()
            if frame is None:
                break
            h, w = frame.shape[:2]
            if engine is None:                      # needs the real frame shape
                engine = GestureEngine(aspect=w / h,
                                       allowed=cfg.ALLOWED_ON_START,
                                       user_templates=load_templates())
            now = time.time()
            fps = 0.9 * fps + 0.1 / max(now - prev_time, 1e-6)
            prev_time = now

            result = engine.update(points, now)
            handle_events(result, out, log, flash, now)
            if hand is not None:
                cam.draw_landmarks(frame, hand)

            # ---------------- drawing ----------------
            draw_zone(frame)
            state = result.hand_state
            if state == "tracked":
                draw_chip(frame, "Hand tracked", GREEN)
            else:
                draw_chip(frame, "Hand lost", AMBER)
            if state == "lost_long":
                draw_banner(frame, "Show your hand to continue")
            if result.paused:
                draw_chip(frame, "Gestures paused", BLUE, y=56)
                cv2.rectangle(frame, (0, 0), (w - 1, h - 1), BLUE, 6)

            if result.pointer is not None:
                draw_pointer(frame, zone_to_pixels(frame, result.pointer),
                             result.pinch_progress,
                             BLUE if result.pinching else WHITE)
            draw_mini_screen(frame, None if result.paused else result.pointer,
                             result.pinch_progress, result.pinching)
            if result.swipe_trail:
                draw_trail(frame, result.swipe_trail)
            if result.circle_trail:
                draw_trail(frame, result.circle_trail, GREEN)

            if result.thumb_state:
                draw_bar(frame, "thumb hold", result.thumb_progress)
            if result.palm_progress > 0:
                draw_bar(frame, "resuming..." if result.paused else "pausing...",
                         result.palm_progress, row=1)
            if result.pose == "open" and result.swipe_info["travel"] > 0:
                draw_bar(frame, "swipe travel",
                         result.swipe_info["travel"] / result.swipe_info["need"])

            if now < flash_until:
                cv2.putText(frame, flash_text, (w // 2 - 230, h - 90),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, flash_colour, 2,
                            cv2.LINE_AA)

            notes = [f"pose: {result.label}",
                     f"gestures: {'PAUSED' if result.paused else 'active'}",
                     f"allowed: {', '.join(sorted(engine.allowed))}",
                     f"pinch hold target {result.pinch_target:.1f}s"
                     + (" (risky)" if engine.risky else "")]
            draw_text(frame, notes, y=130)
            if cfg.SHOW_DEBUG:
                ci = result.circle_info
                lines = [
                    f"FPS: {fps:.0f}",
                    f"pinch dist: {result.pinch_ratio:.2f} "
                    f"(on<{cfg.PINCH_ON}, off>{cfg.PINCH_OFF})",
                    f"index reach: {result.index_reach:.2f} "
                    f"(pinch needs >{cfg.PINCH_MIN_REACH_START})",
                    f"swipe travel: {result.swipe_info['travel']:.2f} of "
                    f"{result.swipe_info['need']:.1f} hands",
                    f"thumb out: {result.thumb_info['out']:.2f} (need >{cfg.THUMB_OUT_START})",
                    f"thumb vert: {result.thumb_info['vert']:+.2f} (up<-"
                    f"{cfg.THUMB_VERT_START}, down>+{cfg.THUMB_VERT_START})",
                    f"palm spread: {result.palm_spread:.2f} (<{cfg.PALM_STILL_START})",
                    f"palm drift: {result.palm_drift:.2f} (<{cfg.PALM_DRIFT_MAX})",
                    f"palm upright: {result.palm_up:.2f} (>{cfg.PALM_UPRIGHT_MIN})",
                    f"palm hold: {result.palm_progress:.2f} of {result.palm_need:.1f}s",
                    f"circle speed: {ci.get('speed', 0):.2f} hands/s "
                    f"(start>{cfg.CIRCLE_START_SPEED}) "
                    f"{'DRAWING' if ci.get('active') else ''}",
                ]
                if "turn" in ci:
                    lines.append(
                        f"last stroke: turn {abs(ci['turn']):.0f} deg, "
                        f"diam {ci.get('diameter', 0):.1f}, gap {ci.get('gap', 0):.2f}, "
                        f"round {ci.get('aspect', 0):.2f}, "
                        f"score {ci.get('score', 0):.2f} (need {cfg.CIRCLE_MIN_SCORE})")
                draw_text(frame, lines, y=240, colour=(200, 255, 200))

            cv2.imshow("Hands-Free Recipe Coach - gestures", frame)
            cv2.waitKey(1)          # only keeps the window alive; keys are NOT read
            if args.seconds and time.time() - started >= args.seconds:
                break
    except KeyboardInterrupt:
        pass                        # Ctrl+C in the terminal stops the program
    finally:
        cam.close()
        log.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()