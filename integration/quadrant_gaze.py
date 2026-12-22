"""Quadrant gaze tracking on the camera worker's frames. Opens no camera and stores no images."""
from __future__ import annotations

import json
import time
from pathlib import Path

import cv2
import numpy as np

import gaze_detail

# (corner, corner, upper lid, lower lid, iris centre)
EYES = ((33, 133, 159, 145, 468), (362, 263, 386, 374, 473))
NAMES = ("Q1", "Q2", "Q3", "Q4")                       # top-left, top-right, bottom-left, bottom-right
TARGETS = np.array([(.25, .25), (.75, .25), (.25, .75), (.75, .75)])
SETTLE, COLLECT, MIN_SAMPLES = 0.8, 1.5, 10
MARGIN, HOLD, MAX_GAP = 0.06, 3, 0.25                  # dead zone at the midlines, frames to switch, seconds
DATA = Path(__file__).resolve().parent / "data" / "quadrant"


def features(pts):
    """(478, 2) pixel landmarks -> (gaze feature, head pose, None) or (None, None, reason)."""
    u, v, centres, widths = [], [], [], []
    for a, b, top, bottom, iris in EYES:
        p, q = sorted((pts[a], pts[b]), key=lambda z: z[0])
        width = float(np.linalg.norm(q - p))
        if width < 20:
            return None, None, "eyes not clear"
        ex = (q - p) / width
        ey = np.array([-ex[1], ex[0]])
        if abs(float((pts[bottom] - pts[top]) @ ey)) / width < .18:
            return None, None, "blink"
        u.append(float((pts[iris] - p) @ ex) / width)
        v.append(float((pts[iris] - p) @ ey) / width)
        centres.append((p + q) / 2)
        widths.append(width)
    if min(widths) / max(widths) < .75 or not all(-.05 < x < 1.05 for x in u):
        return None, None, "eyes not clear"
    if abs(u[0] - u[1]) > .12 or abs(v[0] - v[1]) > .08:
        return None, None, "eyes disagree"
    mid = (centres[0] + centres[1]) / 2
    head = np.array([mid[0], mid[1], np.linalg.norm(centres[1] - centres[0])])
    return np.array([np.mean(u), np.mean(v)]), head, None


def moved(head, ref, shift, zoom):
    return np.linalg.norm(head[:2] - ref[:2]) > shift * ref[2] or abs(head[2] / ref[2] - 1) > zoom


def quadrant(x, y):
    if abs(x - .5) < MARGIN or abs(y - .5) < MARGIN or not (-.2 <= x <= 1.2 and -.2 <= y <= 1.2):
        return None
    return int(x > .5) + 2 * int(y > .5)


def fit(samples):
    """-> (matrix, reference head) or an error message."""
    if any(len(samples.get(i, ())) < MIN_SAMPLES for i in range(4)):
        return "Not enough clear samples. Improve the light and calibrate again."
    F = np.array([np.median([f for f, _ in samples[i]], axis=0) for i in range(4)])
    heads = np.array([np.median([h for _, h in samples[i]], axis=0) for i in range(4)])
    ref = np.median(heads, axis=0)
    if any(moved(h, ref, .35, .15) for h in heads):
        return "Your head moved. Keep it still and calibrate again."
    if abs(F[[1, 3], 0].mean() - F[[0, 2], 0].mean()) < .03 or abs(F[[2, 3], 1].mean() - F[[0, 1], 1].mean()) < .012:
        return "Eye movement too small. Look straight at each dot."
    A = np.c_[np.ones(4), F]
    M = np.linalg.lstsq(A, TARGETS, rcond=None)[0]
    if [quadrant(*p) for p in A @ M] != [0, 1, 2, 3]:
        return "The four dots could not be told apart. Calibrate again."
    return M, ref


def spread_of(samples, model):
    mapped = [np.array([np.r_[1, f] @ model[0] for f, _ in samples[i]]) for i in range(4)]
    return gaze_detail.uncertainty(mapped, TARGETS)


def heatmap(seconds):
    """1280x720 image: each quadrant coloured by its share of attention time."""
    img = np.zeros((720, 1280, 3), np.uint8)
    total, top = sum(seconds) or 1.0, max(seconds) or 1.0
    for i, s in enumerate(seconds):
        x, y = (i % 2) * 640, (i // 2) * 360
        colour = cv2.applyColorMap(np.uint8([[255 * s / top]]), cv2.COLORMAP_JET)[0, 0]
        img[y:y + 360, x:x + 640] = colour
        cv2.rectangle(img, (x + 180, y + 125), (x + 460, y + 235), (255, 255, 255), -1)
        for text, dy in ((f"{NAMES[i]}  {100 * s / total:.0f}%", 170), (f"{s:.1f} s", 215)):
            cv2.putText(img, text, (x + 205, y + dy), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2, cv2.LINE_AA)
    cv2.line(img, (640, 0), (640, 720), (255, 255, 255), 4)
    cv2.line(img, (0, 360), (1280, 360), (255, 255, 255), 4)
    return img


def face_mesh():
    import mediapipe as mp
    mesh = mp.solutions.face_mesh.FaceMesh(max_num_faces=2, refine_landmarks=True,
                                           min_detection_confidence=.6, min_tracking_confidence=.6)

    def landmarks(frame):
        h, w = frame.shape[:2]
        found = mesh.process(np.ascontiguousarray(frame[:, :, ::-1])).multi_face_landmarks
        if not found or len(found) != 1:
            return None
        pts = np.array([(p.x * w, p.y * h) for p in found[0].landmark])
        inside = all(0 <= pts[i][0] < w and 0 <= pts[i][1] < h for eye in EYES for i in eye)
        return pts if inside and len(pts) >= 478 else None
    return landmarks


class QuadrantGaze:
    def __init__(self, mesh_factory=face_mesh, folder=DATA):
        self.factory, self.mesh, self.folder = mesh_factory, None, Path(folder)
        self.reset()

    def reset(self):
        self.model, self.active, self.point, self.samples, self.prev = None, False, None, {}, None
        self.out, self.last_report = [], -9.0
        self.clear()

    def clear(self):
        self.seconds, self.count, self.segments = [0.0] * 4, 0, []
        self.current, self.candidate, self.streak, self.last = None, None, 0, None
        self.detail = gaze_detail.Fixations(max(.08, min(.25, 3 * getattr(self, "jitter", .04))))
        self.page, self.pages = "", {}

    def reliable(self):
        return self.model is not None and self.spread <= gaze_detail.MAX_UNCERTAINTY

    def control(self, msg, now):
        cmd = msg.get("quad_cmd")
        if cmd == "page":
            self.page = str(msg.get("page", ""))[:80]
            self.detail.reset()                       # a fixation never spans two pages
        elif cmd == "reset":
            self.reset()
        elif cmd == "stop":
            if self.active:
                self.out.append({"quad_result": self.save()})
            self.active, self.point = False, None
        elif cmd == "start" and self.model is not None and not self.active:
            self.clear()
            self.active = True
        elif cmd == "calibrate" and type(msg.get("point")) is int and 0 <= msg["point"] < 4 and not self.active:
            i = msg["point"]
            if i == 0:
                self.samples, self.model = {}, None
            self.samples[i], self.point, self.began, self.prev = [], i, now, None

    def save(self):
        result = {"seconds": [round(s, 2) for s in self.seconds], "samples": self.count, "folder": None}
        if self.count < MIN_SAMPLES:
            return result
        folder = self.folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1_000_000:06d}"
        try:
            folder.mkdir(parents=True)
            if not cv2.imwrite(str(folder / "heatmap.png"), heatmap(self.seconds)):
                raise OSError("could not write the heatmap")
            details = []
            for n, (page, fixations) in enumerate(self.pages.items(), 1):     # one hotspot image per page
                if sum(f["seconds"] for f in fixations) < 1:
                    continue
                name = f"hotspots-{n}.png"
                if not cv2.imwrite(str(folder / name), gaze_detail.hotspots(fixations, self.spread)):
                    raise OSError("could not write a hotspot image")
                details.append({"page": page, "image": name, "fixations": fixations})
            (folder / "attention.json").write_text(json.dumps(
                {"seconds": dict(zip(NAMES, result["seconds"])), "valid_samples": self.count, "segments": self.segments,
                 "uncertainty": round(self.spread, 3), "coordinates_reliable": self.reliable(), "pages": details}))
            result["folder"] = str(folder)
        except OSError as error:
            result["error"] = str(error)
        return result

    def record(self, q, now):
        """A quadrant counts after HOLD frames in a row; time is added only between consecutive valid frames."""
        if q is None:
            self.current, self.candidate, self.streak, self.last = None, None, 0, None
            return
        self.streak = self.streak + 1 if q == self.candidate else 1
        self.candidate = q
        if q != self.current:
            if self.streak < HOLD:
                self.last = None
                return
            self.current, self.last = q, None
            self.segments.append({"quadrant": NAMES[q], "start": round(now, 3), "seconds": 0.0})
        self.count += 1
        if self.last is not None and now - self.last <= MAX_GAP:
            self.seconds[q] += now - self.last
            self.segments[-1]["seconds"] = round(self.segments[-1]["seconds"] + now - self.last, 3)
        self.last = now

    def point_detail(self, x, y, now):
        """Filtered fixation time at screen position (x, y), only when the estimate is good enough."""
        if not (self.reliable() and 0 <= x <= 1 and 0 <= y <= 1):
            self.detail.reset()
            return []
        fix = self.detail.add(x, y, now)
        if fix is None:
            return []
        self.pages.setdefault(self.page, []).append(fix)
        return [{"quad_fix": {**fix, "page": self.page}}]

    def step(self, frame, now):
        out, self.out = self.out, []
        if self.point is None and not self.active:
            return out
        if self.mesh is None:
            self.mesh = self.factory()
        pts = self.mesh(frame)
        f, head, reason = features(pts) if pts is not None else (None, None, "no single face")
        if f is not None:
            if self.prev is None or moved(head, self.prev, .12, .06):
                reason = "head moving"
            elif self.active and moved(head, self.model[1], .5, .2):
                reason = "head moved since calibration"
        self.prev = head
        if self.point is not None:
            elapsed = now - self.began
            if reason is None and SETTLE <= elapsed <= SETTLE + COLLECT:
                self.samples[self.point].append((f, head))
            if elapsed >= SETTLE + COLLECT:
                i, self.point = self.point, None
                out.append({"quad_point": i})
                if i == 3:
                    result = fit(self.samples)
                    if not isinstance(result, str):
                        self.model = result
                        self.spread, self.jitter = spread_of(self.samples, result)
                    out.append({"quad_fit": {"ok": self.model is not None, "message": result if isinstance(result, str) else "",
                                             "spread": round(self.spread, 3) if self.reliable() else None}})
            return out
        q = None
        if reason is None:
            x, y = (float(v) for v in np.r_[1, f] @ self.model[0])
            q = quadrant(x, y)
            out += self.point_detail(x, y, now)
        else:
            self.detail.reset()
        self.record(q, now)
        if now - self.last_report >= .2:
            self.last_report = now
            out.append({"quad_state": {"q": self.current, "seconds": [round(s, 1) for s in self.seconds],
                                       "skip": reason or ("between quadrants" if q is None else "")}})
        return out
