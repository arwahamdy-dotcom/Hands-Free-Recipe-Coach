"""
test_integration.py - starts the real hub, camera worker (--demo hand) and Bluetooth service (--fake)
and checks the whole chain over real sockets. No webcam, no phone, no browser needed.
    python test_integration.py
"""
import http.client
import config as C
import os
import hashlib, json, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

import cv2, numpy as np
from websockets.sync.client import connect

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def get(path, n=None):
    with urllib.request.urlopen(f"http://{C.HOST}:{C.HTTP_PORT}" + path, timeout=5) as r:
        if path == "/video":
            # Read exactly one MJPEG part, irrespective of frame rate or compression.
            assert r.readline().strip() == b"--frame"
            headers = http.client.parse_headers(r)
            size = int(headers["Content-Length"])
            assert 0 < size <= 2000000 and headers.get_content_type() == "image/jpeg"
            frame = r.read(size)
            assert len(frame) == size
            return frame
        return r.read() if n is None else r.read(n)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        run_checks(Path(tmp))
    print(f"{sum(results)} / {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


def run_checks(fixtures):
    sys.path.insert(0, str(HERE))
    os.environ["RECIPE_COACH_DB"] = str(fixtures / "test.db")
    import hub                                   # only for hub.INJECT (the tags the hub adds to the page)
    # 0. the other teams' files are exactly as they were delivered
    bad = []
    for line in (HERE / "ORIGINALS.sha256").read_text().splitlines():
        digest, rel = line.split(None, 1)
        if hashlib.sha256((ROOT / rel.strip()).read_bytes()).hexdigest() != digest:
            bad.append(rel.strip())
    check("protected gesture and Bluetooth source files are unchanged", not bad, bad)

    users_file = fixtures / "users.json"
    users_file.write_text(json.dumps({
        "02:00:00:00:00:01": {"user_id": "test-cook", "name": "Test Cook"},
    }), encoding="utf-8")
    fake_bluetooth = (
        "import sys; from pathlib import Path; import bluetooth_service as service; "
        "service.bl.USERS_FILE = Path(sys.argv[1]); service.main(sys.argv[2:])"
    )
    py = sys.executable
    procs = [subprocess.Popen([py, "hub.py"], cwd=HERE, stdout=subprocess.DEVNULL),
             subprocess.Popen([py, "camera_worker.py", "--demo", "--seconds", "110"], cwd=HERE, stdout=subprocess.DEVNULL),
             subprocess.Popen([py, "-c", fake_bluetooth, str(users_file), "--fake", "test-cook",
                               "--interval", "1", "--seconds", "45"],
                              cwd=HERE, stdout=subprocess.DEVNULL)]
    try:
        for _ in range(40):
            try:
                get("/health"); break
            except Exception:
                time.sleep(0.25)
        html = get("/")
        orig = (ROOT / "web" / "index.html").read_bytes()
        check("website is served and contains the original page", orig[:-len(b"</body></html>")] in html)
        check("only the integration and eye-gaze <script> tags were added", html.replace(hub.INJECT, b"") == orig)
        check("eye-gaze files and the gaze lab page are served", b"RegionTracker" in get("/eyegaze/gaze-core.js")
              and b"adaptive-view" in get("/eyegaze/adaptive-view.js") and b"Gaze lab" in get("/gaze-lab"))
        try:
            get("/eyegaze/..%2Findex.html"); traversal = False
        except Exception:
            traversal = True
        check("eye-gaze route refuses paths outside web/eyegaze", traversal)
        check("integration.js is served", b"Live camera" in get("/integration.js"))

        ws = connect(f"ws://{C.HOST}:{C.WS_PORT}")
        ws.send(json.dumps({"allowed": ["point", "select", "swipe_left", "swipe_right", "circle", "open_palm"], "risky": False}))
        ws.send(json.dumps({"view": "ingredients", "ingredients": ["Lemon", "Tomato", "Salt"]}))
        # Start the observation window after startup, even on a cold MediaPipe import.
        msgs = []
        deadline = time.monotonic()+40
        while time.monotonic() < deadline:
            try:
                msg = json.loads(ws.recv(timeout=1))
                msgs.append(msg)
                if msg.get("camera") == "on":
                    break
            except TimeoutError:
                pass
        t0 = time.time()
        while time.time() - t0 < 20:
            try:
                msgs.append(json.loads(ws.recv(timeout=1)))
            except TimeoutError:
                pass
        kinds = lambda k: [m for m in msgs if k in m]
        check("page is told the camera is on", any(m.get("camera") == "on" for m in msgs))
        u = kinds("user")
        check("Bluetooth user reaches the page", u and u[0]["user"]["user_id"] == "test-cook"
              and u[0]["user"]["registered"], u[:1])
        p = kinds("pointer")
        check("pointer stream (x, y, hold) from the hand skeleton", len(p) > 20 and all(0 <= m["pointer"]["x"] <= 1 for m in p), len(p))
        check("pinch-hold ring progress reaches the page", any(m["pointer"]["hold"] > 0.3 for m in p))
        g = [m["gesture"] for m in kinds("gesture")]
        check("Pinch and Hold -> select message", "select" in g, g)
        check("Swipe -> swipe message", any(x.startswith("swipe") for x in g), g)
        check("hand status messages", any(m.get("status") == "hand_lost" for m in msgs) and any(m.get("status") == "hand_tracked" for m in msgs))
        d = kinds("detections")
        check("Ingredient Check statuses arrive", d and set(d[-1]["detections"]) == {"Lemon", "Tomato", "Salt"} if d else False)
        if d:
            s = d[-1]["detections"]
            check("honest statuses: unseen = absent, unknown ingredient = unsure",
                  s["Lemon"]["status"] == "absent" and s["Salt"]["status"] == "unsure", s)

        # context filter really reaches the engine: ban swipes, none may come through
        ws.send(json.dumps({"allowed": ["point", "select", "open_palm"], "risky": False}))
        time.sleep(0.3)
        n0 = len([1 for m in msgs if str(m.get("gesture", "")).startswith("swipe")])
        more, t0 = [], time.time()
        while time.time() - t0 < 17:
            try:
                more.append(json.loads(ws.recv(timeout=1)))
            except TimeoutError:
                pass
        check("context filter: swipes blocked when the screen does not offer them",
              not [m for m in more if str(m.get("gesture", "")).startswith("swipe")])
        check("context filter: select still works", any(m.get("gesture") == "select" for m in more))
        ws.close()

        raw = get("/video")
        i = raw.find(b"\xff\xd8")
        j = raw.find(b"\xff\xd9", i)
        img = cv2.imdecode(np.frombuffer(raw[i:j + 2], np.uint8), cv2.IMREAD_COLOR) if i >= 0 and j > i else None
        check("/video streams real JPEG frames of the camera", img is not None and img.shape[1] == 640, None if img is None else img.shape)
        raw = get("/frame.jpg", 200000)
        b = raw[raw.find(b"\r\n\r\n") + 4:] if raw.startswith(b"HTTP") else raw
        im = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR) if b else None
        check("/frame.jpg returns one real JPEG frame (used by the page, no stream)", im is not None and im.shape[1] == 640)
    finally:
        for p_ in procs:
            p_.terminate()
        for p_ in procs:
            p_.wait(timeout=5)


if __name__ == "__main__":
    main()
