"""Simulated-gaze check that the adaptive layout reorders the real recipe cards after 3 visits.

    python eyegaze/test_layout_reorder.py
"""
import sys, threading, types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "integration"))
try:
    import websockets  # noqa: F401
except ImportError:
    stub = types.ModuleType("websockets"); stub.ConnectionClosed = Exception
    sys.modules["websockets"] = stub
import config as C
import hub as hubmod
from playwright.sync_api import sync_playwright

PORT = 18077
C.HTTP_PORT = PORT
server = hubmod.Hub().make_http()
threading.Thread(target=server.serve_forever, daemon=True).start()

ok_all = []
def check(name, ok, detail=""):
    ok_all.append(bool(ok)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
    errs = []; page.on("pageerror", lambda e: errs.append(str(e)))
    page.goto(f"http://127.0.0.1:{PORT}/")
    page.wait_for_function("typeof loadUser==='function'")
    page.evaluate("loadUser('Guest')"); page.evaluate("go('browse')")
    page.wait_for_selector('#online-recipe-cards > .grid > .card'); page.wait_for_timeout(1700)   # let the module see the new card set
    order = lambda: page.evaluate("Array.from(document.querySelectorAll('#online-recipe-cards > .grid > .card')).map(e=>e.querySelector('b').textContent.trim())")
    ORIG = order(); print("Before:", ORIG)

    # Look mostly at the 3rd card (Falafel) with noisy gaze (+-60px jitter), 3 separate visits.
    def visit():
        page.evaluate("""() => {
          const L = window.GazeAdaptiveLayout; L.beginPage();
          const card = document.querySelectorAll('#online-recipe-cards > .grid > .card')[2].getBoundingClientRect();
          let t = (window.__simT = Math.max(window.__simT||0, performance.now()) + 1000);
          for (let i = 0; i < 60; i++) {         // 60 samples at 20 Hz = 3 s
            t += 50;
            const jx = (Math.random()-.5)*120, jy = (Math.random()-.5)*60;
            window.dispatchEvent(new CustomEvent('hfrc:gaze-sample',
              {detail:{t, x: card.left+card.width/2+jx, y: card.top+card.height/2+jy, valid:true, src:'hub'}}));
            window.__simT = t;
          }
        }""")
        page.evaluate("window.GazeAdaptiveLayout.endPage()")
    for n in (1, 2):
        visit()
        moves = page.evaluate("window.GazeAdaptiveLayout.beginPage() || window.GazeAdaptiveLayout.apply()")
        check(f"after {n} visit(s) nothing moves yet", not moves and order()[0] == ORIG[0], order())
    visit()
    moves = page.evaluate("window.GazeAdaptiveLayout.beginPage() || window.GazeAdaptiveLayout.apply()")
    print("After 3 visits:", order(), moves)
    check("after 3 visits the most-viewed card moves first", order()[0] == ORIG[2], order())
    check("only one move, others keep order", order()[1:] == ORIG[:2] + ORIG[3:], order())
    check("integration.js sorter stood down", page.evaluate("window.__hfrcAdaptiveLayoutActive === true"))
    page.evaluate("window.GazeAdaptiveLayout.resetLayout()")
    check("reset restores the original order", order() == ORIG, order())
    check("no page errors", not errs, errs)
    b.close()
print(f"{sum(ok_all)}/{len(ok_all)} passed")
sys.exit(0 if all(ok_all) else 1)