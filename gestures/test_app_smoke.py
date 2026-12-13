"""
test_app_smoke.py - runs the REAL gesture_app.py loop against a fake camera,
to check that the window code, keys, log file and JSON output all work.
No webcam or MediaPipe needed:   python test_app_smoke.py
"""
import contextlib, csv, importlib, io, os, socket, sys, tempfile

from fake_camera import FakeWorld
from simhand import *

def seqf(*segs):
    def g(t):
        for a, b, f in segs:
            if a <= t < b: return f(t) if callable(f) else f
        return None
    return g

def main():
    results = []
    def check(name, ok, d=""):
        results.append(bool(ok)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" ({d})" if d and not ok else ""))

    here = os.getcwd()
    tmp = tempfile.mkdtemp()
    sys.path.insert(0, here)
    world = FakeWorld(); world.install()
    os.chdir(tmp)
    import gesture_app
    importlib.reload(gesture_app)

    open_still = open_hand(0.9, 0.5); pt = point_hand(0.9, 0.5); pin = pinch_hand(0.9, 0.5)
    tipc = circle_tip(0.9, 0.5, 1.2, 1.2, 11.0, 370, 40, True)
    def circle_part(t):
        xy = tipc(min(max(t, 11.0), 12.2)); return point_hand_tip(*xy)
    world.script = seqf(
        (0.3, 1.0, pt), (1.0, 1.9, pin),                         # select
        (2.5, 3.0, open_still),                                    # (short open hand, nothing)
        (4.0, 5.3, open_still),                                    # pause
        (6.0, 6.8, pt), (6.8, 7.8, pin),                           # select while paused -> blocked
        (8.2, 9.8, open_still),                                    # resume
        (9.8, 10.1, None),
        (10.1, 14.5, circle_part),                                 # circle (keys: C was toggled off then on)
    )
    world.end = 15.5
    world.keys = {3: ord("d"), 10: ord("d")}                       # toggle debug twice (draw code path)
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); rx.bind(("127.0.0.1", 0)); rx.settimeout(0.05)
    port = rx.getsockname()[1]
    buf = io.StringIO()
    # allow circle at start (default allowed has it); also press P twice to test the prompt key
    world.keys[20] = ord("p"); world.keys[40] = ord("p")
    with contextlib.redirect_stdout(buf):
        gesture_app.main(["--send", f"127.0.0.1:{port}"])
    out = [l for l in buf.getvalue().splitlines() if l.startswith("{")]
    print("  messages:", out)
    check("window opened with a title", bool(world.shown))
    check("select was sent once while active", out.count('{"gesture": "select", "risky": false}') == 1, out)
    check("pause and resume messages were sent",
          '{"status": "gestures_paused"}' in out and '{"status": "gestures_resumed"}' in out, out)
    check("circle message was sent", '{"gesture": "circle"}' in out, out)
    got = []
    try:
        while True: got.append(rx.recvfrom(4096)[0].decode())
    except socket.timeout:
        pass
    check("every printed message was also sent by UDP", [g for g in got] == out, (len(got), len(out)))
    rows = list(csv.reader(open("event_log.csv")))
    check("log has the header with a confidence column", rows[0] == ["time", "event", "detail", "confidence"])
    ev = [r[1] for r in rows[1:]]
    check("log has select, blocked, open_palm and circle lines",
          all(k in ev for k in ("select", "blocked", "open_palm", "circle")), ev)
    circ = [r for r in rows if r[1] == "circle"]
    check("the circle log line has its DollarPy score", circ and circ[0][3] != "", circ)
    os.chdir(here)
    print(f"{sum(results)} / {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)

if __name__ == "__main__":
    main()
