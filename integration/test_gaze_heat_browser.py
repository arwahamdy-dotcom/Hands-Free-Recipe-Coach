"""Hands-free report in Chromium with the real tracker logic and synthetic eyes."""
import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

os.environ["RECIPE_COACH_DB"] = tempfile.mkdtemp() + "/t.db"
import config as C
import hub
import test_quadrant as T
from playwright.sync_api import sync_playwright

look = T.at(0)


def worker():
    ctrl, out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ctrl.bind((C.HOST, C.UDP_CONTROL_PORT))
    ctrl.setblocking(False)
    scene = T.Scene(Path(tempfile.mkdtemp()))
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
    js, errors = page.evaluate, []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{C.HTTP_PORT}")
    page.wait_for_function("window.GazeHeat && window.GazeAdapt")
    page.wait_for_timeout(2500)
    js("loadUser('Guest'); go('dashboard')")
    page.click("#qzcalib")
    for i in range(4):
        page.wait_for_selector(f"#qzcal p:has-text('({i + 1} of 4)')")
        look.update(T.at(i))
    page.wait_for_selector("#qzmsg:has-text('Calibrated')", timeout=8000)

    def stare(selector):
        x, y = js("s => { const r = document.querySelector(s).getBoundingClientRect(); return [(r.x + r.width/2)/innerWidth, (r.y + r.height/2)/innerHeight] }", selector)
        look.update(sx=x, sy=y)

    stare("#app .grid .card")
    page.wait_for_timeout(400)
    page.click("#qzstart")
    page.wait_for_timeout(5000)
    y0 = js("app.getBoundingClientRect().top")
    page.click("#qzstop")
    page.wait_for_selector("#gaheat li")
    items = page.locator("#gaheat li").all_inner_texts()
    T.check(items[0].startswith("Browse Recipes") and int(items[0].split(":")[1].strip(" %")) > 70, f"element attention: {items}")
    T.check(page.locator("#gaheat canvas").count() == 1, "hotspot map appears by itself after Stop")
    T.check("Adapted Q1" in page.inner_text("#gainfo") and js("app.classList.contains('lay-dashboard')"), "layout adaptation unchanged")
    T.check(js("document.querySelector('#gaheat').getBoundingClientRect().top >= app.getBoundingClientRect().bottom - 1"), "report sits below the content")
    T.check(js("!document.querySelector('#gaheat button, #gaheat input, #gaheat a')"), "report needs no click")
    page.locator("#gaheat").screenshot(path="/tmp/heat.png")

    js("go('details', R.findIndex(r => r && r.n.toLowerCase().includes('shakshuka')))")
    page.wait_for_timeout(300)
    T.check(not page.is_visible("#gaheat"), "report clears on navigation")
    # one session over two pages: the second page's report must contain only its own elements
    js("go('dashboard')")
    stare("#app .grid .card")
    page.wait_for_timeout(300)
    page.click("#qzstart")
    page.wait_for_timeout(3000)
    js("go('ingredients')")
    page.wait_for_timeout(200)
    stare("#app .li")
    page.wait_for_timeout(4500)
    page.click("#qzstop")
    page.wait_for_selector("#gaheat li")
    items = " ".join(page.locator("#gaheat li").all_inner_texts())
    T.check("Eggs" in items and "Browse Recipes" not in items, f"only the current page: {items}")
    summary = js("GazeHeat.summary()")
    T.check("dashboard" in summary and any(k.startswith("ingredients") for k in summary), f"overall summary keeps every page: {list(summary)}")
    T.check(js("Object.keys(localStorage).concat(Object.keys(sessionStorage)).every(k => !/gaze/i.test(k))"), "summary stays in memory")
    T.check(js("GazeHeat.summary('Salma')") == {}, "summary is separate per user")
    page.click("#qzreset")
    T.check(js("GazeHeat.summary()") == {} and not page.is_visible("#gaheat"), "Reset clears the summary and report")
    T.check(not errors, f"no page errors {errors}")
    print(f"{T.n} checks passed")
