# Eye Gaze and Adaptive View (Members 4 and 5)

Browser-only eye tracking (WebGazer.js) on the existing cooking screen, and one adaptive change: **larger timer digits**
after the cook repeatedly looks back at the timer. Tracking is opt-in and video stays in the browser. The optional
heatmap export stores a page screenshot and gaze points on this computer when you save or change views.

## Try it in two minutes
1. Start the app: `python run.py --no-bluetooth --no-browser`, open <http://127.0.0.1:8000>, **Continue as guest**.
2. Pick a recipe, start cooking, scroll to **Eye gaze & Adaptive View (optional)** at the bottom of the cooking screen.
3. Tick **Adaptive View**, open **Study tools**, press **Timer looked at often** (a sample summary), then go to the **next step**: the timer digits are larger.
   Press **Few timer looks** or **Low tracking quality** and go to the next step: normal size.
4. Real tracking: **Start eye tracking** (camera + calibration) or **Practice with mouse** (mouse pointer = gaze, no camera).
5. Calibration and region accuracy have their own page: <http://127.0.0.1:8000/gaze-lab> (**Gaze lab**).

## Files
| Path | Owner | What it is |
| --- | --- | --- |
| `web/eyegaze/gaze-core.js` | 4 + 5 | Pure logic: region dwell and visit counting, valid tracking time, the Adaptive View rule, accuracy helpers. Runs in Node too. |
| `web/eyegaze/gaze-source.js` | 4 | Gaze sources (`WebGazerSource`, `MouseSource`, `ScriptedSource`), camera error states, calibration and validation screens. |
| `web/eyegaze/gaze-lab.html` | 4 | Stand-alone page: camera, calibration, accuracy check on new targets, region test with CSV/JSON export, live summary, region rectangles. |
| `web/eyegaze/adaptive-view.js` | 5 | The cooking-screen part: three marked regions, opt-in panel, step-boundary rule, larger digits, study tools, session log. |
| `integration/hub.py` | 3 | Two small additions: serves `/eyegaze/*` and `/gaze-lab`, and adds three `<script>` tags to the page. `web/index.html` is not edited. |
| `eyegaze/study/` | 5 + 4 | Task script and two CSV sheets for the pilot. |
| `eyegaze/test_gaze_core.js`, `eyegaze/test_adaptive_e2e.py` | 4 + 5 | Automated checks (below). |

WebGazer is loaded from `web/eyegaze/vendor/webgazer.js` if you put a copy there (works offline), otherwise from
`https://webgazer.cs.brown.edu/webgazer.js`, then from jsDelivr (`webgazer@3.5.3`). Camera access needs `localhost`/`127.0.0.1` (a secure context).

## The three regions (shared IDs)
`instruction` (step text), `ingredients` (ingredient list with edited amounts), `timer` (the whole step-timer block).
They are plain DOM elements with `data-gaze-region="..."`; their rectangles are read again for **every gaze sample**, so scrolling and resizing are handled.
The ingredient region is added to the cooking screen only while the study is on (tracking, Adaptive View, or a sample summary); it replaces the
"Adjusted ingredient amounts" box while visible (the same amounts are in it).

## Handoff record (Member 4 -> Member 5)
```json
{"schema":"gaze-summary/1","regions":{"instruction":{"visits":6,"dwellMs":12000},"ingredients":{"visits":2,"dwellMs":3000},"timer":{"visits":4,"dwellMs":3200}},
 "outsideMs":0,"validMs":25000,"trackedMs":27000,"validRatio":0.926,"samples":800,"missedSamples":60}
```
Shown in the panel as `Timer region | 4 visits | 3.2 seconds of dwell time | 25 seconds of valid tracking` (the plan's example).
* **Valid sample**: WebGazer returned a point inside the window. Time between two samples is credited only if the gap is at most 250 ms (tracking lost = no credit).
* **Visit**: gaze stays in a region at least 120 ms; it ends after 250 ms outside it (or when tracking is lost). This stops border jitter from counting as visits.
* **Dwell**: valid time spent in the region. Gaze on screen but in no region is `outsideMs`. Padding of 24 px around each region allows for gaze error.

## The Adaptive View rule (starting values, tune after the calibration pilot)
Evaluated **only at a step boundary** (new step, or entering the cooking screen), never mid-step:
timer visits >= 3 **and** timer dwell >= 2 s **and** valid tracking >= 15 s **and** valid ratio >= 0.6 **and** calibration not "poor"  ->  digits 60 px -> 112 px.
Anything else, including no camera, low quality, Adaptive View off, or a stopped tracker, keeps (or restores) the normal view. The timer's height is reserved
while Adaptive View is on, so **no button or field moves** when the digits change. The numbers are editable in **Study tools** and in `GazeCore.TRIGGER_DEFAULTS`.
The rule uses cumulative numbers since tracking started; **Recalibrate** or **Stop** resets them.

## Calibration and accuracy
Calibration: 9 dots, 5 clicks each (WebGazer learns from clicks). Check: 5 **different** positions, look only. Rating from the average error as a share of
the screen width: good <= 10 %, ok <= 18 %, otherwise poor (needs data for at least 75 % of the targets). These cut-offs are also pilot values.
Camera problems get their own message: permission refused, camera busy (another app, e.g. the Python hand-gesture worker, holds it), no camera, tracker not loadable.

## Gaze and hand gestures on one webcam (checkpoint 3 of the plan)
The browser tracker and `camera_worker.py` both want the webcam. Chrome on macOS usually lets both open it; on Windows the second app often gets
"camera busy", and the page then says so and keeps the normal view. **This is not solved here and needs a real laptop to test.** Findings to record in `results_sheet.csv`:
which laptop/OS, which opened first, whether both ran, any gesture lag. If they conflict, the shared path to try is one capture loop that feeds both
(for example the worker serving a clean, un-annotated frame stream that the page turns into a video track). Today `/frame.jpg` carries the hand skeleton and boxes, which is **not** suitable for gaze.

## Checks
```bash
node eyegaze/test_gaze_core.js          # 32 logic checks, no browser
python eyegaze/test_adaptive_e2e.py     # 38 browser checks (needs Playwright + Chromium); fake WebGazer and fake camera
python integration/test_integration.py  # the original socket test, extended for the new files
```
Not covered by automated checks (needs people and a real webcam): real WebGazer accuracy, lighting and head-movement behaviour, gaze + gestures together, the usability comparison.

## Local heatmap exports
The browser sends valid gaze samples from WebGazer to the integration heatmap, which keeps page-coordinate points and a recent page screenshot in memory. A view or recipe change saves a heatmap when that group has at least 10 samples; **Save heatmaps** retries any unsaved groups. The hub creates PNG overlays under `data/heatmaps/<user>/<timestamp>/<view>.png` on the same computer. These screenshots and gaze points are not uploaded to an external service. Export needs enough local disk space and the page screenshot must be capturable by html2canvas.
