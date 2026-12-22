"""Spatial detail for the quadrant tracker's X/Y estimate: uncertainty, filtering, fixations, hotspot image."""
from __future__ import annotations

from collections import deque

import cv2
import numpy as np

MAX_UNCERTAINTY = 0.15          # fraction of the screen; above this, hotspots would mislead
MIN_FIXATION, MAX_GAP = 0.2, 0.25
FLOOR = 0.04                    # a 4-dot webcam calibration is never better than this, whatever the samples say


def uncertainty(points_per_dot, targets):
    """Sample jitter and calibration residual, both in screen fractions. An estimate, not a measured accuracy."""
    jitter = float(np.median([np.sqrt(np.var(p, axis=0).sum()) for p in points_per_dot]))
    residual = float(np.sqrt(np.mean([np.sum((np.median(p, axis=0) - t) ** 2) for p, t in zip(points_per_dot, targets)])))
    return max(FLOOR, float(np.hypot(jitter, residual))), jitter


class Fixations:
    """Median filter, then dispersion-threshold fixation detection. add() returns the time to credit, or None."""
    def __init__(self, dispersion=0.12):
        self.dispersion = dispersion
        self.number = 0
        self.reset()

    def reset(self):
        self.raw, self.window, self.active, self.credited = deque(maxlen=5), [], False, 0.0

    def add(self, x, y, now):
        if self.window and now - self.window[-1][2] > MAX_GAP:
            self.reset()
        self.raw.append((x, y))
        if len(self.raw) < 3:                             # a half-filled median lags and fakes stillness
            return None
        fx, fy = np.median(self.raw, axis=0)
        self.window.append((float(fx), float(fy), now))
        pts = np.array(self.window)[:, :2]
        if np.ptp(pts, axis=0).sum() > self.dispersion:
            if self.active:                               # the eyes left this fixation
                self.window, self.active, self.credited = [], False, 0.0
                self.raw.clear()
                self.raw.append((x, y))
            else:
                while len(self.window) > 1 and np.ptp(np.array(self.window)[:, :2], axis=0).sum() > self.dispersion:
                    self.window.pop(0)
            return None
        duration = now - self.window[0][2]
        if duration < MIN_FIXATION or len(self.window) < 3:
            return None
        if not self.active:
            self.active, self.number = True, self.number + 1
        seconds, self.credited = duration - self.credited, duration
        cx, cy = np.median(np.array(self.window)[:, :2], axis=0)
        return {"id": self.number, "x": round(float(cx), 4), "y": round(float(cy), 4), "seconds": round(seconds, 3)}


def hotspots(fixations, spread):
    """Screen-shaped image with Gaussian hotspots; blur is never narrower than the estimated uncertainty."""
    w, h = 1280, 720
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    density = np.zeros((h, w), np.float32)
    sx, sy = max(spread, .04) * w, max(spread, .04) * h
    for f in fixations:
        density += f["seconds"] * np.exp(-(((xx - f["x"] * w) / sx) ** 2 + ((yy - f["y"] * h) / sy) ** 2) / 2)
    level = density / max(float(density.max()), 1e-6)
    heat = cv2.applyColorMap(np.uint8(255 * level), cv2.COLORMAP_JET).astype(np.float32)
    img = (30 + level[..., None] * (heat - 30)).astype(np.uint8)
    cv2.line(img, (w // 2, 0), (w // 2, h), (200, 200, 200), 1)
    cv2.line(img, (0, h // 2), (w, h // 2), (200, 200, 200), 1)
    cv2.putText(img, f"Estimated gaze; uncertainty about {spread * 100:.0f}% of the screen", (20, h - 20),
                cv2.FONT_HERSHEY_SIMPLEX, .7, (255, 255, 255), 1, cv2.LINE_AA)
    return img
