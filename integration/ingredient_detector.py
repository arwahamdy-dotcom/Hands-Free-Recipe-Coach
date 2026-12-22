"""
ingredient_detector.py - camera-based Ingredient Check (screen S8 in the Phase 1 design).

Two back-ends, same output:
  1. YOLO model (optional): put your trained weights at  models/ingredients.pt  and
     `pip install ultralytics`. Class names are matched to the recipe's ingredient names.
  2. Colour baseline (default, OpenCV only): finds blobs of a characteristic colour.
     It is a stand-in, NOT a trained model, so colours that look alike are capped to
     "Needs confirmation" on purpose (honest statuses, as in Phase 1).

Statuses per wanted ingredient:
  detected     (green)  confidence >= DETECTED_MIN
  unsure       (amber)  seen weakly, or not something this detector can recognise
  absent       (red)    supported, but "not detected in view" (never "missing")
"""
from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np

DETECTED_MIN = 0.60
UNSURE_MIN = 0.30
MIN_AREA_FRAC = 0.004          # blob must cover at least 0.4 % of the frame
MEMORY_SECONDS = 4.0           # a sighting is kept this long (people move items around)
MODEL_PATH = Path(__file__).resolve().parent / "models" / "ingredients.pt"

# name -> (HSV ranges [(lo),(hi)], confidence cap). Cap < DETECTED_MIN = look-alike colour.
SIGNATURES = {
    "lemon":       ([((20, 110, 120), (35, 255, 255))], 0.92),
    "tomato":      ([((0, 150, 90), (6, 255, 255)), ((172, 150, 90), (179, 255, 255))], 0.85),
    "parsley":     ([((38, 70, 50), (85, 255, 230))], 0.80),
    "carrot":      ([((8, 170, 140), (19, 255, 255))], 0.72),
    "red lentil":  ([((4, 90, 90), (16, 200, 210))], 0.55),
    "onion":       ([((140, 40, 60), (172, 200, 220))], 0.55),
    "pepper":      ([((38, 90, 50), (85, 255, 200)), ((0, 150, 90), (6, 255, 255))], 0.50),
    "chickpea":    ([((15, 50, 150), (26, 130, 245))], 0.50),
    "egg":         ([((10, 10, 190), (25, 70, 255))], 0.40),
    "garlic":      ([((0, 0, 200), (30, 40, 255))], 0.40),
}


def norm(name: str) -> str:
    n = name.strip().lower()
    return n[:-1] if n.endswith("s") and not n.endswith("ss") else n


class IngredientDetector:
    def __init__(self, colour_only=False):
        self.yolo = None
        if not colour_only and MODEL_PATH.exists():
            try:
                from ultralytics import YOLO          # optional dependency
                self.yolo = YOLO(str(MODEL_PATH))
            except Exception as e:                    # noqa: BLE001
                print(f"[detector] could not load {MODEL_PATH.name}: {e} - using colour baseline")
        self.memory: dict[str, tuple[float, float, list]] = {}   # name -> (conf, time, box)
        self.kernel = np.ones((5, 5), np.uint8)

    @property
    def backend(self) -> str:
        return "yolo" if self.yolo else "colour"

    def reset(self):
        self.memory.clear()

    def supported(self, name: str) -> bool:
        return self.yolo is not None or norm(name) in SIGNATURES

    # ---------------- one frame ----------------
    def scan(self, frame, wanted: list[str], hand_box=None, now=None):
        now = now or time.time()
        h, w = frame.shape[:2]
        if self.yolo is not None:
            found = self._scan_yolo(frame, wanted)
        else:
            found = self._scan_colour(frame, wanted, hand_box)
        for name, (conf, box) in found.items():
            old = self.memory.get(name)
            if old is None or conf >= old[0] or now - old[1] > 1.0:
                self.memory[name] = (conf, now, box)
        for k in [k for k, v in self.memory.items() if now - v[1] > MEMORY_SECONDS]:
            del self.memory[k]

    def _scan_colour(self, frame, wanted, hand_box):
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (w // 2, h // 2))
        hsv = cv2.cvtColor(cv2.GaussianBlur(small, (5, 5), 0), cv2.COLOR_BGR2HSV)
        area_all = hsv.shape[0] * hsv.shape[1]
        out = {}
        for name in wanted:
            sig = SIGNATURES.get(norm(name))
            if not sig:
                continue
            ranges, cap = sig
            mask = np.zeros(hsv.shape[:2], np.uint8)
            for lo, hi in ranges:
                mask |= cv2.inRange(hsv, np.array(lo), np.array(hi))
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self.kernel)
            cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            best = None
            for c in cnts:
                a = cv2.contourArea(c)
                if a / area_all < MIN_AREA_FRAC:
                    continue
                x, y, bw, bh = cv2.boundingRect(c)
                cx, cy = (x + bw / 2) / hsv.shape[1], (y + bh / 2) / hsv.shape[0]
                if hand_box and hand_box[0] <= cx <= hand_box[2] and hand_box[1] <= cy <= hand_box[3]:
                    continue                                   # that blob is the user's hand
                fill = a / max(bw * bh, 1)
                conf = cap * min(1.0, (a / area_all) / 0.02) * (0.6 + 0.4 * fill)
                if best is None or conf > best[0]:
                    best = (conf, [x / hsv.shape[1], y / hsv.shape[0], bw / hsv.shape[1], bh / hsv.shape[0]])
            if best:
                out[name] = best
        return out

    def _scan_yolo(self, frame, wanted):
        out = {}
        res = self.yolo(frame, verbose=False)[0]
        names = res.names
        want = {norm(n): n for n in wanted}
        H, W = frame.shape[:2]
        for b in res.boxes:
            label = norm(str(names[int(b.cls)]))
            if label in want:
                x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
                conf = float(b.conf)
                n = want[label]
                if n not in out or conf > out[n][0]:
                    out[n] = (conf, [x1 / W, y1 / H, (x2 - x1) / W, (y2 - y1) / H])
        return out

    # ---------------- result for the page ----------------
    def statuses(self, wanted: list[str]) -> dict:
        res = {}
        for name in wanted:
            if not self.supported(name):
                res[name] = {"status": "unsure", "conf": 0.0, "why": "not in the detector's set"}
                continue
            conf = self.memory.get(name, (0.0,))[0]
            st = "detected" if conf >= DETECTED_MIN else "unsure" if conf >= UNSURE_MIN else "absent"
            res[name] = {"status": st, "conf": round(conf, 2)}
        return res

    def draw(self, frame):
        h, w = frame.shape[:2]
        for name, (conf, t, box) in self.memory.items():
            x, y, bw, bh = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
            col = (80, 175, 76) if conf >= DETECTED_MIN else (0, 170, 255)
            cv2.rectangle(frame, (x, y), (x + bw, y + bh), col, 2)
            label = f"{name} {int(conf * 100)}%"
            cv2.rectangle(frame, (x, max(y - 22, 0)), (x + 9 * len(label), max(y - 22, 0) + 22), col, -1)
            cv2.putText(frame, label, (x + 4, max(y - 6, 14)), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (255, 255, 255), 1, cv2.LINE_AA)
