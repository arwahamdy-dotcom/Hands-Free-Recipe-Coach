# Structure of the results section

`analysis/analyze.py` writes `results.md` and one PNG per dependent variable. This is what each part
shows and what to say about it. Numbers below are from `analysis/sample_data.csv`, which is invented
demo data — replace them with the real session file.

## 1. Participants

> *"N = 12 participants (7 female, 5 male; mean age …) took part. All completed the three conditions;
> no data were excluded."*

If any session is excluded (practice mode, camera failure, calibration rated poor twice), say how
many and why, before any results.

## 2. Descriptives table (one per dependent variable)

| condition | n | mean | SD | median |
|---|---|---|---|---|
| A | 12 | 14789.1 | 1656.8 | 14457.2 |
| B | 12 | 10978.9 | 1569.4 | 11304.3 |
| C | 12 | 12282.5 | 1985.8 | 11999.8 |

What it shows: the central tendency and spread of each condition. Report mean and SD in the text and
use the table for the rest.

## 3. Assumption checks (one short paragraph, not a table)

- **Normality:** Shapiro-Wilk on the model residuals, per dependent variable. If p < .05, say the
  assumption is questionable and report the Friedman result alongside the ANOVA.
- **Sphericity:** Mauchly's test with the Greenhouse-Geisser epsilon. If Mauchly p < .05, report the
  corrected degrees of freedom and p (`F(1.87, 20.6) = …`), which the script already does.
- **Equal variances** only matters for the between-subjects branch (Levene's test).

## 4. Main test (one table for all dependent variables)

| variable | test | statistic | p | effect size |
|---|---|---|---|---|
| Task completion time | repeated-measures ANOVA | F(2,22) = 16.59 | < .001 | partial η² = 0.601 |
| Errors | repeated-measures ANOVA | F(2,22) = … | … | partial η² = … |
| Time to target | repeated-measures ANOVA | F(2,22) = … | … | partial η² = … |
| SUS | repeated-measures ANOVA | F(2,22) = … | … | partial η² = … |
| NASA-TLX | repeated-measures ANOVA | F(2,22) = … | … | partial η² = … |

Report partial eta squared with every F, and add the plain-language size ("a large effect",
η²p ≥ 0.14 is conventionally large).

## 5. Post-hoc comparisons (one table per variable, or one combined table)

| pair | mean difference | t | df | p | p (Holm) | p (Bonferroni) | Cohen's dz |
|---|---|---|---|---|---|---|---|
| A vs B | 3810.1 | 5.37 | 11 | < .001 | < .001 | < .001 | 1.55 |
| A vs C | 2506.6 | 4.08 | 11 | .002 | .004 | .005 | 1.18 |
| B vs C | -1303.6 | -1.89 | 11 | .086 | .086 | .257 | -0.55 |

This is the table that answers the hypothesis: A vs B is the main claim, A vs C and B vs C say
whether the reduced-complexity condition sits in between. Quote the corrected p, not the raw one.

## 6. Non-parametric fallback

Friedman chi-square, Kendall's W, and Wilcoxon pairs with Holm correction. Include it when normality
or sphericity failed, or keep it as a robustness check in an appendix. Say explicitly whether it
agrees with the parametric result.

## 7. Charts (one per dependent variable)

A bar per condition with 95% CI whiskers and the individual participants plotted as dots. What each
chart is for:

| Chart | What it shows | What to say |
| --- | --- | --- |
| `completion_time_ms.png` | How long the three tasks took under each condition | The height of the bars is the effect; the dots show whether it holds for every participant or is driven by a few |
| `errors.png` | How many wrong clicks per condition | Usually small numbers; if the mean is under 1, say the measure was close to floor |
| `time_to_target_ms.png` | How quickly gaze found the target component | The most direct measure of the adaptation, because reordering changes where the target is |
| `sus_score.png` | Perceived usability | 68 is the usual SUS average; say whether each condition is above or below it |
| `tlx_mean.png` | Perceived workload | Lower is better; the six subscales are in the CSV if a breakdown is wanted |

## 8. Gaze behaviour (qualitative, from the heatmaps)

The exported PNGs under `data/heatmaps/<participant>/<timestamp>/<view>.png` are not part of the
statistics. Use two of them as illustrations: one static-condition heatmap and one adaptive-condition
heatmap of the same view, side by side, to show that attention moved. Caption them with the
participant ID, the view, the sample count and the calibration error, all of which are in the
metadata the export writes next to the image.

## 9. Discussion points the results support

1. Whether the gaze-adaptive condition beat the static one on time and on time-to-target, and by how
   much (effect size, not just p).
2. Whether usability and workload moved in the same direction as the behavioural measures.
3. Whether the reduced-complexity condition landed between the two, which is what the design predicts.
4. The honest limits: n, one session per participant, 100–200 px gaze error, and a prototype.

## 10. What not to write

- Do not describe a non-significant difference as "no difference"; say "not detected with this sample".
- Do not report the raw p next to a corrected one without saying which is which.
- Do not quote a heatmap as proof of where someone looked; it shows a region of attention.
- Do not report practice-mode sessions as real data.
