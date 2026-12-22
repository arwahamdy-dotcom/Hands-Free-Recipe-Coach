# Hands-Free Recipe Coach | Integrated camera

Extract the whole folder before starting. Close other camera apps. Use Python 3.11.
On macOS open Start.command. On Windows run Start_Windows.bat. On a fresh computer allow the first launch to install dependencies from the internet. The launchers skip Bluetooth scanning. To enable it, use the project environment and run `python run.py`.

The local page opens at http://127.0.0.1:18003. Allow camera access. Close the server with Ctrl+C in the terminal when finished. The hidden preview button only hides the video.

1. Use Guest or register a face with consent. A portable copy starts with a fresh database. The original local database is separate.
2. From the dashboard open **Camera Ingredient Check**. Hold an item steady for at least three frames. Try chili powder in a dish or an onion. The camera shows all recognized classes with an ID on each visible object.
3. Select **Shakshuka**. You can add **Chili powder** on the details page. Press **Start Ingredient Check**. The list checks all recipe items including additions. A green match requires confidence of at least 60%. Confirm uncertain or unsupported ingredients manually. Camera and manual confirmations stay checked for this recipe during the current cooking session. Undo blocks an incorrect match until you explicitly confirm or scan again. Only current boxes appear on the video. **Scan again** clears tracking history and preserves checked items. Finishing, signing out or refreshing clears the checklist.
4. Press **Continue**, then **Start Cooking**. Ingredient tracks run alongside the existing utensil and wrist action channels. Track IDs restart for each new screen or scan. After a pause, let the tracker acquire the ingredient again.

## What runs

- One shared camera supplies MediaPipe, face login on login/profile screens, and YOLO26s Original on the camera check and cooking screens. No second OpenCV window is needed.
- The live detector uses 640 pixels and confidence 0.10. ByteTrack links boxes. The last five observations vote by summed confidence for each track. Three consecutive observations are required. “Voted” indicates that the displayed class differs from the current raw prediction. The percentage shown for a matching prediction is its model confidence. These are provisional predictions, not verified ingredient identities.
- YOLO11n tracks utensils for the $1 object stroke. YOLO11n-pose and MediaPipe supply wrists for the skeleton stroke. Run with --no-actions-yolo for a slower computer only if you can skip the utensil and YOLO pose channels.
- If the custom weights cannot load, the page reports manual mode. The scripted --demo uses simulated hands and the legacy colour check, not real YOLO. Use normal mode for the demonstration.
- Run `python run.py test` for the regression suite with local ports 18003, 18768 and 15205–15207 available. The project includes model weights. Do not redistribute personal face templates, profiles or paired-device records.

## Hands-free checks and explanations

- Hold up an ingredient. When landmarks are available, Hand zoom runs a second detection pass near your hand. If your fingers are hidden, select Zoom center and move the item into the middle of the image. Tap Use auto hand zoom to return.
- Use Check manually for any item and Undo for incorrect matches. An unsupported ingredient can still be checked by hand.
- Point in the upper or lower fifth of the screen for about half a second without pinching. Move back to the middle to stop scrolling.
- Choose Explain beside a track while it is visible. The latest matching snapshot is analyzed locally using EigenCAM and nine gray-mask occlusions. Numbers measure changes in matched confidence in percentage points, not class probabilities. The analysis can briefly slow the video. No snapshots are written to disk.

## Hands-free controls

- Start with one tab. Extend just the index finger. Point at a highlighted navigation or checklist button for 1.15 seconds, then move away to rearm. Pinch for 0.6 seconds on other buttons, or 1.2 seconds on risky confirmations.
- Point at blank space near the top or bottom to scroll. Return to the middle to stop. Keep your fingertip away from the edges while drawing.
- Use an open hand to swipe horizontally. Browse changes categories, Details changes recipes, and Cooking changes steps. Try gestures in Gesture Help first.
- For Circle, extend only your index finger, keep the other fingers curled, draw one small loop and pause briefly. Try 1–2 seconds. Look for tips at the top if the loop is rejected. Circle rescans ingredients or repeats the current cooking instruction. The tutorial provides practice.
- Hold thumbs up or down for half a second to rate a finished recipe, respond to a yes/no prompt, or control music when Spotify is ready. These gestures retain their original functions.
- Hold a still open palm to pause. Hold it again for one second to resume. Close the previous version before testing the real camera.

## Portable setup

- A new installation creates its own local database. Keep the database, face templates, device records and event logs private. Share the clean ZIP only.
- On macOS, if Finder removed the executable flag, open Terminal in this folder and run `zsh Start.command`. On Windows use Python 3.11 with the Python launcher. Keep the terminal open. Follow your operating system's camera permission prompt.
- If the page says manual mode, check the terminal and the bundled models before the demonstration. The first model load can take a few seconds. If the camera is busy, close other camera apps. A second instance on the same ports will stop with a message.
- Read TESTS.md for the tested scope. The separate Unity AR scene is outside this folder.
