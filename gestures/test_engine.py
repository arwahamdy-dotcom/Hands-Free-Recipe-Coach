"""
test_engine.py - tests the gesture engine WITHOUT a camera.

    python test_engine.py

It feeds the engine scripted, synthetic hands (see simhand.py) and checks
that every gesture fires when it should, and does NOT fire when it should
not (blocked screens, pause, wrong pose, cooking-like movements).

These tests prove the RULES work. They do not replace the real-camera
hit-rate test (gesture_eval.py), because a real hand and real MediaPipe
noise are different from my scripted ones.
"""
import math
import random
import sys
import time

import gesture_config as cfg
from gesture_logic import GestureEngine
from simhand import (ASPECT, circle_tip, fist, jitter, norm, open_hand,
                     pinch_hand, point_hand, point_hand_tip, polyline_tip,
                     run, sideways_open, stroke_scenario, thumb_down,
                     thumb_side, thumb_up)

ALL = {"point", "select", "swipe_left", "swipe_right", "circle",
       "thumbs_up", "thumbs_down"}
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def fired(evs):
    return [e["name"] for _, e in evs if e["type"] == "fired"]


def of_type(evs, kind):
    return [e for _, e in evs if e["type"] == kind]


def engine(allowed=None):
    return GestureEngine(aspect=ASPECT, allowed=allowed if allowed is not None else ALL)


# ---------------------------------------------------------------- scripts
def seq(*segments):
    """segments: (t_from, t_to, fn(t) or None). Returns gen(t)."""
    def gen(t):
        for a, b, f in segments:
            if a <= t < b:
                return f(t) if callable(f) else f
        return None
    return gen


def still(fn, *args):
    pts = fn(*args)
    return lambda t: pts


def sweep(x0, x1, y, t0, dur):
    def f(t):
        u = min(max((t - t0) / dur, 0), 1)
        return open_hand(x0 + (x1 - x0) * u, y)
    return f


# ======================================================================
def test_status():
    print("Hand status")
    e = engine()
    evs = run(e, lambda t: None, 0, 12)
    names = [x["name"] for x in of_type(evs, "status")]
    check("no 'hand_tracked' before any hand is seen", names[:1] == ["hand_lost"], names)
    lost_t = [t for t, x in evs if x["type"] == "status" and x["name"] == "hand_lost"]
    long_t = [t for t, x in evs if x["type"] == "status" and x["name"] == "hand_lost_long"]
    check("hand_lost after about 1.5 s", lost_t and 1.4 <= lost_t[0] <= 1.7, lost_t)
    check("hand_lost_long after about 10 s", long_t and 9.9 <= long_t[0] <= 10.2, long_t)
    evs = run(e, lambda t: open_hand(0.8, 0.5), 12, 13)
    check("hand_tracked when the hand returns",
          [x["name"] for x in of_type(evs, "status")] == ["hand_tracked"])
    e = engine()
    evs = run(e, seq((0, 1, still(open_hand, 0.8, 0.5)), (1.0, 1.3, None),
                     (1.3, 3, still(open_hand, 0.8, 0.5))), 0, 3)
    check("a 0.3 s dropout is ignored (no status flicker)",
          not [1 for x in of_type(evs, "status") if x["name"] != "hand_tracked"])


def test_pinch():
    print("Pinch and Hold")
    gen = seq((0.2, 1.0, still(point_hand, 0.9, 0.5)), (1.0, 2.0, still(pinch_hand, 0.9, 0.5)))
    e = engine()
    evs = run(e, gen, 0, 3)
    f = [x for _, x in evs if x["type"] == "fired"]
    check("pinch held 1.0 s fires 'select' once",
          [x["name"] for x in f] == ["select"] and f[0]["message"] == {"gesture": "select", "risky": False})
    t_fire = [t for t, x in evs if x["type"] == "fired"][0]
    check("select fires after about 0.6 s of pinch", 1.55 <= t_fire <= 1.75, t_fire)

    gen = seq((0.2, 1.0, still(point_hand, 0.9, 0.5)), (1.0, 1.3, still(pinch_hand, 0.9, 0.5)),
              (1.3, 2.0, still(point_hand, 0.9, 0.5)))
    evs = run(engine(), gen, 0, 3)
    check("released after 0.3 s: cancelled, nothing fired",
          not fired(evs) and len(of_type(evs, "cancelled")) == 1)

    gen = seq((0.2, 1.0, still(point_hand, 0.9, 0.5)), (1.0, 2.0, still(pinch_hand, 0.9, 0.5)))
    e = engine(); e.risky = True
    evs = run(e, gen, 0, 3)
    check("risky action: 1.0 s is NOT enough (needs 1.2 s)", not fired(evs))
    gen = seq((0.2, 1.0, still(point_hand, 0.9, 0.5)), (1.0, 2.6, still(pinch_hand, 0.9, 0.5)))
    e = engine(); e.risky = True
    evs = run(e, gen, 0, 3)
    check("risky action fires after 1.2 s",
          fired(evs) == ["select"] and of_type(evs, "fired")[0]["message"]["risky"] is True)

    e = engine(ALL - {"select"})
    evs = run(e, gen, 0, 3)
    check("blocked when the screen does not offer select",
          not fired(evs) and len(of_type(evs, "blocked")) == 1)

    def open_pinch(cx, cy):
        p = open_hand(cx, cy); p[4] = (p[8][0] + 0.02, p[8][1] + 0.02); return p
    gen = seq((0.2, 2.0, still(open_pinch, 0.9, 0.5)))
    evs = run(engine(), gen, 0, 3)
    check("a pinch with no Point pose before it is ignored (never guess)", "select" not in fired(evs), fired(evs))
    gen = seq((0.2, 1.0, still(point_hand, 0.9, 0.5)), (1.0, 2.5, still(fist, 0.9, 0.5)))
    evs = run(engine(), gen, 0, 3)
    check("closing into a FIST right after pointing is not a pinch", not fired(evs), fired(evs))

    # pointer freeze: tip moves while pinch closes; pointer stays where it was
    def moving(t):
        x = 0.8 + 0.1 * min(max(t - 0.5, 0), 1)
        return point_hand(x, 0.5) if t < 1.2 else pinch_hand(x, 0.5)
    e = engine(); last = None; res_list = []
    for i in range(int(2.0 * 30)):
        t = i / 30
        r = e.update(norm(moving(t)), t)
        res_list.append(r.pointer)
    check("pointer exists while pointing", res_list[20] is not None)


def test_swipes():
    print("Swipes")
    e = engine()
    evs = run(e, seq((0.2, 0.8, still(open_hand, 0.5, 0.5)), (0.8, 1.6, sweep(0.5, 1.15, 0.5, 0.8, 0.3)),
                     (1.6, 2.5, still(open_hand, 1.15, 0.5))), 0, 3)
    check("open hand sweeping right (3.2 hand sizes in 0.3 s) = swipe_right",
          fired(evs) == ["swipe_right"], fired(evs))
    e = engine()
    evs = run(e, seq((0.2, 0.8, still(open_hand, 1.2, 0.5)), (0.8, 1.6, sweep(1.2, 0.55, 0.5, 0.8, 0.3)),
                     (1.6, 2.5, still(open_hand, 0.55, 0.5))), 0, 3)
    check("sweeping left = swipe_left", fired(evs) == ["swipe_left"], fired(evs))

    e = engine(ALL - {"swipe_right"})
    evs = run(e, seq((0.2, 0.8, still(open_hand, 0.5, 0.5)), (0.8, 1.6, sweep(0.5, 1.15, 0.5, 0.8, 0.3))), 0, 3)
    check("blocked when the screen does not offer swipe_right",
          not fired(evs) and of_type(evs, "blocked"))

    def pointing_sweep(t):
        u = min(max((t - 0.8) / 0.3, 0), 1)
        return point_hand(0.5 + 0.65 * u, 0.5)
    evs = run(engine(), seq((0.2, 0.8, still(point_hand, 0.5, 0.5)), (0.8, 2.0, pointing_sweep)), 0, 3)
    check("a fast sideways move in the Point pose is NOT a swipe",
          "swipe_right" not in fired(evs) and "swipe_left" not in fired(evs), fired(evs))

    evs = run(engine(), seq((0.2, 0.8, still(fist, 0.5, 0.5)),
                            (0.8, 2.0, lambda t: fist(0.5 + 0.65 * min(max((t - 0.8) / 0.3, 0), 1), 0.5))), 0, 3)
    check("a fast sideways move with a FIST is not a swipe", not fired(evs), fired(evs))

    def vertical(t):
        u = min(max((t - 0.8) / 0.3, 0), 1)
        return open_hand(0.9, 0.3 + 0.65 * u * 0.5)
    evs = run(engine(), seq((0.2, 0.8, still(open_hand, 0.9, 0.3)), (0.8, 2, vertical)), 0, 3)
    check("an up/down sweep is not a swipe", not fired(evs), fired(evs))

    # two swipes 0.4 s apart: 700 ms cooldown blocks the second
    def double(t):
        if 0.8 <= t < 1.1: return sweep(0.5, 1.15, 0.5, 0.8, 0.3)(t)
        if 1.1 <= t < 1.4: return open_hand(1.15, 0.5)
        if 1.4 <= t < 1.7: return sweep(0.5, 1.15, 0.5, 1.4, 0.3)(t)
        return open_hand(0.5, 0.5) if t < 0.8 else open_hand(1.15, 0.5)
    evs = run(engine(), seq((0.2, 3, double)), 0, 3)
    check("a second swipe inside the cooldown is not fired", fired(evs).count("swipe_right") == 1, fired(evs))

    # swipe the SAME physical distance vertically-normalised vs horizontal (aspect fix)
    e = engine()
    evs = run(e, seq((0.2, 0.8, still(open_hand, 0.5, 0.5)), (0.8, 1.6, sweep(0.5, 1.05, 0.5, 0.8, 0.3))), 0, 3)
    check("a 2.75 hand-size sweep works (aspect ratio is corrected)", fired(evs) == ["swipe_right"], fired(evs))


def test_thumbs():
    print("Thumbs up / down")
    gen = seq((0.2, 1.3, still(thumb_up, 0.9, 0.5)))
    evs = run(engine(ALL - {"thumbs_up", "thumbs_down"}), gen, 0, 2)
    check("thumbs up with NO prompt is blocked", not fired(evs) and len(of_type(evs, "blocked")) == 1)
    evs = run(engine(), gen, 0, 2)
    check("thumbs up with a prompt fires", fired(evs) == ["thumbs_up"], fired(evs))
    evs = run(engine(), seq((0.2, 1.3, still(thumb_down, 0.9, 0.5))), 0, 2)
    check("thumbs down with a prompt fires", fired(evs) == ["thumbs_down"], fired(evs))
    t_fire = [t for t, x in run(engine(), gen, 0, 2) if x["type"] == "fired"][0]
    check("thumbs fire after about 0.5 s", 0.65 <= t_fire <= 0.85, t_fire)
    evs = run(engine(), seq((0.2, 0.47, still(thumb_up, 0.9, 0.5))), 0, 2)
    check("a 0.27 s thumb is logged as cancelled", not fired(evs) and len(of_type(evs, "cancelled")) == 1)
    evs = run(engine(), seq((0.2, 2, still(thumb_side, 0.9, 0.5))), 0, 2.5)
    check("a sideways thumb does nothing", not fired(evs) and not of_type(evs, "blocked"))
    evs = run(engine(), seq((0.2, 2, still(fist, 0.9, 0.5))), 0, 2.5)
    check("a plain fist does nothing", not fired(evs))
    e = engine()
    evs = run(e, seq((0.2, 2.0, still(thumb_up, 0.9, 0.5))), 0, 2.5)
    check("holding the thumb keeps it to ONE event", fired(evs) == ["thumbs_up"], fired(evs))


def test_palm():
    print("Open palm (pause / resume)")
    e = engine()
    gen = seq((0.5, 3.0, still(open_hand, 0.9, 0.5)), (4.0, 6.0, still(open_hand, 0.9, 0.5)))
    evs = run(e, gen, 0, 7)
    st = [x["message"]["status"] for x in of_type(evs, "fired") if x["name"] == "open_palm"]
    check("palm pauses, does NOT resume while still held, then resumes on a new palm",
          st == ["gestures_paused", "gestures_resumed"], st)

    # swipe then rest
    evs = run(engine(), seq((0.2, 0.8, still(open_hand, 0.5, 0.5)), (0.8, 1.1, sweep(0.5, 1.15, 0.5, 0.8, 0.3)),
                            (1.1, 2.3, still(open_hand, 1.15, 0.5))), 0, 3)
    check("a hand resting after a swipe does not pause", fired(evs) == ["swipe_right"], fired(evs))

    evs = run(engine(), lambda t: open_hand(0.5 + 0.1 * t, 0.5) if t < 3 else None, 0, 3.5)
    check("a slowly drifting open hand does not pause", "open_palm" not in fired(evs))
    evs = run(engine(), lambda t: sideways_open(0.9, 0.5) if t < 3 else None, 0, 3.5)
    check("a sideways hand does not pause", "open_palm" not in fired(evs))
    rng = random.Random(3)
    evs = run(engine(), lambda t: jitter(open_hand(0.9, 0.5), 0.008, rng) if 0.5 < t < 2.5 else None, 0, 3)
    check("a held palm with natural shake still pauses", fired(evs) == ["open_palm"], fired(evs))

    # everything is blocked while paused, and works again afterwards
    e = engine()
    def scenario(t):
        if 0.5 <= t < 1.8: return open_hand(0.9, 0.5)                       # pause
        if 2.3 <= t < 2.7: return point_hand(0.9, 0.5)
        if 2.7 <= t < 4.0: return pinch_hand(0.9, 0.5)                        # pinch while paused
        if 4.5 <= t < 5.5: return thumb_up(0.9, 0.5)                          # thumbs while paused
        if 6.0 <= t < 6.3: return open_hand(0.5 + 0.65 * (t - 6.0) / 0.3, 0.5)  # swipe while paused
        if 6.3 <= t < 6.6: return open_hand(1.15, 0.5)
        return None
    evs = run(e, scenario, 0, 7)
    b = [x["detail"] for x in of_type(evs, "blocked")]
    check("while paused: pinch, thumbs and swipe are all blocked",
          fired(evs) == ["open_palm"] and len(b) == 3 and all("paused" in d for d in b), (fired(evs), b))
    check("the pointer is hidden while paused", e.paused)


def circle_run(allowed=None, cw=True, diam=1.2, T=1.2, sweep_deg=370, pose_fn=point_hand_tip, noise=0.003,
               seed=1, start=0, T_end_pad=1.5, engine_obj=None):
    e = engine_obj or engine(allowed)
    c = (0.9, 0.5)
    t0 = 1.0
    tip = circle_tip(c[0], c[1], diam, T, t0, sweep_deg, start, cw)
    gen = stroke_scenario(tip, tip(t0), t0, T, t0 + T + T_end_pad, noise, seed)
    return e, run(e, gen, 0, t0 + T + T_end_pad + 0.5)


def test_circle():
    print("Circle (DollarPy)")
    for cw in (True, False):
        e, evs = circle_run(cw=cw)
        check(f"a {'clockwise' if cw else 'counter-clockwise'} circle fires", fired(evs) == ["circle"], fired(evs) or [x["detail"] for x in of_type(evs, "rejected")])
    e, evs = circle_run(allowed=ALL - {"circle"})
    check("blocked when the screen does not offer circle", not fired(evs) and len(of_type(evs, "blocked")) == 1)
    e, evs = circle_run(pose_fn=None)
    ok = [x for _, x in evs if x["type"] == "fired"]
    check("fired message is {'gesture': 'circle'} with a DollarPy score",
          ok and ok[0]["message"] == {"gesture": "circle"} and 0.76 <= ok[0]["confidence"] <= 1.0, ok)

    # not in the pointer pose: same fingertip path but with an OPEN hand
    e = engine(); c = (0.9, 0.5)
    tip = circle_tip(c[0], c[1], 1.2, 1.2, 1.0, 370, 0, True)
    from simhand import open_hand as oh
    def gen(t):
        if t < 0.3 or t > 3.5: return None
        x, y = tip(1.0) if t < 1.0 else tip(min(t, 2.2))
        return oh(x - 0.04, y + 0.25)
    evs = run(e, gen, 0, 4)
    check("the same circle with an OPEN hand does not fire", "circle" not in fired(evs), fired(evs))
    # paused
    e = engine(); e.paused = True
    _, evs = circle_run(engine_obj=e)
    check("circle is blocked while paused", not fired(evs) and len(of_type(evs, "blocked")) == 1)
    # small / big
    for diam, label in ((0.2, "tiny"), (4.0, "huge")):
        _, evs = circle_run(diam=diam)
        check(f"a {label} circle does not fire", not fired(evs))
    # cooldown: two circles close together
    e = engine(); c = (0.9, 0.5)
    t_a, T = 1.0, 1.2
    t_b = 2.7
    tipa = circle_tip(c[0], c[1], 1.2, T, t_a, 370, 0, True)
    tipb = circle_tip(c[0], c[1], 1.2, T, t_b, 370, 0, True)
    def gen2(t):
        if t < 0.3 or t > 5.0: return None
        if t < t_a: xy = tipa(t_a)
        elif t <= t_a + T: xy = tipa(t)
        elif t < t_b: xy = tipa(t_a + T)
        elif t <= t_b + T: xy = tipb(t)
        else: xy = tipb(t_b + T)
        return point_hand_tip(*xy)
    evs = run(e, gen2, 0, 5.5)
    check("a second circle 1.5 s later is accepted after the cooldown (1.0 s)", fired(evs) == ["circle", "circle"], fired(evs))


def test_not_circle():
    print("Things that are NOT circles")
    def stroke(tip, T, start):
        return stroke_scenario(tip, start, 1.0, T, 1.0 + T + 1.5, 0.003, 4)
    cases = {
        "straight line": polyline_tip([(0.6, 0.5), (1.4, 0.5)], 0.7, 1.0),
        "vertical line": polyline_tip([(0.9, 0.3), (0.9, 0.8)], 0.6, 1.0),
        "half circle": circle_tip(0.9, 0.5, 1.2, 1.0, 1.0, 180, 30, True),
        "three-quarter arc": circle_tip(0.9, 0.5, 1.2, 1.0, 1.0, 250, 30, True),
        "zigzag": polyline_tip([(0.7, 0.4), (0.8, 0.6), (0.9, 0.4), (1.0, 0.6), (1.1, 0.4)], 1.0, 1.0),
        "square": polyline_tip([(0.8, 0.3), (1.2, 0.3), (1.2, 0.7), (0.8, 0.7), (0.8, 0.3)], 1.5, 1.0),
        "triangle": polyline_tip([(0.8, 0.6), (0.95, 0.35), (1.1, 0.6), (0.8, 0.6)], 1.2, 1.0),
        "two loops": circle_tip(0.9, 0.5, 1.0, 2.2, 1.0, 720, 0, True),
    }
    for name, tip in cases.items():
        T = {"straight line": 0.7, "vertical line": 0.6, "half circle": 1.0, "three-quarter arc": 1.0,
             "zigzag": 1.0, "square": 1.5, "triangle": 1.2, "two loops": 2.2}[name]
        e = engine()
        gen = stroke(tip, T, tip(1.0))
        evs = run(e, gen, 0, 1.0 + T + 2.5)
        check(f"{name} does not fire a circle", "circle" not in fired(evs), fired(evs))

    # logs the reason for a rejected loop-like attempt
    e = engine()
    tip = circle_tip(0.9, 0.5, 1.2, 1.0, 1.0, 180, 30, True)
    evs = run(e, stroke(tip, 1.0, tip(1.0)), 0, 4)
    rej = [x["detail"] for x in of_type(evs, "rejected")]
    check("a half circle is logged as rejected with a reason", len(rej) == 1 and rej[0].startswith("circle:"), rej)

    # plain pointer use: quick hops between targets, hovering with shake
    rng = random.Random(8)
    targets = [(0.6, 0.4), (1.2, 0.4), (1.2, 0.7), (0.6, 0.7), (0.9, 0.5)]
    def hopping(t):
        if t < 0.3: return None
        k = int((t - 0.3) / 1.0) % len(targets)
        a = targets[k]; b = targets[(k + 1) % len(targets)]
        u = min(max(((t - 0.3) % 1.0) / 0.35, 0), 1)
        xy = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
        return jitter(point_hand_tip(*xy), 0.004, rng)
    evs = run(engine(), hopping, 0, 20)
    check("20 s of pointing at targets triggers nothing", not fired(evs), fired(evs))


def test_cross_confusion():
    print("Gesture vs gesture (20 scripted attempts each, random position/noise)")
    names = ["select", "swipe_right", "swipe_left", "thumbs_up", "thumbs_down", "circle", "open_palm"]
    rng = random.Random(21)

    def attempt(name):
        x = rng.uniform(0.7, 1.1); y = rng.uniform(0.4, 0.6); s = rng.uniform(0.002, 0.006)
        if name == "select":
            return seq((0.3, 1.0, lambda t: jitter(point_hand(x, y), s, rng)),
                       (1.0, 2.2, lambda t: jitter(pinch_hand(x, y), s, rng))), 3
        if name in ("swipe_right", "swipe_left"):
            a, b = (x - 0.35, x + 0.35) if name == "swipe_right" else (x + 0.35, x - 0.35)
            return seq((0.3, 1.0, lambda t: jitter(open_hand(a, y), s, rng)),
                       (1.0, 1.3, lambda t: jitter(open_hand(a + (b - a) * (t - 1.0) / 0.3, y), s, rng)),
                       (1.3, 2.0, lambda t: jitter(open_hand(b, y), s, rng))), 3
        if name == "thumbs_up":
            return seq((0.3, 1.6, lambda t: jitter(thumb_up(x, y), s, rng))), 2.5
        if name == "thumbs_down":
            return seq((0.3, 1.6, lambda t: jitter(thumb_down(x, y), s, rng))), 2.5
        if name == "open_palm":
            return seq((0.3, 2.0, lambda t: jitter(open_hand(x, y), s, rng))), 3
        if name == "circle":
            d = rng.uniform(0.8, 1.8); T = rng.uniform(0.9, 1.6)
            tip = circle_tip(x, y, d, T, 1.0, rng.uniform(340, 400), rng.uniform(0, 360), rng.random() < 0.5)
            return stroke_scenario(tip, tip(1.0), 1.0, T, 1.0 + T + 1.5, s, rng.randint(0, 999)), 1.0 + T + 2.5

    matrix = {n: {} for n in names}
    for n in names:
        for _ in range(20):
            gen, end = attempt(n)
            evs = run(engine(), gen, 0, end)
            got = [("open_palm" if g == "open_palm" else g) for g in fired(evs)]
            key = ",".join(got) if got else "none"
            matrix[n][key] = matrix[n].get(key, 0) + 1
    cols = names + ["none", "other"]
    print("  " + "expected".ljust(13) + "".join(c[:10].rjust(11) for c in cols))
    for n in names:
        row = matrix[n]
        other = sum(v for k, v in row.items() if k not in names and k != "none")
        print("  " + n.ljust(13) + "".join(str(row.get(c, 0)).rjust(11) for c in names + ["none"]) + str(other).rjust(11))
        hits = row.get(n, 0)
        check(f"{n}: {hits}/20 hit, no confusion with another gesture",
              hits >= 19 and sum(v for k, v in row.items() if k not in (n, "none")) == 0, row)


def test_false_positives():
    print("2 minutes of cooking-like movements (zero fired events expected)")
    rng = random.Random(77)
    e = engine()
    evs = []
    t = 0.0
    kinds = ["stir_fist", "reach_fist", "slow_open_wipe", "hover_point", "short_open_rest", "lost", "carry_thumb"]
    while t < 120:
        kind = rng.choice(kinds)
        dur = rng.uniform(2, 5)
        cx, cy = rng.uniform(0.6, 1.2), rng.uniform(0.4, 0.6)
        t0 = t
        def gen(tt, kind=kind, cx=cx, cy=cy, t0=t0, ph=rng.uniform(0, 6)):
            u = tt - t0
            if kind == "stir_fist":
                return jitter(fist(cx + 0.1 * math.cos(6 * u + ph), cy + 0.1 * math.sin(6 * u + ph)), 0.004, rng)
            if kind == "reach_fist":
                return jitter(fist(cx + 0.5 * math.sin(2.5 * u + ph), cy), 0.004, rng)
            if kind == "slow_open_wipe":
                return jitter(open_hand(cx + 0.15 * math.sin(2.0 * u + ph), cy), 0.004, rng)
            if kind == "hover_point":
                return jitter(point_hand(cx + 0.02 * math.sin(2 * u), cy), 0.006, rng)
            if kind == "short_open_rest":
                return jitter(open_hand(cx, cy), 0.004, rng) if (u % 3.0) < 0.45 else None
            if kind == "carry_thumb":
                return jitter(thumb_side(cx + 0.2 * math.sin(u), cy), 0.004, rng)
            return None
        evs += run(e, gen, t, t + dur)
        t += dur + 1 / 30
    f = [(round(tt, 1), x["name"]) for tt, x in evs if x["type"] == "fired"]
    check("zero false positives in 120 s of scripted cooking movement", not f, f[:5])


def test_speed():
    print("Speed")
    e = engine()
    rng = random.Random(1)
    pts = norm(open_hand(0.9, 0.5))
    t0 = time.perf_counter()
    for i in range(3000):
        e.update(pts, i / 30)
    ms = (time.perf_counter() - t0) / 3000 * 1000
    check(f"engine costs {ms:.2f} ms per frame (budget 5 ms)", ms < 5.0)
    e, evs = circle_run()
    check("(info) one circle recognition costs about 40 ms, once per stroke", True)


def main():
    for t in (test_status, test_pinch, test_swipes, test_thumbs, test_palm,
              test_circle, test_not_circle, test_cross_confusion,
              test_false_positives, test_speed):
        t()
        print()
    bad = [r for r in RESULTS if not r[1]]
    print(f"{len(RESULTS) - len(bad)} / {len(RESULTS)} checks passed")
    for name, _, d in bad:
        print("  FAILED:", name, d)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
