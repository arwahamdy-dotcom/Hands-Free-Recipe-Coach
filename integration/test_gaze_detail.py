"""Uncertainty, filtering, fixations, hotspot position, per-page storage and the reliability gate."""
import json
import tempfile
from pathlib import Path

import numpy as np

import gaze_detail as D
import test_quadrant as T

n = 0


def check(ok, name):
    global n
    assert ok, name
    n += 1
    print("  [PASS]", name)


def feed(f, points, start=0.0, step=0.05):
    return [r for i, (x, y) in enumerate(points) if (r := f.add(x, y, start + i * step))]


if __name__ == "__main__":
    out = feed(D.Fixations(), [(.2, .3)] * 40)
    check(out[0]["x"] == .2 and abs(sum(o["seconds"] for o in out) - 1.85) < .01, "steady gaze is one fixation with its real duration")
    noisy = [(.2 + dx, .3 + dy) for dx, dy in np.random.default_rng(1).normal(0, .015, (60, 2))]
    noisy[20] = noisy[40] = (.9, .9)
    out = feed(D.Fixations(), noisy)
    check(out and all(abs(o["x"] - .2) < .03 and abs(o["y"] - .3) < .03 for o in out), "noise and single outliers are filtered")
    check(not feed(D.Fixations(), [(i / 40, i / 40) for i in range(40)]), "a sweep across the screen is not a fixation")
    out = feed(D.Fixations(), [(.2, .2)] * 20 + [(.8, .8)] * 20)
    check(len({o["id"] for o in out}) == 2, "a jump starts a new fixation")

    img = D.hotspots([{"x": .15, "y": .2, "seconds": 3}], .05).astype(int)
    red = lambda x, y: img[int(y * 720), int(x * 1280), 2] - img[int(y * 720), int(x * 1280), 0]
    check(red(.15, .2) > 100 and red(.4, .4) <= 0, "hotspot sits on one spot inside Q1, not the whole quadrant")

    with tempfile.TemporaryDirectory() as tmp:
        s = T.Scene(tmp)
        fit = s.calibrate()[-1]["quad_fit"]
        check(fit["ok"] and fit["spread"] < .05, "clean calibration is reported reliable")
        s.cmd("start")
        s.cmd("page", page="dashboard")
        a = [m["quad_fix"] for m in s.run(2, sx=.12, sy=.15) if "quad_fix" in m]
        s.cmd("page", page="details")
        b = [m["quad_fix"] for m in s.run(2, sx=.8, sy=.8) if "quad_fix" in m]
        check({f["page"] for f in a} == {"dashboard"} and {f["page"] for f in b} == {"details"}, "fixations keep their page")
        check(abs(a[-1]["x"] - .12) < .02 and abs(a[-1]["y"] - .15) < .02, "real X/Y, not a quadrant number")
        check(all(abs(f["x"] - .8) < .02 for f in b), "nothing from the previous page leaks into the next")
        before = list(s.t.seconds)
        check(before[0] > 1.5 and before[3] > 1.5, "quadrant timing still works")
        s.cmd("stop")
        folder = Path(s.run(.1)[0]["quad_result"]["folder"])
        saved = json.loads((folder / "attention.json").read_text())
        check([p["page"] for p in saved["pages"]] == ["dashboard", "details"] and (folder / "hotspots-2.png").exists()
              and (folder / "heatmap.png").exists(), "quadrant heatmap kept; one hotspot image per page added")

        s.t.spread = .3                                   # a noisy calibration
        s.cmd("start")
        out = s.run(2, sx=.12, sy=.15)
        check(not any("quad_fix" in m for m in out) and s.t.seconds[0] > 1.5, "unreliable coordinates: quadrants only")
        s.cmd("stop")
        folder = Path(s.run(.1)[0]["quad_result"]["folder"])
        check(not list(folder.glob("hotspots-*")), "no misleading hotspot image is written")
    rng = np.random.default_rng(2)
    spread = lambda sd: D.uncertainty([t + rng.normal(0, sd, (30, 2)) for t in T.Q.TARGETS], T.Q.TARGETS)[0]
    check(spread(.02) < D.MAX_UNCERTAINTY < spread(.2), "uncertainty grows with jitter and trips the limit")
    print(f"{n} checks passed")
