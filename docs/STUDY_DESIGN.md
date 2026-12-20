# Study design

## Research question

Does a gaze-adaptive cooking interface reduce the effort of following a recipe hands-free compared
with a static one, and does a reduced-complexity (emotion-adaptive) variant sit between them?

**H1.** With the gaze-adaptive interface, task completion time, errors and time to find a target
component are lower than with the static interface.

**H2.** Usability (SUS) is higher and workload (NASA-TLX) lower with the gaze-adaptive interface than
with the static interface.

**H3.** The emotion-adaptive variant improves on the static interface but by less than the
gaze-adaptive one, because it changes complexity rather than where things are.

## Design

Repeated measures, within subject: **every participant completes all three conditions**, so
individual differences in cooking skill and gaze accuracy cancel out instead of adding noise.

| Condition | Interface | What is on |
| --- | --- | --- |
| **A** | Static interface (baseline) | Adaptive view off, reordering off, normal layout |
| **B** | Gaze-adaptive | Timer digits enlarge after repeated timer looks; independent panels reorder after 3 sessions of evidence; at most 2 moves per visit |
| **C** | Emotion-adaptive | Reduced-complexity layout (fewer panels, larger text), reordering suspended so the two layers never fight |

**Order is counterbalanced.** The six possible orders (ABC, ACB, BAC, BCA, CAB, CBA) are assigned by
participant number, so each order is used by the same number of participants as the others (within
one participant). This spreads practice and fatigue across conditions instead of always favouring the
first or the last.

## Participants

- Target **12–20 participants**, recruited from classmates and family, each with normal or
  corrected-to-normal vision, no diagnosis affecting eye movement, and no prior use of this interface.
- Everyone does all three conditions, so the analysis uses the within-subject error term.
- **What the sample size means.** With n = 12 the design has about 80% power to detect a large
  within-subject effect (Cohen's dz ≈ 0.9 between two conditions) and about 71% power at dz = 0.8.
  A medium effect (dz ≈ 0.5) needs about 34 participants. So with a class-sized sample this study can
  find large effects and cannot reliably find small ones.
- **Report this honestly.** State the achieved n, report partial eta squared and Cohen's dz next to
  every p value, and say in the discussion that a non-significant result here means "not detected
  with this sample", not "no effect".

## Tasks (identical in every condition, so the dependent variables are comparable)

| ID | Task | Target component | What is measured |
| --- | --- | --- | --- |
| T1 | Go to the recipe list and open a recipe so cooking starts | the recipe card grid | completion time, errors, time to target |
| T2 | Find how much of an ingredient the recipe needs | the ingredients panel | completion time, errors, time to target |
| T3 | Find how much time is left on the step timer | the timer panel | completion time, errors, time to target |

"Time to target" is the first time gaze rests inside the target component for at least 180 ms. It is
the measure that separates the conditions most directly, because reordering changes where the target
sits rather than how long the whole task takes.

## Dependent variables

1. Task completion time (ms)
2. Errors (clicks outside the target component)
3. Time to target component (ms)
4. SUS score (0–100)
5. NASA-TLX mean workload (0–100), plus the six subscales

## Procedure (about 25 minutes per participant)

1. Consent screen, participant ID entered by the researcher (never a name).
2. Camera check and 9-point calibration, then the 5-dot validation. The average error and the
   good/ok/poor rating are recorded; poor accuracy is repeated once.
3. Condition A: three tasks, then SUS and NASA-TLX.
4. Condition B: three tasks, then SUS and NASA-TLX.
5. Condition C: three tasks, then SUS and NASA-TLX.
6. Session ends: the CSV downloads and any pending heatmaps are written under `data/heatmaps/`.

Between conditions the participant gets a short break and the researcher sets up the next condition.

## Materials and apparatus

- Chrome on a laptop with a working webcam, the app served from `http://127.0.0.1:8000`
  (a secure context, so the camera is allowed).
- Gaze: WebGazer 3.x in the browser, ridge regression, Kalman filter on, 9-point calibration.
- Heart of the interface: `web/eyegaze/` (`gaze-core.js`, `gaze-source.js`, `adaptive-view.js`,
  `adaptive-layout.js`, `study.js`).
- Output: one CSV per session plus heatmap PNGs, all local.

## Controls and threats to validity

| Threat | Control |
| --- | --- |
| Practice effect across conditions | Counterbalanced order; identical tasks in every condition |
| Fatigue | Short tasks, a break between conditions, ~25 minutes total |
| Feedback loop in the adaptive condition (moving a panel changes looking) | A component that moved is excluded from that visit's average; a baseline condition A always exists for comparison |
| Gaze accuracy drift | Calibration quality is logged per condition; a poor rating triggers recalibration |
| Camera quality differences between participants | Same laptop, same room, same lighting for every session |
| Order of the questionnaire | The same SUS then NASA-TLX order in every condition |
| Researcher bias | The task text is read from the same script every time (`TASK_SCRIPT.md`) |

## Limitations to state in the report

- Webcam gaze is approximate (roughly 100–200 px of error), so time-to-target is indicative rather
  than precise, and the heatmaps show a region of attention, not a point.
- One session per participant and a small sample: no learning curve over days, limited power.
- The emotion-adaptive condition is a reduced-complexity stand-in, not a facial-expression model.
- The interface is a prototype, not a finished product; the findings transfer to similar
  gaze-adaptive layouts, not to cooking apps in general.

## Ethics and privacy

Everything stays on the participant's laptop: camera frames are never recorded or uploaded, only
estimated screen coordinates and timings are stored, participants are identified by ID, and the
camera indicator is visible whenever tracking runs. The consent text is in
`CONSENT_AND_INSTRUCTIONS.md` and is the same text the app shows on its first screen.
