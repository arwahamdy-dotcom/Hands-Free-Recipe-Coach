/* Checks for web/eyegaze/gaze-core.js (region dwell/visits, the adaptive rule, accuracy helpers).
   No browser, no camera:   node eyegaze/test_gaze_core.js                                          */
"use strict";
const GC = require("../web/eyegaze/gaze-core.js");
let pass = 0, fail = 0;
function check(name, ok, detail) { (ok ? pass++ : fail++); console.log(`  [${ok ? "PASS" : "FAIL"}] ${name}` + (!ok && detail !== undefined ? `  (${detail})` : "")); }
const near = (a, b, tol) => Math.abs(a - b) <= tol;

const rects = {
  instruction: {left: 40, top: 40, right: 900, bottom: 160},
  ingredients: {left: 40, top: 200, right: 900, bottom: 320},
  timer: {left: 40, top: 360, right: 900, bottom: 560},
};
const mk = (r) => new GC.RegionTracker({instruction: () => r.instruction, ingredients: () => r.ingredients, timer: () => r.timer});
const centre = (r) => ({x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2});
/* stream(tracker, [[regionId|"off"|"away", ms], ...]) at 30 Hz from t0 */
function stream(tr, plan, t0 = 1000, rs = rects) {
  let t = t0;
  for (const [where, ms] of plan) {
    for (let e = 0; e < ms; e += 33) {
      t += 33;
      if (where === "away") tr.feed({t, x: NaN, y: NaN, valid: false});
      else if (where === "off") tr.feed({t, x: 1100, y: 650, valid: true});
      else tr.feed(Object.assign({t, valid: true}, centre(rs[where])));
    }
  }
  return t;
}

console.log("RegionTracker");
{
  const tr = mk(rects);
  // four looks at the timer (about 0.8 s each) between looks at the instruction (1 s each)
  const plan = []; for (let i = 0; i < 4; i++) plan.push(["instruction", 1000], ["timer", 800]);
  stream(tr, plan);
  const s = tr.summary();
  check("4 visits to the timer are counted", s.regions.timer.visits === 4, s.regions.timer.visits);
  check("timer dwell is about 3.2 s", near(s.regions.timer.dwellMs, 3200, 250), s.regions.timer.dwellMs);
  check("instruction visits counted too", s.regions.instruction.visits === 4, s.regions.instruction.visits);
  check("valid time is the sum of all valid samples", near(s.validMs, 7200, 400), s.validMs);
  check("valid ratio is 1 with no missed samples", s.validRatio === 1);
  check("handoff record text matches the plan's example format",
    GC.formatRecord({regions: {timer: {visits: 4, dwellMs: 3200}}, validMs: 25000}, "timer") ===
    "Timer region | 4 visits | 3.2 seconds of dwell time | 25 seconds of valid tracking");
}
{
  const tr = mk(rects);
  // flicker across the border faster than enterMs: never a visit
  let t = 1000;
  for (let i = 0; i < 60; i++) { t += 30; tr.feed({t, x: 400, y: i % 2 ? 200 + 10 : 150, valid: true}); }
  check("jitter between two regions makes no visits", tr.summary().regions.timer.visits + tr.summary().regions.instruction.visits + tr.summary().regions.ingredients.visits === 0);
}
{
  const tr = mk(rects);
  const t = stream(tr, [["timer", 1000], ["away", 1000], ["timer", 1000]]);
  const s = tr.summary();
  check("looking away ends the visit, coming back is a new visit", s.regions.timer.visits === 2, s.regions.timer.visits);
  check("missed samples are counted", s.missedSamples > 25, s.missedSamples);
  check("valid ratio drops with missed samples", s.validRatio < 0.8 && s.validRatio > 0.5, s.validRatio);
  check("away time is not credited to any region", near(s.regions.timer.dwellMs, 2000, 150), s.regions.timer.dwellMs);
}
{
  const tr = mk(rects);
  tr.feed(Object.assign({t: 1000, valid: true}, centre(rects.timer)));
  tr.feed(Object.assign({t: 3000, valid: true}, centre(rects.timer)));      // 2 s without samples = tracking lost
  const s = tr.summary();
  check("a gap longer than maxGapMs credits no time", s.regions.timer.dwellMs === 0 && s.validMs === 0, JSON.stringify(s.regions.timer));
}
{
  const tr = mk(rects);
  stream(tr, [["off", 1000]]);
  const s = tr.summary();
  check("gaze on screen but outside every region is tracked separately", s.outsideMs > 900 && s.regions.timer.dwellMs === 0, s.outsideMs);
  const tr2 = mk(rects);
  for (let i = 1; i <= 20; i++) tr2.feed({t: 1000 + i * 33, x: 5000, y: 5000, valid: true});
  check("gaze outside the window is not valid", tr2.summary().validMs === 0 && tr2.summary().missedSamples === 20);
}
{
  // scroll: the same gaze point moves from the timer to the instruction because the rectangles moved
  const moving = {instruction: {...rects.instruction}, ingredients: {...rects.ingredients}, timer: {...rects.timer}};
  const tr = new GC.RegionTracker({instruction: () => moving.instruction, ingredients: () => moving.ingredients, timer: () => moving.timer});
  const p = centre(rects.timer);
  let t = 1000;
  for (let i = 0; i < 20; i++) { t += 33; tr.feed({t, x: p.x, y: p.y, valid: true}); }
  for (const k of Object.keys(moving)) { moving[k] = {...moving[k], top: moving[k].top + 400, bottom: moving[k].bottom + 400}; }   // page scrolled up by 400 px
  moving.instruction.top -= 0; // keep as is
  const p2 = {x: p.x, y: p.y};                                                                                  // same gaze point
  let seen = null;
  for (let i = 0; i < 20; i++) { t += 33; seen = tr.feed({t, x: p2.x, y: p2.y, valid: true}); }
  check("region positions are re-read after a scroll", seen !== "timer", seen);
}
{
  const tr = mk(rects);
  stream(tr, [["timer", 500]]); tr.pause(); stream(tr, [["timer", 500]], 9000);
  check("pause() stops credit across ignored periods and starts a fresh visit", tr.summary().regions.timer.visits === 2 && tr.summary().regions.timer.dwellMs < 1100, JSON.stringify(tr.summary().regions.timer));
}
{
  const tr = mk(rects); stream(tr, [["timer", 500]]); tr.reset();
  check("reset() clears everything", tr.summary().samples === 0 && tr.summary().regions.timer.visits === 0);
}

console.log("Adaptive rule");
const good = {regions: {timer: {visits: 4, dwellMs: 3200}}, validMs: 25000, trackedMs: 27000, validRatio: 0.926};
check("repeated timer looks with enough data enlarge", GC.decideTimerEnlarge(good).enlarge === true);
check("the plan's example record triggers with the default starting values", GC.decideTimerEnlarge(good).reason === "enlarge");
check("too few visits does not enlarge", GC.decideTimerEnlarge({...good, regions: {timer: {visits: 2, dwellMs: 3200}}}).reason === "not-repeated");
check("too little dwell does not enlarge", GC.decideTimerEnlarge({...good, regions: {timer: {visits: 5, dwellMs: 500}}}).reason === "not-repeated");
check("not enough valid time waits", GC.decideTimerEnlarge({...good, validMs: 8000}).reason === "not-enough-data");
check("low valid ratio keeps the normal view", GC.decideTimerEnlarge({...good, validRatio: 0.4, trackedMs: 62000}).reason === "low-quality");
check("poor calibration keeps the normal view", GC.decideTimerEnlarge(good, null, "poor").enlarge === false);
check("no summary keeps the normal view", GC.decideTimerEnlarge(null).reason === "no-summary");
check("thresholds can be changed after the pilot", GC.decideTimerEnlarge({...good, regions: {timer: {visits: 2, dwellMs: 3200}}}, {minVisits: 2}).enlarge === true);

console.log("Accuracy helpers");
{
  const ok = GC.evaluateValidation([
    {target: {x: 300, y: 200}, predictions: [{x: 320, y: 210}, {x: 310, y: 190}]},
    {target: {x: 900, y: 200}, predictions: [{x: 880, y: 230}]},
    {target: {x: 600, y: 600}, predictions: [{x: 650, y: 620}]}], 1280);
  check("small errors are rated good", ok.quality === "good", ok.quality + " " + ok.meanErrorPx);
  const bad = GC.evaluateValidation([{target: {x: 300, y: 200}, predictions: [{x: 700, y: 500}]}, {target: {x: 900, y: 200}, predictions: [{x: 300, y: 600}]}], 1280);
  check("large errors are rated poor", bad.quality === "poor");
  const none = GC.evaluateValidation([{target: {x: 1, y: 1}, predictions: []}, {target: {x: 2, y: 2}, predictions: []}], 1280);
  check("no data is rated poor, not a crash", none.quality === "poor" && none.meanErrorPx === null);
  const cm = GC.buildConfusion([
    {expected: "timer", counts: {timer: 70, instruction: 20, outside: 10}, missed: 5},
    {expected: "away", counts: {outside: 10, timer: 2}, missed: 88}]);
  check("confusion: correct rate and mix-ups", cm.timer.correctRate === 0.7 && cm.timer.mixups[0].region === "instruction", JSON.stringify(cm.timer));
  check("confusion: looking away counts missed samples", cm.away.missedRate === 0.88 && cm.away.correct === 10);
  check("csv quoting", GC.toCsv([{a: 'x,"y"', b: 1}], ["a", "b"]) === 'a,b\n"x,""y""",1\n');
}

console.log(`${pass} / ${pass + fail} checks passed`);
process.exit(fail ? 1 : 0);
