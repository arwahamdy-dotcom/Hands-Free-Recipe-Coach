"""Adaptive interface in Chromium: decisions, each quadrant on real screens, restore, and a full tracked session."""

import os, tempfile
os.environ["RECIPE_COACH_DB"] = tempfile.mkdtemp() + "/t.db"
import test_quadrant as T
import config as C
import hub
import json, os, socket, tempfile, threading, time
from pathlib import Path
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


def result(*seconds, samples=100):
    return {"seconds": list(seconds), "samples": samples}


threading.Thread(target=worker, daemon=True).start()
threading.Thread(target=hub.main, daemon=True).start()
with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": 1280, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{C.HTTP_PORT}")
    page.wait_for_function("window.GazeAdapt")
    page.wait_for_timeout(2000)
    js = page.evaluate
    js("loadUser('Guest'); go('dashboard')")
    marked = lambda: js("app.querySelectorAll('.ga').length")
    apply = lambda r: js("r => GazeAdapt.handle(r)", r)
    for name, data, want in [("40/30/20/10", result(4, 3, 2, 1), 0), ("31/45", result(31, 45, 14, 10), 1),
                             ("all in Q3", result(0, 0, 9, 0), 2), ("Q4 by 10 points", result(2, 2, 2.5, 3.5), 3),
                             ("equal", result(3, 3, 3, 3), None), ("nearly equal", result(5.2, 5, 1, 1), None),
                             ("empty", result(0, 0, 0, 0, samples=0), None), ("too short", result(2, 0, 0, 0), None),
                             ("9 samples", result(5, 0, 0, 0, samples=9), None), ("garbage", {"seconds": "x"}, None),
                             ("missing", None, None)]:
        T.check(js("r => GazeAdapt.decide(r).q", data) == want, f"decision {name}: {want}")
    recipe = js("R.findIndex(r=>r&&r.n.toLowerCase().includes('shakshuka'))")
    views = ["go('dashboard')", "go('browse')", f"go('details',{recipe})", "go('ingredients')", "go('review')", "go('cook')"]
    for view in views:
        js(view)
        page.wait_for_timeout(300)
        counts = []
        for q in range(4):
            seconds = [1, 1, 1, 1]
            seconds[q] = 7
            js("""() => GazeAdapt.restore() || app.querySelectorAll('*').forEach(e => { const r = e.getBoundingClientRect();
                e.dataset.q = (r.left + r.width/2 > innerWidth/2) + 2*(r.top + r.height/2 > innerHeight/2) })""")
            apply(result(*seconds))
            T.check(js("q => [...app.querySelectorAll('.ga')].every(e => e.dataset.q == q)", q),
                    f"{view} Q{q + 1}: only that quadrant's original content is adapted")
            counts.append(marked())
            T.check(js("document.documentElement.scrollWidth <= innerWidth"), f"{view} Q{q + 1}: no sideways scroll")
            page.screenshot(path=f"/tmp/a_{view.split(chr(39))[1]}_{q}.png")
        js("GazeAdapt.restore()")
        T.check(marked() == 0 and js("!app.querySelector('.ga-list')"), f"{view}: restore; adapted per quadrant {counts}")
    js("go('ingredients')")
    apply(result(1, 7, 1, 1))
    T.check(js("getComputedStyle(app.querySelector('.ga-list>.li')).flexDirection") == "column", "ingredients turn vertical")
    page.locator(".check-actions button").first.click()
    page.wait_for_timeout(400)
    T.check(js("app.querySelector('.ga-list>.li').style.order") == "1", "confirmed ingredient moves below the others")
    T.check(marked() > 0, "stays adapted after the list updates")
    page.click("#garestore")
    T.check(marked() == 0, "Restore button")
    js("go('cook')")
    apply(result(1, 1, 7, 1))
    page.locator(".cook-timer button", has_text="Start").click()
    page.wait_for_timeout(1500)
    T.check(marked() > 0 and js("app.querySelector('.timer').innerText") != "05:00", "timer runs while adapted")
    js("stp(1)")
    page.wait_for_timeout(300)
    T.check(marked() > 0, "next step keeps the adaptation")
    js("go('dashboard')")
    js("loadUser('Salma'); go('dashboard')")
    page.wait_for_timeout(300)
    T.check(marked() == 0, "switching profile restores")

    # full session: calibrate, track Q1, Stop -> adaptation and heatmap
    page.click("#qzcalib")
    for i in range(4):
        page.wait_for_selector(f"#qzcal p:has-text('({i + 1} of 4)')")
        look.update(T.at(i))
    page.wait_for_selector("#qzmsg:has-text('Calibrated')", timeout=8000)
    look.update(T.at(0))
    page.wait_for_timeout(500)
    page.click("#qzstart")
    page.wait_for_timeout(4500)
    T.check(marked() == 0, "nothing adapts before Stop")
    page.click("#qzstop")
    page.wait_for_selector("#gainfo:has-text('Adapted Q1')")
    T.check(marked() > 0 and (next(folder.iterdir()) / "heatmap.png").exists(), "Stop adapts Q1; heatmap still saved")
    page.screenshot(path="/tmp/session.png")
    T.check(js("getComputedStyle(document.querySelector('#qz')).position") == "static", "gaze panel is in page flow")
    page.click("#garestore")
    T.check(marked() == 0, "Restore after a tracked session")
    page.click("#qzcalib")
    page.keyboard.press("Escape")
    T.check(not errors, f"no page errors {errors}")
