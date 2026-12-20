"""
test_integration.py - starts the real hub, camera worker (--demo hand) and Bluetooth service (--fake)
and checks the whole chain over real sockets. No webcam, no phone, no browser needed.
    python test_integration.py
"""
import base64, hashlib, json, os, subprocess, sys, tempfile, time, urllib.request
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
    with urllib.request.urlopen("http://127.0.0.1:8000" + path, timeout=5) as r:
        return r.read() if n is None else r.read(n)


def post_json(path, payload):
    request = urllib.request.Request(
        "http://127.0.0.1:8000" + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        run_checks(Path(tmp))
    print(f"{sum(results)} / {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


def run_checks(fixtures):
    sys.path.insert(0, str(HERE))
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
    heatmap_dir = fixtures / "heatmaps"
    hub_env = os.environ.copy()
    hub_env["HFR_HEATMAP_DIR"] = str(heatmap_dir)
    fake_bluetooth = (
        "import sys; from pathlib import Path; import bluetooth_service as service; "
        "service.bl.USERS_FILE = Path(sys.argv[1]); service.main(sys.argv[2:])"
    )
    py = sys.executable
    procs = [subprocess.Popen([py, "hub.py"], cwd=HERE, stdout=subprocess.DEVNULL, env=hub_env),
             subprocess.Popen([py, "camera_worker.py", "--demo", "--seconds", "40"], cwd=HERE, stdout=subprocess.DEVNULL),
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
        check("local screenshot, integration, and eye-gaze scripts are injected", html.replace(hub.INJECT, b"") == orig
              and html.index(b"/eyegaze/vendor/html2canvas.min.js") < html.index(b"/integration.js"))
        check("eye-gaze files and the gaze lab page are served", b"RegionTracker" in get("/eyegaze/gaze-core.js")
              and b"adaptive-view" in get("/eyegaze/adaptive-view.js") and b"Gaze lab" in get("/gaze-lab"))
        check("html2canvas is served from the local eye-gaze assets", b"html2canvas" in get("/eyegaze/vendor/html2canvas.min.js"))
        try:
            get("/eyegaze/..%2Findex.html"); traversal = False
        except Exception:
            traversal = True
        check("eye-gaze route refuses paths outside web/eyegaze", traversal)
        check("integration.js is served", b"Live camera" in get("/integration.js"))

        screenshot = np.full((80, 120, 3), 220, dtype=np.uint8)
        encoded_ok, encoded_screenshot = cv2.imencode(".jpg", screenshot)
        if not encoded_ok:
            raise RuntimeError("Could not encode the heatmap test screenshot.")
        points = [{"x": 60 + (i % 3), "y": 40 + (i % 2)} for i in range(12)]
        payload = {
            "view": "test-view",
            "recipe": "test-recipe",
            "user": "../../Test Cook",
            "points": points,
            "img": "data:image/jpeg;base64," + base64.b64encode(encoded_screenshot).decode("ascii"),
            "vw": 120,
            "vh": 80,
            "pw": 120,
            "ph": 80,
        }
        status, saved = post_json("/save_heatmap", payload)
        png_path = heatmap_dir / saved.get("saved", "missing.png")
        png = cv2.imdecode(np.frombuffer(png_path.read_bytes(), np.uint8), cv2.IMREAD_COLOR) if png_path.is_file() else None
        original = cv2.imdecode(encoded_screenshot, cv2.IMREAD_COLOR)
        safe_path = heatmap_dir.resolve() in png_path.resolve().parents if png_path.exists() else False
        check("heatmap endpoint saves a blended PNG under the local output directory",
              status == 201 and safe_path and png is not None and original is not None
              and png.shape == original.shape and not np.array_equal(png, original), saved)
        try:
            post_json("/save_heatmap", {"view": "../bad"})
            invalid_status = 0
        except urllib.error.HTTPError as exc:
            invalid_status = exc.code
        check("heatmap endpoint rejects incomplete requests", invalid_status == 400, invalid_status)

        ws = connect("ws://127.0.0.1:8765")
        ws.send(json.dumps({"allowed": ["point", "select", "swipe_left", "swipe_right", "circle", "open_palm"], "risky": False}))
        ws.send(json.dumps({"view": "ingredients", "ingredients": ["Lemon", "Tomato", "Salt"]}))
        msgs, t0 = [], time.time()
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

        raw = get("/video", 200000)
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
