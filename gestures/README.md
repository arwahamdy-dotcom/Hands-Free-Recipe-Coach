# Hands-Free Recipe Coach - gesture recognition (all 8 gestures)

Python 3.9 - 3.12. Install once:

    pip install -r requirements.txt

## Files

| File | What it is |
|---|---|
| `gesture_config.py` | **Every tunable number**, with a comment each. Edit this, nothing else, to tune. |
| `gesture_logic.py` | **All gesture rules.** No camera code. Input: 21 landmarks + time. Output: events. This is the file to port to the browser. |
| `gesture_app.py` | The webcam window, drawing, log and output. Run this. |
| `gesture_eval.py` | Guided hit-rate test, confusion matrix, 2-minute false-positive test, report tables. |
| `test_receiver.py` | Prints the messages sent with `--send` (for your socket teammates). |
| `test_engine.py`, `test_eval.py`, `test_app_smoke.py` | Offline tests with scripted fake hands. No camera needed. |
| `simhand.py`, `fake_camera.py` | Helpers for those tests. |

## 1. Try it (hands only: no keyboard, no mouse)

    python gesture_app.py

The window shows your hand, the pose, the pointer and the debug numbers (always on).
The program reads **no keys at all**. Stop it with Ctrl+C in the terminal, or use
`python gesture_app.py --seconds 60` to make it stop by itself.

In this standalone test every gesture is allowed from the start (`ALLOWED_ON_START` in
`gesture_config.py`), so thumbs up/down work at any time. The website sets the real
per-screen list later through `engine.allowed`.

Everything fired, blocked, rejected (with the reason) or cancelled goes to `event_log.csv`.

## 2. Check on your real hand - the numbers I could only estimate

| Gesture | Do this | The number should be |
|---|---|---|
| Open palm | flat, upright, still | palm spread < 0.20, palm drift < 0.08, palm upright > 1.3 |
| Thumbs up/down | fist, thumb out | thumb out > 0.40, thumb vert < -0.40 (up) / > +0.40 (down) |
| Pinch | point first, then touch thumb and index | pinch dist < 0.30, index reach > 0.55 |
| Swipe | open hand, sweep | swipe travel bar reaches full |
| Circle | point, draw a circle about 5-12 cm wide, then pause | "last stroke" line: turn 290-460, gap < 0.5, score > 0.76 |

If a gesture does not fire, send me the numbers on that line.

## 3. Tuning cheat sheet (all in `gesture_config.py`)

| Problem | Change |
|---|---|
| Swipe too hard / too easy | `SWIPE_DIST_HANDS` (2.5) |
| Circle rejected: "low match score" | lower `CIRCLE_MIN_SCORE` (0.76) |
| Circle rejected: "not a full loop / loop not closed" | lower `CIRCLE_MIN_TURN`, raise `CIRCLE_MAX_GAP` |
| Circle never starts | lower `CIRCLE_START_SPEED` |
| Pause fires by accident | lower `PALM_STILL_START`, raise `HOLD_PAUSE` |
| Pinch fires when making a fist | raise `PINCH_MIN_REACH_START` |
| Thumbs not recognised | `THUMB_OUT_START`, `THUMB_VERT_START` |

## 4. Tests for the report

    python gesture_eval.py --condition normal                    # 20 attempts x 8 gestures (no keys: each block starts after a countdown; Ctrl+C stops)
    python gesture_eval.py --condition dim
    python gesture_eval.py --condition far
    python gesture_eval.py --condition normal --hand left
    python gesture_eval.py --condition wet-hands                 # optional
    python gesture_eval.py --false-positive --condition normal   # 2 min, goal: 0
    python gesture_eval.py --summary                             # tables -> eval_results/summary.md

## 5. Messages for the rest of the system

    {"gesture": "select", "risky": false}     Pinch and Hold
    {"gesture": "swipe_right"}  {"gesture": "swipe_left"}
    {"gesture": "thumbs_up"}    {"gesture": "thumbs_down"}    {"gesture": "circle"}
    {"status": "hand_tracked"}  {"status": "hand_lost"}  {"status": "hand_lost_long"}
    {"status": "gestures_paused"}  {"status": "gestures_resumed"}

Printed as JSON, and with `--send HOST:PORT` also sent as one UDP datagram each.
Point is continuous: use the pointer position from `GestureEngine.update(...).pointer`.
The website decides which gestures a screen offers: set `engine.allowed`.
The circle-template recorder (`engine.record_circle_template()`) still exists in the engine but has no key; call it from code if you want it.

## 6. Porting to the browser

`gesture_logic.py` uses only numbers, lists and time. Port it function by function.
MediaPipe Tasks (JavaScript) gives the same 21 landmarks. Pass the frame `aspect` (width / height).
Replace the DollarPy call (`dollar_match`) with a JavaScript $P recognizer; the geometry checks
around it are plain math and port as they are.

## Known limits

- A hand swaying less than about 0.3 hand sizes counts as "still" (can pause).
- A hand-drawn pentagon or hexagon is accepted as a circle (it is nearly one).
- The circle check takes about 40 ms once per stroke (a one-frame pause).
- Palm-facing-the-camera is not checked (2D landmarks cannot tell front from back).