/* adaptive-view.js - Eye Gaze + Adaptive View on the existing cooking screen (Member 5, with Member 4's gaze signal).
   Injected into web/index.html by integration/hub.py. index.html itself is NOT edited: this file wraps V.cook()
   and uses the page's own globals (S, V, R, app, esc, toast, recipeIngredients, ingredientAmount).

   What the cook sees
   * Nothing changes until they open "Eye gaze & Adaptive View" at the bottom of the cooking screen (opt-in).
   * Three regions are marked on the cooking screen: instruction, ingredients, timer.
   * With Adaptive View on, the timer digits become larger at the NEXT STEP BOUNDARY (never in the middle of a step)
     after the cook has looked back at the timer repeatedly and there is enough valid gaze data.
   * Buttons and inputs never move: the timer's height is reserved up front.
   * Low gaze quality, no camera, or Adaptive View off = the normal view.                                           */
(function () {
  "use strict";
  if (!window.GazeCore || !window.GazeSource || typeof V === "undefined" || !V.cook) return;
  const GC = window.GazeCore, GS = window.GazeSource;

  /* ---------------------------------------------------------------- state */
  const st = {
    open: false, studyOpen: false,
    mode: null,             // null | "camera" | "mouse" | "scripted"
    source: null,
    tracking: false,
    busy: false,            // calibration overlay is up
    quality: null,          // calibration quality: good | ok | poor | null
    qualityText: "",
    adaptive: false,
    large: false,           // timer digits currently enlarged
    mock: null,             // sample summary used instead of live data
    mockName: "",
    status: "Eye tracking is off.",
    decision: null,         // last decision {enlarge, reason, metrics}
    trigger: Object.assign({}, GC.TRIGGER_DEFAULTS),
    showDebug: false,
    task: null,             // timer-reading helper: {t0}
    log: [],
    sessionStart: Date.now(),
    lastKey: null,
  };

  const rectOf = (id) => () => {
    const el = document.querySelector('[data-gaze-region="' + id + '"]');
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 ? r : null;
  };
  const tracker = new GC.RegionTracker({
    instruction: rectOf("instruction"), ingredients: rectOf("ingredients"), timer: rectOf("timer"),
  });

  const MOCKS = {
    "timer-heavy": {label: "Timer looked at often", summary: {schema: "gaze-summary/1",
      regions: {instruction: {visits: 6, dwellMs: 12000}, ingredients: {visits: 2, dwellMs: 3000}, timer: {visits: 4, dwellMs: 3200}},
      validMs: 25000, trackedMs: 27000, validRatio: 0.926, samples: 800, missedSamples: 60}},
    "few-looks": {label: "Few timer looks", summary: {schema: "gaze-summary/1",
      regions: {instruction: {visits: 7, dwellMs: 15000}, ingredients: {visits: 3, dwellMs: 4000}, timer: {visits: 1, dwellMs: 600}},
      validMs: 25000, trackedMs: 27000, validRatio: 0.926, samples: 800, missedSamples: 60}},
    "low-quality": {label: "Low tracking quality", summary: {schema: "gaze-summary/1",
      regions: {instruction: {visits: 6, dwellMs: 6000}, ingredients: {visits: 2, dwellMs: 1500}, timer: {visits: 5, dwellMs: 3000}},
      validMs: 25000, trackedMs: 60000, validRatio: 0.42, samples: 1800, missedSamples: 1000}},
  };

  const now = () => Date.now() - st.sessionStart;
  const logEvent = (type, data) => st.log.push(Object.assign({tMs: now(), type}, data || {}));
  const condition = () => (!st.adaptive ? "standard" : st.large ? "adaptive-large" : "adaptive-normal");

  /* ---------------------------------------------------------------- styles */
  const style = document.createElement("style");
  style.textContent = `
  .gaze-ingredients{margin-top:18px;padding:12px 16px;background:var(--sf);color:var(--gr);border-radius:10px}
  .gaze-ingredients h2{font-size:18px;margin-bottom:4px}
  .gaze-ingredients ul{padding-inline-start:20px;columns:2;column-gap:28px}
  .gaze-ingredients li{break-inside:avoid;margin:2px 0}
  body.adaptive-on .cook-timer .timer{min-height:136px;display:flex;align-items:center}
  .cook-timer .timer{transition:font-size .25s ease}
  .cook-timer.gaze-large .timer{font-size:112px;line-height:1.1}
  @media (prefers-reduced-motion:reduce){.cook-timer .timer{transition:none}}
  .gaze-panel{margin-top:22px;background:var(--sf);color:var(--gr);border:2px solid var(--ln);border-radius:12px;padding:12px 16px}
  .gaze-panel>summary,.gaze-panel details>summary{cursor:pointer;font-weight:700;min-height:32px}
  .gaze-panel p{margin:8px 0}
  .gaze-panel .gz-status{font-weight:600}
  .gaze-panel .gz-record{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:14px;background:var(--ds);padding:6px 10px;border-radius:8px}
  .gaze-panel label.gz-check{display:flex;gap:10px;align-items:center;margin:12px 0;font-weight:600}
  .gaze-panel label.gz-check input{width:24px;height:24px}
  .gaze-panel .row{margin-top:10px}
  .gaze-panel .btn{padding:10px 16px;font-size:15px}
  .gaze-panel input[type=number]{width:5.5em;min-height:40px;padding:4px 8px;border:2px solid var(--ln);border-radius:8px;background:var(--sf);color:var(--gr);font:inherit}
  .gaze-panel .gz-trig{display:flex;gap:14px;flex-wrap:wrap}.gaze-panel .gz-trig label{display:grid;gap:3px;font-size:14px}
  #gz-dot{position:fixed;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;background:#2f6fed;border:2px solid #fff;pointer-events:none;z-index:99998;display:none;opacity:.85}
  body.gz-debug [data-gaze-region]{outline:3px dashed #2f6fed;outline-offset:2px}
  `;
  document.head.appendChild(style);
  const dot = document.createElement("div");
  dot.id = "gz-dot";
  document.body.appendChild(dot);

  /* ---------------------------------------------------------------- the three regions */
  function tagRegions() {
    const cook = document.querySelector("#app .cook");
    if (!cook) return;
    const h1 = cook.querySelector("h1");
    const timer = cook.querySelector(".cook-timer");
    if (h1) h1.setAttribute("data-gaze-region", "instruction");
    if (timer) timer.setAttribute("data-gaze-region", "timer");
    const study = st.tracking || st.adaptive || st.mock;     // the ingredient region exists only while the study is on
    cook.querySelectorAll(".gaze-ingredients").forEach((n) => n.remove());
    const amounts = cook.querySelector(".cook-amounts");
    if (amounts) amounts.hidden = !!study;                  // same information is in the ingredient region
    if (study && h1) {
      let items = [];
      try {
        const rec = R[S.cur];
        items = recipeIngredients(rec).map((name, i) => {
          const amt = ingredientAmount(rec, i);
          return esc(name) + (amt ? " · " + esc(amt) : "");
        });
      } catch (e) { /* recipe data not ready */ }
      const sec = document.createElement("section");
      sec.className = "gaze-ingredients";
      sec.setAttribute("data-gaze-region", "ingredients");
      sec.setAttribute("aria-label", "Ingredients");
      sec.innerHTML = "<h2>Ingredients</h2><ul>" + items.map((i) => "<li>" + i + "</li>").join("") + "</ul>";
      (amounts && !amounts.hidden ? amounts : h1).insertAdjacentElement("afterend", sec);
    }
    if (timer) timer.classList.toggle("gaze-large", st.large);
  }

  /* ---------------------------------------------------------------- the adaptive decision */
  function currentSummary() {
    if (st.mock) return st.mock;
    return st.tracking ? tracker.summary() : null;
  }
  function decideAtBoundary(why) {
    const wasLarge = st.large;
    if (!st.adaptive) { st.large = false; st.decision = null; }
    else {
      const sourceBad = !st.mock && (!st.tracking || (st.source && /^error/.test(st.source.state)));
      st.decision = sourceBad ? {enlarge: false, reason: "low-quality", metrics: null}
        : GC.decideTimerEnlarge(currentSummary(), st.trigger, st.mock ? null : st.quality);
      st.large = st.decision.enlarge;
    }
    logEvent("boundary", {why, step: S.step, recipe: R[S.cur] && R[S.cur].n, adaptive: st.adaptive,
      enlarged: st.large, reason: st.decision && st.decision.reason, metrics: st.decision && st.decision.metrics});
    return {wasLarge, nowLarge: st.large};
  }

  /* Wrap V.cook: a new step (or coming back to the cooking screen) is the only place the view may change. */
  const originalCook = V.cook;
  V.cook = function () {
    const appEl = document.getElementById("app");
    const wasCook = !!(appEl && appEl.querySelector(".cook"));
    const key = (R[S.cur] && R[S.cur].id) + ":" + S.step;
    const boundary = !wasCook || key !== st.lastKey;
    let change = null;
    if (boundary) { st.lastKey = key; change = decideAtBoundary(wasCook ? "next-step" : "enter-cooking"); }
    const out = originalCook.apply(this, arguments);
    afterRender();
    if (change && !change.wasLarge && change.nowLarge && typeof toast === "function") toast("Timer digits are larger from this step");
    return out;
  };
  /* Leaving the cooking screen: forget the step key so coming back counts as a boundary. */
  new MutationObserver(() => { if (!document.querySelector("#app .cook")) { st.lastKey = null; tracker.pause(); } })
    .observe(document.getElementById("app"), {childList: true});

  function afterRender() {
    document.body.classList.toggle("adaptive-on", st.adaptive);
    tagRegions();
    const cook = document.querySelector("#app .cook");
    if (!cook) return;
    cook.querySelectorAll(".gaze-panel").forEach((n) => n.remove());
    const wrap = document.createElement("div");
    wrap.innerHTML = panelHtml();
    cook.appendChild(wrap.firstElementChild);
    document.body.classList.toggle("gz-debug", st.showDebug);
  }

  /* ---------------------------------------------------------------- panel */
  function panelHtml() {
    const live = st.tracking || st.mock;
    const btn = (id, label, cls, extra) => '<button type="button" class="btn ' + (cls || "o") + '" data-gz="' + id + '"' + (extra || "") + ">" + label + "</button>";
    const trig = st.trigger;
    return '<details class="gaze-panel"' + (st.open ? " open" : "") + ' data-gz-panel><summary>Eye gaze &amp; Adaptive View (optional)</summary>' +
      '<p>Eye tracking runs inside this browser with your webcam. No video is saved or sent anywhere, and the numbers stay on this page until you close it.</p>' +
      '<div class="row">' +
      (st.tracking ? btn("stop", "Stop eye tracking") : btn("start-camera", "Start eye tracking", "") + btn("start-mouse", "Practice with mouse")) +
      (st.tracking && st.mode === "camera" ? btn("recalibrate", "Recalibrate") : "") +
      "</div>" +
      '<label class="gz-check"><input type="checkbox" data-gz="adaptive"' + (st.adaptive ? " checked" : "") + '> Adaptive View: enlarge the timer digits after repeated looks</label>' +
      '<p class="gz-status" role="status" aria-live="polite" id="gz-status">' + esc(statusLine()) + "</p>" +
      '<p class="gz-record" id="gz-record">' + esc(live ? GC.formatRecord(currentSummary() || tracker.summary(), "timer") : "No gaze data yet.") + "</p>" +
      '<details data-gz-study' + (st.studyOpen ? " open" : "") + "><summary>Study tools (facilitator)</summary>" +
      "<p>Sample summaries let you test the screen without eye tracking. They replace live data until cleared.</p>" +
      '<div class="row">' + Object.keys(MOCKS).map((k) => btn("mock:" + k, MOCKS[k].label, st.mockName === k ? "" : "o")).join("") +
      (st.mock ? btn("mock:none", "Clear sample") : "") + "</div>" +
      '<label class="gz-check"><input type="checkbox" data-gz="debug"' + (st.showDebug ? " checked" : "") + "> Show gaze dot and region outlines</label>" +
      '<div class="gz-trig"><label>Timer visits<input type="number" min="1" max="20" data-gz-trig="minVisits" value="' + trig.minVisits + '"></label>' +
      '<label>Timer dwell (s)<input type="number" min="0" max="60" step="0.5" data-gz-trig="minDwellMs" value="' + trig.minDwellMs / 1000 + '"></label>' +
      '<label>Valid time (s)<input type="number" min="0" max="300" step="1" data-gz-trig="minValidMs" value="' + trig.minValidMs / 1000 + '"></label>' +
      '<label>Valid ratio<input type="number" min="0" max="1" step="0.05" data-gz-trig="minValidRatio" value="' + trig.minValidRatio + '"></label></div>' +
      "<p>Timer-reading task: press <b>Ask</b> when you ask &quot;how much time is left?&quot;, then record the answer.</p>" +
      '<div class="row">' + btn("task-ask", "Ask") + btn("task-right", "Answered correctly", "o", st.task ? "" : " disabled") + btn("task-wrong", "Answered wrongly", "o", st.task ? "" : " disabled") + "</div>" +
      '<div class="row">' + btn("download", "Download session log") + "</div>" +
      "</details></details>";
  }

  function statusLine() {
    const bits = [];
    if (st.mock) bits.push("Using sample summary: " + (MOCKS[st.mockName] ? MOCKS[st.mockName].label : "custom") + ".");
    else bits.push(st.status);
    if (st.tracking && st.qualityText && !st.mock) bits.push(st.qualityText);
    if (st.adaptive) {
      bits.push(st.large ? "Adaptive View: larger timer." :
        st.decision ? GC.REASON_TEXT[st.decision.reason] : "Adaptive View is on. The timer can change at the next step.");
    }
    return bits.join(" ");
  }
  function updateLive() {
    const s = document.getElementById("gz-status"), r = document.getElementById("gz-record");
    if (s) { const t = statusLine(); if (s.textContent !== t) s.textContent = t; }
    if (r) {
      const live = st.tracking || st.mock;
      const t = live ? GC.formatRecord(currentSummary() || tracker.summary(), "timer") : "No gaze data yet.";
      if (r.textContent !== t) r.textContent = t;
    }
  }
  setInterval(updateLive, 500);

  /* ---------------------------------------------------------------- actions */
  function rerenderPanel() {
    const cook = document.querySelector("#app .cook");
    if (!cook) return;
    cook.querySelectorAll(".gaze-panel").forEach((n) => n.remove());
    const wrap = document.createElement("div");
    wrap.innerHTML = panelHtml();
    cook.appendChild(wrap.firstElementChild);
  }
  function refreshStudyLayout() { tagRegions(); document.body.classList.toggle("adaptive-on", st.adaptive); rerenderPanel(); }

  function attach(source, mode) {
    st.source = source; st.mode = mode; st.tracking = true;
    source.onSample((s) => {
      if (!st.busy && !document.hidden && s.valid && (mode !== "camera" || st.quality !== null)) {
        window.dispatchEvent(new CustomEvent("hfrc:gaze-sample", {
          detail: {t: s.t, x: s.x, y: s.y, valid: true},
        }));
      }
      const cookNow = S.view === "cook" && !st.busy && !document.hidden && !document.querySelector("#md.show");
      if (!cookNow) { tracker.pause(); return; }
      tracker.feed(s);
      if (st.showDebug && s.valid) { dot.style.display = "block"; dot.style.left = s.x + "px"; dot.style.top = s.y + "px"; }
      else if (st.showDebug) dot.style.display = "none";
    });
    source.onState((e) => {
      if (e.state === "stopped") return;
      st.status = e.message;
      if (/^error/.test(e.state)) { st.tracking = false; st.mode = null; }
      if (!/^running$/.test(e.state)) { rerenderPanel(); }
    });
  }

  async function startTracking(mode, injected) {
    if (st.tracking) stopTracking();
    tracker.reset();
    st.quality = null; st.qualityText = "";
    const source = injected || (mode === "camera" ? new GS.WebGazerSource() : new GS.MouseSource());
    attach(source, mode);
    try {
      await source.start();
    } catch (e) {
      st.tracking = false; st.mode = null;
      logEvent("tracking-failed", {mode, state: source.state});
      refreshStudyLayout();
      return false;
    }
    if (mode === "camera" && source.learns) {
      st.busy = true; rerenderPanel();
      const cal = await GS.calibrate(source);
      if (!cal.completed) { st.busy = false; stopTracking("Calibration was cancelled. Eye tracking is off."); return false; }
      const val = await GS.validate(source);
      st.busy = false;
      const ev = GC.evaluateValidation(val.targets, innerWidth);
      st.quality = val.completed ? ev.quality : "poor";
      st.qualityText = val.completed
        ? "Accuracy check: " + ev.quality + (ev.meanErrorPctWidth !== null ? " (average error " + ev.meanErrorPctWidth + "% of the screen width)" : "") + "."
        : "Accuracy check was not finished.";
      logEvent("calibrated", {quality: st.quality, meanErrorPx: ev.meanErrorPx && Math.round(ev.meanErrorPx), targets: ev.targetsWithData + "/" + ev.targetsTotal});
      tracker.reset();
    } else {
      st.quality = "good";
      st.qualityText = "";
    }
    st.status = mode === "camera" ? "Eye tracking is on." : "Practice mode: the mouse pointer stands in for your gaze.";
    logEvent("tracking-started", {mode});
    refreshStudyLayout();
    return true;
  }
  function stopTracking(message) {
    if (st.source) { try { st.source.stop(); } catch (e) {} }
    st.tracking = false; st.mode = null; st.source = null; st.quality = null; st.qualityText = "";
    st.status = message || "Eye tracking is off.";
    dot.style.display = "none";
    tracker.pause();
    logEvent("tracking-stopped");
    refreshStudyLayout();
  }

  function download() {
    const body = {schema: "gaze-session-log/1", exportedAt: new Date().toISOString(), trigger: st.trigger,
      finalSummary: currentSummary(), events: st.log};
    const url = URL.createObjectURL(new Blob([JSON.stringify(body, null, 2)], {type: "application/json"}));
    const a = document.createElement("a"); a.href = url; a.download = "gaze-session-log.json";
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-gz]");
    if (!b || b.tagName === "INPUT") return;
    const a = b.getAttribute("data-gz");
    if (a === "start-camera") startTracking("camera");
    else if (a === "start-mouse") startTracking("mouse");
    else if (a === "recalibrate") startTracking("camera");
    else if (a === "stop") stopTracking();
    else if (a.startsWith("mock:")) {
      const k = a.slice(5);
      st.mock = k === "none" ? null : MOCKS[k].summary; st.mockName = k === "none" ? "" : k;
      logEvent("mock", {name: st.mockName}); refreshStudyLayout();
    } else if (a === "task-ask") { st.task = {t0: performance.now()}; logEvent("task-ask", {condition: condition()}); rerenderPanel(); }
    else if (a === "task-right" || a === "task-wrong") {
      if (st.task) { logEvent("timer-read", {ms: Math.round(performance.now() - st.task.t0), correct: a === "task-right", condition: condition(), step: S.step}); st.task = null; rerenderPanel(); toast && toast("Recorded"); }
    } else if (a === "download") download();
  });
  document.addEventListener("change", (e) => {
    const t = e.target;
    if (!t.getAttribute) return;
    const a = t.getAttribute("data-gz");
    if (a === "adaptive") {
      st.adaptive = t.checked; logEvent("adaptive-toggle", {on: st.adaptive});
      if (!st.adaptive) { st.large = false; st.decision = null; }     // switching off restores the normal view now
      document.body.classList.toggle("adaptive-on", st.adaptive);
      refreshStudyLayout();
    } else if (a === "debug") { st.showDebug = t.checked; document.body.classList.toggle("gz-debug", st.showDebug); if (!st.showDebug) dot.style.display = "none"; }
    const k = t.getAttribute("data-gz-trig");
    if (k) {
      const v = parseFloat(t.value);
      if (isFinite(v) && v >= 0) st.trigger[k] = k === "minVisits" || k === "minValidRatio" ? v : v * 1000;
    }
  });
  document.addEventListener("toggle", (e) => {
    const t = e.target;
    if (t.matches && t.matches("[data-gz-panel]")) st.open = t.open;
    else if (t.matches && t.matches("[data-gz-study]")) st.studyOpen = t.open;
  }, true);

  /* Stop the camera when the page closes. */
  addEventListener("pagehide", () => { if (st.source) { try { st.source.stop(); } catch (e) {} } });

  /* Public hooks for the pilot, the lab page and the automated checks. */
  window.GazeAdaptive = {
    state: st, tracker, MOCKS,
    startTracking, stopTracking, decideAtBoundary,
    setMock(name) { st.mock = name ? MOCKS[name].summary : null; st.mockName = name || ""; refreshStudyLayout(); },
    setAdaptive(on) { st.adaptive = !!on; if (!on) { st.large = false; st.decision = null; } refreshStudyLayout(); },
    useScriptedSource() { const src = new GS.ScriptedSource(); return startTracking("scripted", src).then(() => src); },
    summary: () => tracker.summary(),
  };
})();
