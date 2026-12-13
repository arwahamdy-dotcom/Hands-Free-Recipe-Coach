"""
test_eval.py - checks the scoring logic of gesture_eval.py with a SIMULATED user
(no camera):   python test_eval.py
"""
import os, sys, tempfile, shutil
import gesture_eval as ev
from gesture_logic import GestureEngine
from simhand import *

results = []
def check(name, ok, d=""):
    results.append(bool(ok)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" ({d})" if d and not ok else ""))

def user(gesture, tg):
    """What a perfect user's hand looks like tg seconds after GO (None = hand down)."""
    if tg is None: return None
    x, y = 0.9, 0.5
    if gesture == "point": return point_hand(x, y) if tg > 0.2 else None
    if gesture == "select": return point_hand(x, y) if tg < 0.8 else pinch_hand(x, y)
    if gesture in ("swipe_right", "swipe_left"):
        a, b = (0.6, 1.25) if gesture == "swipe_right" else (1.25, 0.6)
        if tg < 0.6: return open_hand(a, y)
        if tg < 0.9: return open_hand(a + (b - a) * (tg - 0.6) / 0.3, y)
        return open_hand(b, y)
    if gesture == "open_palm": return open_hand(x, y) if tg > 0.2 else None
    if gesture == "thumbs_up": return thumb_up(x, y) if tg > 0.2 else None
    if gesture == "thumbs_down": return thumb_down(x, y) if tg > 0.2 else None
    if gesture == "circle":
        tip = circle_tip(x, y, 1.2, 1.2, 0.8, 370, 40, True)
        xy = tip(min(max(tg, 0.8), 2.0))
        return point_hand_tip(*xy) if tg > 0.2 else None

def simulate(runner, engine, behaviour, max_s=2000):
    t, dt = 0.0, 1 / 30
    while not runner.finished and t < max_s:
        tg = (t - runner.go_start) if runner.phase == "go" else None
        g = runner.gesture
        what = behaviour(g, runner.n)             # which gesture the user ACTUALLY does
        pts = user(what, tg) if what else None
        res = engine.update(norm(pts) if pts else None, t)
        runner.step(t, res, space=(runner.phase == "intro"))
        t += dt
    return t

def main():
    tmp = tempfile.mkdtemp()
    old = os.getcwd(); os.chdir(tmp)
    rows = []
    engine = GestureEngine(aspect=ASPECT, allowed={"point", "select", "swipe_left", "swipe_right",
                                                   "circle", "thumbs_up", "thumbs_down"})
    runner = ev.EvalRunner(engine, ev.TEST_GESTURES, 3, "normal", "right", rows.append)
    elapsed = simulate(runner, engine, lambda g, n: g)
    att = [r for r in rows if r["outcome"] in ("hit", "miss", "confused")]
    check("a perfect user scores 24 / 24 (8 gestures x 3 attempts)",
          len(att) == 24 and all(r["outcome"] == "hit" for r in att),
          [(r["gesture"], r["attempt"], r["outcome"], r["detected"], r["note"]) for r in att if r["outcome"] != "hit"])
    check("no stray events with a perfect user", not [r for r in rows if r["outcome"] == "stray"],
          [(r["gesture"], r["detected"], r["note"]) for r in rows if r["outcome"] == "stray"])
    pal = [r for r in rows if r["gesture"] == "open_palm"]
    check("open palm alternates pause / resume and ends un-paused", len(pal) == 3 and not engine.paused)

    # imperfect user: swipe_left attempt 2 is really a swipe_right; thumbs_up attempt 3 never happens
    rows2 = []
    engine2 = GestureEngine(aspect=ASPECT, allowed={"point", "select", "swipe_left", "swipe_right",
                                                    "circle", "thumbs_up", "thumbs_down"})
    r2 = ev.EvalRunner(engine2, ["swipe_left", "thumbs_up"], 3, "dim", "left", rows2.append)
    def behave(g, n):
        if g == "swipe_left" and n == 2: return "swipe_right"
        if g == "thumbs_up" and n == 3: return None
        return g
    simulate(r2, engine2, behave)
    out = {(r["gesture"], r["attempt"]): (r["outcome"], r["detected"]) for r in rows2 if r["outcome"] != "stray"}
    check("a wrong gesture is scored 'confused' with what was detected",
          out[("swipe_left", 2)] == ("confused", "swipe_right"), out)
    check("doing nothing is scored 'miss'", out[("thumbs_up", 3)] == ("miss", "none"), out)
    check("the other attempts are hits", out[("swipe_left", 1)][0] == "hit" and out[("thumbs_up", 1)][0] == "hit", out)

    # summary tables
    text = ev.summarize(rows2, [{"condition": "normal", "hand": "right", "gesture": "swipe_left",
                                 "at_s": "30", "detail": "x"}],
                        [{"condition": "normal", "hand": "right", "seconds": "120", "near": "4"}])
    check("summary has a hit-rate table with percentages", "| Swipe Left | 3 | 2 | 67% |" in text, text[:400])
    check("summary has a confusion matrix", "Confusion matrix" in text and "| Swipe Left |" in text)
    check("summary reports false positives", "**1** false positives in 120 s" in text, text[-300:])

    # false-positive runner
    fps = []
    e3 = GestureEngine(aspect=ASPECT, allowed={"select", "swipe_right", "swipe_left", "circle", "point"})
    fr = ev.FalsePositiveRunner(e3, 5.0, "normal", "right", fps.append)
    t = 0.0
    while not fr.finished:
        pts = fist(0.9, 0.5) if t < 2 else (open_hand(0.6 + 0.65 * min((t - 2) / 0.3, 1), 0.5) if t < 3 else None)
        fr.step(t, e3.update(norm(pts) if pts else None, t)); t += 1 / 30
    check("the false-positive runner counts a fired gesture (a real swipe here)",
          fr.count == 1 and fps and fps[0]["gesture"] == "swipe_right", (fr.count, fps))
    os.chdir(old); shutil.rmtree(tmp, ignore_errors=True)
    print(f"{sum(results)} / {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)

if __name__ == "__main__":
    main()
