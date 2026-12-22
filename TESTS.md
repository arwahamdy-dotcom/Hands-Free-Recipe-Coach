# Recipe Coach | Release checks

## Reproduce the automated checks

Stop the app first. From this folder, run `zsh Start.command test` on macOS or `Start_Windows.bat test` on Windows. An existing project environment can use `python run.py test`. Install Node.js to include the two JavaScript test groups. For camera simulation run the launcher with `--demo`. That mode uses scripted hands and colour checks. Normal startup loads the custom model.

## What was checked

- Local macOS environment with Python 3.11, MediaPipe 0.10.14 and Ultralytics 8.4.245. The test suite covers gesture recognition, tracking, voting, simulated Bluetooth, database operations, face matching logic, wrist and utensil actions, local sockets, gaze logic and profile synchronization.
- The model smoke test loads the 78-class detector, ByteTrack, YOLO11n and YOLO11n-pose, and both face networks. It uses a blank frame and a simulated hand region.
- Chrome with scripted input exercised guest login, recipe selection, manual confirmation, rescan feedback, step changes, pause and resume, and both final ratings. A repeated chili powder image exercised tracking, the nine occlusions and the explanation display. The checklist retained detected and manually checked items after blank frames.
- Circle tests use eight scripted paths per condition at 15 or 30 frames per second. Regular loops scored 8/8 before and after. Slower loops scored 4/8 before and 8/8 after. Loops interrupted by a brief loss of landmarks scored 0/8 before and 8/8 after. Neither configuration fired on the 32 negative examples. These are synthetic checks. They do not estimate real user accuracy.

## Before presenting

1. On the target computer, try guest mode and then a consenting test profile. Confirm registration, recognition, restart and saved progress.
2. Try Circle in both directions. Check that pointing, scrolling and partial loops do not trigger a rescan. Try both thumbs at the end of a recipe.
3. Show a supported ingredient on a counter and in a hand. Move it, cover it briefly, remove it and try Undo. Verify a manual check for an unsupported ingredient.
4. Try safe utensil motions, wrist motions, step language, timer sound, and optional gaze calibration. Verify Bluetooth and Spotify separately if used.

Windows installation, physical devices, live gesture accuracy, user-specific face recognition and online services require testing on the intended computer.
