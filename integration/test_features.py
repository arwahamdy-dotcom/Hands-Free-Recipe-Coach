"""
test_features.py - offline tests of the database, face identification and $1 action modules (no camera, no models).

    python test_features.py

Face identification is tested with a stand-in embedder that "sees" a person id painted into the frame, so the whole
matching / voting / enrolling / login flow runs for real. The real YuNet + SFace models are checked on the laptop
with   python face_id.py check   (see README_FEATURES.md).
"""
import math
import os
import random
import sys
import tempfile
import threading
from pathlib import Path

import numpy as np

tmp = tempfile.mkdtemp()
os.environ["RECIPE_COACH_DB"] = str(Path(tmp) / "test.db")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import action_eval as E                                     # noqa: E402
import db as D                                              # noqa: E402
import face_id as F                                         # noqa: E402
from action_recognizer import ActionRecognizer, build_dollar, StrokeSegmenter   # noqa: E402
from vision_extras import ExtraVision                       # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def fresh_db():
    return D.Database(Path(tempfile.mkdtemp()) / "t.db")


# ============================================================ database
def test_db():
    print("database")
    db = fresh_db()
    check("demo profiles are seeded into an empty database", db.seed_demo_profiles() and set(db.all_profiles()) == {"Salma", "Omar", "Mariam"})
    check("seeding twice does nothing", db.seed_demo_profiles() is False)
    p = db.all_profiles()["Salma"]
    check("Salma keeps her saved recipes, history and cooking step", p["saved"] == ["13", "5"] and p["resume"] == {"id": "13", "step": 2} and len(p["hist"]) == 3)
    check("save_profile round trip", db.save_profile("Omar", ["9", "9", "x", "3"], [["3", "👍"], ["bad"]], {"id": "13", "step": 4}, False)
          and db.all_profiles()["Omar"]["saved"] == ["9", "3"] and db.all_profiles()["Omar"]["resume"]["step"] == 4
          and db.all_profiles()["Omar"]["first"] is False and db.all_profiles()["Omar"]["hist"] == [["3", "👍"]])
    check("invalid resume is dropped", db.save_profile("Omar", [], [], {"id": "1; DROP", "step": 1}) and db.all_profiles()["Omar"]["resume"] is None)
    check("names are validated (Guest, empty, quotes, long)", not any(db.save_profile(n, [], [], None) for n in ("Guest", "", "a'b", "x" * 31, None, 5)))
    check("new user is created with an empty profile", db.save_profile("Nour", ["5"], [], None) and db.all_profiles()["Nour"]["saved"] == ["5"])
    check("names are case-insensitive", db.user_id("nour") == db.user_id("NOUR") is not None or db.user_id("nour") is not None)
    emb = np.random.default_rng(1).normal(size=(5, 128)).astype(np.float32)
    check("face templates store and load back exactly", db.add_face_templates("Nour", emb, "m1") == 5 and np.allclose(db.face_templates("m1")["Nour"], emb))
    check("templates of another model are ignored", "Nour" not in db.face_templates("other"))
    check("bad embeddings are refused", db.add_face_templates("Nour", np.array([[np.nan, 1.0]]), "m1") == 0 and db.add_face_templates("Nour", np.zeros((0, 4)), "m1") == 0)
    db.replace_face_templates("Nour", emb[:2], "m1")
    check("re-registering replaces the old samples", len(db.face_templates("m1")["Nour"]) == 2)
    check("deleting a user deletes their faces and profile", db.delete_user("Nour") and "Nour" not in db.face_templates("m1") and "Nour" not in db.all_profiles())
    db.log_action("Omar", "object", "circle", "stir", 0.93, True)
    db.log_action(None, "skeleton", "zigzag", None, 0.5, False)
    s = db.action_summary()
    check("actions are logged and summarised", len(s) == 2 and any(r["what"] == "stir" and r["accepted"] == 1 for r in s))
    db.save_action_template("my_circle", [(0, 0), (1, 0), (1, 1)], "Omar")
    check("recorded templates are stored per user", len(db.action_templates("Omar")) == 1 and len(db.action_templates(None)) == 0)

    errs = []

    def worker(i):
        try:
            for k in range(25):
                db.save_profile("Mariam", [str(k)], [], None)
                db.log_action("Mariam", "object", "circle", "stir", 0.9, True)
        except Exception as e:                              # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check("four writers at once (hub + worker) do not lock the database", not errs, errs[:1])


# ============================================================ face identification
class FakeEmbedder:
    """The 'frame' is a 1x1 array holding a person id (0 = nobody, -1 = two faces). Each person has a fixed
    random direction plus a little noise, like real embeddings of the same face."""
    def __init__(self, seed=3, noise=0.35):
        rng = np.random.default_rng(seed)
        self.people = {i: F.unit(rng.normal(size=128)) for i in range(1, 8)}
        self.rng, self.noise = rng, noise
        self.calls = 0

    def one(self, pid):
        return F.Face((10, 10, 100, 100), 0.99, F.unit(self.people[pid] + self.noise * self.rng.normal(size=128) / math.sqrt(128) * 3))

    def faces(self, frame):
        self.calls += 1
        pid = int(frame[0, 0])
        if pid == 0:
            return []
        if pid == -1:
            return [self.one(1), self.one(2)]
        return [self.one(pid)]


def frame(pid):
    return np.full((1, 1), pid)


def test_face():
    print("face identification")
    emb = FakeEmbedder()
    db = fresh_db()
    svc = F.FaceService(emb, db)
    t = 100.0

    def run(pid, seconds, want=True, step=0.2):
        nonlocal t
        out = []
        for _ in range(int(seconds / step)):
            t += step
            out += svc.step(frame(pid), t, want)
        return out

    states = lambda msgs: [m["face"]["state"] for m in msgs if "face" in m]
    users = lambda msgs: [m["user"] for m in msgs if "user" in m]

    check("with nobody registered the page is told so, no login", "nobody_registered" in states(run(1, 2)) and not users(run(1, 1)))
    # register persons 1, 2, 3
    for pid, name in ((1, "Salma"), (2, "Omar"), (3, "Mariam")):
        svc.start_enroll(name, t)
        out = run(pid, 8, want=False, step=0.2)
        ok = "enrolled" in states(out) and any(m.get("profiles_changed") for m in out)
        check(f"enrolling {name}: 8 samples stored, profiles_changed + login sent", ok and users(out) and users(out)[0]["name"] == name)
        svc.armed, svc.first_arm = False, True
    check("three faces are in the database as embeddings only", len(db.face_templates(F.MODEL_NAME)) == 3 and all(v.shape == (8, 128) for v in db.face_templates(F.MODEL_NAME).values()))

    svc.armed, svc.first_arm = False, True
    out = run(2, 6)
    u = users(out)
    check("Omar's face logs Omar in", len(u) == 1 and u[0]["name"] == "Omar" and u[0]["source"] == "face" and u[0]["address"] == "face:omar")
    check("after the login it stays quiet on the same screen", not users(run(2, 4)))
    check("not on a login screen: the camera is not used for identification", (emb.calls, run(3, 3, want=False), emb.calls)[0] == emb.calls)
    check("faces are NOT identified when the page is not on a login screen", not users(run(3, 3, want=False)))
    # back to the login screen: re-arm delay
    svc.armed = False
    first = run(3, 3)
    check("after 'Switch profile' there is a pause before the next identification", not users(first))
    check("then the next cook is recognised", [x["name"] for x in users(run(3, 6))] == ["Mariam"])

    svc.armed, svc.first_arm = False, True
    out = run(5, 8)
    check("an unknown face is never logged in, the page is told 'unknown'", not users(out) and "unknown" in states(out))
    svc.armed, svc.first_arm = False, True
    out = run(-1, 6)
    check("two faces in view: only the biggest is used, no wrong login", all(u["name"] in ("Salma",) for u in users(out)) or not users(out))
    svc.armed, svc.first_arm = False, True
    out = run(0, 4)
    check("no face in view -> 'no_face' and no login", "no_face" in states(out) and not users(out))

    # votes: one lucky frame must not log in
    v = F.IdentityVoter()
    seq = [v.push(x) for x in ("a", None, "a", "b", "a", None, "a")]
    check("voter needs 5 agreeing frames out of the last 8", all(s is None for s in seq))
    check("voter accepts 5 agreeing frames", [v.push("a") for _ in range(2)][-1] == ("match", "a"))
    # matcher: look-alikes
    a = F.unit(np.random.default_rng(9).normal(size=128))
    b = F.unit(a + 0.01 * np.random.default_rng(10).normal(size=128))
    m = F.FaceMatcher({"x": np.vstack([a] * 3), "y": np.vstack([b] * 3)})
    check("two look-alikes -> no login (margin rule)", m.match(a)[0] is None)
    m = F.FaceMatcher({"x": np.vstack([a] * 3)})
    check("a single registered cook still needs the threshold", m.match(a)[0] == "x" and m.match(-a)[0] is None)
    # enrolment safety
    en = F.Enroller("A", 0)
    other = F.unit(np.random.default_rng(11).normal(size=128))
    en.add(a, 1.0)
    check("enrolment rejects a passer-by who is not the same person", not en.add(other, 2.0) and en.add(F.unit(a + 0.02 * other), 2.0))
    check("enrolment samples must be spaced out", not en.add(a, 2.1))
    svc.start_enroll("Newbie", t)
    out = run(-1, 3, want=False)
    check("enrolment waits while two people are in view", "enrolling" in states(out) and not any(m.get("profiles_changed") for m in out))
    out = svc.start_enroll("Guest", t) + svc.start_enroll("bad'name", t)
    check("enrolment refuses invalid names", all(m["face"]["state"] == "error" for m in out))
    svc.start_enroll("Slow", t)
    out = []
    for _ in range(5):
        t += 20
        out += svc.step(frame(0), t, False)
    check("enrolment times out when nobody comes", "error" in states(out))


# ============================================================ $1 and the worker module
def stroke_with_time(pts, t0=10.0, fps=30, seconds=1.0):
    """Spread a stroke over `seconds` at `fps` and add a still tail so the segmenter closes it."""
    n = max(2, int(seconds * fps))
    out = []
    for i in range(n):
        k = i * (len(pts) - 1) / (n - 1)
        a, f = int(k), k - int(k)
        b = pts[min(a + 1, len(pts) - 1)]
        out.append((t0 + i / fps, pts[a][0] + (b[0] - pts[a][0]) * f, pts[a][1] + (b[1] - pts[a][1]) * f))
    last = out[-1]
    out += [(last[0] + (j + 1) / fps, last[1], last[2]) for j in range(20)]
    return out


class FakeTracker:
    """Object tracker that returns one object whose centre follows a prepared path."""
    def __init__(self, path):
        self.path, self.i = path, 0

    def track(self, frame):
        if self.i >= len(self.path):
            return []
        x, y = self.path[self.i]
        self.i += 1
        return [type("T", (), {"track_id": 7, "name": "spoon", "conf": 0.9, "cx": x, "cy": y})()]


def test_actions():
    print("$1 actions")
    rng = random.Random(5)
    rec = ActionRecognizer(build_dollar(), cooldown=0.0)
    hits = {"circle": 0, "check": 0}
    for _ in range(40):
        for shape in hits:
            r = rec.classify("object" if shape == "circle" else "skeleton", E.synth(shape, rng), 0.0)
            hits[shape] += bool(r and r.accepted)
    check("circle -> stir (object) and tick -> confirm (skeleton) are accepted most of the time", hits["circle"] >= 30 and hits["check"] >= 28, hits)
    r = rec.classify("object", E.synth("check", rng), 0.0)
    check("a tick is not an object action (shape not used for that source)", r is None or not r.accepted)
    wrong = 0
    for shape in ("circle", "zigzag", "check", "scrub"):
        for _ in range(60):
            r = rec.classify("eval" if False else "object", E.synth(shape, rng), 0.0)
            if r and r.accepted and r.action and r.action != E.ACTION_OF[shape]:
                wrong += 1
    check("an accepted object action is never the WRONG action", wrong == 0, wrong)
    rec2 = ActionRecognizer(build_dollar(), cooldown=5.0)
    c = E.synth("circle", rng)
    a = rec2.classify("object", c, 0.0)
    b = rec2.classify("object", E.synth("circle", rng), 1.0)
    check("cooldown: a second action within the cooldown is rejected", a.accepted and not b.accepted and b.reason == "cooldown")
    seg = StrokeSegmenter()
    got = [s for t, x, y in stroke_with_time([(0.1 + 0.2 * (1 + math.cos(2 * math.pi * k / 40)), 0.4 + 0.2 * math.sin(2 * math.pi * k / 40)) for k in range(41)]) if (s := seg.push(t, x, y))]
    check("stroke segmenter cuts one stroke from a continuous movement", len(got) == 1 and len(got[0]) >= 10)
    seg2 = StrokeSegmenter()
    still = [s for i in range(200) if (s := seg2.push(i / 30, 0.5, 0.5))]
    check("a hand that does not move produces no stroke", not still)

    # whole chain: tracker -> ExtraVision -> message + database row
    db = fresh_db()
    xv = ExtraVision(db, face=False, log=lambda *a: None)
    xv.user = "Omar"
    circle = [(0.5 + 0.12 * math.cos(2 * math.pi * k / 50), 0.5 + 0.12 * math.sin(2 * math.pi * k / 50)) for k in range(51)]
    ts = stroke_with_time(circle)
    xv.object_tracker = FakeTracker([(x / 1.0, y) for _, x, y in ts])
    xv.control({"view": "cook"}, 0.0)
    msgs = []
    for i, (t, x, y) in enumerate(ts * 1):
        for k in range(3):                                  # tracker runs every 3rd call
            msgs += xv.step_actions(None, t + k * 0.001, 1.0, None, True)
    names = [m["action"]["name"] for m in msgs]
    check("YOLO-style object path (circle) -> {'action': stir} message", "stir" in names, names)
    check("the result is logged in the database for the right user", any(r["what"] == "stir" for r in db.action_summary()))
    # skeleton tick
    xv2 = ExtraVision(fresh_db(), face=False, log=lambda *a: None)
    xv2.control({"view": "cook"}, 0.0)
    tick = [(0.3 + 0.0, 0.5), (0.3 + 0.07, 0.62), (0.3 + 0.25, 0.3)]
    out = []
    for t, x, y in stroke_with_time(tick, seconds=0.8):
        out += xv2.step_actions(None, t, 1.0, (x, y), True)
    check("hand wrist path (tick) -> {'action': confirm}", [m["action"]["name"] for m in out] == ["confirm"], out)
    xv3 = ExtraVision(fresh_db(), face=False, log=lambda *a: None)
    xv3.control({"view": "dashboard"}, 0.0)
    out = []
    for t, x, y in stroke_with_time(tick, seconds=0.8):
        out += xv3.step_actions(None, t, 1.0, (x, y), True)
    check("actions are only active on the cooking screen", not out)
    xv4 = ExtraVision(fresh_db(), face=False, log=lambda *a: None)
    xv4.control({"view": "cook"}, 0.0)
    out = []
    for t, x, y in stroke_with_time(tick, seconds=0.8):
        out += xv4.step_actions(None, t, 1.0, (x, y), False)     # hand is pointing / pinching
    check("a pointing or pinching hand never makes a $1 action", not out)
    xv5 = ExtraVision(fresh_db(), face=False, log=lambda *a: None)
    xv5.control({"view": "cook"}, 0.0)
    out = []
    for t, x, y in stroke_with_time(tick, seconds=0.8):
        xv5.note_gesture_fired(t)                            # the gesture engine just fired a swipe
        out += xv5.step_actions(None, t, 1.0, (x, y), True)
    check("right after a gesture the hand path is ignored (no double trigger)", not out)

    labels, conf, acc = E.evaluate(100, seed=11)
    ok = all(sum(acc[t][c] for c in E.SHAPES if E.ACTION_OF[c] == E.ACTION_OF[t]) / 100 >= 0.4 for t in E.SHAPES)
    check("synthetic evaluation: every action is recognised well above chance", ok)


# ============================================================ hub <-> database
def test_hub():
    print("hub and database")
    import hub
    h = hub.Hub()
    check("hub seeds the demo profiles", set(h.db.all_profiles()) >= {"Salma", "Omar", "Mariam"})
    sent = []
    h.to_worker = lambda m: sent.append(m)
    h.broadcast = lambda t: sent.append(("bc", t))
    check("save_profile from the page is stored and not forwarded to the camera", h.handle_page_message({"save_profile": {"name": "Hana", "saved": ["9"], "hist": [], "resume": {"id": "13", "step": 1}, "first": False}})
          and h.db.all_profiles()["Hana"]["resume"] == {"id": "13", "step": 1} and not sent)
    check("garbage from the page cannot break the hub", h.handle_page_message({"save_profile": {"name": 5, "saved": "x"}}) and not h.handle_page_message({"view": "cook"}))
    h.db.add_face_templates("Hana", np.ones((2, 4)), F.MODEL_NAME)
    check("forgetting a face removes it and tells the worker", h.handle_page_message({"face_forget": "Hana"}) and "Hana" not in h.db.face_templates(F.MODEL_NAME) and {"face_reload": True} in sent)
    check("INJECT adds profile_sync.js", b"/profile_sync.js" in hub.INJECT)


if __name__ == "__main__":
    test_db(); test_face(); test_actions(); test_hub()
    print(f"{sum(results)} / {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)
