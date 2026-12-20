"""
Browser checks for the study layer added to the Eye Gaze work (Members 4 and 5):
web/eyegaze/adaptive-layout.js (evidence-based reordering) and web/eyegaze/study.js
(conditions, task logging, questionnaires, CSV).

Serves the page with the REAL hub HTTP code (no camera, no Bluetooth), replaces WebGazer with a
small fake, and drives a whole session: three conditions x three tasks + questionnaires.

    python eyegaze/test_study_kit.py
"""
import sys
import threading
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "integration"))
try:
    import websockets  # noqa: F401
except ImportError:                           # the page server does not need it
    stub = types.ModuleType("websockets")
    stub.ConnectionClosed = Exception
    sys.modules["websockets"] = stub

import config as C          # noqa: E402
import hub as hubmod        # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

PORT = 18010
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))


FAKE_WEBGAZER = """
window.webgazer = (() => { let fn = null;
  const wg = {
    saveDataAcrossSessions(){return wg}, setRegression(){return wg}, showVideoPreview(){return wg},
    showPredictionPoints(){return wg}, showFaceOverlay(){return wg}, showFaceFeedbackBox(){return wg},
    applyKalmanFilter(){return wg}, clearData(){},
    setGazeListener(f){ fn = f; return wg }, clearGazeListener(){ fn = null },
    async begin(){ return wg }, end(){}, pause(){}, resume(){},
    __emit(x, y){ if (fn) fn({x, y}, 0) },
  }; return wg; })();
"""


def start_server():
    C.HTTP_PORT = PORT
    server = hubmod.Hub().make_http()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main():
    server = start_server()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        context.add_init_script(FAKE_WEBGAZER)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(f"http://127.0.0.1:{PORT}/")
        page.wait_for_function("typeof loadUser==='function'")
        page.evaluate("loadUser('Guest')")

        print("The new files are loaded by the page")
        check("adaptive-layout.js is active", page.evaluate("typeof window.GazeAdaptiveLayout === 'object'"))
        check("study.js is active", page.evaluate("typeof window.GazeStudy === 'object'"))
        check("the study panel is on the page", page.is_visible("#hfrc-study-panel"))
        check("the adaptive layout panel is on the page", page.is_visible("#hfrc-layout-panel"))

        print("Reordering needs evidence, respects its limits, and can be undone")
        page.evaluate("go('browse')")
        order = page.evaluate("""() => {
          const host = document.createElement('div');
          host.id = 'test-panels'; host.dataset.gazeGroup = 'test-panels';
          host.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:20px';
          ['Timers','Ingredients','Tips','History'].forEach((label, i) => {
            const d = document.createElement('section');
            d.dataset.reorderable = 'true'; d.dataset.gazeId = 'panel-' + label.toLowerCase();
            d.innerHTML = '<h3>' + label + '</h3><p>body ' + i + '</p>';
            host.appendChild(d);
          });
          document.querySelector('#app').appendChild(host);
          return Array.from(host.children).map(c => c.querySelector('h3').textContent);
        }""")
        seed = """(sessions) => {
          const L = window.GazeAdaptiveLayout; L.beginPage();
          const prio = {};
          ['panel-timers','panel-ingredients','panel-tips','panel-history'].forEach((id, i) => {
            prio[id] = {sum: i === 3 ? 10 : 2, n: sessions};
          });
          localStorage.setItem('hfrc_layout_' + L.state.participant + '_' + L.state.pageKey, JSON.stringify(prio));
          L.beginPage();
          return L.apply();
        }"""
        moves2 = page.evaluate(seed, 2)
        check("two sessions of evidence move nothing", len(moves2) == 0, moves2)
        moves3 = page.evaluate(seed, 3)
        after = page.evaluate("Array.from(document.getElementById('test-panels').children).map(c=>c.querySelector('h3').textContent)")
        check("three sessions of evidence move the most-attended panel up", len(moves3) == 1, moves3)
        check("the right panel moved", after[0] == "History", after)
        check("the other panels keep their order", after[1:] == ["Timers", "Ingredients", "Tips"], after)
        check("the move limit is 1-2 per visit", page.evaluate("window.GazeAdaptiveLayout.CFG.maxMoves") == 2)
        reset = page.evaluate("() => { window.GazeAdaptiveLayout.resetLayout(); return Array.from(document.getElementById('test-panels').children).map(c=>c.querySelector('h3').textContent); }")
        check("reset layout restores the original order", reset == order, (reset, order))

        page.evaluate("S.cur=1;S.step=0;go('cook')")
        page.wait_for_selector("#app .cook")
        nav_before = page.evaluate("Array.from(document.querySelectorAll('nav button, header button')).map(b=>b.textContent.trim()).join('|')")
        steps_before = page.evaluate("Array.from(document.querySelectorAll('#app .cook li')).map(b=>b.textContent.trim()).join('|')")
        page.wait_for_timeout(2200)
        nav_after = page.evaluate("Array.from(document.querySelectorAll('nav button, header button')).map(b=>b.textContent.trim()).join('|')")
        steps_after = page.evaluate("Array.from(document.querySelectorAll('#app .cook li')).map(b=>b.textContent.trim()).join('|')")
        check("navigation is never reordered", nav_before == nav_after)
        check("recipe steps are never reordered", steps_before == steps_after)

        print("A whole session: three conditions, three tasks, a questionnaire each")
        page.evaluate("window.GazeStudy.start('P01')")
        page.wait_for_timeout(400)
        seen = []
        for _ in range(3):
            seen.append(page.evaluate("window.GazeStudy.state.condition"))
            for _ in range(3):
                page.evaluate("window.GazeStudy.finishTask('done')")
                page.wait_for_timeout(750)
            page.wait_for_selector("#hfrc-study-overlay", state="visible", timeout=5000)
            for i in range(10):
                page.check(f"input[name='sus{i}'][value='4']")
            page.click("#hfrc-q-save")
            page.wait_for_timeout(600)

        rows = page.evaluate("window.GazeStudy.rows()")
        check("one row per participant x condition x task", len(rows) == 9, len(rows))
        check("the conditions ran in a counterbalanced order", seen == ["A", "B", "C"], seen)
        check("SUS score saved on every row", all(r["sus_score"] not in ("", None) for r in rows))
        check("NASA-TLX saved on every row", all(r["tlx_mean"] not in ("", None) for r in rows))
        check("condition flags saved (adaptive / reorder / simplified)",
              all(r["adaptive_enabled"] in (0, 1) and r["reorder_enabled"] in (0, 1) and r["simplified"] in (0, 1) for r in rows))
        check("the session is marked finished", page.evaluate("window.GazeStudy.state.finished"))
        csv = page.evaluate("window.GazeStudy.csv()")
        header = csv.splitlines()[0].split(",")
        check("the CSV has the columns analysis/analyze.py reads",
              all(c in header for c in ["participant_id", "condition", "task_id", "completion_time_ms",
                                        "errors", "time_to_target_ms", "sus_score", "tlx_mean"]), header)
        check("the CSV has a header plus nine rows", len(csv.strip().splitlines()) == 10, len(csv.strip().splitlines()))

        print("Everything that already worked still works")
        check("no page errors", not errors, errors[:3])
        check("the original gaze panel is still there", page.evaluate("!!window.GazeAdaptive"))
        browser.close()
    server.shutdown()
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
