"""
Browser checks for the Eye Gaze + Adaptive View work (needs Chrome/Chromium through Playwright).
Serves the page with the REAL hub HTTP code (no camera, no Bluetooth, no sockets other than HTTP), then drives
the cooking screen. WebGazer is replaced by a small fake and Chrome gets a fake camera, so no webcam or
internet is needed.

    python eyegaze/test_adaptive_e2e.py
"""
import re
import sys
import threading
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "integration"))
try:
    import websockets  # noqa: F401
except ImportError:                           # the page server does not need it; hub.py only imports it
    stub = types.ModuleType("websockets")
    stub.ConnectionClosed = Exception
    sys.modules["websockets"] = stub

import config as C          # noqa: E402
import hub as hubmod        # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

PORT = 18000
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))


# Fake WebGazer: same calls the app makes, and a test hook to push gaze points.
FAKE_WEBGAZER = """
window.webgazer = (() => { let fn = null, running = false, timer = null;
  const wg = {
    saveDataAcrossSessions(){return wg}, setRegression(){return wg}, showVideoPreview(){return wg}, showPredictionPoints(){return wg},
    showFaceOverlay(){return wg}, showFaceFeedbackBox(){return wg}, applyKalmanFilter(){return wg}, clearData(){},
    setGazeListener(f){ fn = f; return wg }, clearGazeListener(){ fn = null },
    async begin(){ running = true; return wg }, end(){ running = false },
    pause(){}, resume(){},
    __emit(x, y){ if (fn) fn(x === null ? null : {x, y}, 0) },
    // follow the validation dot like a good tracker would (with a small offset)
    __followDots(on){ clearInterval(timer); if (!on) return;
      timer = setInterval(() => { const d = document.querySelector('.gz-dot.look'); if (d && fn) { const r = d.getBoundingClientRect(); fn({x: r.left + r.width/2 + 12, y: r.top + r.height/2 - 9}, 0); } }, 33); },
  }; return wg; })();
"""


def start_server():
    C.HTTP_PORT = PORT
    server = hubmod.Hub().make_http()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def goto_cook(page, step=0):
    page.goto(f"http://127.0.0.1:{PORT}/")
    page.wait_for_function("typeof loadUser==='function' && typeof GazeAdaptive==='object'")
    page.evaluate("loadUser('Guest')")
    page.evaluate(f"S.cur=1;S.step={step};go('cook')")
    page.wait_for_selector("#app .cook")


def open_panel(page):
    page.evaluate("document.querySelector('[data-gz-panel]').open=true;document.querySelector('[data-gz-study]').open=true")
    page.wait_for_function("GazeAdaptive.state.open && GazeAdaptive.state.studyOpen")


def timer_gap(page):
    return page.evaluate("document.querySelector('#timer-toggle').getBoundingClientRect().top - document.querySelector('.cook-timer').getBoundingClientRect().top")


def digits_px(page):
    page.wait_for_timeout(400)                    # the size change is a short transition
    return page.evaluate("parseFloat(getComputedStyle(document.querySelector('#tm')).fontSize)")


def next_step(page):
    page.evaluate("stp(S.step < currentSteps().length - 1 ? 1 : -1)")   # always a real step change
    page.wait_for_selector("#app .cook")


def main():
    server = start_server()
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.add_init_script(FAKE_WEBGAZER)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "WebSocket" not in m.text and "ERR_" not in m.text and "Failed to load resource" not in m.text else None)

        print("Cooking screen, nothing switched on")
        goto_cook(page)
        check("regions: instruction and timer are marked", page.locator('[data-gaze-region="instruction"]').count() == 1 and page.locator('[data-gaze-region="timer"]').count() == 1)
        check("ingredient region is not added until the study is on", page.locator('[data-gaze-region="ingredients"]').count() == 0)
        check("the Eye gaze panel is there but closed (opt-in)", page.locator("[data-gz-panel]").count() == 1 and not page.evaluate("document.querySelector('[data-gz-panel]').open"))
        check("normal view: no enlarged timer, no reserved space", not page.evaluate("document.body.classList.contains('adaptive-on')") and digits_px(page) == 60)

        print("Sample summaries and the step boundary")
        open_panel(page)
        page.click('[data-gz="adaptive"]')
        page.click('[data-gz="mock:timer-heavy"]')
        check("ingredient region appears once the study is on", page.locator('[data-gaze-region="ingredients"]').count() == 1)
        check("all three regions have a size", all(page.evaluate(f"(()=>{{const r=document.querySelector('[data-gaze-region={i}]').getBoundingClientRect();return r.width>50&&r.height>10}})()") for i in ("instruction", "timer", "ingredients")))
        gap_before = timer_gap(page)
        check("nothing changes in the middle of a step", digits_px(page) == 60)
        next_step(page)
        check("timer digits are larger at the next step", digits_px(page) == 112, digits_px(page))
        check("buttons stay in place relative to the timer", abs(timer_gap(page) - gap_before) < 1.5, f"{gap_before} -> {timer_gap(page)}")
        check("the panel explains the change", "larger" in page.inner_text("#gz-status").lower())
        page.evaluate("document.querySelector('[data-gz=\"adaptive\"]').click()")
        check("Adaptive View off restores the normal view at once", digits_px(page) == 60 and not page.evaluate("document.body.classList.contains('adaptive-on')"))
        page.evaluate("document.querySelector('[data-gz=\"adaptive\"]').click()")
        check("switching it on again does not change the current step", digits_px(page) == 60)
        next_step(page)
        check("it enlarges again at the next boundary", digits_px(page) == 112)

        print("Not enough evidence, low quality")
        page.click('[data-gz="mock:few-looks"]'); next_step(page)
        check("few timer looks: normal view", digits_px(page) == 60)
        page.click('[data-gz="mock:timer-heavy"]'); next_step(page)
        check("timer-heavy again: larger", digits_px(page) == 112)
        page.click('[data-gz="mock:low-quality"]'); next_step(page)
        check("low tracking quality: normal view kept", digits_px(page) == 60 and "quality" in page.inner_text("#gz-status").lower(), page.inner_text("#gz-status"))
        page.click('[data-gz="mock:none"]'); page.evaluate("document.querySelector('[data-gz=\"adaptive\"]').checked")
        check("no data at all: normal view", digits_px(page) == 60)

        print("Live gaze through a scripted source")
        goto_cook(page)
        open_panel(page)
        page.evaluate("document.querySelector('[data-gz=\"adaptive\"]').click()")
        page.evaluate("GazeAdaptive.useScriptedSource().then(s => { window.__src = s; })")
        page.wait_for_function("window.__src")
        page.evaluate("GazeAdaptive.tracker.reset()")
        # 30 s of virtual time: eight alternating looks, four at the timer
        page.evaluate("""(() => {
          const tr = GazeAdaptive.tracker; let t = 10000;
          const c = (id) => { const r = document.querySelector('[data-gaze-region="' + id + '"]').getBoundingClientRect(); return {x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2}; };
          const look = (id, ms) => { for (let e = 0; e < ms; e += 33) { t += 33; tr.feed(Object.assign({t, valid: true}, c(id))); } };
          for (let i = 0; i < 6; i++) { look('instruction', 2200); look('timer', 1100); look('ingredients', 1500); }
        })()""")
        sm = page.evaluate("GazeAdaptive.summary()")
        check("live summary: timer visits and dwell are counted", sm["regions"]["timer"]["visits"] == 6 and sm["regions"]["timer"]["dwellMs"] > 6000, sm["regions"]["timer"])
        check("live summary: valid tracking time is counted", sm["validMs"] > 25000, sm["validMs"])
        check("live record text is shown in the panel", "Timer region | 6 visits" in page.inner_text("#gz-record") or page.wait_for_function("document.getElementById('gz-record').textContent.includes('Timer region | 6 visits')", timeout=2000))
        next_step(page)
        check("real live data (not a sample) enlarges the timer at the next step", digits_px(page) == 112, digits_px(page))
        page.evaluate("document.body.classList.contains('gz-debug')")
        # scrolling moves the regions: the tracker must read them again
        page.evaluate("GazeAdaptive.tracker.reset()")
        pt = page.evaluate("(() => { const r = document.querySelector('[data-gaze-region=timer]').getBoundingClientRect(); return {x:(r.left+r.right)/2, y:(r.top+r.bottom)/2} })()")
        page.evaluate("window.scrollBy(0, 300)")
        inside_after = page.evaluate("GazeAdaptive.tracker.hit(%s, %s)" % (pt["x"], pt["y"]))
        check("after a scroll the same screen point is not the timer any more (or is, only if the page could not scroll)", inside_after != "timer" or page.evaluate("window.scrollY") == 0, inside_after)

        print("Camera path with the fake WebGazer: calibration, check, camera problems")
        goto_cook(page)
        open_panel(page)
        page.click('[data-gz="start-camera"]')
        page.wait_for_selector(".gz-overlay .gz-dot")
        check("calibration shows 9 dots", page.locator(".gz-overlay .gz-dot").count() == 9)
        for i in range(9):
            dot = page.locator(".gz-overlay .gz-dot").nth(i)
            for _ in range(5):
                dot.click()
        page.wait_for_selector(".gz-dot.look", timeout=8000)
        page.evaluate("webgazer.__followDots(true)")
        page.wait_for_function("!document.querySelector('.gz-overlay')", timeout=30000)
        page.evaluate("webgazer.__followDots(false)")
        check("accuracy check finished and rated good", page.evaluate("GazeAdaptive.state.quality") == "good", page.evaluate("GazeAdaptive.state.quality"))
        check("tracking is on and the panel says so", page.evaluate("GazeAdaptive.state.tracking") and "Accuracy check: good" in page.inner_text("#gz-status"), page.inner_text("#gz-status"))
        page.evaluate("window.__hfrcSamples=0;addEventListener('hfrc:gaze-sample',()=>window.__hfrcSamples++);webgazer.__emit(500,400)")
        page.wait_for_function("window.__hfrcSamples>0")
        check("calibrated browser gaze samples reach the integration heatmap", page.evaluate("window.__hfrcSamples>0"))
        page.evaluate("document.querySelector('[data-gz=\"stop\"]').click()")
        check("stopping tracking turns it off", not page.evaluate("GazeAdaptive.state.tracking"))

        busy = ctx.new_page()
        busy.add_init_script("navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('in use', 'NotReadableError'));")
        busy.on("pageerror", lambda e: errors.append(str(e)))
        goto_cook(busy)
        open_panel(busy)
        busy.evaluate("document.querySelector('[data-gz=\"adaptive\"]').click()")
        busy.click('[data-gz="start-camera"]')
        busy.wait_for_function("document.getElementById('gz-status').textContent.toLowerCase().includes('busy')", timeout=5000)
        check("camera busy (another app has it): clear message, no tracking", not busy.evaluate("GazeAdaptive.state.tracking"))
        next_step(busy)
        check("camera unavailable: normal view and the cooking screen still works", digits_px(busy) == 60 and busy.locator("#timer-toggle").count() == 1)
        busy.close()

        denied = ctx.new_page()
        denied.add_init_script("navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('no', 'NotAllowedError'));")
        goto_cook(denied); open_panel(denied)
        denied.click('[data-gz="start-camera"]')
        denied.wait_for_function("document.getElementById('gz-status').textContent.toLowerCase().includes('permission')", timeout=5000)
        check("camera permission refused: clear message", True)
        denied.close()

        print("Everything else on the cooking screen still works with the panel there")
        goto_cook(page)
        page.evaluate("stp(1)"); page.wait_for_selector("#app .cook")
        check("Next step works", page.evaluate("S.step") == 1)
        page.evaluate("setStepLanguage('ar')"); page.wait_for_selector("#app .cook")
        check("language switch re-renders without a boundary change", page.locator(".gaze-panel").count() == 1)
        page.evaluate("document.querySelector('#timer-minutes').value=0;document.querySelector('#timer-seconds').value=5;updateTimerDuration()")
        page.click("#timer-toggle")
        page.wait_for_function("S.run===true")
        check("timer starts", True)
        page.evaluate("go('dashboard')")
        page.evaluate("S.cur=1;go('cook')")
        page.wait_for_selector("#app .cook")
        check("leaving and returning keeps one panel", page.locator(".gaze-panel").count() == 1)

        print("Persistent component attention and adaptive ordering")
        prefs = ctx.new_page()
        prefs.goto(f"http://127.0.0.1:{PORT}/")
        prefs.wait_for_function("typeof loadUser==='function' && typeof GazeAdaptive==='object'")
        prefs.evaluate("loadUser('Guest');S.view='browse'")
        make_catalog = """(() => {
          const catalog=document.createElement('div');catalog.id='online-recipe-cards';
          catalog.style.cssText='position:fixed;left:20px;top:100px;width:280px;z-index:60';
          const low=document.createElement('div');low.className='card';low.textContent='Low attention card';
          const high=document.createElement('div');high.className='card';high.textContent='High attention card';
          catalog.append(low,high);document.getElementById('app').appendChild(catalog);window.__heatCatalog=catalog;window.__highCard=high;
        })()"""
        # adaptive-layout.js now owns card ordering and integration.js's legacy sorter stands down;
        # switch the flag off here so this block keeps covering the legacy fallback path.
        prefs.evaluate("window.__hfrcAdaptiveLayoutActive=false")
        prefs.evaluate(make_catalog)
        prefs.click("#gaze-adapt-toggle")
        for _ in range(10):
            prefs.evaluate("""(() => {
              const r=window.__highCard.getBoundingClientRect();
              dispatchEvent(new CustomEvent('hfrc:gaze-sample',{detail:{x:r.left+r.width/2,y:r.top+r.height/2,valid:true}}));
            })()""")
            prefs.wait_for_timeout(260)
        check("attention on a non-cooking page is scored and orders recipe cards",
              prefs.locator("#online-recipe-cards > :first-child").inner_text() == "High attention card")
        prefs.reload()
        prefs.wait_for_function("typeof loadUser==='function' && typeof GazeAdaptive==='object'")
        prefs.evaluate("loadUser('Guest');S.view='browse'")
        prefs.evaluate("window.__hfrcAdaptiveLayoutActive=false")
        prefs.evaluate(make_catalog)
        prefs.wait_for_timeout(200)
        check("adaptive preference and card order persist after reload",
              prefs.locator("#gaze-adapt-toggle").get_attribute("aria-pressed") == "true"
              and prefs.locator("#online-recipe-cards > :first-child").inner_text() == "High attention card")
        prefs.click("#gaze-adapt-toggle")
        prefs.close()

        print("Gaze lab page")
        lab = ctx.new_page()
        lab.on("pageerror", lambda e: errors.append(str(e)))
        lab.goto(f"http://127.0.0.1:{PORT}/gaze-lab")
        lab.click("#b-mouse")
        lab.wait_for_function("!document.querySelector('#b-stop').disabled")
        box = lab.locator("#r-timer").bounding_box()
        for i in range(30):
            lab.mouse.move(box["x"] + box["width"] / 2 + (i % 3), box["y"] + box["height"] / 2)
            lab.wait_for_timeout(33)
        lab.wait_for_timeout(700)
        txt = lab.inner_text("#live-rows")
        check("lab: mouse practice counts timer dwell and a visit", re.search(r"timer\s+1\s+[0-9.]+", txt) is not None and not txt.startswith("instruction\t1"), txt)
        check("lab: rectangles are shown", "scrollY" in lab.inner_text("#rects"))
        lab.close()

        print("Server")
        import urllib.request, urllib.error
        def code(path):
            try:
                return urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=3).status
            except urllib.error.HTTPError as e:
                return e.code
        check("eyegaze scripts are served", code("/eyegaze/gaze-core.js") == 200 and code("/eyegaze/adaptive-view.js") == 200)
        check("other files are refused", code("/eyegaze/..%2f..%2frun.py") == 404 and code("/eyegaze/nothing.js") == 404 and code("/eyegaze/vendor/") == 404)
        check("no page errors in the browser", not errors, "; ".join(errors[:3]))
        browser.close()
    server.shutdown()
    print(f"{sum(results)} / {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()