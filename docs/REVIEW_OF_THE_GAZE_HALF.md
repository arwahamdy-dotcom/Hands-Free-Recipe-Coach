# Review of the Eye Gaze half, and what was added

Reviewed against the six-item spec (gaze capture and calibration, heatmap, adaptive interface,
study logging, ANOVA, emotion half) and against the team plan in `docs/Hands-Free_Recipe_Coach_Team_Plan.pdf`.

Files read: `web/eyegaze/gaze-core.js`, `web/eyegaze/gaze-source.js`, `web/eyegaze/adaptive-view.js`,
`web/eyegaze/gaze-lab.html`, `web/index.html`, `integration/hub.py`, `integration/integration.js`,
`eyegaze/README.md`, `eyegaze/test_gaze_core.js`, `eyegaze/test_adaptive_e2e.py`, `eyegaze/study/*`.

Both existing suites were run before any change: `node eyegaze/test_gaze_core.js` 32/32 and
`python eyegaze/test_adaptive_e2e.py` 41/41. They still pass after the additions.

## What was already good

- `gaze-source.js` is a proper gaze source: WebGazer with camera permission refused / camera busy /
  no camera classified separately, a watchdog that reports missed samples instead of silence, plus
  mouse and scripted sources. Calibration is 9 points with clicks, validation is 5 fresh look-only
  dots with a good / ok / poor rating.
- `gaze-core.js` has a real region tracker (visits, dwell, valid tracking time, jitter guards) and
  runs in Node, so the logic is testable without a browser.
- The heatmap path is browser screenshot + gaze points to `/save_heatmap` in `hub.py`, which draws
  the heat with OpenCV and refuses fewer than 10 points. That is the skip rule the spec asks for.
- The timer rule is careful: it only fires at a step boundary, reserves the height so nothing moves,
  and requires valid tracking time and a calibration quality gate.

## What was broken or missing

1. **Two gaze systems in one page.** `integration.js` brings its own gaze tools (a 5-point affine
   calibration, an `hfrc_heatmaps_v1` grid, and a card sorter keyed on `hfrc_attention_v1`) while
   `web/eyegaze/adaptive-view.js` brings a second panel with its own 9-point calibration, region
   tracker and timer rule. Both attach to the cooking screen and both listen for `hfrc:gaze-sample`.
   A participant sees two panels, two calibrations and two adaptation rules.
2. **The card sorter is not evidence-based.** `attention[key] += 0.25` per sample, forever, with a
   threshold of 2, re-sorting every card on every mutation. No decay, no size normalisation, no
   session requirement, no move limit, no explanation, and no guard against the feedback loop the
   spec warns about (moving a card changes where people look).
3. **Adaptation is limited to the recipe cards and the timer digits.** The spec asks for independent
   panels generally, with navigation and recipe steps explicitly excluded.
4. **No study logging, no questionnaire, no analysis.** There was a JSON event log from the panel,
   but nothing with participant / condition / task rows, nothing to answer SUS or NASA-TLX, and no
   script to produce the ANOVA.
5. **No consent screen**, although the spec's privacy section requires one before recording.
6. **"No gaze samples arriving" has no diagnosis.** The code is correct, so the failure is upstream:
   WebGazer's default `TFFacemesh` tracker fetches its face model over the network, and when that
   fetch fails (offline machine, blocked CDN) `begin()` still resolves, the panel still says
   "Eye tracking is on.", and no prediction ever arrives. Nothing in the page says so. The new study
   panel now shows a live sample count and says `NO GAZE SAMPLES for 5 s` with the three things to
   check.
7. **Heatmap export can fail on a short visit.** `saveHeat` needs a snapshot for that page key, and
   snapshots are only taken by `takeSnap()` (every 6 s or on a view change). Pressing **Save
   heatmaps** sooner says "No matching page screenshot is available yet." Reproduced and confirmed
   working once a snapshot exists: a real run wrote
   `data/heatmaps/Guest/20261219T222241Z/cook.png` from the page.

## What was added, in the project's own style

| File | What it does | Why it is a separate file |
| --- | --- | --- |
| `web/eyegaze/adaptive-layout.js` | Attention score = (dwell, fixations, revisits) / sqrt(area); running average per participant and page; a component needs 3 sessions before it may move; the best must beat the runner-up by 1.35x; at most 2 moves per visit; each move is explained in a toast; a component that moved is excluded from that visit's average; reset layout and on/off in a small panel. Only `[data-reorderable="true"]` members of a `[data-gaze-group]` (and the recipe card grid) can move. | It replaces a rule instead of editing `integration.js`, so the existing tests keep their target and the change can be reviewed on its own. |
| `web/eyegaze/study.js` | Consent, participant ID, counterbalanced A/B/C order, three tasks per condition, one CSV row per participant x condition x task, SUS + NASA-TLX after each condition, CSV download, sample-rate diagnostics. | Same reason: the tested gaze files are untouched. |
| `analysis/analyze.py` | Repeated-measures ANOVA with Shapiro-Wilk on the residuals, Mauchly sphericity, Greenhouse-Geisser correction, partial eta squared, paired post-hoc with Holm and Bonferroni, Cohen's dz, Friedman + Wilcoxon fallback, a between-subjects branch (one-way ANOVA, Levene, Tukey HSD, Kruskal-Wallis), and bar charts with 95% CI whiskers plus the individual points. | Python is where the statistics belong; the CSV columns match what `study.js` writes. |
| `eyegaze/test_study_kit.py` | 22 browser checks for the two new files, in the same shape as `test_adaptive_e2e.py`. | Same test style, same fake WebGazer, same hub HTTP server. |

One small edit is needed for the new files to load: two `<script>` tags in `integration/hub.py`
(written out in `patches/HOW_TO_EDIT.md`). The second edit, a guard in `integration.js`'s
`applyAdaptiveOrder`, is optional and only matters if the recipe cards are handed to the new rule;
by default they keep the existing sorter so the existing checks keep their meaning.

## Not fixed here, because it needs her laptop

- **Real WebGazer accuracy.** Nothing in this folder can measure it; the calibration and validation
  screens exist and the study logs the calibration quality per condition, so the pilot produces the
  number.
- **Camera contention with the Python gesture worker** on Windows. The page already reports
  "camera busy"; the shared-capture solution is still the open item in the team plan.
- **Emotion half.** Not present, since Shahd left. Condition C is a reduced-complexity stub with a
  visible switch, and `analyze.py` handles two or three conditions, so the study can run as A/B now
  and gain C later without changing the analysis.
