"""Layout adaptation per quadrant on Dashboard, Recipe Details and Ingredients, in Chromium."""
import os
import tempfile
import threading
import time

os.environ["RECIPE_COACH_DB"] = tempfile.mkdtemp() + "/t.db"
import config as C
import hub
from playwright.sync_api import sync_playwright

n = 0


def check(ok, name):
    global n
    assert ok, name
    n += 1
    print("  [PASS]", name)


SNAPSHOT = """() => [app.className, ...[...app.querySelectorAll('*')].map(e => { const r = e.getBoundingClientRect();
    return [e.tagName, String(e.className), e.getAttribute('style') || '', r.x|0, r.y|0, r.width|0, r.height|0].join() })].join(';')"""
GEOMETRY = """() => [...app.querySelectorAll('.grid>.card,.recipe-detail>div,.recipe-detail .row,.two>div,#app>.row')]
    .map(e => { const r = e.getBoundingClientRect(); return [r.x|0, r.y + scrollY|0, r.width|0].join() }).join(';')"""
# every control must be reachable (not covered) once scrolled into view
HIDDEN = """() => [...app.querySelectorAll('button,input')].filter(e => { if (!e.offsetParent) return false;
    e.scrollIntoView({block: 'center'}); const r = e.getBoundingClientRect();
    const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !(top && (e === top || e.contains(top))) })
    .map(e => e.innerText || e.outerHTML.slice(0, 60))"""
OVERLAP = """() => { const a = [...app.querySelectorAll('.grid>.card,.li')].map(e => e.getBoundingClientRect());
    return a.some((p, i) => a.some((q, j) => j > i && p.left < q.right - 1 && q.left < p.right - 1 && p.top < q.bottom - 1 && q.top < p.bottom - 1)) }"""

threading.Thread(target=hub.main, daemon=True).start()
time.sleep(1)
with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": 1280, "height": 800})
    js, errors = page.evaluate, []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{C.HTTP_PORT}")
    page.wait_for_function("window.GazeAdapt")
    page.wait_for_timeout(2500)
    recipe = js("R.findIndex(r => r && r.n.toLowerCase().includes('shakshuka'))")
    apply = lambda q: js("q => { const s = [1,1,1,1]; s[q] = 7; GazeAdapt.handle({seconds: s, samples: 100}) }", q)
    settle = lambda: (js("scrollTo(0, 0)"), page.wait_for_timeout(500))
    views = {"dashboard": "go('dashboard')", "details": f"go('details',{recipe})", "ingredients": "go('ingredients')"}
    for user in ["Guest", "Salma"]:                       # Salma has a Resume card on the dashboard
        js(f"loadUser('{user}')")
        for name, open_view in views.items():
            js(open_view)
            settle()
            original, seen = js(SNAPSHOT), [js(GEOMETRY)]
            for q in range(4):
                apply(q)
                settle()
                tag = f"{user} {name} Q{q + 1}"
                check(js(f"app.classList.contains('lay-{name}') && app.querySelectorAll('.ga').length > 0"), f"{tag}: visual + layout applied")
                seen.append(js(GEOMETRY))
                if name == "dashboard":
                    check(js("(() => { const f = app.querySelector('.ga-feature').getBoundingClientRect(); return f.height >= 280 && f.width > 380 })()"), f"{tag}: feature card is 2x2")
                page.screenshot(path=f"/tmp/l_{user}_{name}_{q}.png")
                check(js("document.documentElement.scrollWidth <= innerWidth"), f"{tag}: no sideways scroll")
                check(not js(OVERLAP), f"{tag}: no overlapping cards or rows")
                hidden = js(HIDDEN)
                check(not hidden, f"{tag}: every control reachable {hidden}")
                js("GazeAdapt.restore()")
                settle()
                check(js(SNAPSHOT) == original, f"{tag}: restore returns the exact original")
            check(len(set(seen)) == 5, f"{user} {name}: original and four quadrants all differ")
    page.set_viewport_size({"width": 390, "height": 800})
    for name, open_view in views.items():
        js(open_view)
        for q in range(4):
            apply(q)
            settle()
            check(js("document.documentElement.scrollWidth <= innerWidth") and not js(OVERLAP), f"phone width {name} Q{q + 1}")
    page.set_viewport_size({"width": 1280, "height": 800})
    js("go('dashboard')")
    apply(1)
    js(f"go('details',{recipe})")
    page.wait_for_timeout(300)
    check(js("!app.classList.contains('lay') && !app.querySelector('.ga')"), "another page does not inherit the layout")
    js("go('profile')")
    page.wait_for_timeout(300)
    check(js("!app.querySelector('.ga') && !app.classList.contains('lay')"), "profile screen is not adapted")
    js("loadUser('Salma'); go('ingredients')")
    apply(0)
    page.locator(".check-actions button").first.click()
    page.wait_for_timeout(400)
    check(js("app.querySelector('.ga-list > .li, .li').style.order !== null && app.classList.contains('lay-ingredients')"), "manual check keeps layout")
    page.locator("#app>.row button", has_text="Continue").click()
    check(js("S.view") == "review", "Continue works while adapted")
    page.wait_for_timeout(300)
    check(js("!app.classList.contains('lay')"), "leaving the page cleared the layout")
    js("go('dashboard')")
    apply(1)
    page.click("#garestore")
    check(js("!app.querySelector('.ga') && !app.classList.contains('lay')"), "Restore button")
    check(not errors, f"no page errors {errors}")
    print(f"{n} checks passed")
