"""Quadrant gaze checks with synthetic eyes, plus the real Face Mesh on a photo. No camera needed."""
import json
import tempfile
from pathlib import Path

import numpy as np

import quadrant_gaze as Q

n = 0


def check(ok, name):
    global n
    assert ok, name
    n += 1
    print("  [PASS]", name)


def face(sx=.25, sy=.25, blink=False, skew=0.0, shift=0.0, width=40):
    pts = np.zeros((478, 2))
    for k, (a, b, top, bottom, iris) in enumerate(Q.EYES):
        x0, y, lid = 260 + k * 80 + shift, 200, 1 if blink else 6
        u, v = .4 + .2 * sx + (skew if k else 0), -.04 + .08 * sy
        pts[a], pts[b] = (x0, y), (x0 + width, y)
        pts[top], pts[bottom], pts[iris] = (x0 + width / 2, y - lid), (x0 + width / 2, y + lid), (x0 + width * u, y + width * v)
    return pts


class Scene:
    def __init__(self, folder):
        self.t, self.now, self.pts = Q.QuadrantGaze(lambda: lambda frame: self.pts, folder), 0.0, face()

    def run(self, seconds, **look):
        self.pts, out = None if look.pop("nobody", False) else face(**look), []
        for _ in range(round(seconds * 20)):
            self.now += .05
            out += self.t.step(None, self.now)
        return out

    def cmd(self, cmd, **more):
        self.t.control({"quad_cmd": cmd, **more}, self.now)

    def calibrate(self):
        out = []
        for i, (x, y) in enumerate(Q.TARGETS):
            self.cmd("calibrate", point=i)
            out += self.run(2.4, sx=x, sy=y)
        return out


def at(q):
    return dict(zip(("sx", "sy"), Q.TARGETS[q]))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        s = Scene(tmp)
        check(s.calibrate()[-1]["quad_fit"]["ok"], "4-point calibration")
        for q in range(4):
            s.cmd("start")
            s.run(3, **at(q))
            share = s.t.seconds[q] / sum(s.t.seconds)
            check(share == 1 and abs(s.t.seconds[q] - 3) < .2, f"{Q.NAMES[q]} alone: {s.t.seconds[q]:.2f} s of 3 s")
            s.cmd("reset")
            s.calibrate()
        s.cmd("start")
        plan = [(0, 2), (1, 4), (3, 1), (2, 3), (0, 1)]
        for q, seconds in plan:
            s.run(seconds, **at(q))
        got, want = s.t.seconds, [3, 4, 3, 1]
        check([x["quadrant"] for x in s.t.segments] == [Q.NAMES[q] for q, _ in plan], "transitions recorded in order")
        check(all(abs(g - w) < .35 for g, w in zip(got, want)), f"durations {[round(g, 2) for g in got]} for {want}")
        for name, look in [("blink", {"blink": True}), ("eyes disagree", {"skew": .2}), ("no face", {"nobody": True}),
                           ("small eyes", {"width": 15}), ("moved head", {"shift": 60}), ("screen centre", {"sx": .5, "sy": .5})]:
            before = list(s.t.seconds)
            s.run(1.5, **look)
            check(s.t.seconds == before, f"{name} adds no time")
        before = sum(s.t.seconds)
        s.run(.1, **at(1))
        check(sum(s.t.seconds) == before, "a 2-frame flicker is not counted")
        s.cmd("stop")
        result = s.run(.1)[0]["quad_result"]
        folder = Path(result["folder"])
        saved = json.loads((folder / "attention.json").read_text())
        check(all(p.name in ("attention.json", "heatmap.png") or p.name.startswith("hotspots-") for p in folder.iterdir()),
              "only gaze data and heatmap images saved")
        check(list(saved["seconds"].values()) == result["seconds"], "saved durations match")
        img = Q.cv2.imread(str(folder / "heatmap.png"))
        px = [img[(i // 2) * 360 + 30, (i % 2) * 640 + 30].astype(int) for i in range(4)]
        check(px[1][2] > px[1][0] and px[3][0] > px[3][2], "most-viewed quadrant is red, least is blue")
        s.cmd("start")
        s.run(.4, **at(0))
        s.cmd("stop")
        check(s.run(.1)[0]["quad_result"]["folder"] is None and len(list(Path(tmp).iterdir())) == 1, "under 10 samples: nothing saved")
        s.cmd("reset")
        s.cmd("start")
        check(not s.run(1) and sum(s.t.seconds) == 0, "Reset clears calibration and time")
        for i in range(4):
            s.cmd("calibrate", point=i)
            out = s.run(2.4, sx=.5, sy=.5)
        check(not out[-1]["quad_fit"]["ok"], "calibration refused when the eyes do not move")

    import cv2
    import matplotlib
    photo = cv2.imread(str(Path(matplotlib.get_data_path()) / "sample_data" / "grace_hopper.jpg"))
    check(Q.features(Q.face_mesh()(photo))[2] is None, "real Face Mesh gives a usable sample on a photo")
    print(f"{n} checks passed")
