#!/usr/bin/env python3
"""Create a demo CSV in the exact shape study.js exports, so analyze.py can be tried before
real participants arrive. The numbers are invented: condition B is simulated to be a bit faster
and lower workload than A, C in between, with realistic noise."""
import csv, math, random
from pathlib import Path

random.seed(11)
rows = []
DVS = {}
for p in range(1, 13):
    pid = f"P{p:02d}"
    order = ["A", "B", "C"] if p % 2 else ["B", "A", "C"]
    base = random.gauss(0, 1)
    for pos, cond in enumerate(order, start=1):
        offset = {"A": 0.0, "B": -2600.0, "C": -900.0}[cond]
        sus = {"A": 62.0, "B": 76.0, "C": 69.0}[cond]
        tlx = {"A": 58.0, "B": 44.0, "C": 51.0}[cond]
        for t in ("T1", "T2", "T3"):
            completion = max(1500, random.gauss(14000 + offset + base * 900, 2200))
            ttt = max(300, random.gauss(4200 + offset * 0.6 + base * 400, 900))
            rows.append({
                "participant_id": pid,
                "session_id": f"{pid}-20260101-1200",
                "condition": cond,
                "condition_order": ">".join(order),
                "condition_position": pos,
                "task_id": t,
                "task_name": {"T1": "Open a recipe", "T2": "Find an ingredient amount", "T3": "Find the time left"}[t],
                "started_at": "2026-01-01T12:00:00Z",
                "ended_at": "2026-01-01T12:00:20Z",
                "completion_time_ms": round(completion),
                "errors": max(0, int(random.gauss(1.1 if cond == "A" else 0.5, 0.8))),
                "target_component": {"T1": "#online-recipe-cards", "T2": "ingredients", "T3": "timer"}[t],
                "time_to_target_ms": round(ttt),
                "gaze_valid_samples": random.randint(400, 900),
                "gaze_invalid_samples": random.randint(20, 120),
                "calibration_quality": random.choice(["good", "good", "ok"]),
                "adaptive_enabled": 1 if cond == "B" else 0,
                "reorder_enabled": 1 if cond == "B" else 0,
                "adaptive_moves": random.randint(0, 2) if cond == "B" else 0,
                "adaptive_move_detail": "",
                "simplified": 1 if cond == "C" else 0,
                "sus_score": round(min(100, max(0, random.gauss(sus, 7))), 1),
                "tlx_mental": round(min(100, max(0, random.gauss(tlx, 9)))),
                "tlx_physical": round(min(100, max(0, random.gauss(tlx - 8, 9)))),
                "tlx_temporal": round(min(100, max(0, random.gauss(tlx - 4, 9)))),
                "tlx_performance": round(min(100, max(0, random.gauss(tlx + 5, 9)))),
                "tlx_effort": round(min(100, max(0, random.gauss(tlx + 2, 9)))),
                "tlx_frustration": round(min(100, max(0, random.gauss(tlx - 10, 10)))),
                "notes": "",
            })
for r in rows:
    vals = [r[k] for k in ("tlx_mental", "tlx_physical", "tlx_temporal", "tlx_performance", "tlx_effort", "tlx_frustration")]
    r["tlx_mean"] = round(sum(vals) / len(vals), 1)

out = Path(__file__).with_name("sample_data.csv")
with out.open("w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
print(f"wrote {out} with {len(rows)} rows")
