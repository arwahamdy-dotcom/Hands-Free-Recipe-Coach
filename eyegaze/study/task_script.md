# Timer-reading task script (Member 5, with Member 4 as facilitator)

Goal: find out whether the larger timer digits (Adaptive View) make the remaining time **easier to find and read**,
and whether the change is **distracting**. Same task, two views, order varied between participants.

## Before you start (5 min)
1. Start the app (`python run.py --no-bluetooth --no-browser`), open <http://127.0.0.1:8000>, choose **Continue as guest**.
2. Pick **Egyptian Red Lentil Soup** (or Shakshuka) and open the cooking screen.
3. Open **Eye gaze & Adaptive View** at the bottom, open **Study tools**.
4. Participant sits about 50-60 cm from the screen, face lit from the front, head still. Note the laptop and lighting.
5. Press **Start eye tracking**, allow the camera, calibrate (9 dots x 5 clicks), then the accuracy check.
   * Accuracy "poor": recalibrate once. Still poor: record that in the sheet and run the **standard view only**.
6. Tick **Show gaze dot and region outlines** only for the facilitator's screen check, then untick it for the task.

## Order (vary it: P1 standard first, P2 adaptive first, P3 standard first ...)
| Participant | First view | Second view |
| --- | --- | --- |
| odd numbers | Standard (Adaptive View off) | Adaptive View on |
| even numbers | Adaptive View on | Standard (Adaptive View off) |

## The task (repeat once per view, about 3 minutes)
1. Say: "You are cooking. Read the instruction, check the ingredients, start the timer, and keep cooking. I will sometimes ask how much time is left."
2. The participant starts the step timer (use **Use recommended** or set 2 minutes) and works through three steps using hand gestures (swipe) or the Next button.
3. At random moments (about every 20-30 s) press **Ask** in Study tools and say: **"How much time is left?"**
4. The participant answers aloud. Press **Answered correctly** or **Answered wrongly** straight away. The page records the time and the view condition.
5. In **Adaptive View**: nothing changes mid-step. If the participant looked back at the timer repeatedly, the digits become larger at the next step. Do not tell them when.
6. Also do once per participant: swipe to the next step with a hand gesture while tracking is on (checks gestures and gaze together).

## After each view (1 min)
Ask: "How easy was it to find the remaining time? 1 (hard) to 5 (easy)" and "Did anything on the screen distract you? 1 (not at all) to 5 (very much)." Write the answers and any comment in the results sheet.

## Also try (once, any participant)
* Adaptive View **off**: nothing changes, the timer stays at the normal size.
* Camera unavailable (close the other app using the camera, or refuse permission): normal view, cooking screen works.
* Sample summaries (Study tools): *Timer looked at often* -> larger at the next step; *Few timer looks* and *Low tracking quality* -> normal view.

## Save the data
Press **Download session log** (JSON, no video, no gaze trail) and fill in `results_sheet.csv`.
