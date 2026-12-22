"""Chromium + real hub, WebSocket, UDP and page; synthetic eyes instead of a camera."""
import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

os.environ["RECIPE_COACH_DB"] = str(Path(tempfile.mkdtemp()) / "t.db")
import config as C
import hub
import test_quadrant as T
from playwright.sync_api import sync_playwright

folder, look = Path(tempfile.mkdtemp()), T.at(0)


def worker():
    ctrl, out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ctrl.bind((C.HOST, C.UDP_CONTROL_PORT))
    ctrl.setblocking(False)
    scene = T.Scene(folder)
    while True:
        try:
            while True:
                scene.t.control(json.loads(ctrl.recvfrom(65535)[0]), time.monotonic())
        except BlockingIOError:
            pass
        scene.pts = T.face(**look)
        for m in scene.t.step(None, time.monotonic()):
            out.sendto(json.dumps(m).encode(), (C.HOST, C.UDP_EVENTS_PORT))
        time.sleep(.05)


threading.Thread(target=worker, daemon=True).start()
threading.Thread(target=hub.main, daemon=True).start()
with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": 1280, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{C.HTTP_PORT}")
    page.wait_for_timeout(3000)
    page.evaluate("loadUser('Guest'); go('dashboard')")
    page.click("#qzcalib")
    for i in range(4):
        page.wait_for_selector(f"#qzcal p:has-text('({i + 1} of 4)')")
        look.update(T.at(i))
    page.wait_for_selector("#qzmsg:has-text('Calibrated')", timeout=8000)
    T.check(True, "browser calibration")
    page.click("#qzstart")
    for q in (0, 1, 2, 3):
        look.update(T.at(q))
        page.wait_for_timeout(1200)
        T.check(page.locator("#qzmap span").nth(q).get_attribute("class") == "on", f"panel highlights Q{q + 1}")
    page.screenshot(path="/tmp/quad.png")
    page.click("#qzstop")
    page.wait_for_selector("#qzmsg:has-text('Saved to')")
    saved = next(folder.iterdir())
    secs = json.loads((saved / "attention.json").read_text())["seconds"]
    T.check(all(.7 < s < 1.6 for s in secs.values()), f"about 1.2 s per quadrant: {secs}")
    Path("/tmp/qheat.png").write_bytes((saved / "heatmap.png").read_bytes())
    page.click("#qzstart")
    page.wait_for_timeout(1000)
    page.click("#qzreset")
    T.check(page.is_disabled("#qzstart") and len(list(folder.iterdir())) == 1, "Reset discards and needs recalibration")
    T.check(not errors, f"no page errors {errors}")
