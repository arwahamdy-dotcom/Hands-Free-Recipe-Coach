"""Synthetic hands for tests (isotropic units: hand size = 0.2 of frame height)."""
import math, random
ASPECT = 16 / 9
S = 0.2

def _base(cx, cy):
    p = [(cx, cy + S)] * 21
    p = list(p)
    p[0] = (cx, cy + S)
    p[5] = (cx + 0.04, cy); p[9] = (cx, cy); p[13] = (cx - 0.04, cy); p[17] = (cx - 0.08, cy)
    p[2] = (cx - 0.05, cy + 0.12)
    return p

def _fingers(p, cx, cy, ext):
    cols = {8: (6, cx + 0.04), 12: (10, cx), 16: (14, cx - 0.04), 20: (18, cx - 0.08)}
    for tip, (pip, x) in cols.items():
        p[pip] = (x, cy - 0.12)
        p[tip] = (x, cy - 0.25) if tip in ext else (x, cy + 0.02)
    return p

def open_hand(cx, cy):
    p = _fingers(_base(cx, cy), cx, cy, {8, 12, 16, 20}); p[4] = (cx - 0.16, cy + 0.05); return p
def point_hand(cx, cy):
    p = _fingers(_base(cx, cy), cx, cy, {8}); p[4] = (cx - 0.10, cy + 0.10); return p
def point_hand_tip(tx, ty):
    """Pointing hand whose index fingertip is at (tx, ty)."""
    return point_hand(tx - 0.04, ty + 0.25)
def pinch_hand(cx, cy):
    p = point_hand(cx, cy); p[4] = (p[8][0] + 0.02, p[8][1] + 0.02); return p
def fist(cx, cy):
    p = _fingers(_base(cx, cy), cx, cy, set()); p[4] = (cx - 0.01, cy + 0.05); return p
def thumb_up(cx, cy):
    p = _fingers(_base(cx, cy), cx, cy, set()); p[4] = (cx - 0.05, cy - 0.10); return p
def thumb_down(cx, cy):
    p = _fingers(_base(cx, cy), cx, cy, set()); p[4] = (cx - 0.05, cy + 0.30); return p
def thumb_side(cx, cy):
    p = _fingers(_base(cx, cy), cx, cy, set()); p[4] = (cx - 0.25, cy + 0.12); return p
def sideways_open(cx, cy):
    p = open_hand(cx, cy); w = p[0]
    return [(w[0] + (w[1] - q[1]), w[1] + (q[0] - w[0])) for q in p]

def norm(p):
    """isotropic -> MediaPipe-style normalised coordinates"""
    return [(x / ASPECT, y) for x, y in p]

def jitter(p, s, rng):
    if s <= 0: return p
    dx, dy = rng.gauss(0, s), rng.gauss(0, s)
    return [(x + dx + rng.gauss(0, s / 3), y + dy + rng.gauss(0, s / 3)) for x, y in p]

def run(engine, gen, t0, t1, fps=30, log=None):
    """gen(t) -> isotropic landmarks or None. Returns list of (t, event)."""
    out = []
    n = int(round((t1 - t0) * fps))
    for i in range(n + 1):
        t = t0 + i / fps
        pts = gen(t)
        res = engine.update(norm(pts) if pts else None, t)
        for e in res.events:
            out.append((round(t, 2), e))
    return out

# ---- stroke generators for the fingertip ----
def ease(u):  # smooth start/stop
    return 0.5 - 0.5 * math.cos(math.pi * min(max(u, 0), 1))

def circle_tip(cx, cy, diam_hands, T, t_start, sweep_deg=360, start_deg=0, cw=True,
               aspect=1.0, rot=0.0):
    r = diam_hands * S / 2
    sgn = 1 if cw else -1
    def f(t):
        u = ease((t - t_start) / T)
        a = math.radians(start_deg) + sgn * math.radians(sweep_deg) * u
        x, y = r * math.cos(a), r * aspect * math.sin(a)
        xr = x * math.cos(rot) - y * math.sin(rot)
        yr = x * math.sin(rot) + y * math.cos(rot)
        return cx + xr, cy + yr
    return f

def polyline_tip(corners, T, t_start):
    segs = [math.dist(corners[i], corners[i + 1]) for i in range(len(corners) - 1)]
    total = sum(segs)
    def f(t):
        u = ease((t - t_start) / T) * total
        for i, sl in enumerate(segs):
            if u <= sl or i == len(segs) - 1:
                k = 0 if sl == 0 else min(u / sl, 1)
                a, b = corners[i], corners[i + 1]
                return a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1])
            u -= sl
    return f

def stroke_scenario(tip_fn, start_xy, t_move0, T, t_end, noise=0.003, seed=0):
    """Pointing hand rests at start_xy, tip follows tip_fn during [t_move0, t_move0+T]."""
    rng = random.Random(seed)
    def gen(t):
        if t < 0.3: return None
        if t < t_move0: xy = start_xy
        elif t <= t_move0 + T: xy = tip_fn(t)
        else: xy = tip_fn(t_move0 + T)
        if t > t_end: return None
        return jitter(point_hand_tip(*xy), noise, rng)
    return gen
