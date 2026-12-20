# Task script (facilitator)

Read the task text exactly as written. The same three tasks run in every condition, so the only
thing that changes between blocks is the interface.

## Before the session

1. Start the app: `python run.py --no-bluetooth --no-browser`, then open <http://127.0.0.1:8000>.
2. Check the webcam works and the room is evenly lit; avoid a window behind the participant.
3. Have the participant ID ready (P01, P02, …). Never write a name anywhere.
4. Read the consent screen aloud, tick the box with the participant, and continue.

## Setup, once per participant

5. Enter the participant ID. The app shows which order that ID will use (for example `A → B → C`).
6. Open **Eye gaze & Adaptive View**, press **Start eye tracking**, allow the camera.
7. Run the 9-point calibration: look at each dot and click it five times.
8. Run the 5-dot accuracy check without clicking. Record the rating the panel shows.
   If it says **poor**, recalibrate once. If it is still poor, note it and continue — the study logs
   the quality per condition.

## Condition A — static interface (baseline)

9. Confirm **Adaptive View** is off and the adaptive layout panel shows `reorder off`.
10. Start the study: **Open study panel → Start session**.

| Task | Read this | Wait for |
| --- | --- | --- |
| T1 | "Go to the recipe list and open any recipe, so the cooking screen appears." | The cooking screen. The task ends by itself. |
| T2 | "Find how much of an ingredient you need for this recipe." | **Task done** |
| T3 | "Find out how much time is left on the step timer." | **Task done** |

11. Questionnaire: SUS (ten items) then NASA-TLX (six sliders). Save and continue.

## Condition B — gaze-adaptive interface

12. The app switches the condition itself. Confirm the panel shows `Adaptive View on` and the
    layout panel shows `reorder on`.
13. Say: *"The next version works the same way, but the interface may behave differently."* Do not
    explain what changes.
14. Same three tasks, same wording. If a panel moves, say nothing about it; the app tells the
    participant why ("Moved Timers up based on your viewing").
15. Questionnaire again.

## Condition C — emotion-adaptive interface (reduced complexity)

16. The app switches to the reduced-complexity layout: fewer panels, larger text, reordering paused.
17. Same three tasks, same wording, then the questionnaire.

## End of session

18. The session screen appears. Press **Download study CSV** if it has not downloaded already.
19. Any pending heatmaps are written under `data/heatmaps/<participant>/<timestamp>/<view>.png`.
20. Thank the participant and tell them they can ask for deletion at any time.

## Facilitator rules

- Do not name the condition before the participant works in it, and do not describe the adaptation
  while they work.
- If a participant asks what the app is doing, answer after the condition ends.
- If a task stalls for more than a minute, move on with **Skip** and note it.
- Never help with the task itself (no pointing at the screen). Helping changes the measure.
- If the camera fails mid-condition, switch to **Practice with mouse**, note it, and mark the data as
  simulated when it is analysed.

## Recorded per participant

| Field | Where it comes from |
| --- | --- |
| participant_id, session_id | entered at setup |
| condition, condition_order, condition_position | assigned order |
| task_id, task_name | fixed task list |
| completion_time_ms | task start to **Task done** |
| errors | clicks outside the target component during the task |
| time_to_target_ms | first 180 ms of gaze inside the target component |
| gaze_valid_samples / gaze_invalid_samples | samples during the task |
| calibration_quality | the rating after the accuracy check |
| adaptive_enabled / reorder_enabled / simplified | the condition's flags |
| adaptive_moves, adaptive_move_detail | reorders applied during the task |
| sus_score, tlx_* | the questionnaire after that condition |
