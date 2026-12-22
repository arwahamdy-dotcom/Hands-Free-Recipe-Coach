"""
action_eval.py - measures the $1 action recogniser on SYNTHETIC strokes (no camera needed).

    python action_eval.py            print the confusion matrix, accuracy and the false-accept rate

Synthetic strokes imitate a hand or an object moving in front of a camera: random size, position, rotation, mirror,
different numbers of loops / zig-zags, uneven proportions, jitter and a slow wobble. They are NOT a substitute for
recordings of real users: use them to catch bugs and to compare settings, and report accuracy on real recordings
(5 users) in the experiment section.
"""
from __future__ import annotations

import math
import random
import sys
from collections import Counter

from action_recognizer import ActionRecognizer, build_dollar, path_length

SHAPES = ("circle", "zigzag", "check", "scrub")
# all four shapes enabled for the evaluation (in the app each source uses its own subset, see ACTION_MAP)
EVAL_MAP = {"eval": {"circle": "stir", "zigzag": "chop", "scrub": "chop", "check": "confirm"}}
ACTION_OF = EVAL_MAP["eval"]


def _base(shape, rng):
    if shape == "circle":
        loops = rng.uniform(0.95, 1.6)
        n = int(60 * loops)
        phase = rng.uniform(0, 2 * math.pi)
        return [(math.cos(phase + 2 * math.pi * loops * k / n), math.sin(phase + 2 * math.pi * loops * k / n)) for k in range(n + 1)]
    if shape == "zigzag":
        strokes = rng.choice([3, 4, 5, 6])
        verts = [(k / strokes, (k % 2) * rng.uniform(0.7, 1.2)) for k in range(strokes + 1)]
    elif shape == "scrub":                                                   # chopping / waving: back and forth along a line
        passes, drift = rng.choice([2, 3, 4, 5, 6]), rng.uniform(0.02, 0.12)
        verts = [((k % 2) * rng.uniform(0.9, 1.1), drift * k * rng.uniform(0.7, 1.3)) for k in range(passes + 1)]
    elif shape == "check":
        arm = rng.uniform(0.15, 0.45)
        verts = [(0.0, 0.5 + rng.uniform(-0.1, 0.1)), (arm, 1.0), (1.0, rng.uniform(-0.1, 0.1))]
    elif shape == "wander":                                                  # not an action: a random smooth path
        verts = [(rng.uniform(0, 1), rng.uniform(0, 1)) for _ in range(rng.choice([2, 3, 4]))]
    else:
        raise ValueError(shape)
    pts = []
    for (x0, y0), (x1, y1) in zip(verts, verts[1:]):
        steps = max(4, int(40 * math.hypot(x1 - x0, y1 - y0)))
        pts += [(x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps) for k in range(steps)]
    pts.append(verts[-1])
    return pts


def synth(shape, rng: random.Random, noise=0.04):
    """One noisy stroke in frame coordinates (x already times the aspect ratio)."""
    pts = _base(shape, rng)
    if rng.random() < 0.5:                                                   # mirrored: other hand / other direction
        pts = [(-x, y) for x, y in pts]
    ang = rng.uniform(-math.pi, math.pi) if shape != "check" else rng.uniform(-0.7, 0.7)
    c, s = math.cos(ang), math.sin(ang)
    size = rng.uniform(0.10, 0.30)
    sx, sy = rng.uniform(0.85, 1.15), rng.uniform(0.85, 1.15)
    ox, oy = rng.uniform(0.3, 1.1), rng.uniform(0.3, 0.7)
    wob_a, wob_f, wob_p = rng.uniform(0, 0.03), rng.uniform(1, 3), rng.uniform(0, 6)
    out = []
    for i, (x, y) in enumerate(pts):
        x, y = x * sx, y * sy
        x, y = x * c - y * s, x * s + y * c
        w = wob_a * math.sin(wob_f * i / 8 + wob_p)
        out.append((ox + size * x + w + rng.gauss(0, noise * size), oy + size * y - w + rng.gauss(0, noise * size)))
    return out


def evaluate(n_per_class=150, seed=7, noise=0.04, min_score=0.80, min_margin=0.04):
    rng = random.Random(seed)
    rec = ActionRecognizer(build_dollar(), action_map=EVAL_MAP, min_score=min_score, min_margin=min_margin, cooldown=0.0)
    labels = list(SHAPES) + ["wander"]
    conf = {t: Counter() for t in labels}                                    # true class -> predicted shape (raw best)
    accepted = {t: Counter() for t in labels}                                # true class -> accepted shape or 'rejected'
    for truth in labels:
        for _ in range(n_per_class):
            pts = synth(truth, rng, noise)
            if path_length(pts) <= 0:
                continue
            r = rec.classify("eval", pts, 0.0)                                # the real accept rule, cooldown off
            conf[truth][r.shape if r else "none"] += 1
            accepted[truth][r.shape if r and r.accepted else "rejected"] += 1
    return labels, conf, accepted


def report(labels, conf, accepted, n):
    print("Raw best match (rows = true shape, columns = predicted):")
    cols = list(SHAPES)
    print(f"{'':10}" + "".join(f"{c:>9}" for c in cols))
    for t in labels:
        print(f"{t:10}" + "".join(f"{conf[t][c]:>9}" for c in cols))
    print("\nAfter the accept rule (score and margin):")
    print(f"{'':10}" + "".join(f"{c:>9}" for c in cols) + f"{'rejected':>10}")
    for t in labels:
        print(f"{t:10}" + "".join(f"{accepted[t][c]:>9}" for c in cols) + f"{accepted[t]['rejected']:>10}")
    stats = {}
    for t in SHAPES:                                     # right = the accepted shape leads to the same action as the true one
        stats[t] = sum(accepted[t][c] for c in SHAPES if ACTION_OF[c] == ACTION_OF[t]) / n
    wrong = sum(accepted[t][c] for t in SHAPES for c in SHAPES if ACTION_OF[c] != ACTION_OF[t]) / (n * len(SHAPES))
    false_accept = sum(accepted["wander"][c] for c in SHAPES) / n
    print("\nrecall per shape (accepted as the right ACTION):", {k: round(v, 3) for k, v in stats.items()})
    print(f"wrong ACTION accepted for a real action: {wrong:.3f}")
    print(f"random movement accepted as an action: {false_accept:.3f}")
    return stats, wrong, false_accept


if __name__ == "__main__":
    n = 150
    report(*evaluate(n), n)
    sys.exit(0)
