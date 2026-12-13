/* gaze-core.js - the pure logic of the Eye Gaze workstream (Members 4 and 5).
   No camera, no DOM and no WebGazer in this file, so it runs in the browser AND in Node
   (see eyegaze/test_gaze_core.js).

   What it does
   1. RegionTracker : turns gaze samples {t, x, y, valid} into per-region dwell time and visit counts,
                      using region rectangles that are read again for every sample (so scroll and
                      resize are handled), and valid tracking time.
   2. decideTimerEnlarge : the Adaptive View rule (Member 5) - "enough valid data AND the user keeps
                      coming back to the timer" -> enlarge the timer digits at the next step boundary.
   3. evaluateValidation / buildConfusion : accuracy numbers for calibration and region tests (Member 4).

   Privacy: only counters are kept. No video, no raw gaze trail is stored or sent anywhere. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.GazeCore = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  /* The three regions of the cooking screen. Member 5 owns these IDs, Member 4 reads them. */
  const REGION_IDS = ["instruction", "timer", "ingredients"];
  const REGION_LABELS = {instruction: "Instruction", timer: "Timer", ingredients: "Ingredients"};

  /* Starting values. The plan says: "The team should set the trigger after the calibration pilot",
     so every number here can be overridden (adaptive-view.js exposes them in the Study panel). */
  const DEFAULTS = {
    maxGapMs: 250,        // longer gap between two samples = tracking was lost, that time is not credited
    enterMs: 120,         // must stay in a region this long before a visit is counted (kills jitter at borders)
    leaveMs: 250,         // must stay out of a region this long before the visit ends
    paddingPx: 24,        // gaze error tolerance added around every region
    viewportMarginPx: 0,  // samples further outside the window than this are "not valid"
  };
  const TRIGGER_DEFAULTS = {
    minVisits: 3,         // repeated looks at the timer
    minDwellMs: 2000,     // total time on the timer
    minValidMs: 15000,    // enough valid tracking time to trust the numbers
    minValidRatio: 0.6,   // valid time / tracked time; below this the gaze is "low quality"
  };

  const isNum = (v) => typeof v === "number" && isFinite(v);

  /* ---------------------------------------------------------------- RegionTracker */
  class RegionTracker {
    /* regions: {id: () => {left, top, right, bottom} | null}  (viewport coordinates, like getBoundingClientRect) */
    constructor(regions, options) {
      this.cfg = Object.assign({}, DEFAULTS, options || {});
      this.regions = regions || {};
      this.viewport = () => ({
        width: typeof innerWidth === "number" ? innerWidth : 1280,
        height: typeof innerHeight === "number" ? innerHeight : 720,
      });
      this.reset();
    }

    reset() {
      this.ids = Object.keys(this.regions);
      this.stats = {};
      this.ids.forEach((id) => (this.stats[id] = {visits: 0, dwellMs: 0}));
      this.outsideMs = 0;       // valid gaze that is on the screen but in no region
      this.validMs = 0;
      this.trackedMs = 0;
      this.samples = 0;
      this.missed = 0;          // samples without a usable gaze point
      this.lastT = null;
      this.current = null;      // confirmed region of the current visit
      this.cand = null;         // {region, since} waiting to be confirmed
      this.lastRegion = null;
    }

    /* Call while samples are being ignored (other screen, dialog open, tab hidden):
       the next sample starts a fresh stretch and no time is credited for the pause. */
    pause() { this.lastT = null; this.current = null; this.cand = null; }

    setRegions(regions) {
      this.regions = regions || {};
      this.ids.forEach((id) => { if (!(id in this.regions)) delete this.stats[id]; });
      Object.keys(this.regions).forEach((id) => { if (!this.stats[id]) this.stats[id] = {visits: 0, dwellMs: 0}; });
      this.ids = Object.keys(this.regions);
    }

    /* Which region contains this point right now? Rectangles are read fresh, so a scroll or resize
       between two samples is picked up automatically. Smallest region wins if padded areas overlap. */
    hit(x, y) {
      let best = null, bestArea = Infinity;
      for (const id of this.ids) {
        const get = this.regions[id];
        const r = typeof get === "function" ? get() : get;
        if (!r) continue;
        const p = this.cfg.paddingPx;
        const inside = x >= r.left - p && x <= r.right + p && y >= r.top - p && y <= r.bottom + p;
        if (!inside) continue;
        // a point really inside the region beats a point only inside the padding
        const exact = x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
        const area = (r.right - r.left) * (r.bottom - r.top) + (exact ? 0 : 1e9);
        if (area < bestArea) { best = id; bestArea = area; }
      }
      return best;
    }

    usable(s) {
      if (!s || s.valid === false || !isNum(s.x) || !isNum(s.y)) return false;
      const vp = this.viewport(), m = this.cfg.viewportMarginPx;
      return s.x >= -m && s.y >= -m && s.x <= vp.width + m && s.y <= vp.height + m;
    }

    /* Feed one sample: {t: ms, x, y, valid?}. Returns the region id the sample fell into (or null). */
    feed(s) {
      const t = s.t;
      let dt = 0, gap = false;
      if (this.lastT !== null) {
        const d = t - this.lastT;
        if (d > this.cfg.maxGapMs) gap = true;   // tracking was lost in between: do not credit the gap
        else if (d > 0) dt = d;
      }
      this.lastT = t;
      this.samples++;
      this.trackedMs += dt;

      const ok = this.usable(s);
      let region = null;
      if (ok) {
        this.validMs += dt;
        region = this.hit(s.x, s.y);
        if (region) this.stats[region].dwellMs += dt; else this.outsideMs += dt;
      } else {
        this.missed++;
      }
      this._visit(gap || !ok ? null : region, t, gap);
      this.lastRegion = region;
      return region;
    }

    /* Visit state machine: enter after enterMs, leave after leaveMs (null = no region / no tracking). */
    _visit(raw, t, gap) {
      if (gap) { this.cand = null; this.current = null; }
      if (raw === this.current) { this.cand = null; return; }
      if (!this.cand || this.cand.region !== raw) { this.cand = {region: raw, since: t}; }
      const need = raw === null ? this.cfg.leaveMs : this.cfg.enterMs;
      if (t - this.cand.since >= need) {
        this.current = raw;
        this.cand = null;
        if (raw) this.stats[raw].visits++;
      }
    }

    /* The handoff record (Member 4 -> Member 5). Plain JSON, safe to keep in memory or copy by hand. */
    summary(extra) {
      const regions = {};
      this.ids.forEach((id) => {
        regions[id] = {visits: this.stats[id].visits, dwellMs: Math.round(this.stats[id].dwellMs)};
      });
      return Object.assign({
        schema: "gaze-summary/1",
        regions,
        outsideMs: Math.round(this.outsideMs),
        validMs: Math.round(this.validMs),
        trackedMs: Math.round(this.trackedMs),
        validRatio: this.trackedMs > 0 ? +(this.validMs / this.trackedMs).toFixed(3) : 0,
        samples: this.samples,
        missedSamples: this.missed,
      }, extra || {});
    }
  }

  /* "Timer region | 4 visits | 3.2 seconds of dwell time | 25 seconds of valid tracking time." */
  function formatRecord(summary, id) {
    const r = (summary.regions && summary.regions[id]) || {visits: 0, dwellMs: 0};
    const label = REGION_LABELS[id] || id;
    return label + " region | " + r.visits + " visit" + (r.visits === 1 ? "" : "s") + " | " +
      (r.dwellMs / 1000).toFixed(1) + " seconds of dwell time | " +
      Math.round((summary.validMs || 0) / 1000) + " seconds of valid tracking";
  }

  /* ---------------------------------------------------------------- Adaptive rule */
  /* Returns {enlarge, reason, metrics}. reason is one of
     "enlarge"            enough valid data and repeated timer looks
     "no-summary"         nothing to decide from
     "low-quality"        valid tracking ratio too low or calibration quality poor -> keep the normal view
     "not-enough-data"    not enough valid tracking time yet
     "not-repeated"       enough data, but the user is not returning to the timer often/long enough */
  function decideTimerEnlarge(summary, trigger, calibrationQuality) {
    const t = Object.assign({}, TRIGGER_DEFAULTS, trigger || {});
    if (!summary || !summary.regions) return {enlarge: false, reason: "no-summary", metrics: null};
    const timer = summary.regions.timer || {visits: 0, dwellMs: 0};
    const metrics = {visits: timer.visits, dwellMs: timer.dwellMs, validMs: summary.validMs || 0,
      validRatio: summary.validRatio || 0, calibrationQuality: calibrationQuality || null};
    if (calibrationQuality === "poor" || (summary.trackedMs > 0 && metrics.validRatio < t.minValidRatio))
      return {enlarge: false, reason: "low-quality", metrics};
    if (metrics.validMs < t.minValidMs) return {enlarge: false, reason: "not-enough-data", metrics};
    if (timer.visits >= t.minVisits && timer.dwellMs >= t.minDwellMs)
      return {enlarge: true, reason: "enlarge", metrics};
    return {enlarge: false, reason: "not-repeated", metrics};
  }

  const REASON_TEXT = {
    "enlarge": "You looked back at the timer several times, so its digits are larger from this step.",
    "no-summary": "No gaze data yet. Normal view kept.",
    "low-quality": "Gaze quality is low. Normal view kept.",
    "not-enough-data": "Not enough valid gaze time yet. Normal view kept.",
    "not-repeated": "No repeated timer looks. Normal view kept.",
  };

  /* ---------------------------------------------------------------- Accuracy helpers (Member 4) */
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const median = (xs) => {
    if (!xs.length) return null;
    const s = xs.slice().sort((a, b) => a - b), m = s.length >> 1;
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  };

  /* targets: [{target:{x,y}, predictions:[{x,y}...]}] collected while the participant looked at each
     NEW (never clicked during calibration) target. Quality is relative to the screen width:
       good  mean error <= 10% of width    ok <= 18%    poor otherwise / too few points. */
  function evaluateValidation(targets, viewportWidth) {
    const per = (targets || []).map((t) => {
      const n = t.predictions.length;
      if (!n) return {target: t.target, n: 0, errorPx: null};
      const c = {x: t.predictions.reduce((a, p) => a + p.x, 0) / n, y: t.predictions.reduce((a, p) => a + p.y, 0) / n};
      return {target: t.target, n, mean: c, errorPx: dist(c, t.target),
        medianErrorPx: median(t.predictions.map((p) => dist(p, t.target)))};
    });
    const have = per.filter((p) => p.errorPx !== null);
    const meanErrorPx = have.length ? have.reduce((a, p) => a + p.errorPx, 0) / have.length : null;
    const w = viewportWidth || 1280;
    let quality = "poor";
    if (meanErrorPx !== null && have.length >= Math.max(2, Math.ceil(per.length * 0.75))) {
      if (meanErrorPx <= 0.10 * w) quality = "good";
      else if (meanErrorPx <= 0.18 * w) quality = "ok";
    }
    return {per, meanErrorPx, meanErrorPctWidth: meanErrorPx === null ? null : +(100 * meanErrorPx / w).toFixed(1),
      targetsWithData: have.length, targetsTotal: per.length, quality};
  }

  /* rows: [{expected: "timer"|"away"|..., counts: {instruction:n, timer:n, ingredients:n, outside:n}, missed:n}]
     -> per-expected hit rate, mix-ups and missed share. */
  function buildConfusion(rows) {
    const out = {};
    (rows || []).forEach((r) => {
      const e = out[r.expected] || (out[r.expected] = {counts: {}, missed: 0, total: 0});
      Object.keys(r.counts || {}).forEach((k) => { e.counts[k] = (e.counts[k] || 0) + r.counts[k]; e.total += r.counts[k]; });
      e.missed += r.missed || 0;
    });
    Object.keys(out).forEach((k) => {
      const e = out[k], all = e.total + e.missed;
      e.correct = k === "away" ? (e.counts.outside || 0) : (e.counts[k] || 0);
      e.correctRate = e.total ? +(e.correct / e.total).toFixed(3) : null;
      e.missedRate = all ? +(e.missed / all).toFixed(3) : null;
      const wrong = Object.keys(e.counts).filter((c) => c !== (k === "away" ? "outside" : k) && e.counts[c] > 0);
      e.mixups = wrong.sort((a, b) => e.counts[b] - e.counts[a]).map((c) => ({region: c, samples: e.counts[c]}));
    });
    return out;
  }

  function toCsv(rows, columns) {
    const q = (v) => { const s = v === null || v === undefined ? "" : String(v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    return [columns.join(",")].concat(rows.map((r) => columns.map((c) => q(r[c])).join(","))).join("\n") + "\n";
  }

  return {REGION_IDS, REGION_LABELS, DEFAULTS, TRIGGER_DEFAULTS, REASON_TEXT, RegionTracker,
    formatRecord, decideTimerEnlarge, evaluateValidation, buildConfusion, toCsv};
});
