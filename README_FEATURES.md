# Face ID, $1 action recognition and the database (my part of Phase IV)

## 1. Capture User ID using Face Identification
Files: `integration/face_id.py`, `vision_extras.py`, `download_models.py`, `profile_sync.js`, `db.py`

1. **Once:** `python integration/download_models.py` (YuNet detector + SFace embedding, ~40 MB, from the OpenCV model zoo).
   Check on your laptop: `python integration/face_id.py check`.
2. **Register:** on the login / "Who is cooking today?" screen tick the consent box, type your name, press *Register my face*.
   8 samples are taken (the app rejects a passer-by or a second person in view). Only 128-number embeddings are stored (no photos).
3. **Login:** on the login screens the camera worker compares the face with the stored embeddings every 0.5 s.
   The same person must win 5 of the last 8 attempts and beat the runner-up by a margin; then `{"user": ...}` is sent and
   the page opens **that cook's dashboard with their saved recipes, history and the "Resume cooking" card**.
   Unknown face / no models / no camera: the page keeps offering Bluetooth, a profile and Guest.
4. **Privacy:** `python integration/db.py forget-face NAME` deletes a face, `delete-user NAME` deletes everything.
   Say in the report: this is a convenience login, not security (a photo can fool it), and describe the consent step.

Lab 6 only detected faces (Haar cascade) and described them (DeepFace.analyze); identification needs embeddings + matching, which is what `face_id.py` adds.
Tune `COSINE_THRESHOLD` / `MARGIN` on your own 5 users and report the numbers.

## 2. Action recognition with $1 for Objects and Skeleton
Files: `integration/action_recognizer.py`, `yolo_tracker.py`, `action_eval.py`, `vision_extras.py`

* A real **$1 recogniser** (resample 64 points, rotate by indicative angle, scale, centre, golden-section search +-45 deg).
* **Skeleton** stroke = path of the wrist (MediaPipe landmark 0; optional YOLO11-pose with `--pose`).
* **Object** stroke = path of the centre of a tracked spoon / knife / bowl ... (YOLO11 + ByteTrack with `--yolo`; `pip install ultralytics`).
* MediaPipe is **kept** for the pointer, pinch-and-hold and the 8 gestures (YOLO has no finger points); $1 adds the actions:

| source | shape | action | on the cooking screen |
|---|---|---|---|
| object | circle | stir | repeat the step (same as Circle) |
| object | zig-zag / back-and-forth | chop | next step |
| skeleton | tick | confirm | "yes" to a question |
| skeleton | zig-zag / back-and-forth | wave | previous step |

* A stroke is accepted only if score >= 0.85, clearly better than the best *different* action, and the cooldown has passed.
  Every stroke (accepted or rejected) is logged in table `action_events` -> `python integration/db.py actions`.
* A pointing / pinching hand, or a hand right after a gesture fired, never produces an action.
* `python integration/action_eval.py` prints a confusion matrix on synthetic strokes (bugs and settings only).
  **Report accuracy from real recordings of 5 users**; templates recorded per user go in `action_templates` (`db.save_action_template`).

## 3. Database
`integration/data/recipe_coach.db` (SQLite, standard library). Tables: `users`, `face_templates`, `profile_state`, `action_events`, `action_templates`.
Recipes are stored by recipe id, not by position. The page saves the profile (saved recipes, history, cooking step) when it
changes and every 3 s while cooking. The three demo cooks are seeded only into an empty database.

## Tests
`python run.py test` (or `python integration/test_features.py`): 57 offline checks (+ 11 for the page script, `node integration/test_profile_sync.js`) for the database, face matching / voting /
enrolling / login flow (stand-in embedder), $1 and the worker chain, and the hub messages.

## NOT yet verified (needs your laptop)
* The real YuNet/SFace models and a real webcam (this build had no internet and no camera): run `face_id.py check`, register, log in.
* `profile_sync.js` inside a real browser (it is tested against a stub page only: profile load, save, early login, actions; the panel layout and the camera picture are not seen).
* YOLO11 with `--yolo` / `--pose`.
* Accuracy numbers on real users.
