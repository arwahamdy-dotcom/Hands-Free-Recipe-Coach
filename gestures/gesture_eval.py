"""
gesture_eval.py - the tests for your report (hit rate, confusion, false positives).

    python gesture_eval.py --condition normal                  # 20 attempts for each of the 8 gestures
    python gesture_eval.py --condition dim --hand right        # same, in dim light
    python gesture_eval.py --condition far --only swipe_right,circle --attempts 10
    python gesture_eval.py --false-positive --condition normal # 2 minutes of normal cooking movements
    python gesture_eval.py --summary                           # tables for the report

How a hit-rate attempt works
  1. The window tells you which gesture to do and counts down a REST time.
     Lower your hand during the rest. No keys are used: each block starts by itself after a countdown;
     stop with Ctrl+C in the terminal.
  2. GO: do the gesture. The FIRST gesture the engine fires decides the outcome:
        hit       = it fired the expected gesture
        confused  = it fired a DIFFERENT gesture (goes into the confusion matrix)
        miss      = nothing fired before the time ran out
     For misses, the reasons the engine gave (rejected / cancelled) are saved.
  3. Anything that fires after the attempt ended is saved as "stray".
During the test every gesture is allowed on the screen (the hardest case).
Open Palm attempts alternate pause, resume, pause, resume ...
Point counts as a hit when the Point pose is held 0.5 s.

Everything is appended to eval_results/attempts.csv and
eval_results/false_positives.csv, so you can stop (Q) and continue later.
Use --condition and --hand to label each run: normal, dim, far, left-hand,
wet-hands ... --summary then groups the numbers by those labels.
"""
import argparse
import csv
import os
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime

import gesture_config as cfg
from gesture_logic import GestureEngine

RESULT_DIR = "eval_results"
ATTEMPT_FILE = os.path.join(RESULT_DIR, "attempts.csv")
FP_FILE = os.path.join(RESULT_DIR, "false_positives.csv")
FP_RUNS_FILE = os.path.join(RESULT_DIR, "false_positive_runs.csv")
SUMMARY_FILE = os.path.join(RESULT_DIR, "summary.md")

TEST_GESTURES = ["point", "select", "swipe_right", "swipe_left", "open_palm",
                 "thumbs_up", "thumbs_down", "circle"]
NAMES = {"point": "Point", "select": "Pinch and Hold", "swipe_right": "Swipe Right",
         "swipe_left": "Swipe Left", "open_palm": "Open Palm",
         "thumbs_up": "Thumbs Up", "thumbs_down": "Thumbs Down", "circle": "Circle"}
HOWTO = {
    "point": "Index finger out, other fingers curled. Hold it 0.5 s.",
    "select": "Point first, then touch thumb and index fingertip and HOLD.",
    "swipe_right": "Open hand, sweep it to the RIGHT quickly.",
    "swipe_left": "Open hand, sweep it to the LEFT quickly.",
    "open_palm": "Flat upright palm, hold STILL. (pause, then resume, ...)",
    "thumbs_up": "Fist with the thumb pointing UP. Hold it.",
    "thumbs_down": "Fist with the thumb pointing DOWN. Hold it.",
    "circle": "Point, then draw a small circle in the air and pause.",
}
WINDOW = {"point": 3.0, "select": 4.0, "swipe_right": 3.0, "swipe_left": 3.0,
          "open_palm": 4.5, "thumbs_up": 3.5, "thumbs_down": 3.5, "circle": 4.5}
INTRO_TIME = 6.0         # countdown before each gesture block starts by itself
REST_TIME = 1.8          # seconds to lower the hand between attempts
RESULT_TIME = 0.9        # seconds the outcome is shown
POINT_HOLD = 0.5         # seconds of Point pose that count as a Point "hit"
ATTEMPT_COLUMNS = ["time", "condition", "hand", "gesture", "attempt",
                   "outcome", "detected", "delay_s", "note"]
FP_COLUMNS = ["time", "condition", "hand", "gesture", "at_s", "detail"]
FP_RUN_COLUMNS = ["condition", "hand", "seconds", "near"]


# ======================================================================
# Result files
# ======================================================================
def append_row(path, columns, row):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        if new:
            w.writeheader()
        w.writerow({c: row.get(c, "") for c in columns})


def stamp():
    return datetime.now().isoformat(timespec="seconds")


# ======================================================================
# The attempt state machine (no camera code: easy to test)
# ======================================================================
class EvalRunner:
    """step(now, result, space) is called once per frame and returns a dict
    for the screen. rows go to `sink(row)` as soon as an attempt is decided."""

    def __init__(self, engine, gestures, attempts, condition, hand, sink):
        self.engine = engine
        self.gestures = list(gestures)
        self.attempts = attempts
        self.condition, self.hand, self.sink = condition, hand, sink
        self.g = 0                       # index of the current gesture
        self.n = 1                       # current attempt number
        self.phase = "intro"             # intro | rest | go | result | done
        self.phase_until = None
        self.go_start = 0.0
        self.notes = []
        self.point_since = None
        self.outcome = ""
        self.finished = False

    # -------- helpers --------
    @property
    def gesture(self):
        return self.gestures[min(self.g, len(self.gestures) - 1)]

    def _row(self, outcome, detected="", delay="", note=""):
        row = {"time": stamp(), "condition": self.condition, "hand": self.hand,
               "gesture": self.gesture, "attempt": self.n, "outcome": outcome,
               "detected": detected, "delay_s": delay, "note": note}
        self.sink(row)

    def _decide(self, now, outcome, detected="", delay=""):
        self._row(outcome, detected, delay, "; ".join(self.notes)[:200])
        self.outcome = outcome if outcome != "confused" else f"confused with {detected}"
        self.phase = "result"
        self.phase_until = now + RESULT_TIME

    def _next_attempt(self, now):
        if self.n < self.attempts:
            self.n += 1
            self.phase, self.phase_until = "rest", now + REST_TIME
            return
        if self.engine.paused:
            self.engine.force_resume()
        self.g += 1
        self.n = 1
        if self.g >= len(self.gestures):
            self.phase = "done"
            self.finished = True
        else:
            self.phase = "intro"
            self.phase_until = None

    # -------- per frame --------
    def step(self, now, result, space=False):
        ui = {"phase": self.phase, "gesture": self.gesture, "n": self.n,
              "total": self.attempts, "g": self.g + 1, "g_total": len(self.gestures),
              "time_left": 0.0, "outcome": self.outcome}
        if self.phase == "intro":
            if self.phase_until is None:
                self.phase_until = now + INTRO_TIME
            ui["time_left"] = max(self.phase_until - now, 0.0)
            if space or now >= self.phase_until:
                self.engine.force_resume()
                self.phase, self.phase_until = "rest", now + REST_TIME
        elif self.phase == "rest":
            ui["time_left"] = max(self.phase_until - now, 0.0)
            for e in result.events:                       # late stuff from the last attempt
                if e["type"] == "fired":
                    self._row("stray", e["name"], note="during rest")
            if now >= self.phase_until:
                self.phase, self.go_start = "go", now
                self.notes, self.point_since = [], None
        elif self.phase == "go":
            ui["time_left"] = max(WINDOW[self.gesture] - (now - self.go_start), 0.0)
            if self.gesture == "open_palm":
                ui["expect"] = "RESUME" if self.engine.paused else "PAUSE"
            decided = False
            for e in result.events:
                if e["type"] == "fired" and not decided:
                    decided = True
                    delay = round(now - self.go_start, 2)
                    if e["name"] == self.gesture:
                        self._decide(now, "hit", e["name"], delay)
                    else:
                        self._decide(now, "confused", e["name"], delay)
                elif e["type"] == "fired":
                    self._row("stray", e["name"], note="same frame")
                elif e["type"] in ("rejected", "cancelled", "blocked"):
                    self.notes.append(e["detail"])
            if not decided and self.gesture == "point":
                if result.pose == "point":
                    self.point_since = self.point_since or now
                    if now - self.point_since >= POINT_HOLD:
                        self._decide(now, "hit", "point", round(now - self.go_start, 2))
                        decided = True
                else:
                    self.point_since = None
            if not decided and now - self.go_start >= WINDOW[self.gesture]:
                self._decide(now, "miss", "none")
        elif self.phase == "result":
            for e in result.events:
                if e["type"] == "fired":
                    self._row("stray", e["name"], note="after the attempt")
            if now >= self.phase_until:
                self._next_attempt(now)
        ui["phase"] = self.phase
        ui["gesture"] = self.gesture
        ui["n"], ui["g"] = self.n, self.g + 1
        return ui


class FalsePositiveRunner:
    """Counts every gesture that fires while you do normal movements."""

    def __init__(self, engine, seconds, condition, hand, sink):
        self.engine, self.seconds = engine, seconds
        self.condition, self.hand, self.sink = condition, hand, sink
        self.start = None
        self.count = 0
        self.near = Counter()
        self.finished = False
        self.last = ""

    def step(self, now, result):
        if self.start is None:
            self.start = now
        t = now - self.start
        for e in result.events:
            if e["type"] == "fired":
                self.count += 1
                self.last = f"{e['name']} at {t:.0f}s"
                self.sink({"time": stamp(), "condition": self.condition,
                           "hand": self.hand, "gesture": e["name"],
                           "at_s": round(t, 1), "detail": e.get("detail", "")})
            elif e["type"] == "rejected":
                self.near[e["detail"].split("(")[0].strip()] += 1
        if t >= self.seconds:
            self.finished = True
        return {"left": max(self.seconds - t, 0.0), "count": self.count, "last": self.last}


# ======================================================================
# Summary for the report
# ======================================================================
def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def summarize(attempt_rows, fp_rows, fp_runs=()):
    """Returns markdown text with the numbers for the report."""
    out = []
    groups = defaultdict(list)
    for r in attempt_rows:
        groups[(r["condition"], r["hand"])].append(r)
    if not groups:
        out.append("No attempts recorded yet. Run: python gesture_eval.py --condition normal\n")
    for (cond, hand), rows in sorted(groups.items()):
        out.append(f"## Hit rate - condition: {cond}, hand: {hand}\n")
        out.append("| Gesture | Attempts | Hits | Hit rate | Median time to fire | Missed | Confused | Stray |")
        out.append("|---|---|---|---|---|---|---|---|")
        tot_a = tot_h = 0
        for g in TEST_GESTURES:
            gr = [r for r in rows if r["gesture"] == g]
            att = [r for r in gr if r["outcome"] in ("hit", "miss", "confused")]
            if not att:
                continue
            hits = [r for r in att if r["outcome"] == "hit"]
            delays = [float(r["delay_s"]) for r in hits if r["delay_s"] != ""]
            med = f"{statistics.median(delays):.2f} s" if delays else "-"
            miss = sum(1 for r in att if r["outcome"] == "miss")
            conf = sum(1 for r in att if r["outcome"] == "confused")
            stray = sum(1 for r in gr if r["outcome"] == "stray")
            out.append(f"| {NAMES[g]} | {len(att)} | {len(hits)} | "
                       f"{100 * len(hits) / len(att):.0f}% | {med} | {miss} | {conf} | {stray} |")
            tot_a += len(att)
            tot_h += len(hits)
        if tot_a:
            out.append(f"| **All** | {tot_a} | {tot_h} | **{100 * tot_h / tot_a:.0f}%** | | | | |")
        out.append("")
        # confusion matrix
        seen = [g for g in TEST_GESTURES if any(r["gesture"] == g and r["outcome"] in ("hit", "miss", "confused") for r in rows)]
        cols = seen + [g for g in TEST_GESTURES if g not in seen and any(
            r["detected"] == g and r["outcome"] == "confused" for r in rows)]
        out.append(f"### Confusion matrix ({cond}, {hand}) - rows: what you did, columns: what was detected\n")
        out.append("| Did \\ Detected | " + " | ".join(NAMES[c] for c in cols) + " | Nothing |")
        out.append("|---|" + "---|" * (len(cols) + 1))
        for g in seen:
            att = [r for r in rows if r["gesture"] == g and r["outcome"] in ("hit", "miss", "confused")]
            cnt = Counter(r["detected"] if r["outcome"] != "miss" else "none" for r in att)
            out.append(f"| {NAMES[g]} | " + " | ".join(str(cnt.get(c, 0)) for c in cols)
                       + f" | {cnt.get('none', 0)} |")
        out.append("")
        reasons = Counter()
        for r in rows:
            if r["outcome"] == "miss" and r["note"]:
                for part in r["note"].split(";"):
                    reasons[part.strip().split(":", 1)[-1].strip()[:60]] += 1
        if reasons:
            out.append("Reasons the engine gave for misses: " + ", ".join(
                f"{k} x{v}" for k, v in reasons.most_common(6)) + "\n")
    # false positives
    fp_groups = defaultdict(list)
    for r in fp_rows:
        fp_groups[(r["condition"], r["hand"])].append(r)
    if fp_rows or fp_runs:
        out.append("## False-positive test (goal: zero)\n")
    out_runs = []
    for run in fp_runs:
        k = (run["condition"], run["hand"])
        n = len(fp_groups.get(k, []))
        names = Counter(r["gesture"] for r in fp_groups.get(k, []))
        extra = "" if not names else " (" + ", ".join(f"{a} x{b}" for a, b in names.items()) + ")"
        out_runs.append(f"- {run['condition']}, {run['hand']}: **{n}** false positives in "
                        f"{run['seconds']} s{extra}; near misses (rejected attempts): {run['near']}")
    out += out_runs
    return "\n".join(out) + "\n"


# ======================================================================
# Camera programs
# ======================================================================
def draw_big(frame, text, y, scale=1.0, colour=(255, 255, 255)):
    import cv2
    h, w = frame.shape[:2]
    size = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)[0]
    cv2.putText(frame, text, (max((w - size[0]) // 2, 10), y),
                cv2.FONT_HERSHEY_SIMPLEX, scale, colour, 2, cv2.LINE_AA)


def run_camera(args):
    import cv2
    from gesture_app import (AMBER, BLUE, GREEN, RED, WHITE, HandCamera,
                             draw_chip, draw_trail)
    cam = HandCamera(index=args.camera)
    if not cam.opened:
        print("Camera not available. Check the cable or use --camera 1.")
        return
    engine = None
    runner = None
    try:
        while True:
            frame, points, hand = cam.read()
            if frame is None:
                break
            h, w = frame.shape[:2]
            now = time.time()
            if engine is None:
                engine = GestureEngine(aspect=w / h, allowed=set(cfg.ALL_GESTURES) - {"open_palm"},
                                       user_templates=_load_user_templates())
                if args.false_positive:
                    runner = FalsePositiveRunner(
                        engine, args.minutes * 60, args.condition, args.hand,
                        lambda r: append_row(FP_FILE, FP_COLUMNS, r))
                else:
                    gestures = ([g.strip() for g in args.only.split(",")] if args.only
                                else TEST_GESTURES)
                    bad = [g for g in gestures if g not in TEST_GESTURES]
                    if bad:
                        print("Unknown gesture(s):", bad, "- choose from", TEST_GESTURES)
                        return
                    runner = EvalRunner(engine, gestures, args.attempts, args.condition,
                                        args.hand, lambda r: append_row(ATTEMPT_FILE, ATTEMPT_COLUMNS, r))
            result = engine.update(points, now)
            if hand is not None:
                cam.draw_landmarks(frame, hand)
            cv2.waitKey(1)              # keeps the window alive; keys are NOT read

            cv2.rectangle(frame, (0, 0), (w, 110), (30, 30, 30), -1)
            if args.false_positive:
                ui = runner.step(now, result)
                draw_big(frame, "FALSE-POSITIVE TEST: do normal cooking movements, NO gestures", 35, 0.8)
                draw_big(frame, f"time left {ui['left']:.0f} s    false positives so far: {ui['count']}",
                         75, 0.9, RED if ui["count"] else GREEN)
                if ui["last"]:
                    draw_big(frame, f"last: {ui['last']}", h - 30, 0.7, AMBER)
                if runner.finished:
                    append_row(FP_RUNS_FILE, FP_RUN_COLUMNS,
                               {"condition": args.condition, "hand": args.hand,
                                "seconds": args.minutes * 60,
                                "near": sum(runner.near.values())})
                    print(f"Done: {runner.count} false positive(s) in {args.minutes} min.")
                    break
            else:
                ui = runner.step(now, result)
                g = ui["gesture"]
                head = f"{NAMES[g]}   ({ui['g']}/{ui['g_total']})"
                if ui["phase"] == "intro":
                    draw_big(frame, head, 35, 0.9)
                    draw_big(frame, HOWTO[g], 75, 0.6, AMBER)
                    draw_big(frame, f"{args.attempts} attempts. Starting in {ui['time_left']:.0f} s ...", h - 30, 0.8, GREEN)
                elif ui["phase"] == "rest":
                    draw_big(frame, f"{head}   attempt {ui['n']}/{ui['total']}", 35, 0.9)
                    draw_big(frame, f"REST - lower your hand ({ui['time_left']:.1f})", 80, 0.9, AMBER)
                elif ui["phase"] == "go":
                    extra = f"  -> {ui['expect']}" if "expect" in ui else ""
                    draw_big(frame, f"{head}   attempt {ui['n']}/{ui['total']}", 35, 0.9)
                    draw_big(frame, f"GO!{extra}   {ui['time_left']:.1f}", 85, 1.2, GREEN)
                    draw_big(frame, HOWTO[g], h - 30, 0.55)
                elif ui["phase"] == "result":
                    ok = ui["outcome"] == "hit"
                    draw_big(frame, ui["outcome"].upper(), 85, 1.3, GREEN if ok else RED)
                elif ui["phase"] == "done":
                    draw_big(frame, "ALL DONE. Run: python gesture_eval.py --summary", 70, 0.9, GREEN)
                if result.circle_trail:
                    draw_trail(frame, result.circle_trail, GREEN)
                if runner.finished:
                    cv2.imshow("Gesture evaluation", frame)
                    cv2.waitKey(1500)
                    break
            draw_chip(frame, f"pose: {result.label}", BLUE, y=120, w=240)
            cv2.imshow("Gesture evaluation", frame)
    except KeyboardInterrupt:
        pass                            # Ctrl+C in the terminal stops the test
    finally:
        cam.close()
        cv2.destroyAllWindows()
    print("Saved in the folder", RESULT_DIR, "- run  python gesture_eval.py --summary")


def _load_user_templates():
    try:
        from gesture_app import load_templates
        return load_templates()
    except Exception:
        return []


def show_summary():
    text = summarize(read_csv(ATTEMPT_FILE), read_csv(FP_FILE), read_csv(FP_RUNS_FILE))
    print(text)
    os.makedirs(RESULT_DIR, exist_ok=True)
    with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
        f.write("# Gesture test results\n\n" + text)
    print("(also saved to", SUMMARY_FILE + ")")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gesture hit-rate and false-positive tests")
    ap.add_argument("--condition", default="normal", help="label: normal, dim, far, wet-hands ...")
    ap.add_argument("--hand", default="right", help="label: right or left")
    ap.add_argument("--attempts", type=int, default=20, help="attempts per gesture (default 20)")
    ap.add_argument("--only", help="comma list, e.g. select,circle")
    ap.add_argument("--false-positive", action="store_true", help="run the false-positive test")
    ap.add_argument("--minutes", type=float, default=2.0, help="length of the false-positive test")
    ap.add_argument("--summary", action="store_true", help="print the tables for the report")
    ap.add_argument("--camera", type=int, default=cfg.CAMERA_INDEX)
    args = ap.parse_args(argv)
    if args.summary:
        show_summary()
    else:
        run_camera(args)


if __name__ == "__main__":
    main()