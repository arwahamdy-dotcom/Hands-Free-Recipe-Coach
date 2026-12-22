"""
action_recognizer.py - "Action Recognition using $1 for both Objects and Skeleton".

The $1 recognizer (Wobbrock, Wilson, Li 2007) compares ONE stroke (a path of x,y points) with stored templates:
    1. resample the path to 64 points   2. rotate so the first point is at angle 0 (indicative angle)
    3. scale to a 250 x 250 square      4. move the centre to the origin
    5. mean distance to each template, searching +-45 degrees with a golden-section search
    score = 1 - distance / (half the square's diagonal)      (1.0 = identical shape)

Where the stroke comes from (two sources, the same recogniser):
    "skeleton"  the path of the user's hand/wrist: MediaPipe hand landmarks (kept: the pointer and the 8 gestures
                need them) or the wrist keypoint of YOLO11-pose (yolo_tracker.YoloPoseTracker)
    "object"    the path of the centre of a tracked object (spoon, knife, bowl ...) from YOLO11 + tracker
                (yolo_tracker.YoloObjectTracker); every tracked object has its own stroke buffer

A continuous movement is cut into strokes by StrokeSegmenter (starts when the point moves fast enough, ends when it
stops or after max_duration seconds). A stroke is accepted only if the best score is high, clearly better than the
runner-up, the shape is used for that source, and the cooldown has passed - otherwise it is rejected (abstains)
and only logged. $1 is rotation invariant on purpose: a circle is a circle whichever way it starts, so templates are
also stored mirrored (clockwise / anticlockwise, left / right hand, mirrored camera).
"""
from __future__ import annotations

import math
from typing import NamedTuple

N_POINTS = 64
SQUARE = 250.0
HALF_DIAGONAL = 0.5 * math.sqrt(2 * SQUARE * SQUARE)
ANGLE_RANGE = math.radians(45)
ANGLE_PRECISION = math.radians(2)
PHI = 0.5 * (-1 + math.sqrt(5))

# shape (template name) -> what it means for each source. A shape that is not listed for a source is ignored
# for that source (e.g. a hand circle is already the 'circle' gesture of the gesture engine, so it is not reused).
ACTION_MAP = {
    "object": {"circle": "stir", "zigzag": "chop", "scrub": "chop"},
    "skeleton": {"check": "confirm", "zigzag": "wave", "scrub": "wave"},
}


# ======================================================================  $1 core (plain geometry)
def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def path_length(pts):
    return sum(dist(pts[i - 1], pts[i]) for i in range(1, len(pts)))


def centroid(pts):
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def resample(points, n=N_POINTS):
    pts = [tuple(p) for p in points]
    total = path_length(pts)
    if len(pts) < 2 or total <= 0:
        return [pts[0]] * n
    step = total / (n - 1)
    acc, out, i = 0.0, [pts[0]], 1
    while i < len(pts):
        a, b = pts[i - 1], pts[i]
        d = dist(a, b)
        if d > 0 and acc + d >= step:
            t = (step - acc) / d
            q = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            out.append(q)
            pts.insert(i, q)
            acc = 0.0
        else:
            acc += d
        i += 1
    while len(out) < n:                       # floating point can leave the last point out
        out.append(pts[-1])
    return out[:n]


def rotate_by(pts, theta):
    cx, cy = centroid(pts)
    c, s = math.cos(theta), math.sin(theta)
    return [((x - cx) * c - (y - cy) * s + cx, (x - cx) * s + (y - cy) * c + cy) for x, y in pts]


def scale_to(pts, size=SQUARE):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    big = max(w, h)
    if big < 1e-9:
        return [(0.0, 0.0)] * len(pts)
    if min(w, h) < 0.3 * big:                 # an almost straight stroke: keep its proportions (paper's 1-D problem)
        sx = sy = size / big
    else:
        sx, sy = size / w, size / h
    return [(x * sx, y * sy) for x, y in pts]


def translate_to_origin(pts):
    cx, cy = centroid(pts)
    return [(x - cx, y - cy) for x, y in pts]


def preprocess(points):
    pts = resample(points)
    cx, cy = centroid(pts)
    pts = rotate_by(pts, -math.atan2(cy - pts[0][1], cx - pts[0][0]))
    return translate_to_origin(scale_to(pts))


def path_distance(a, b):
    return sum(dist(p, q) for p, q in zip(a, b)) / len(a)


def distance_at_best_angle(pts, template):
    def at(theta):
        return path_distance(rotate_by(pts, theta), template)
    a, b = -ANGLE_RANGE, ANGLE_RANGE
    x1, x2 = PHI * a + (1 - PHI) * b, (1 - PHI) * a + PHI * b
    f1, f2 = at(x1), at(x2)
    while abs(b - a) > ANGLE_PRECISION:
        if f1 < f2:
            b, x2, f2 = x2, x1, f1
            x1 = PHI * a + (1 - PHI) * b
            f1 = at(x1)
        else:
            a, x1, f1 = x1, x2, f2
            x2 = (1 - PHI) * a + PHI * b
            f2 = at(x2)
    return min(f1, f2)


class DollarOne:
    def __init__(self):
        self.templates: list[tuple[str, list]] = []          # (name, preprocessed points)

    def add_template(self, name, points, mirror=True):
        """Store a template; with mirror=True also its mirror image (same name)."""
        pts = [tuple(p) for p in points]
        self.templates.append((name, preprocess(pts)))
        if mirror:
            self.templates.append((name, preprocess([(-x, y) for x, y in pts])))

    def recognize(self, points) -> list[tuple[str, float]]:
        """[(name, score)] best score per name, highest first. Empty when there are no templates."""
        if len(points) < 2 or path_length(points) <= 0 or not self.templates:
            return []
        cand = preprocess(points)
        best: dict[str, float] = {}
        for name, tpl in self.templates:
            score = 1.0 - distance_at_best_angle(cand, tpl) / HALF_DIAGONAL
            if score > best.get(name, -1.0):
                best[name] = score
        return sorted(best.items(), key=lambda kv: kv[1], reverse=True)


# ======================================================================  built-in templates
def _polyline(vertices, per_edge=24):
    out = []
    for (x0, y0), (x1, y1) in zip(vertices, vertices[1:]):
        out += [(x0 + (x1 - x0) * k / per_edge, y0 + (y1 - y0) * k / per_edge) for k in range(per_edge)]
    out.append(vertices[-1])
    return out


def default_templates() -> list[tuple[str, list]]:
    """Clean, hand-made shapes. Replace or add recorded ones (db.save_action_template) for your own users."""
    t = []
    for loops in (1.0, 1.4):                                              # stir: circle, about one to one and a half turns
        n = int(48 * loops)
        t.append(("circle", [(math.cos(2 * math.pi * loops * k / n), math.sin(2 * math.pi * loops * k / n)) for k in range(n + 1)]))
    for strokes in (3, 4, 5, 6, 7):                                       # chop / wave: zig-zag (any number of strokes)
        t.append(("zigzag", _polyline([(k / strokes, (k % 2) * 1.0) for k in range(strokes + 1)])))
    for passes, drift in ((2, 0.05), (3, 0.06), (4, 0.06), (5, 0.08), (6, 0.08)):   # chop / wave along a line: back and forth
        t.append(("scrub", _polyline([((k % 2) * 1.0, drift * k) for k in range(passes + 1)])))
    t.append(("check", _polyline([(0.0, 0.55), (0.28, 1.0), (1.0, 0.0)])))   # confirm: tick
    return t


def build_dollar(extra: list | None = None) -> DollarOne:
    d = DollarOne()
    for name, pts in default_templates() + list(extra or []):
        d.add_template(name, pts)
    return d


# ======================================================================  stroke segmentation
class StrokeSegmenter:
    """Turns a stream of (time, x, y) into strokes. Units: x and y are 0..1 of the frame (x already multiplied by
    the aspect ratio so a circle stays round); speeds are frame-widths per second."""

    def __init__(self, start_speed=0.30, end_speed=0.12, still_time=0.35, max_duration=1.8,
                 min_points=10, min_length=0.12, alpha=0.6, max_gap=0.5):
        self.start_speed, self.end_speed, self.still_time = start_speed, end_speed, still_time
        self.max_duration, self.min_points, self.min_length = max_duration, min_points, min_length
        self.alpha, self.max_gap = alpha, max_gap
        self.reset()

    def reset(self):
        self.active, self.points = False, []
        self.t_start = self.still_since = self.missing_since = None
        self.last = None                                    # (x, y, t) of the smoothed position

    def _finish(self):
        pts, self.active, self.points, self.still_since = self.points, False, [], None
        if len(pts) >= self.min_points and path_length(pts) >= self.min_length:
            return pts
        return None

    def push(self, t, x, y):
        """Feed one observation (x=None when the point was not seen). Returns a finished stroke or None."""
        if x is None:
            if self.active:
                self.missing_since = t if self.missing_since is None else self.missing_since
                if t - self.missing_since >= self.still_time:
                    self.last = None
                    return self._finish()
            return None
        self.missing_since = None
        if self.last is not None and t - self.last[2] > self.max_gap:       # long hole in the data: start over
            done = self._finish() if self.active else None
            self.last = None
            if done:
                return done
        if self.last is None:
            self.last = (x, y, t)
            return None
        px, py, pt = self.last
        dt = t - pt
        if dt <= 0:
            return None
        sx, sy = self.alpha * x + (1 - self.alpha) * px, self.alpha * y + (1 - self.alpha) * py
        speed = dist((sx, sy), (px, py)) / dt
        self.last = (sx, sy, t)
        if not self.active:
            if speed >= self.start_speed:
                self.active, self.points, self.t_start, self.still_since = True, [(px, py), (sx, sy)], t, None
            return None
        self.points.append((sx, sy))
        if speed < self.end_speed:
            self.still_since = t if self.still_since is None else self.still_since
            if t - self.still_since >= self.still_time:
                return self._finish()
        else:
            self.still_since = None
        if t - self.t_start >= self.max_duration:                           # continuous movement: cut a stroke, keep going
            return self._finish()
        return None


class ActionResult(NamedTuple):
    source: str
    shape: str
    action: str | None
    score: float
    runner_up: float
    accepted: bool
    reason: str
    n_points: int


class ActionRecognizer:
    def __init__(self, dollar: DollarOne | None = None, action_map=None, min_score=0.80, min_margin=0.04,
                 cooldown=1.0, segmenter_args=None):
        self.dollar = dollar or build_dollar()
        self.action_map = action_map or ACTION_MAP
        self.min_score, self.min_margin, self.cooldown = min_score, min_margin, cooldown
        self.segmenter_args = segmenter_args or {}
        self._segs: dict = {}
        self._seen: dict = {}
        self._last_accept: dict = {}

    def feed(self, source, key, t, x, y):
        """One observation of one tracked point (source 'skeleton'/'object', key = track id or 'hand')."""
        k = (source, key)
        seg = self._segs.get(k)
        if seg is None:
            seg = self._segs[k] = StrokeSegmenter(**self.segmenter_args)
        if x is not None:
            self._seen[k] = t
        stroke = seg.push(t, x, y)
        return self.classify(source, stroke, t) if stroke else None

    def feed_missing(self, source, present_keys, t):
        """Tell every stroke buffer of `source` whose point is not in `present_keys` that it was not seen this time."""
        out = []
        for (src, key) in list(self._segs):
            if src == source and key not in present_keys:
                r = self.feed(src, key, t, None, None)
                if r is not None:
                    out.append(r)
        return out

    def prune(self, now, max_age=3.0):
        """Forget tracked objects that have not been seen for a while."""
        for k in [k for k, ts in self._seen.items() if now - ts > max_age]:
            self._segs.pop(k, None)
            self._seen.pop(k, None)

    def classify(self, source, points, t) -> ActionResult | None:
        ranking = self.dollar.recognize(points)
        if not ranking:
            return None
        shape, score = ranking[0]
        amap = self.action_map.get(source, {})
        action = amap.get(shape)
        # the runner-up that matters is the best shape that would mean something DIFFERENT (zigzag and scrub both mean "chop")
        rivals = [sc for name, sc in ranking[1:] if (amap.get(name) or name) != (action or shape)]
        runner = rivals[0] if rivals else 0.0
        if score < self.min_score:
            ok, why = False, "low_score"
        elif score - runner < self.min_margin:
            ok, why = False, "ambiguous"
        elif action is None:
            ok, why = False, "shape_not_used_for_" + source
        elif t - self._last_accept.get(source, -1e9) < self.cooldown:
            ok, why = False, "cooldown"
        else:
            ok, why = True, "ok"
            self._last_accept[source] = t
        return ActionResult(source, shape, action if ok else None, round(score, 3), round(runner, 3), ok, why, len(points))
