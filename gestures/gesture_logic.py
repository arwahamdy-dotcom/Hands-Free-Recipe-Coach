"""
gesture_logic.py - ALL gesture rules for the Hands-Free Recipe Coach.

There is NO camera code here. The engine takes hand landmarks (21 points,
x and y between 0 and 1, exactly what MediaPipe Hands gives) plus the current
time, and returns what happened. That makes it easy to test without a webcam
and easy to port to JavaScript later.

    engine = GestureEngine(aspect=16 / 9)       # aspect = frame width / height
    engine.allowed = {"point", "select", "swipe_left", "swipe_right", "circle"}
    result = engine.update(points_or_None, now)   # call once per video frame
    for event in result.events: ...

The 8 gestures:  point, select (= Pinch and Hold), swipe_right, swipe_left,
open_palm (pause / resume), thumbs_up, thumbs_down, circle.

Event dictionaries (in result.events):
    {"type": "fired",     "name": ..., "detail": ..., "message": {...}, "confidence": 0..1 or None}
    {"type": "blocked",   "name": ..., "detail": ...}   gesture seen but not allowed now
    {"type": "rejected",  "name": ..., "detail": ...}   movement seen but not sure enough
    {"type": "cancelled", "name": ..., "detail": ...}   hold released too early
    {"type": "status",    "name": "hand_tracked" | "hand_lost" | "hand_lost_long", ...}
    {"type": "template",  "name": "circle", "points": [...]}   a recorded circle template
The "message" of a fired / status event is exactly what the rest of the system
should receive, for example {"gesture": "swipe_right"}.
"""

import math
from collections import deque

import gesture_config as cfg

try:
    from dollarpy import Point, Recognizer, Template
    DOLLARPY_OK = True
except ImportError:                      # the rest still works without it
    DOLLARPY_OK = False

# ----------------------------------------------------------------------
# Landmark indices (MediaPipe Hands)
# ----------------------------------------------------------------------
WRIST = 0
THUMB_MCP, THUMB_TIP = 2, 4
INDEX_MCP, INDEX_PIP, INDEX_TIP = 5, 6, 8
MIDDLE_MCP, MIDDLE_PIP, MIDDLE_TIP = 9, 10, 12
RING_MCP, RING_PIP, RING_TIP = 13, 14, 16
PINKY_MCP, PINKY_PIP, PINKY_TIP = 17, 18, 20
PALM_POINTS = (WRIST, INDEX_MCP, MIDDLE_MCP, RING_MCP, PINKY_MCP)

STATUS_NAMES = {"tracked": "hand_tracked", "lost": "hand_lost",
                "lost_long": "hand_lost_long"}


# ======================================================================
# Basic geometry (plain numbers only)
# ======================================================================
def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def hand_size(p):
    """Wrist to middle-finger base. Used to normalise distances."""
    return dist(p[WRIST], p[MIDDLE_MCP])


def finger_extended(p, tip, pip):
    return dist(p[tip], p[WRIST]) > dist(p[pip], p[WRIST]) * cfg.EXTEND_MARGIN


def classify_pose(p):
    """'point' (index out, others curled), 'open' (all four fingers out),
    or 'other'. The thumb is ignored on purpose."""
    index = finger_extended(p, INDEX_TIP, INDEX_PIP)
    middle = finger_extended(p, MIDDLE_TIP, MIDDLE_PIP)
    ring = finger_extended(p, RING_TIP, RING_PIP)
    pinky = finger_extended(p, PINKY_TIP, PINKY_PIP)
    if index and not (middle or ring or pinky):
        return "point"
    if index and middle and ring and pinky:
        return "open"
    return "other"


def palm_center(p):
    """Average of the wrist and the four finger bases: steady while the
    fingers move, so it is a good point to track."""
    xs = [p[i][0] for i in PALM_POINTS]
    ys = [p[i][1] for i in PALM_POINTS]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def pinch_ratio(p):
    size = hand_size(p)
    if size <= 0:
        return 9.9
    return dist(p[THUMB_TIP], p[INDEX_TIP]) / size


def palm_upright_value(p):
    """Height of the middle fingertip above the wrist, in hand sizes.
    Large = hand points up. About 0 = hand sideways."""
    size = hand_size(p)
    if size <= 0:
        return 0.0
    return (p[WRIST][1] - p[MIDDLE_TIP][1]) / size


def map_to_screen(x, y):
    z = cfg.ZONE
    sx = (x - z[0]) / (z[2] - z[0])
    sy = (y - z[1]) / (z[3] - z[1])
    return min(max(sx, 0.0), 1.0), min(max(sy, 0.0), 1.0)


# ======================================================================
# Small building blocks
# ======================================================================
class HandStatus:
    def __init__(self):
        self.last_seen = None

    def update(self, hand_present, now):
        if hand_present:
            self.last_seen = now
            return "tracked"
        if self.last_seen is None:
            self.last_seen = now
        missing = now - self.last_seen
        if missing >= cfg.HAND_LOST_BANNER_AFTER:
            return "lost_long"
        if missing >= cfg.HAND_LOST_CHIP_AFTER:
            return "lost"
        return "tracked"


class PinchDetector:
    def __init__(self):
        self.active = False
        self.last_point_time = -99.0

    def reset(self):
        self.active = False

    def update(self, ratio, pose, now, reach=9.9):
        """reach = distance index tip to index base, in hand sizes.
        A fist keeps the thumb next to the curled index fingertip, which
        looks like a pinch; but its index tip is close to the palm."""
        if pose == "point":
            self.last_point_time = now
        if self.active:
            if ratio > cfg.PINCH_OFF or reach < cfg.PINCH_MIN_REACH_STAY:
                self.active = False
        else:
            armed = (now - self.last_point_time) <= cfg.PINCH_ARM_WINDOW
            if (ratio < cfg.PINCH_ON and armed
                    and reach >= cfg.PINCH_MIN_REACH_START):
                self.active = True
        return self.active


class HoldTimer:
    """Fires once after `hold_time` seconds of being active."""

    def __init__(self):
        self.start = None
        self.fired = False

    def update(self, active, now, hold_time):
        if not active:
            event = None
            if self.start is not None and not self.fired:
                event = ("cancelled", now - self.start)
            self.start = None
            self.fired = False
            return 0.0, event
        if self.start is None:
            self.start = now
            self.fired = False
        held = now - self.start
        if held >= hold_time and not self.fired:
            self.fired = True
            return 1.0, ("fired", held)
        return min(held / hold_time, 1.0), None


class PointerSmoother:
    def __init__(self):
        self.pos = None
        self.history = deque()

    def reset(self):
        self.pos = None
        self.history.clear()

    def update(self, raw, now):
        if self.pos is None:
            self.pos = raw
        else:
            a = cfg.SMOOTHING
            self.pos = (self.pos[0] + a * (raw[0] - self.pos[0]),
                        self.pos[1] + a * (raw[1] - self.pos[1]))
        self.history.append((now, self.pos))
        while self.history and now - self.history[0][0] > 1.0:
            self.history.popleft()
        return self.pos

    def position_before(self, now, seconds):
        target = now - seconds
        best = self.pos
        for t, pos in self.history:
            if t <= target:
                best = pos
            else:
                break
        return best


# ======================================================================
# Swipe
# ======================================================================
class SwipeDetector:
    """Detects a fast, mostly horizontal sweep of an OPEN hand.

    update() returns (event, info):
      event = None
              | ("fired", "swipe_left"/"swipe_right", travel_in_hands)
              | ("rejected", reason, direction, travel_in_hands)
      info  = {"travel": current travel in hand sizes, "need": needed}
    """

    def __init__(self):
        self.buf = deque()      # (time, x, y, hand_size, is_open)
        self.last_fire = -99.0
        self.last_dir = None
        self.last_reject_log = -99.0

    def reset(self):
        self.buf.clear()

    def trail(self):
        return [(x, y) for _, x, y, _, _ in self.buf]

    def update(self, now, center, size, is_open):
        if self.buf and size > 0:
            _, px, py, _, _ = self.buf[-1]
            if dist((px, py), center) > cfg.MAX_JUMP_HANDS * size:
                self.buf.clear()        # tracking glitch, not a swipe
        self.buf.append((now, center[0], center[1], size, is_open))
        while self.buf and now - self.buf[0][0] > cfg.SWIPE_WINDOW:
            self.buf.popleft()

        info = {"travel": 0.0, "need": cfg.SWIPE_DIST_HANDS}
        n = len(self.buf)
        if n < 3:
            return None, info
        t0, x0, y0, _, _ = self.buf[0]
        if now - t0 < cfg.SWIPE_MIN_DURATION:
            return None, info

        mean_size = sum(b[3] for b in self.buf) / n
        if mean_size <= 0:
            return None, info
        open_frac = sum(1 for b in self.buf if b[4]) / n
        dx, dy = center[0] - x0, center[1] - y0
        travel = abs(dx) / mean_size
        info["travel"] = travel if open_frac >= cfg.OPEN_FRACTION else 0.0

        if open_frac < cfg.OPEN_FRACTION or travel < cfg.SWIPE_DIST_HANDS:
            return None, info

        direction = "swipe_right" if dx > 0 else "swipe_left"
        reason = None
        if abs(dy) > abs(dx) * cfg.MAX_VERTICAL_RATIO:
            reason = "not horizontal enough"
        elif now - self.last_fire < cfg.SWIPE_COOLDOWN:
            reason = "cooldown"
        elif (self.last_dir and direction != self.last_dir
              and now - self.last_fire < cfg.OPPOSITE_LOCK):
            reason = "return stroke ignored"

        self.buf.clear()  # one sweep = one decision
        if reason:
            if now - self.last_reject_log < cfg.REJECT_LOG_GAP:
                return None, info
            self.last_reject_log = now
            return ("rejected", reason, direction, travel), info

        self.last_fire = now
        self.last_dir = direction
        return ("fired", direction, travel), info


# ======================================================================
# Thumbs up / down
# ======================================================================
class ThumbDetector:
    """Four fingers curled, thumb out and pointing clearly up or down.
    Hysteresis keeps a thumb at the edge of the limits from flickering.
    update(p) returns (state, info): state is 'up', 'down' or None."""

    def __init__(self):
        self.state = None

    def reset(self):
        self.state = None

    def update(self, p):
        size = hand_size(p)
        info = {"out": 0.0, "vert": 0.0}
        if size <= 0:
            self.state = None
            return None, info

        curled = not (finger_extended(p, INDEX_TIP, INDEX_PIP)
                      or finger_extended(p, MIDDLE_TIP, MIDDLE_PIP)
                      or finger_extended(p, RING_TIP, RING_PIP)
                      or finger_extended(p, PINKY_TIP, PINKY_PIP))
        out = dist(p[THUMB_TIP], p[INDEX_MCP]) / size
        vert = (p[THUMB_TIP][1] - p[THUMB_MCP][1]) / size   # negative = up
        horiz = abs(p[THUMB_TIP][0] - p[THUMB_MCP][0]) / size
        info = {"out": out, "vert": vert}

        started = self.state is not None
        out_min = cfg.THUMB_OUT_STAY if started else cfg.THUMB_OUT_START
        vert_min = cfg.THUMB_VERT_STAY if started else cfg.THUMB_VERT_START
        ratio = 0.8 if started else cfg.THUMB_VERTICAL_RATIO
        vertical_ok = abs(vert) >= ratio * horiz

        if (not curled or out < out_min or abs(vert) < vert_min
                or not vertical_ok):
            self.state = None
            return None, info
        self.state = "up" if vert < 0 else "down"
        return self.state, info


# ======================================================================
# Open palm (pause / resume)
# ======================================================================
class StillnessDetector:
    """Is the palm centre staying inside a small area for PALM_WINDOW s?
    update() returns (is_still, spread, drift), all in hand sizes.
      spread = farthest distance of any recent point from their average
      drift  = distance between the average of the older half and the
               average of the newer half of the window (slow one-way
               movement shows up here; random jitter does not)
    Hysteresis: easier to STAY still than to START being still."""

    def __init__(self):
        self.buf = deque()      # (time, x, y, hand_size)
        self.still = False

    def reset(self):
        self.buf.clear()
        self.still = False

    def update(self, now, center, size):
        self.buf.append((now, center[0], center[1], size))
        while self.buf and now - self.buf[0][0] > cfg.PALM_WINDOW:
            self.buf.popleft()
        if len(self.buf) < 4 or now - self.buf[0][0] < cfg.PALM_MIN_FILL:
            self.still = False
            return False, 9.9, 9.9
        n = len(self.buf)
        mx = sum(b[1] for b in self.buf) / n
        my = sum(b[2] for b in self.buf) / n
        msize = sum(b[3] for b in self.buf) / n
        if msize <= 0:
            self.still = False
            return False, 9.9, 9.9
        spread = max(dist((b[1], b[2]), (mx, my)) for b in self.buf) / msize
        half = n // 2
        old, new = list(self.buf)[:half], list(self.buf)[half:]
        o = (sum(b[1] for b in old) / len(old), sum(b[2] for b in old) / len(old))
        w = (sum(b[1] for b in new) / len(new), sum(b[2] for b in new) / len(new))
        drift = dist(o, w) / msize
        limit = cfg.PALM_STILL_STAY if self.still else cfg.PALM_STILL_START
        self.still = spread < limit and drift < cfg.PALM_DRIFT_MAX
        return self.still, spread, drift


class PalmToggle:
    """Hold a still palm to pause (HOLD_PAUSE) or resume (HOLD_RESUME).

    update(ok, now, paused) returns (progress 0..1, event)
      event = None | ("fired", held) | ("cancelled", held)
    After it fires, the palm must disappear for PALM_RELEASE_GAP before it
    can count again (otherwise holding on would pause and then resume)."""

    def __init__(self):
        self.start = None
        self.last_ok = None
        self.locked = False
        self.release_since = None

    def reset(self):
        self.start = None
        self.locked = False
        self.release_since = None

    def update(self, ok, now, paused):
        need = cfg.HOLD_RESUME if paused else cfg.HOLD_PAUSE
        if self.locked:
            if ok:
                self.release_since = None
            else:
                if self.release_since is None:
                    self.release_since = now
                if now - self.release_since >= cfg.PALM_RELEASE_GAP:
                    self.locked = False
                    self.release_since = None
            return 0.0, None
        if ok:
            self.last_ok = now
            if self.start is None:
                self.start = now
            held = now - self.start
            if held >= need:
                self.start = None
                self.locked = True
                self.release_since = None
                return 1.0, ("fired", held)
            return held / need, None
        if self.start is not None:
            if now - self.last_ok <= cfg.PALM_GRACE:   # short dropout: keep going
                return min((self.last_ok - self.start) / need, 1.0), None
            held = self.last_ok - self.start
            self.start = None
            return 0.0, ("cancelled", held)
        return 0.0, None


# ======================================================================
# Circle (DollarPy $P recognizer + geometry checks)
# ======================================================================
def path_length(pts):
    return sum(dist(pts[i - 1], pts[i]) for i in range(1, len(pts)))


def resample_path(pts, n):
    """n points spaced equally along the path."""
    total = path_length(pts)
    if total <= 0 or len(pts) < 2:
        return list(pts)
    step = total / (n - 1)
    out = [pts[0]]
    acc = 0.0
    prev = pts[0]
    i = 1
    pts = list(pts)
    while i < len(pts):
        d = dist(prev, pts[i])
        if d > 0 and acc + d >= step:
            t = (step - acc) / d
            q = (prev[0] + t * (pts[i][0] - prev[0]),
                 prev[1] + t * (pts[i][1] - prev[1]))
            out.append(q)
            pts.insert(i, q)
            prev = q
            acc = 0.0
        else:
            acc += d
            prev = pts[i]
        i += 1
    while len(out) < n:
        out.append(pts[-1])
    return out[:n]


def turning_stats(pts):
    """Signed and absolute total turning (degrees) along a resampled path."""
    net = 0.0
    total = 0.0
    for i in range(1, len(pts) - 1):
        a1 = math.atan2(pts[i][1] - pts[i - 1][1], pts[i][0] - pts[i - 1][0])
        a2 = math.atan2(pts[i + 1][1] - pts[i][1], pts[i + 1][0] - pts[i][0])
        d = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        net += d
        total += abs(d)
    return math.degrees(net), math.degrees(total)


def smooth_path(pts):
    """3-point moving average; the two end points stay where they are, so
    the gap between start and end is not changed."""
    if len(pts) < 3:
        return list(pts)
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        out.append(((pts[i - 1][0] + pts[i][0] + pts[i + 1][0]) / 3,
                    (pts[i - 1][1] + pts[i][1] + pts[i + 1][1]) / 3))
    out.append(pts[-1])
    return out


def trim_overshoot(pts):
    """If the finger kept going past the start point (very common), cut the
    path where it came closest to the start again."""
    n = len(pts)
    if n < 8:
        return list(pts)
    k = min(range(n // 2, n), key=lambda i: dist(pts[i], pts[0]))
    return list(pts[:k + 1])


def whiten(pts):
    """Turn an ellipse into a circle: centre the path, rotate it to its
    principal axes and stretch both axes to the same spread. A hand-drawn
    'circle' is usually a slightly tilted oval; this removes the tilt and
    the oval-ness, so the templates only need round circles. Squares,
    triangles and other real shapes stay clearly different."""
    n = len(pts)
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - cx) ** 2 for p in pts) / n
    syy = sum((p[1] - cy) ** 2 for p in pts) / n
    sxy = sum((p[0] - cx) * (p[1] - cy) for p in pts) / n
    mid = (sxx + syy) / 2
    disc = math.sqrt(max(((sxx - syy) / 2) ** 2 + sxy ** 2, 0.0))
    l1, l2 = mid + disc, mid - disc
    if l2 <= 1e-12:
        return [(p[0] - cx, p[1] - cy) for p in pts]
    th = 0.5 * math.atan2(2 * sxy, sxx - syy)
    c, s = math.cos(th), math.sin(th)
    a, b = math.sqrt(l1), math.sqrt(l2)
    return [(((p[0] - cx) * c + (p[1] - cy) * s) / a,
             (-(p[0] - cx) * s + (p[1] - cy) * c) / b) for p in pts]


def circle_match(templates, pts):
    """Whole matching pipeline for a resampled stroke:
    round it off, put its gap on +x, ask DollarPy. -> (name, score)"""
    return dollar_match(templates, rotate_gap_to_x(whiten(pts)))


def rotate_gap_to_x(pts):
    """Centre the path and turn it so the middle of the gap between its
    start and end points lies on the +x axis. A hand-drawn circle is never
    perfectly closed and the gap can be anywhere; this way the templates
    only need the gap in ONE place. (Same idea as the 'indicative angle'
    in the $1 recognizer.)"""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    mx = (pts[0][0] + pts[-1][0]) / 2 - cx
    my = (pts[0][1] + pts[-1][1]) / 2 - cy
    ang = math.atan2(my, mx)
    c, s = math.cos(-ang), math.sin(-ang)
    return [((x - cx) * c - (y - cy) * s, (x - cx) * s + (y - cy) * c)
            for x, y in pts]


def _ring(n=48, rx=1.0, ry=1.0, close=1.0, rot=0.0):
    """Circle / ellipse whose gap (if close < 1) is centred on +x."""
    gap = 2 * math.pi * (1 - close)
    pts = []
    for i in range(n):
        a = gap / 2 + 2 * math.pi * close * i / (n - 1)
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((x * math.cos(rot) - y * math.sin(rot),
                    x * math.sin(rot) + y * math.cos(rot)))
    return pts


def _poly(corners, n=48, rot=0.0):
    pts = resample_path(corners, n)
    return [(x * math.cos(rot) - y * math.sin(rot),
             x * math.sin(rot) + y * math.cos(rot)) for x, y in pts]


def builtin_templates():
    """(name, points). The circles are the positives, the rest are
    NEGATIVES. A template matcher always returns its best match, even for
    bad input, so we give it shapes that are NOT circles to lose against."""
    pi = math.pi
    t = []
    for c in (1.0, 0.95, 0.9, 0.85, 0.8):                  # slightly open circles
        t.append(("circle", _ring(close=c)))
    t.append(("line", _poly([(0, 0), (1, 0)])))
    t.append(("line", _poly([(0, 0), (0, 1)])))
    t.append(("line", _poly([(0, 0), (1, 1)])))
    t.append(("arc", _ring(close=0.5)))                     # half circle
    t.append(("arc", _ring(close=0.65)))
    sq = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    t.append(("square", _poly(sq)))
    t.append(("square", _poly(sq, rot=pi / 4)))
    rc = [(0, 0), (1.6, 0), (1.6, 1), (0, 1), (0, 0)]
    t.append(("rectangle", _poly(rc)))
    t.append(("rectangle", _poly(rc, rot=pi / 2)))
    tri = [(0, 1), (0.5, 0), (1, 1), (0, 1)]
    t.append(("triangle", _poly(tri)))
    t.append(("triangle", _poly(tri, rot=pi / 6)))
    t.append(("zigzag", _poly([(0, 0), (0.33, 1), (0.66, 0), (1, 1)])))
    t.append(("wave", [(i / 47, 0.5 * math.sin(2 * pi * i / 47 * 1.5))
                       for i in range(48)]))
    t.append(("figure8", [(math.sin(2 * pi * i / 47),
                           0.8 * math.sin(4 * pi * i / 47)) for i in range(48)]))
    t.append(("spiral", [((0.3 + 0.7 * i / 47) * math.cos(2 * pi * 1.8 * i / 47),
                          (0.3 + 0.7 * i / 47) * math.sin(2 * pi * 1.8 * i / 47))
                         for i in range(48)]))
    return t


def dollar_match(templates, pts):
    """Run DollarPy. Fresh Point/Template objects every call, because
    Recognizer.recognize() inserts points into the lists it is given
    (templates would grow with every call and get slower and slower)."""
    if not DOLLARPY_OK:
        return None, 0.0
    ts = [Template(name, [Point(x, y, 1) for x, y in tp])
          for name, tp in templates]
    rec = Recognizer(ts)
    name, score = rec.recognize([Point(x, y, 1) for x, y in pts])
    return name, float(score)


def normalise_for_template(pts):
    """Centre on the origin and scale to a box of size 1."""
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    size = max(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return [((x - cx) / size, (y - cy) / size) for x, y in pts]


class CircleDetector:
    """Follows the index fingertip while in the Point pose.

    A STROKE starts when the fingertip speeds up and ends when it pauses.
    Then the stroke is judged by (1) simple geometry (size, roundness,
    turning angle, closed loop) and (2) DollarPy: the best match must be
    "circle" and its score must reach CIRCLE_MIN_SCORE. Anything unsure is
    rejected: "never guess".

    update(now, tip, size) -> (event, info). Coordinates must be isotropic
    (same scale in x and y). event is None or one of
      ("fired", info) | ("rejected", reason, info) | ("recorded", points)
    """

    def __init__(self, user_templates=None):
        self.user_templates = list(user_templates or [])
        self.record_next = False
        self.last_fire = -99.0
        self.last_reject_log = -99.0
        self.last_info = {}
        self.reset()

    def reset(self):
        self.active = False
        self.stroke = []
        self.below_since = None
        self.start_time = 0.0
        self.sm = None
        self.hist = deque()
        self.need_still = False
        self.last_pose_time = None

    def templates(self):
        return builtin_templates() + [("circle", p) for p in self.user_templates]

    def trail(self):
        return [(s[1], s[2]) for s in self.stroke] if self.active else []

    # ---- speed of the smoothed fingertip, in hand sizes per second ----
    def _speed(self, now):
        h = self.hist
        if len(h) < 3:
            return 0.0
        ref = None
        for e in h:
            if e[0] >= now - cfg.CIRCLE_SPEED_WINDOW:
                ref = e
                break
        cur = h[-1]
        if ref is None:
            return 0.0
        dt = cur[0] - ref[0]
        if dt < 0.05:
            return 0.0
        size = (cur[3] + ref[3]) / 2
        if size <= 0:
            return 0.0
        return dist((cur[1], cur[2]), (ref[1], ref[2])) / size / dt

    def pose_off(self, now):
        """Called when the hand is not in the Point pose (or is gone)."""
        if (self.active and self.last_pose_time is not None
                and now - self.last_pose_time > cfg.CIRCLE_POSE_GRACE):
            stroke = self.stroke
            self.reset()
            if stroke and self._path_hands(stroke) >= 1.0:
                return ("rejected", "left the pointer pose", {}), self._info(0.0)
            return None, self._info(0.0)
        if not self.active and (self.last_pose_time is None
                                or now - self.last_pose_time > cfg.CIRCLE_POSE_GRACE):
            self.reset()
        return None, self._info(0.0)

    def _info(self, speed):
        return {"speed": speed, "active": self.active, **self.last_info}

    @staticmethod
    def _path_hands(stroke):
        size = sum(s[3] for s in stroke) / len(stroke)
        pts = [(s[1], s[2]) for s in stroke]
        return path_length(pts) / size if size > 0 else 0.0

    def update(self, now, tip, size):
        self.last_pose_time = now
        if self.sm is None:
            self.sm = tip
        else:
            a = cfg.CIRCLE_SMOOTH
            self.sm = (self.sm[0] + a * (tip[0] - self.sm[0]),
                       self.sm[1] + a * (tip[1] - self.sm[1]))
        self.hist.append((now, self.sm[0], self.sm[1], size))
        while self.hist and now - self.hist[0][0] > 0.6:
            self.hist.popleft()
        speed = self._speed(now)

        if not self.active:
            if self.need_still:
                if speed < cfg.CIRCLE_STOP_SPEED:
                    self.need_still = False
                return None, self._info(speed)
            if speed > cfg.CIRCLE_START_SPEED:
                self.active = True
                self.below_since = None
                self.stroke = [h for h in self.hist
                               if h[0] >= now - cfg.CIRCLE_PRE_ROLL]
                self.start_time = self.stroke[0][0]
            return None, self._info(speed)

        self.stroke.append(self.hist[-1])
        if speed < cfg.CIRCLE_STOP_SPEED:
            if self.below_since is None:
                self.below_since = now
            if now - self.below_since >= cfg.CIRCLE_END_PAUSE:
                return self._finish(now, self.below_since), self._info(speed)
        else:
            self.below_since = None
        if now - self.start_time > cfg.CIRCLE_MAX_TIME + 0.5:
            return self._finish(now, now), self._info(speed)
        return None, self._info(speed)

    # ---- judge a finished stroke ----
    def _finish(self, now, end_t):
        stroke = [s for s in self.stroke if s[0] <= end_t]
        self.active = False
        self.stroke = []
        self.below_since = None
        self.need_still = True
        if len(stroke) < 5:
            return None
        return self._judge(now, stroke)

    def _reject(self, now, reason, info, turn_abs):
        self.last_info = info
        if turn_abs < cfg.CIRCLE_LOG_MIN_TURN:
            return None                       # ordinary pointer move
        if now - self.last_reject_log < cfg.REJECT_LOG_GAP:
            return None
        self.last_reject_log = now
        return ("rejected", reason, info)

    def _judge(self, now, stroke):
        size = sum(s[3] for s in stroke) / len(stroke)
        if size <= 0:
            return None
        duration = stroke[-1][0] - stroke[0][0]
        raw = [(s[1] / size, s[2] / size) for s in stroke]
        path = path_length(raw)
        info = {"duration": duration, "path": path}
        if path < cfg.CIRCLE_IGNORE_BELOW_PATH:
            self.last_info = info
            return None                       # tiny wiggle: pointer jitter
        n = cfg.CIRCLE_RESAMPLE
        pts_u = smooth_path(resample_path(raw, n))      # whole stroke
        net_u, total_u = turning_stats(pts_u)
        pts = resample_path(trim_overshoot(pts_u), n)   # without the overshoot
        xs = [q[0] for q in pts]
        ys = [q[1] for q in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        diameter = max(w, h)
        aspect = (min(w, h) / diameter) if diameter > 0 else 0.0
        gap = dist(pts[0], pts[-1]) / diameter if diameter > 0 else 9.9
        net, total = turning_stats(pts)
        consistency = abs(net) / total if total > 0 else 0.0
        info.update({"diameter": diameter, "aspect": aspect, "gap": gap,
                     "turn": net, "turn_raw": net_u,
                     "consistency": consistency})

        if total_u < cfg.CIRCLE_LOG_MIN_TURN:
            self.last_info = info
            return None                       # a straight-ish move
        if duration < cfg.CIRCLE_MIN_TIME:
            return self._reject(now, "too fast", info, total_u)
        if duration > cfg.CIRCLE_MAX_TIME:
            return self._reject(now, "too slow", info, total_u)
        if diameter < cfg.CIRCLE_MIN_DIAMETER:
            return self._reject(now, "too small", info, total_u)
        if diameter > cfg.CIRCLE_MAX_DIAMETER:
            return self._reject(now, "too big (not a small circle)", info, total_u)
        if aspect < cfg.CIRCLE_MIN_ASPECT:
            return self._reject(now, "not round enough", info, total_u)
        if abs(net_u) > cfg.CIRCLE_MAX_TURN:
            return self._reject(
                now, f"more than one loop ({abs(net_u):.0f} deg)", info, total_u)
        if abs(net) < cfg.CIRCLE_MIN_TURN:
            return self._reject(
                now, f"not a full loop (turned {abs(net):.0f} deg)", info, total_u)
        if consistency < cfg.CIRCLE_MIN_CONSISTENCY:
            return self._reject(now, "wobbly path", info, total_u)
        if gap > cfg.CIRCLE_MAX_GAP:
            return self._reject(now, "loop not closed", info, total_u)

        if self.record_next:                  # geometry is fine: keep as template
            self.record_next = False
            tpl = normalise_for_template(pts)
            self.user_templates.append(tpl)
            self.last_info = info
            return ("recorded", tpl)

        if not DOLLARPY_OK:
            return self._reject(now, "DollarPy is not installed", info, total_u)
        name, score = circle_match(self.templates(), pts)
        info["match"] = name
        info["score"] = score
        if name != "circle":
            return self._reject(now, f"looks like '{name}', not a circle",
                                info, total_u)
        if score < cfg.CIRCLE_MIN_SCORE:
            return self._reject(
                now, f"low match score {score:.2f} (need {cfg.CIRCLE_MIN_SCORE})",
                info, total_u)
        if now - self.last_fire < cfg.CIRCLE_COOLDOWN:
            return self._reject(now, "cooldown", info, total_u)
        self.last_fire = now
        self.last_info = info
        return ("fired", info)


# ======================================================================
# The engine: all 8 gestures + context filter + pause
# ======================================================================
class FrameResult:
    """What the engine tells the interface after each frame."""

    def __init__(self):
        self.events = []
        self.hand_state = "tracked"      # tracked | lost | lost_long
        self.hand_present = False
        self.pose = "none"               # none | point | open | other
        self.label = "NONE"              # pose label for the screen
        self.pinch_ratio = 9.9
        self.index_reach = 0.0
        self.pinching = False
        self.pinch_progress = 0.0
        self.pinch_target = cfg.HOLD_NORMAL
        self.pointer = None              # (x, y) 0..1 on the screen, or None
        self.swipe_info = {"travel": 0.0, "need": cfg.SWIPE_DIST_HANDS}
        self.swipe_trail = []            # normalised image coordinates
        self.thumb_state = None
        self.thumb_info = {"out": 0.0, "vert": 0.0}
        self.thumb_progress = 0.0
        self.palm_ok = False
        self.palm_progress = 0.0
        self.palm_need = cfg.HOLD_PAUSE
        self.palm_spread = 9.9
        self.palm_drift = 9.9
        self.palm_up = 0.0
        self.circle_info = {}
        self.circle_trail = []           # normalised image coordinates
        self.paused = False


class GestureEngine:
    def __init__(self, aspect=16 / 9, allowed=None, user_templates=None):
        self.aspect = aspect
        self.allowed = set(allowed if allowed is not None
                           else cfg.DEFAULT_ALLOWED)
        self.risky = False
        self.paused = False
        self.status = HandStatus()
        self.pinch = PinchDetector()
        self.hold = HoldTimer()
        self.pointer = PointerSmoother()
        self.swipe = SwipeDetector()
        self.thumbs = ThumbDetector()
        self.hold_up, self.hold_down = HoldTimer(), HoldTimer()
        self.still = StillnessDetector()
        self.palm = PalmToggle()
        self.circle = CircleDetector(user_templates)
        self.last_status_sent = None
        self.hand_ever_seen = False
        self.last_swipe_time = -99.0
        self.was_pinching = False
        self.frozen_pos = None

    # ---- controls for the interface / tests ----
    def force_resume(self):
        self.paused = False
        self.palm.reset()

    def record_circle_template(self):
        """The next clean circle is saved as one of YOUR templates."""
        self.circle.record_next = True

    @property
    def user_templates(self):
        return self.circle.user_templates

    # ---- helpers ----
    def _block_reason(self, name):
        if self.paused:
            return "gestures paused"
        if name not in self.allowed:
            if name.startswith("thumbs"):
                return "no prompt is asking"
            return "not offered on this screen"
        return None

    def _fire(self, events, name, detail, message, confidence=None):
        reason = self._block_reason(name)
        if reason:
            events.append({"type": "blocked", "name": name,
                           "detail": f"{name}: {reason}"})
        else:
            events.append({"type": "fired", "name": name, "detail": detail,
                           "message": message, "confidence": confidence})

    # ---- main entry point: call once per video frame ----
    def update(self, points, now):
        r = FrameResult()
        ev = r.events
        present = points is not None
        r.hand_present = present
        state = self.status.update(present, now)
        r.hand_state = state
        self.hand_ever_seen = self.hand_ever_seen or present
        if state != self.last_status_sent and (self.hand_ever_seen
                                               or state != "tracked"):
            self.last_status_sent = state
            name = STATUS_NAMES[state]
            ev.append({"type": "status", "name": name, "detail": state,
                       "message": {"status": name}})

        pinching = False
        palm_ok = False

        if present:
            # Isotropic copy: x is scaled by width/height so that a circle
            # in the air is a circle in the numbers (and horizontal moves
            # are not measured 1.8x too small on a 16:9 frame).
            p = [(x * self.aspect, y) for x, y in points]
            size = hand_size(p)
            pose = classify_pose(p)
            ratio = pinch_ratio(p)
            reach = dist(p[INDEX_TIP], p[INDEX_MCP]) / size if size > 0 else 0.0
            pinching = self.pinch.update(ratio, pose, now, reach)
            r.pose, r.pinch_ratio, r.index_reach = pose, ratio, reach

            # ---- pointer (point or pinch) ----
            if pose == "point" or pinching:
                live = self.pointer.update(map_to_screen(*points[INDEX_TIP]), now)
                if pinching and not self.was_pinching:
                    self.frozen_pos = self.pointer.position_before(
                        now, cfg.PINCH_FREEZE_LOOKBACK)
                pos = self.frozen_pos if pinching else live
                if not self.paused and "point" in self.allowed:
                    r.pointer = pos
            else:
                self.pointer.reset()

            # ---- swipe (open hand only; never in the Point pose) ----
            if pose == "point" or pinching:
                self.swipe.reset()
            else:
                sw, r.swipe_info = self.swipe.update(
                    now, palm_center(p), size, pose == "open")
                if sw:
                    self.last_swipe_time = now
                    if sw[0] == "fired":
                        _, direction, travel = sw
                        conf = min(travel / cfg.SWIPE_DIST_HANDS, 1.0)
                        self._fire(ev, direction, f"travel {travel:.1f} hands",
                                   {"gesture": direction}, conf)
                    else:
                        _, reason, direction, travel = sw
                        if not self.paused:
                            ev.append({"type": "rejected", "name": direction,
                                       "detail": f"{direction}: {reason} "
                                                 f"(travel {travel:.1f} hands)"})
                if pose == "open":
                    r.swipe_trail = [(x / self.aspect, y)
                                     for x, y in self.swipe.trail()]

            # ---- thumbs up / down (fist with the thumb out) ----
            if pose == "other" and not pinching:
                r.thumb_state, r.thumb_info = self.thumbs.update(p)
            else:
                self.thumbs.reset()

            # ---- open palm: a STILL, upright, flat hand ----
            if pose == "open" and not pinching:
                still_now, r.palm_spread, r.palm_drift = self.still.update(
                    now, palm_center(p), size)
                r.palm_up = palm_upright_value(p)
                palm_ok = (still_now and r.palm_up >= cfg.PALM_UPRIGHT_MIN
                           and now - self.last_swipe_time
                           >= cfg.PALM_AFTER_SWIPE_LOCK)
            else:
                self.still.reset()

            # ---- circle (Point pose only) ----
            if pose == "point" and not pinching:
                c_ev, r.circle_info = self.circle.update(
                    now, p[INDEX_TIP], size)
            else:
                c_ev, r.circle_info = self.circle.pose_off(now)
            r.circle_trail = [(x / self.aspect, y) for x, y in self.circle.trail()]
            self._handle_circle(ev, c_ev)
        else:
            self.pinch.reset()
            self.pointer.reset()
            self.swipe.reset()
            self.thumbs.reset()
            self.still.reset()
            c_ev, r.circle_info = self.circle.pose_off(now)
            self._handle_circle(ev, c_ev)

        r.palm_ok = palm_ok
        self.was_pinching = pinching
        r.pinching = pinching

        # ---- pinch hold timer ----
        r.pinch_target = cfg.HOLD_RISKY if self.risky else cfg.HOLD_NORMAL
        r.pinch_progress, hev = self.hold.update(pinching, now, r.pinch_target)
        if hev:
            kind, held = hev
            if kind == "fired":
                self._fire(ev, "select",
                           f"held {held:.2f}s risky={self.risky}",
                           {"gesture": "select", "risky": self.risky})
            else:
                ev.append({"type": "cancelled", "name": "select",
                           "detail": f"released after {held:.2f}s "
                                     f"(needed {r.pinch_target:.1f}s)"})

        # ---- open palm hold: pause (0.7 s) / resume (1.0 s) ----
        r.palm_need = cfg.HOLD_RESUME if self.paused else cfg.HOLD_PAUSE
        r.palm_progress, pev = self.palm.update(palm_ok, now, self.paused)
        if pev:
            kind, held = pev
            if kind == "fired":
                self.paused = not self.paused
                msg = "gestures_paused" if self.paused else "gestures_resumed"
                ev.append({"type": "fired", "name": "open_palm",
                           "detail": f"{'pause' if self.paused else 'resume'}: "
                                     f"palm held {held:.2f}s",
                           "message": {"status": msg}, "confidence": None})
            elif held >= cfg.PALM_CANCEL_LOG_MIN:
                ev.append({"type": "cancelled", "name": "open_palm",
                           "detail": f"released after {held:.2f}s "
                                     f"(needed {r.palm_need:.1f}s)"})

        # ---- thumb hold timers (0.5 s, fire once) ----
        for name, wanted, timer in (("thumbs_up", "up", self.hold_up),
                                    ("thumbs_down", "down", self.hold_down)):
            prog, tev = timer.update(r.thumb_state == wanted, now,
                                     cfg.HOLD_THUMB)
            r.thumb_progress = max(r.thumb_progress, prog)
            if not tev:
                continue
            kind, held = tev
            if kind == "fired":
                self._fire(ev, name, f"held {held:.2f}s", {"gesture": name})
            elif held >= cfg.THUMB_CANCEL_LOG_MIN:
                ev.append({"type": "cancelled", "name": name,
                           "detail": f"released after {held:.2f}s "
                                     f"(needed {cfg.HOLD_THUMB:.1f}s)"})

        r.paused = self.paused
        if pinching:
            r.label = "PINCH"
        elif r.thumb_state:
            r.label = "THUMBS_" + r.thumb_state.upper()
        else:
            r.label = r.pose.upper()
        return r

    def _handle_circle(self, ev, c_ev):
        if not c_ev:
            return
        kind = c_ev[0]
        if kind == "fired":
            info = c_ev[1]
            self._fire(ev, "circle",
                       f"score {info['score']:.2f}, turn {abs(info['turn']):.0f} deg, "
                       f"diameter {info['diameter']:.1f} hands",
                       {"gesture": "circle"}, info["score"])
        elif kind == "rejected":
            if not self.paused:
                info = c_ev[2]
                conf = info.get("score")
                ev.append({"type": "rejected", "name": "circle",
                           "detail": f"circle: {c_ev[1]}", "confidence": conf})
        elif kind == "recorded":
            ev.append({"type": "template", "name": "circle",
                       "detail": "new circle template recorded",
                       "points": c_ev[1]})
