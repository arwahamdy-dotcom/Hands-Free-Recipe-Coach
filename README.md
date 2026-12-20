# Hands-Free Recipe Coach

Hands-Free Recipe Coach is a university project that guides a cook through a recipe with on-screen and spoken instructions, hand gestures, ingredient checking, and cooking timers. This team handoff contains the current local prototype, the original gesture and Bluetooth components, and the plan for the next two workstreams.

## Start here

Use **Python 3.11** and Chrome for the first run. Open a terminal in the extracted project folder, where `run.py` and `requirements.txt` are located.

### macOS

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py --no-bluetooth --no-browser
```

If you already have a working `recipe-coach` Conda environment, activate it and run the last command. Allow camera access for the app that launches Python, such as Terminal or VS Code, if macOS asks.

### Windows

In PowerShell, use the virtual environment's Python directly.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --no-bluetooth --no-browser
```

On either system, keep the terminal open, visit [the local app](http://127.0.0.1:8000), and choose **Continue as guest**. Press **Ctrl+C** in the terminal to stop. To try the interface with scripted camera input, add `--demo` to the launch command. To try another camera, add `--camera 1`.

The optional Bluetooth sign-up is a separate Windows flow. Pair a phone in Windows, run `python run.py signup` using the project environment, then start the app with `python run.py`. Sign-up creates the local profile file `bluetooth/users.json`. Keep that file on the device where it was created.

## A five-minute first run

1. Enter as a guest. Check the camera preview and try pointing or pinching in the gesture tutorial. Mouse and keyboard controls are available, including **Scroll up** and **Scroll down** buttons.
2. Open **Camera Ingredient Check** and choose **Shakshuka**. Change an amount and add an ingredient from the recipe details screen. Open the check, look for **Not scanned yet** before the first result, and try camera and manual confirmation.
3. Enter cooking mode. Switch the step text between **English** and **عربي**, use **Repeat step**, and advance to the next step. Check that edited amounts and custom ingredients appear in cooking mode.
4. Check the recommended timer. Set a short duration, such as 10 seconds, start it and listen for the finish chime. If audio is blocked, click or use the keyboard in the app once to enable browser audio.
5. Optionally open **Music**, turn on **Autoplay**, and load one of the Spotify selections. Start playback with a click if Chrome requires it. Public selections use the embedded player and can be tried without setting up Liked Songs.

## What has been built

| Area | Current behavior |
| --- | --- |
| Camera and controls | A mirrored camera preview and hand landmarks. A compact preview can be shown or hidden while browsing and cooking. The camera worker uses MediaPipe and the gesture engine, and the browser sends back which gestures each screen accepts. Camera recovery, mouse and keyboard fallback, and on-screen scroll controls were added during the integration. |
| Recipes | The original demo reused one cooking step list. The current flow shows the selected recipe's own ingredients and instructions. **Browse Recipes** combines bundled Arabic and Egyptian recipes with regional and international recipes from TheMealDB. Local suggestions pick breakfast before 11:00, lunch from 11:00 to 15:59, and dinner from 16:00. |
| Step language | The language switch changes the cooking instructions. Bundled recipes include Arabic text. Online recipes request Arabic translations through MyMemory and require internet access for the translation request. |
| Ingredient Check | A dedicated section lists selected recipes and camera-checkable ingredients. A scan starts pending and shows results when they arrive. The current camera detector uses color matching. Manual confirmation is available for uncertain, unmatched and custom items. |
| Ingredient edits and timer | Users can change amounts and add ingredients before cooking. The timer suggests a recipe or instruction-specific duration where available, with 20 minutes as the general fallback. Users can edit the time and hear a chime at the end once browser audio is enabled. A running timer stays attached to its original step. |
| Music | The cooking screen supports Spotify embeds, a queue, suggested playlists, and an Autoplay option. Spotify determines whether an embed can play a full track or a preview. Hand gesture pause and resume are still being validated on a real webcam. |
| Profiles | Guest Mode is the simplest handoff path. Optional Windows Bluetooth can select locally registered profiles. Favorites, history and cooking progress are held in browser memory and reset on refresh. |

## What is in the folder

| Path | Purpose |
| --- | --- |
| `run.py` and `requirements.txt` | Starts the app, camera and optional Bluetooth service. Lists Python dependencies. |
| `web/index.html` | Recipe browser, guest and profile views, cooking steps, ingredient edits, timer and music interface. |
| `web/spotify-library.js` and `web/spotify-callback.html` | Optional Spotify sign-in and saved tracks. |
| `gestures/` | Gesture recognition, hand tracking, scripted hand simulation, tests, and the gesture team's detailed README. |
| `bluetooth/` | Bluetooth discovery, profile registration and mocked Bluetooth tests. |
| `integration/hub.py`, `config.py`, `integration.js` | HTTP and WebSocket hub, shared settings, and browser integration for live previews, gestures and scanning. |
| `web/eyegaze/`, `eyegaze/` | Eye Gaze and Adaptive View prototype (WebGazer): gaze lab page, region tracking, larger timer digits, local screenshot heatmap exports, pilot task script and sheets. See [eyegaze/README.md](eyegaze/README.md). |
| `integration/camera_worker.py` and `ingredient_detector.py` | Capture and camera events, color-based ingredient checking, and the slot for optional trained YOLO weights. |
| `integration/arabic_recipes.py`, `regional_recipes.py`, `mealdb.py` | Bundled recipes, the active regional and international catalog and translation integration, and a smaller TheMealDB helper. |
| `integration/bluetooth_service.py`, `test_integration.py`, `ORIGINALS.sha256` | Bluetooth-to-hub bridge, socket integration test with a temporary fake profile, and checksums for the original team files kept in this distribution. |
| [Team implementation plan](docs/Hands-Free_Recipe_Coach_Team_Plan.pdf) | Five numbered roles, expected handoffs, tools, and first tests for Ingredient Check and Eye Gaze. |

The app runs on the same laptop as the browser. The camera and optional Bluetooth workers send events to the hub over local UDP. The hub serves pages and camera frames over HTTP port **8000** and sends gesture and profile updates over WebSocket port **8765**. The browser sends the current screen state back to the hub. The worker channels use UDP ports **5005–5007**.

## Optional Spotify Liked Songs

1. In your own Spotify developer app, register `http://127.0.0.1:8000/spotify/callback` as the redirect URI. Use an account allowed by that developer app. See [Spotify's development-mode requirements](https://developer.spotify.com/documentation/web-api/concepts/quota-modes).
2. Open Recipe Coach at [127.0.0.1](http://127.0.0.1:8000), then go to **Music → Spotify connection settings** and enter your app's public **Client ID**.
3. Select **Connect Spotify** and grant library access. Choose **Load** or **Queue** beside a liked song once the library appears. Use **Disconnect Spotify** to clear that connection.

The sign-in flow uses PKCE and keeps its tokens in browser session storage. The team copy starts without a Spotify session or a preconfigured personal Client ID. If the Liked Songs request returns an access error, use the built-in Spotify selections while checking the developer app's account access.

## Run the checks

From the project folder, with the environment active:

```bash
python gestures/test_engine.py
python gestures/test_eval.py
python bluetooth/test_bluetooth_login.py
python integration/test_integration.py
node eyegaze/test_gaze_core.js
python eyegaze/test_adaptive_e2e.py
```

In Windows PowerShell without an activated environment, substitute `.\.venv\Scripts\python.exe` for `python`. Stop the running app before the socket integration test so the test hub can use the local ports. The socket test uses scripted input and a temporary fake Bluetooth profile.

This handoff passed 66 gesture-engine checks, 10 gesture-evaluation checks, the mocked Bluetooth tests, and 17 socket integration checks. A simulated-camera Chrome run also verified Guest Mode, camera frames, scroll controls, ingredient edits, both step languages, and the timer chime.

The original stand-alone gesture smoke test can hang, which also stalls `python run.py test`. Use the separate commands above for this handoff. The real webcam, Windows phone discovery and a complete cross-device cooking run are separate manual checks.

## What is still open

1. **Train Ingredient Check.** Confirm the seven ingredient classes for Shakshuka and Egyptian Red Lentil Soup, gather and label images, train and evaluate the detector, then load the weights at `integration/models/ingredients.pt`. Verify false matches, missing or unclear ingredients, manual confirmation and a fresh rescan. The training dataset and model weights are still to be built.
2. **Run the Eye Gaze pilot.** The prototype is built (see [eyegaze/README.md](eyegaze/README.md)): the cooking screen has instruction, ingredient and timer regions, an opt-in **Eye gaze & Adaptive View** panel, and larger timer digits at the next step after repeated timer looks. It passed its browser checks with a fake camera only. Still to do with people and a real webcam: calibration accuracy by region, tuning the trigger numbers, gaze and hand gestures on one webcam, and the standard-versus-adaptive timer task (`eyegaze/study/`).
3. **Finish the usability and reliability checks.** Test fresh installation on another laptop, save favorites and cooking progress across reloads, review Bluetooth profile expiry, and fix the stand-alone smoke test. Verify gesture-based Spotify pause and resume and Liked Songs with an approved account.
4. **Keep camera-based recipe recommendations as a follow-up.** Build that separately after the selected recipe's ingredient check works reliably.

See the [team implementation plan](docs/Hands-Free_Recipe_Coach_Team_Plan.pdf) for who owns each dataset, model, integration and Eye Gaze task. The online catalog uses [TheMealDB's educational API](https://www.themealdb.com/api.php).
