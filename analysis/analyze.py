#!/usr/bin/env python3
"""
analyze.py - statistics for the Hands-Free Recipe Coach gaze study.

Reads the CSV that web/eyegaze/study.js exports (one row per participant x condition x task)
and runs, for every dependent variable:

  * descriptives per condition (mean, SD, n)
  * repeated-measures ANOVA (every participant did every condition) - the design chosen for this
    project: F, df, p, partial eta squared
  * assumption checks: Shapiro-Wilk on the model residuals, Mauchly's test of sphericity with the
    Greenhouse-Geisser correction when sphericity is violated
  * post-hoc pairwise comparisons: paired t-tests with Holm and with Bonferroni correction
  * non-parametric fallback when normality fails: Friedman test, then Wilcoxon signed-rank pairs
  * effect sizes: partial eta squared, Cohen's dz for pairs, Kendall's W for Friedman
  * if the CSV turns out to be a between-subjects design (each participant in one condition only):
    one-way ANOVA, Levene's test, Tukey HSD, and Kruskal-Wallis + Mann-Whitney as the fallback
  * bar charts with error bars per condition, one PNG per dependent variable

Usage
  python analysis/analyze.py --data hfc_study_P01_....csv
  python analysis/analyze.py --data all.csv --out analysis/out

Needs: pandas, numpy, scipy, matplotlib  (pip install pandas numpy scipy matplotlib)
"""
from __future__ import annotations

import argparse
import itertools
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

DV_LABELS = {
    "completion_time_ms": "Task completion time (ms)",
    "errors": "Errors",
    "time_to_target_ms": "Time to target (ms)",
    "sus_score": "SUS score (0-100)",
    "tlx_mean": "NASA-TLX mean workload (0-100)",
}
# dependent variables are averaged over the tasks of a condition first
DVS = list(DV_LABELS.keys())


# --------------------------------------------------------------------------- data
def load(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    for col in ("participant_id", "condition", "task_id"):
        if col not in df.columns:
            sys.exit(f"The CSV needs a '{col}' column. Found: {list(df.columns)}")
    df["participant_id"] = df["participant_id"].astype(str)
    df["condition"] = df["condition"].astype(str).str.strip().str.upper()
    for col in DVS + ["tlx_mental", "tlx_physical", "tlx_temporal", "tlx_performance", "tlx_effort", "tlx_frustration"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "tlx_mean" not in df.columns:
        tlx_cols = [c for c in df.columns if c.startswith("tlx_") and c != "tlx_mean"]
        if tlx_cols:
            df["tlx_mean"] = df[tlx_cols].mean(axis=1)
    return df


def wide_table(df: pd.DataFrame, dv: str) -> pd.DataFrame:
    """One row per participant, one column per condition, averaged over that condition's tasks."""
    if dv not in df.columns:
        return pd.DataFrame()
    sub = df[["participant_id", "condition", dv]].dropna()
    if sub.empty:
        return pd.DataFrame()
    per_person = sub.groupby(["participant_id", "condition"])[dv].mean().unstack("condition")
    return per_person.dropna(axis=0, how="any")


# --------------------------------------------------------------------------- helpers
def descriptives(table: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cond in table.columns:
        col = table[cond]
        rows.append({
            "condition": cond, "n": int(col.count()),
            "mean": round(float(col.mean()), 3),
            "sd": round(float(col.std(ddof=1)), 3) if col.count() > 1 else float("nan"),
            "median": round(float(col.median()), 3),
        })
    return pd.DataFrame(rows)


def rm_anova(table: pd.DataFrame) -> dict:
    """Classic repeated-measures ANOVA on a complete n x k table."""
    y = table.to_numpy(dtype=float)
    n, k = y.shape
    grand = y.mean()
    subj = y.mean(axis=1)
    cond = y.mean(axis=0)
    ss_total = float(((y - grand) ** 2).sum())
    ss_subject = float(k * ((subj - grand) ** 2).sum())
    ss_cond = float(n * ((cond - grand) ** 2).sum())
    ss_error = ss_total - ss_subject - ss_cond
    df_cond, df_error = k - 1, (n - 1) * (k - 1)
    ms_cond = ss_cond / df_cond
    ms_error = ss_error / df_error if df_error else float("nan")
    f = ms_cond / ms_error if ms_error and ms_error > 0 else float("nan")
    p = float(stats.f.sf(f, df_cond, df_error)) if np.isfinite(f) else float("nan")
    eta_p = ss_cond / (ss_cond + ss_error) if (ss_cond + ss_error) > 0 else float("nan")
    return {"F": float(f), "df1": df_cond, "df2": df_error, "p": p,
            "partial_eta2": float(eta_p), "ss_cond": ss_cond, "ss_error": ss_error,
            "n": n, "k": k, "means": {c: float(v) for c, v in zip(table.columns, cond)}}


def mauchly(table: pd.DataFrame) -> dict:
    """Mauchly's test of sphericity via the eigenvalues of the contrast covariance matrix."""
    y = table.to_numpy(dtype=float)
    n, k = y.shape
    if k < 3 or n < 3:
        return {"applicable": False}
    s = np.cov(y, rowvar=False)
    # orthonormal contrasts (k-1 x k)
    c = np.zeros((k - 1, k))
    for i in range(k - 1):
        c[i, i] = 1.0
        c[i, i + 1] = -1.0
    # orthonormalise
    q, _ = np.linalg.qr(c.T)
    cmat = q.T
    lam = np.linalg.eigvalsh(cmat @ s @ cmat.T)
    lam = np.clip(lam, 1e-12, None)
    w = float(np.prod(lam) / (lam.mean() ** (k - 1)))
    d = 1 - (2 * k * k - 3 * k + 3) / (6 * (k - 1) * (n - 1))
    chi2 = float(-(n - 1) * d * math.log(max(w, 1e-12)))
    df = k * (k - 1) // 2 - 1
    p = float(stats.chi2.sf(chi2, df)) if df > 0 else float("nan")
    eps = float((lam.sum() ** 2) / ((k - 1) * (lam ** 2).sum()))
    return {"applicable": True, "W": w, "chi2": chi2, "df": df, "p": p,
            "gg_epsilon": min(1.0, max(1.0 / (k - 1), eps))}


def shapiro_residuals(table: pd.DataFrame) -> dict:
    """Shapiro-Wilk on the residuals of the repeated-measures model (y - subject - condition + grand)."""
    y = table.to_numpy(dtype=float)
    grand = y.mean()
    resid = y - y.mean(axis=1, keepdims=True) - y.mean(axis=0, keepdims=True) + grand
    r = resid.ravel()
    if len(r) < 3 or np.allclose(r, r[0]):
        return {"W": float("nan"), "p": float("nan")}
    w, p = stats.shapiro(r)
    return {"W": float(w), "p": float(p)}


def holm(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    out = [1.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        adj = (m - rank) * pvals[i]
        running = max(running, adj)
        out[i] = min(1.0, running)
    return out


def paired_posthoc(table: pd.DataFrame) -> list[dict]:
    pairs = list(itertools.combinations(table.columns, 2))
    raw = []
    for a, b in pairs:
        x, y = table[a].to_numpy(float), table[b].to_numpy(float)
        diff = x - y
        if np.allclose(diff, 0) or len(diff) < 2:
            raw.append({"pair": f"{a} vs {b}", "t": float("nan"), "df": len(diff) - 1,
                        "p": float("nan"), "dz": float("nan"),
                        "mean_diff": float(diff.mean()) if len(diff) else float("nan")})
            continue
        t, p = stats.ttest_rel(x, y)
        dz = float(diff.mean() / diff.std(ddof=1)) if diff.std(ddof=1) > 0 else float("nan")
        raw.append({"pair": f"{a} vs {b}", "t": float(t), "df": len(diff) - 1, "p": float(p),
                    "dz": dz, "mean_diff": float(diff.mean())})
    ps = [r["p"] if np.isfinite(r["p"]) else 1.0 for r in raw]
    hs = holm(ps)
    for r, ph, pb in zip(raw, hs, [min(1.0, p * len(ps)) for p in ps]):
        r["p_holm"] = float(ph)
        r["p_bonferroni"] = float(pb)
    return raw


def friedman(table: pd.DataFrame) -> dict:
    arrays = [table[c].to_numpy(float) for c in table.columns]
    if len(arrays) < 3:
        return {"applicable": False}
    stat, p = stats.friedmanchisquare(*arrays)
    n, k = table.shape
    w = float(stat / (n * (k - 1))) if n and k > 1 else float("nan")
    pairs = []
    raw_p = []
    for a, b in itertools.combinations(table.columns, 2):
        diff = table[a].to_numpy(float) - table[b].to_numpy(float)
        if np.allclose(diff, 0):
            pairs.append({"pair": f"{a} vs {b}", "p": float("nan")})
            raw_p.append(1.0)
            continue
        _, pv = stats.wilcoxon(table[a].to_numpy(float), table[b].to_numpy(float))
        pairs.append({"pair": f"{a} vs {b}", "p": float(pv)})
        raw_p.append(float(pv))
    for r, adj in zip(pairs, holm(raw_p)):
        r["p_holm"] = float(adj)
    return {"applicable": True, "chi2": float(stat), "p": float(p), "kendall_w": w, "pairs": pairs}


# --------------------------------------------------------------------------- between subjects
def is_between_subjects(df: pd.DataFrame) -> bool:
    counts = df.groupby("participant_id")["condition"].nunique()
    return bool(len(counts)) and counts.max() == 1 and df["condition"].nunique() > 1


def between_anova(df: pd.DataFrame, dv: str) -> dict:
    groups = [g[dv].dropna().to_numpy(float) for _, g in df.groupby("condition")]
    groups = [g for g in groups if len(g) > 1]
    if len(groups) < 2:
        return {"applicable": False}
    f, p = stats.f_oneway(*groups)
    lev_w, lev_p = stats.levene(*groups)
    k = len(groups)
    n_total = sum(len(g) for g in groups)
    df1, df2 = k - 1, n_total - k
    ss_between = sum(len(g) * (g.mean() - np.concatenate(groups).mean()) ** 2 for g in groups)
    ss_within = sum(((g - g.mean()) ** 2).sum() for g in groups)
    eta2 = ss_between / (ss_between + ss_within) if (ss_between + ss_within) > 0 else float("nan")
    # Tukey HSD using the studentized range distribution
    mse = ss_within / df2 if df2 else float("nan")
    tukey = []
    names = [name for name, _ in df.groupby("condition")]
    for (i, a), (j, b) in itertools.combinations(list(enumerate(groups)), 2):
        diff = a.mean() - b.mean()
        se = math.sqrt(mse / 2 * (1 / len(a) + 1 / len(b)))
        q = abs(diff) / se if se else float("nan")
        p_adj = float(stats.studentized_range.sf(q * math.sqrt(2), k, df2)) if np.isfinite(q) else float("nan")
        tukey.append({"pair": f"{names[i]} vs {names[j]}", "mean_diff": float(diff), "q": float(q), "p_tukey": p_adj})
    h, h_p = stats.kruskal(*groups)
    return {"applicable": True, "F": float(f), "df1": df1, "df2": df2, "p": float(p),
            "partial_eta2": float(eta2), "levene_p": float(lev_p), "tukey": tukey,
            "kruskal_H": float(h), "kruskal_p": float(h_p), "n_per_group": [len(g) for g in groups]}


# --------------------------------------------------------------------------- charts
def chart(table: pd.DataFrame, dv: str, out_dir: Path) -> Path | None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    desc = descriptives(table)
    fig, ax = plt.subplots(figsize=(6.8, 4.2), dpi=150)
    x = np.arange(len(desc))
    means = desc["mean"].to_numpy(float)
    sd = desc["sd"].fillna(0).to_numpy(float)
    n = desc["n"].to_numpy(float)
    sem = np.divide(sd, np.sqrt(np.maximum(n, 1)), out=np.zeros_like(sd), where=n > 0)
    ci = 1.96 * sem
    bars = ax.bar(x, means, yerr=ci, capsize=6, color=["#7d8fa3", "#3f7fbf", "#8a6fbf"][: len(x)],
                  edgecolor="#22303c", linewidth=1)
    # individual participants, jittered
    rng = np.random.default_rng(7)
    for i, cond in enumerate(table.columns):
        pts = table[cond].to_numpy(float)
        ax.scatter(np.full(len(pts), x[i]) + rng.uniform(-0.06, 0.06, len(pts)), pts,
                   s=14, color="#1b2733", alpha=0.55, zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{c}\n(n={int(nn)})" for c, nn in zip(desc["condition"], n)])
    ax.set_ylabel(DV_LABELS.get(dv, dv))
    ax.set_title(DV_LABELS.get(dv, dv) + " by condition", fontsize=11)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.2)
    fig.tight_layout()
    path = out_dir / f"{dv}.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- report
def fmt(x, digits=3):
    if x is None:
        return "n/a"
    try:
        if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
            return "n/a"
    except TypeError:
        pass
    return f"{x:.{digits}f}" if isinstance(x, float) else str(x)


def pfmt(p):
    if p is None or (isinstance(p, float) and math.isnan(p)):
        return "n/a"
    return "< .001" if p < 0.001 else f"{p:.3f}"


def run(path: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    df = load(path)
    lines: list[str] = []
    add = lines.append

    participants = df["participant_id"].nunique()
    conditions = sorted(df["condition"].unique())
    between = is_between_subjects(df)
    add("# Hands-Free Recipe Coach - statistical results")
    add("")
    add(f"Source file: `{path.name}`")
    add("")
    add(f"- participants: **{participants}**")
    add(f"- conditions: **{', '.join(conditions)}**")
    add(f"- rows (participant x condition x task): **{len(df)}**")
    add(f"- design detected: **{'between-subjects' if between else 'repeated measures'}**")
    if "condition_order" in df.columns:
        orders = sorted(df["condition_order"].dropna().unique())
        add(f"- condition orders used (counterbalancing): {', '.join(orders)}")
    if participants < 10:
        add("")
        add(f"> Sample size is small (n = {participants}). Report the effect sizes and treat the "
            "p-values as indicative rather than decisive.")
    add("")

    tables = {}
    for dv in DVS:
        table = wide_table(df, dv)
        if table.empty or table.shape[1] < 2:
            continue
        tables[dv] = table

    if not tables:
        add("No dependent variable had data for at least two conditions. Check the CSV columns.")
        report = out_dir / "results.md"
        report.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return report

    summary_rows = []
    for dv, table in tables.items():
        label = DV_LABELS.get(dv, dv)
        add(f"## {label}")
        add("")
        desc = descriptives(table)
        add("| condition | n | mean | SD | median |")
        add("|---|---|---|---|---|")
        for _, r in desc.iterrows():
            add(f"| {r['condition']} | {int(r['n'])} | {fmt(r['mean'])} | {fmt(r['sd'])} | {fmt(r['median'])} |")
        add("")

        if between:
            res = between_anova(df, dv)
            if res.get("applicable"):
                add(f"One-way ANOVA: F({res['df1']}, {res['df2']}) = {fmt(res['F'])}, "
                    f"p = {pfmt(res['p'])}, partial eta squared = {fmt(res['partial_eta2'])}")
                add("")
                add(f"Levene's test for equal variances: p = {pfmt(res['levene_p'])}"
                    + (" (variances differ - read the Welch/Kruskal result)" if res["levene_p"] < 0.05 else " (variances comparable)"))
                add("")
                add("Tukey HSD post-hoc:")
                add("")
                add("| pair | mean difference | q | p (Tukey) |")
                add("|---|---|---|---|")
                for t in res["tukey"]:
                    add(f"| {t['pair']} | {fmt(t['mean_diff'])} | {fmt(t['q'], 2)} | {pfmt(t['p_tukey'])} |")
                add("")
                add(f"Kruskal-Wallis (non-parametric fallback): H = {fmt(res['kruskal_H'])}, p = {pfmt(res['kruskal_p'])}")
                add("")
                summary_rows.append({"dv": dv, "test": "one-way ANOVA",
                                     "statistic": fmt(res["F"]), "p": pfmt(res["p"]),
                                     "effect": f"eta2p={fmt(res['partial_eta2'])}"})
            chart_path = chart(table, dv, out_dir)
            if chart_path:
                add(f"![{label}]({chart_path.name})")
                add("")
            continue

        if table.shape[0] < 3:
            add(f"Only {table.shape[0]} participant(s) have data for every condition, so the repeated-measures "
                "ANOVA cannot be estimated. The descriptives above are all that can be reported from this file.")
            add("")
            chart_path = chart(table, dv, out_dir)
            if chart_path:
                add(f"![{label}]({chart_path.name})")
                add("")
            summary_rows.append({"dv": dv, "test": "descriptives only (n too small)",
                                 "statistic": f"n={table.shape[0]}", "p": "n/a", "effect": "n/a"})
            continue

        anova = rm_anova(table)
        sw = shapiro_residuals(table)
        mau = mauchly(table)
        add(f"Repeated-measures ANOVA: F({anova['df1']}, {anova['df2']}) = {fmt(anova['F'])}, "
            f"p = {pfmt(anova['p'])}, partial eta squared = {fmt(anova['partial_eta2'])}")
        add("")
        add(f"Shapiro-Wilk on the model residuals: W = {fmt(sw['W'])}, p = {pfmt(sw['p'])}"
            + (" - normality is questionable, read the Friedman result too." if (sw["p"] == sw["p"] and sw["p"] < 0.05) else " - normality is acceptable."))
        add("")
        if mau.get("applicable"):
            add(f"Mauchly's test of sphericity: W = {fmt(mau['W'])}, chi2({mau['df']}) = {fmt(mau['chi2'])}, "
                f"p = {pfmt(mau['p'])}, Greenhouse-Geisser epsilon = {fmt(mau['gg_epsilon'])}")
            if mau["p"] < 0.05:
                df1 = anova["df1"] * mau["gg_epsilon"]
                df2 = anova["df2"] * mau["gg_epsilon"]
                p_gg = float(stats.f.sf(anova["F"], df1, df2))
                add("")
                add(f"Sphericity is violated, so the corrected test is reported: "
                    f"F({fmt(df1, 2)}, {fmt(df2, 2)}) = {fmt(anova['F'])}, p = {pfmt(p_gg)} (Greenhouse-Geisser).")
        else:
            add("Mauchly's test is not applicable (fewer than three conditions or too few participants).")
        add("")

        post = paired_posthoc(table)
        add("Post-hoc pairwise comparisons (paired t-tests):")
        add("")
        add("| pair | mean difference | t | df | p | p (Holm) | p (Bonferroni) | Cohen's dz |")
        add("|---|---|---|---|---|---|---|---|")
        for r in post:
            add(f"| {r['pair']} | {fmt(r['mean_diff'])} | {fmt(r['t'], 2)} | {r['df']} | {pfmt(r['p'])} | "
                f"{pfmt(r['p_holm'])} | {pfmt(r['p_bonferroni'])} | {fmt(r['dz'], 2)} |")
        add("")

        fr = friedman(table)
        if fr.get("applicable"):
            add(f"Non-parametric fallback - Friedman test: chi2({len(table.columns) - 1}) = {fmt(fr['chi2'])}, "
                f"p = {pfmt(fr['p'])}, Kendall's W = {fmt(fr['kendall_w'])}")
            add("")
            add("| pair | Wilcoxon p | p (Holm) |")
            add("|---|---|---|")
            for r in fr["pairs"]:
                add(f"| {r['pair']} | {pfmt(r['p'])} | {pfmt(r['p_holm'])} |")
            add("")

        chart_path = chart(table, dv, out_dir)
        if chart_path:
            add(f"![{label}]({chart_path.name})")
            add("")

        summary_rows.append({
            "dv": dv,
            "test": "repeated-measures ANOVA",
            "statistic": f"F({anova['df1']},{anova['df2']})={fmt(anova['F'])}",
            "p": pfmt(anova["p"]),
            "effect": f"eta2p={fmt(anova['partial_eta2'])}",
        })

    add("## Summary")
    add("")
    add("| variable | test | statistic | p | effect size |")
    add("|---|---|---|---|---|")
    for r in summary_rows:
        add(f"| {DV_LABELS.get(r['dv'], r['dv'])} | {r['test']} | {r['statistic']} | {r['p']} | {r['effect']} |")
    add("")
    add("Charts are written next to this report as PNG files.")
    add("")
    add("### Reading the results")
    add("")
    add("- A significant F with a positive partial eta squared means the conditions differ; the post-hoc "
        "table says which pair differs after the correction.")
    add("- Cohen's dz is the standardised mean difference for a paired comparison (0.2 small, 0.5 medium, "
        "0.8 large).")
    add("- Webcam gaze is approximate (roughly 100-200 px of error), so gaze-derived measures should be "
        "reported as indicative, not precise.")

    report = out_dir / "results.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    desc_all = pd.concat([descriptives(t).assign(variable=dv) for dv, t in tables.items()], ignore_index=True)
    desc_all.to_csv(out_dir / "descriptives.csv", index=False)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="CSV exported by web/eyegaze/study.js")
    ap.add_argument("--out", default=None, help="output folder (default: <csv folder>/analysis_out)")
    args = ap.parse_args()
    path = Path(args.data)
    if not path.exists():
        sys.exit(f"No such file: {path}")
    out = Path(args.out) if args.out else path.parent / "analysis_out"
    report = run(path, out)
    print(f"wrote {report}")
    print(f"charts and descriptives are in {report.parent}")


if __name__ == "__main__":
    main()
