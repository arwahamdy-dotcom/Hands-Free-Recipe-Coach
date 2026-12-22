"""Per-page attention (real tracker logic, synthetic eyes), no covered controls, and keyboard order."""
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


# no control may be covered once scrolled into view, and the gaze bar may not intersect page content
COVERED = """() => [...document.querySelectorAll('#app button,#app input,#gadock button')].filter(e => { if (!e.getClientRects().length || e.disabled) return false;
    e.scrollIntoView({block: 'center'}); const r = e.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2);
    return !(t && (e === t || e.contains(t))) }).map(e => e.innerText || e.tagName)"""
OVERLAP = """() => { const box = e => e.getBoundingClientRect(), hit = (p, q) => p.width && q.width && p.left < q.right-1 && q.left < p.right-1 && p.top < q.bottom-1 && q.top < p.bottom-1;
    const out = [];
    const d = box(document.querySelector('#gadock')); if (hit(d, box(app))) out.push('dock/app');
    const row = app.querySelector(':scope>.row');
    if (row) for (const e of app.querySelectorAll('.li,.cam,.ingredient-feed,.zoom-btn')) if (hit(box(row), box(e))) out.push('actions/' + e.className);
    return out }"""
ACTIONS_VISIBLE = """() => [...app.querySelectorAll(':scope>.row button')].every(e => { const r = e.getBoundingClientRect(),
    t = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2); return r.top >= 0 && r.bottom <= innerHeight && (e === t || e.contains(t)) })"""
LABEL = "e => e ? (e.id || (e.innerText || e.getAttribute('aria-label') || e.placeholder || e.name || e.tagName).trim()) : ''"

threading.Thread(target=worker, daemon=True).start()
threading.Thread(target=hub.main, daemon=True).start()
with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": 1280, "height": 800})
    js, errors = page.evaluate, []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{C.HTTP_PORT}")
    page.wait_for_function("window.GazeAdapt")
    page.wait_for_timeout(2500)
    js("loadUser('Salma')")
    recipe = js("R.findIndex(r => r && r.n.toLowerCase().includes('shakshuka'))")
    views = {"dashboard": "go('dashboard')", "details": f"go('details',{recipe})", "ingredients": "go('ingredients')"}

    # ---- page-specific attention
    js(views["dashboard"])
    page.click("#qzcalib")
    for i in range(4):
        page.wait_for_selector(f"#qzcal p:has-text('({i + 1} of 4)')")
        look.update(T.at(i))
    page.wait_for_selector("#qzmsg:has-text('Calibrated')", timeout=8000)

    def session(plan):
        """plan: [(view, quadrant, seconds)] in one tracking session -> (message, app classes)."""
        js(views[plan[0][0]])
        look.update(T.at(plan[0][1]))
        page.wait_for_timeout(500)
        page.click("#qzstart")
        for i, (view, quadrant, seconds) in enumerate(plan):
            if i:
                js(views[view])
            look.update(T.at(quadrant))
            page.wait_for_timeout(int(seconds * 1000))
        page.click("#qzstop")
        page.wait_for_selector("#qzmsg:has-text('Saved to')")
        page.wait_for_timeout(300)
        return js("document.querySelector('#gainfo').textContent"), js("app.className")

    msg, cls = session([("dashboard", 1, 7), ("details", 2, 4.5)])
    T.check("Adapted Q3" in msg and "lay-details" in cls, f"Dashboard Q2 (7 s) then Details Q3 (4.5 s): Details uses Q3 only: {msg}")
    msg, cls = session([("dashboard", 1, 6), ("details", 1, 1)])
    T.check("Adapted" not in msg and "lay" not in cls, f"old Dashboard time cannot adapt a new page: {msg}")
    for plan, want in [([("details", 0, 4), ("ingredients", 3, 4)], 4), ([("ingredients", 2, 4), ("dashboard", 1, 4)], 2),
                       ([("dashboard", 3, 6), ("details", 0, 2), ("dashboard", 0, 4.5)], 1)]:
        msg, cls = session(plan)
        T.check(f"Adapted Q{want}" in msg and f"lay-{plan[-1][0]}" in cls, f"{[(v, 'Q%d' % (q + 1)) for v, q, _ in plan]} -> {msg}")
    js(views["details"])
    page.wait_for_timeout(300)
    T.check(js("!app.classList.contains('lay') && !app.querySelector('.ga')"), "navigating away clears the adaptation")

    # ---- covering, pinned actions, keyboard: every page, quadrant and three window sizes
    for width, height in [(1280, 800), (1024, 650), (390, 800)]:
        page.set_viewport_size({"width": width, "height": height})
        for name, open_view in views.items():
            js(open_view)
            for q in range(4):
                tag = f"{width}x{height} {name} Q{q + 1}"
                js("q => { const s = [1,1,1,1]; s[q] = 7; GazeAdapt.handle({seconds: s, samples: 100}) }", q)
                page.wait_for_timeout(500)
                covered, over = js(COVERED), js(OVERLAP)
                T.check(not covered and not over, f"{tag}: nothing covered or overlapping {covered} {over}")
                if name == "ingredients" and q > 1 and width >= 900:
                    bottom = js("scrollTo(0, document.body.scrollHeight), scrollY")
                    visible = []
                    for y in [bottom * .4, bottom * .7, bottom]:
                        js(f"scrollTo(0, {y})")
                        page.wait_for_timeout(100)
                        visible.append(js(ACTIONS_VISIBLE) and not js(OVERLAP))
                    T.check(all(visible), f"{tag}: Scan and Continue stay visible while scrolling {visible}")
                js("scrollTo(0, 0); document.activeElement.blur()")
                # expected order, computed here from the screen: Back, then each column top to bottom
                expected = js("""() => { const all = [...app.querySelectorAll('button,input')].filter(e => !e.disabled && e.getClientRects().length);
                    const cols = [...app.querySelectorAll('.recipe-detail>div,.two>div')].map(c => c.getBoundingClientRect());
                    const key = e => { const r = e.getBoundingClientRect(), x = r.x + r.width/2, y = r.y + r.height/2;
                        if (!cols.length) return [0, Math.round(y/20), x];
                        if (e.matches('.crumb')) return [-2, y, x];
                        const firstCol = Math.min(...cols.map(c => c.top));
                        if (y < firstCol) return [-1, y, x];
                        const i = cols.map(c => c.left).sort((a, b) => a - b).filter(l => l <= x).length;
                        const stacked = cols.length > 1 && Math.abs(cols[0].left - cols[1].left) < 5;
                        return [stacked ? 1 : i, y, x] };
                    const cmp = (a, b) => { const p = key(a), q = key(b); return p[0]-q[0] || (Math.abs(p[1]-q[1]) > (cols.length ? 20 : 0) ? p[1]-q[1] : p[2]-q[2]) };
                    all.sort(cmp).forEach((e, i) => e.dataset.expect = i); return all.length }""")
                seen, rings = [], []
                for _ in range(expected + 30):
                    page.keyboard.press("Tab")
                    state = js("""() => { const e = document.activeElement; return app.contains(e) && e.dataset.expect !== undefined
                        ? [+e.dataset.expect, getComputedStyle(e).outlineStyle, parseFloat(getComputedStyle(e).outlineWidth)] : null }""")
                    if state:
                        seen.append(state[0])
                        rings.append(state[1] == "solid" and state[2] >= 3)
                        if len(seen) == expected:
                            break
                T.check(seen == list(range(expected)), f"{tag}: Tab follows the screen through {expected} controls {seen}")
                T.check(all(rings), f"{tag}: visible focus ring on every control")
                page.keyboard.press("Shift+Tab")
                T.check(js("+document.activeElement.dataset.expect") == expected - 2, f"{tag}: Shift+Tab goes back")
                T.check(js("![...document.querySelectorAll('[tabindex]')].some(e => e.tabIndex > 0)"), f"{tag}: no positive tabindex")
                js("GazeAdapt.restore()")
    page.set_viewport_size({"width": 1280, "height": 800})
    js(views["ingredients"])
    js("GazeAdapt.handle({seconds: [1,1,7,1], samples: 100})")
    page.locator(".check-actions button").first.focus()
    page.keyboard.press("Enter")
    page.wait_for_timeout(400)
    T.check(js("/undo|confirmed/i.test(app.querySelector('.two>div:nth-child(2)').innerText)"), "Enter confirms an ingredient")
    page.locator("#app>.row button", has_text="Continue").focus()
    page.keyboard.press("Enter")
    T.check(js("S.view") == "review", "Enter on Continue")
    js(views["dashboard"])
    js("GazeAdapt.handle({seconds: [7,1,1,1], samples: 100})")
    page.locator("#garestore").focus()
    page.keyboard.press("Enter")
    T.check(js("!app.classList.contains('lay') && !app.querySelector('.ga')"), "Restore works from the keyboard")
    T.check(not errors, f"no page errors {errors}")
    print(f"{T.n} checks passed")
