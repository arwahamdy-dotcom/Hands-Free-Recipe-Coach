/* gaze-source.js - where gaze samples come from, plus the calibration and validation screens (Member 4).
   Browser only. Three interchangeable sources, all with the same small interface:

     source.start() -> Promise     source.stop()
     source.onSample(fn)           fn({t, x, y, valid})  (t = performance.now() in ms)
     source.onState(fn)            fn({state, message})
     source.learns                 true if clicking targets trains it (WebGazer), false otherwise

   WebGazerSource   the real webcam eye tracker (WebGazer.js, runs fully in the browser, no video leaves the page)
   MouseSource      the mouse pointer pretends to be the gaze (no camera needed: practice, demos, tests)
   ScriptedSource   a test or pilot rig pushes samples by hand: source.push(x, y)

   States: idle | loading | permission | running | stopped |
           error-load (WebGazer script could not be loaded)
           error-denied (camera permission refused)
           error-busy (camera is used by another app, e.g. the Python hand-gesture worker)
           error-nocamera | error-other                                                       */
(function (root) {
  "use strict";

  /* Local copy first (works offline: save webgazer.js as web/eyegaze/vendor/webgazer.js), then the project site, then npm. */
  const WEBGAZER_URLS = [
    "/eyegaze/vendor/webgazer.js",
    "https://webgazer.cs.brown.edu/webgazer.js",
    "https://cdn.jsdelivr.net/npm/webgazer@3.5.3/dist/webgazer.js",
  ];

  function loadScript(url) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = url; s.async = true;
      s.onload = () => resolve(url);
      s.onerror = () => { s.remove(); reject(new Error("could not load " + url)); };
      document.head.appendChild(s);
    });
  }
  async function loadWebGazer(urls) {
    if (root.webgazer) return "preloaded";
    let last;
    for (const url of urls || WEBGAZER_URLS) {
      try { await loadScript(url); if (root.webgazer) return url; } catch (e) { last = e; }
    }
    throw last || new Error("WebGazer not available");
  }

  class BaseSource {
    constructor() { this.sampleFns = []; this.stateFns = []; this.state = "idle"; this.learns = false; }
    onSample(fn) { this.sampleFns.push(fn); return this; }
    onState(fn) { this.stateFns.push(fn); return this; }
    emit(x, y, valid) {
      const s = {t: performance.now(), x, y, valid: valid !== false && isFinite(x) && isFinite(y)};
      this.sampleFns.forEach((f) => f(s));
    }
    setState(state, message) {
      this.state = state;
      this.stateFns.forEach((f) => f({state, message: message || ""}));
    }
  }

  /* ------------------------------------------------------------ real webcam */
  class WebGazerSource extends BaseSource {
    constructor(options) {
      super();
      this.learns = true;
      this.opts = Object.assign({showFaceBox: false, urls: null}, options || {});
      this.lastT = 0;
      this.watchdog = null;
    }

    async start() {
      this.setState("loading", "Loading the eye tracker…");
      try { await loadWebGazer(this.opts.urls); }
      catch (e) { this.setState("error-load", "The eye tracker could not be loaded. Check the internet connection or add web/eyegaze/vendor/webgazer.js."); throw e; }

      // Ask for the camera ourselves first, so we can tell "refused" from "busy" from "none".
      this.setState("permission", "Waiting for camera permission…");
      try {
        const probe = await navigator.mediaDevices.getUserMedia({video: true});
        probe.getTracks().forEach((t) => t.stop());          // WebGazer opens its own stream next
      } catch (e) {
        const n = e && e.name;
        if (n === "NotAllowedError" || n === "SecurityError") this.setState("error-denied", "Camera permission was refused. Allow the camera for this page, or use the mouse practice mode.");
        else if (n === "NotReadableError" || n === "AbortError") this.setState("error-busy", "The camera is busy. Another app (for example the hand-gesture camera worker) is using it. Close it or use the mouse practice mode.");
        else if (n === "NotFoundError" || n === "OverconstrainedError") this.setState("error-nocamera", "No camera found.");
        else this.setState("error-other", "Camera error: " + (n || e));
        throw e;
      }

      const wg = root.webgazer;
      const call = (name, ...args) => { try { if (typeof wg[name] === "function") wg[name](...args); } catch (e) { /* version differences */ } };
      call("saveDataAcrossSessions", false);                 // nothing is kept after this page closes
      call("setRegression", "ridge");
      call("showVideoPreview", false);                       // no video is ever shown or stored by us
      call("showPredictionPoints", false);
      call("showFaceOverlay", false);
      call("showFaceFeedbackBox", !!this.opts.showFaceBox);
      call("applyKalmanFilter", true);
      wg.setGazeListener((data) => {
        this.lastT = performance.now();
        if (data && isFinite(data.x) && isFinite(data.y)) this.emit(data.x, data.y, true);
        else this.emit(NaN, NaN, false);
      });
      try { await wg.begin(); }
      catch (e) { this.setState("error-other", "The eye tracker could not start: " + (e && e.message || e)); throw e; }
      this.lastT = performance.now();
      // WebGazer goes quiet when no face is found: report that as missed samples instead of silence.
      this.watchdog = setInterval(() => {
        if (this.state === "running" && performance.now() - this.lastT > 300) this.emit(NaN, NaN, false);
      }, 100);
      this.setState("running", "Eye tracking is on.");
    }

    pause() { try { root.webgazer.pause(); } catch (e) {} }
    resume() { try { root.webgazer.resume(); } catch (e) {} }

    stop() {
      clearInterval(this.watchdog); this.watchdog = null;
      try { root.webgazer.clearGazeListener && root.webgazer.clearGazeListener(); } catch (e) {}
      try { root.webgazer.clearData && root.webgazer.clearData(); } catch (e) {}
      try { root.webgazer.end(); } catch (e) {}              // releases the camera
      this.setState("stopped", "Eye tracking is off.");
    }
  }

  /* ------------------------------------------------------------ mouse as gaze */
  class MouseSource extends BaseSource {
    constructor() { super(); this.pos = null; this.timer = null; this.onMove = null; this.onLeave = null; }
    start() {
      this.onMove = (e) => { this.pos = {x: e.clientX, y: e.clientY}; };
      this.onLeave = () => { this.pos = null; };
      addEventListener("mousemove", this.onMove, {passive: true});
      document.documentElement.addEventListener("mouseleave", this.onLeave);
      this.timer = setInterval(() => { this.pos ? this.emit(this.pos.x, this.pos.y, true) : this.emit(NaN, NaN, false); }, 33);
      this.setState("running", "Practice mode: the mouse pointer stands in for your gaze.");
      return Promise.resolve();
    }
    stop() {
      clearInterval(this.timer);
      removeEventListener("mousemove", this.onMove);
      document.documentElement.removeEventListener("mouseleave", this.onLeave);
      this.setState("stopped", "Eye tracking is off.");
    }
  }

  /* ------------------------------------------------------------ scripted (tests, pilots) */
  class ScriptedSource extends BaseSource {
    start() { this.setState("running", "Scripted gaze."); return Promise.resolve(); }
    stop() { this.setState("stopped", "Eye tracking is off."); }
    push(x, y, valid) { this.emit(x, y, valid); }
  }

  /* ------------------------------------------------------------ calibration + validation UI */
  const css = `
  .gz-overlay{position:fixed;inset:0;z-index:100000;background:rgba(10,18,14,.94);color:#fff;font:16px system-ui,Arial,sans-serif;user-select:none}
  .gz-overlay .gz-msg{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:min(560px,86vw);text-align:center;line-height:1.5;pointer-events:none}
  .gz-overlay .gz-msg b{display:block;font:700 24px Georgia,serif;margin-bottom:6px}
  .gz-dot{position:absolute;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:50%;border:4px solid #fff;background:#e8590c;color:#fff;font:700 15px system-ui;cursor:pointer;display:grid;place-items:center;padding:0}
  .gz-dot.done{background:#2c9d4a;opacity:.55}
  .gz-dot.look{background:#2f6fed;cursor:default}
  .gz-skip{position:absolute;right:16px;top:12px;z-index:2;background:transparent;border:2px solid #fff8;color:#fff;border-radius:10px;padding:8px 14px;font:inherit;cursor:pointer}
  .gz-bar{position:absolute;left:0;bottom:0;height:6px;background:#e8590c;transition:width .15s}
  `;
  function ensureCss() {
    if (document.getElementById("gz-style")) return;
    const s = document.createElement("style"); s.id = "gz-style"; s.textContent = css; document.head.appendChild(s);
  }
  function overlay(html) {
    ensureCss();
    const o = document.createElement("div");
    o.className = "gz-overlay"; o.setAttribute("role", "dialog"); o.setAttribute("aria-modal", "true");
    o.innerHTML = '<button class="gz-skip" type="button">Cancel (Esc)</button><div class="gz-msg">' + html + '</div><div class="gz-bar" style="width:0"></div>';
    document.body.appendChild(o);
    return o;
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  /* Calibration: 9 targets, click each one 5 times while looking at it (WebGazer learns from clicks).
     Resolves {completed:true} or {completed:false} if cancelled. */
  function calibrate(source, opts) {
    const o = Object.assign({clicksPerPoint: 5, grid: [0.1, 0.5, 0.9]}, opts || {});
    return new Promise((resolve) => {
      const ov = overlay("<b>Calibration</b>Keep your head still. Look at each orange dot and click it " + o.clicksPerPoint + " times.");
      const msg = ov.querySelector(".gz-msg"), bar = ov.querySelector(".gz-bar");
      const pts = [];
      o.grid.forEach((fy) => o.grid.forEach((fx) => pts.push({fx, fy})));
      let doneCount = 0;
      const finish = (completed) => { removeEventListener("keydown", esc, true); ov.remove(); resolve({completed, points: pts.length}); };
      const esc = (e) => { if (e.key === "Escape") finish(false); };
      addEventListener("keydown", esc, true);
      ov.querySelector(".gz-skip").onclick = () => finish(false);
      pts.forEach((p) => {
        const d = document.createElement("button");
        d.type = "button"; d.className = "gz-dot"; d.style.left = p.fx * 100 + "%"; d.style.top = p.fy * 100 + "%";
        let n = 0; d.textContent = String(o.clicksPerPoint);
        d.setAttribute("aria-label", "Calibration point, click " + o.clicksPerPoint + " times");
        d.onclick = () => {
          if (d.classList.contains("done")) return;
          n++; d.textContent = String(o.clicksPerPoint - n);
          if (n >= o.clicksPerPoint) { d.classList.add("done"); d.textContent = "✓"; doneCount++; bar.style.width = (100 * doneCount / pts.length) + "%";
            if (doneCount === pts.length) setTimeout(() => finish(true), 250); }
        };
        ov.appendChild(d);
      });
      msg.style.top = "50%";
    });
  }

  /* Validation: targets at positions that were NOT used for calibration. The participant only LOOKS
     (no clicking, so nothing is learned). Resolves {completed, targets:[{target, predictions}]}. */
  async function validate(source, opts) {
    const o = Object.assign({
      positions: [[0.25, 0.25], [0.75, 0.3], [0.3, 0.75], [0.7, 0.72], [0.5, 0.15]],
      settleMs: 700, collectMs: 1600,
    }, opts || {});
    const ov = overlay("<b>Check</b>Now just look at each blue dot. Do not click.");
    let cancelled = false;
    const finish = () => { removeEventListener("keydown", esc, true); ov.remove(); };
    const esc = (e) => { if (e.key === "Escape") cancelled = true; };
    addEventListener("keydown", esc, true);
    ov.querySelector(".gz-skip").onclick = () => { cancelled = true; };
    const bar = ov.querySelector(".gz-bar");
    const results = [];
    await sleep(1400);
    ov.querySelector(".gz-msg").style.opacity = ".0";
    let collecting = null;
    const fn = (s) => { if (collecting && s.valid) collecting.push({x: s.x, y: s.y}); };
    source.onSample(fn);
    for (let i = 0; i < o.positions.length && !cancelled; i++) {
      const [fx, fy] = o.positions[i];
      const d = document.createElement("div");
      d.className = "gz-dot look"; d.style.left = fx * 100 + "%"; d.style.top = fy * 100 + "%";
      ov.appendChild(d);
      await sleep(o.settleMs);
      collecting = [];
      await sleep(o.collectMs);
      const target = {x: Math.round(fx * innerWidth), y: Math.round(fy * innerHeight)};
      results.push({target, predictions: collecting}); collecting = null;
      d.remove();
      bar.style.width = (100 * (i + 1) / o.positions.length) + "%";
    }
    source.sampleFns = source.sampleFns.filter((f) => f !== fn);
    finish();
    return {completed: !cancelled, targets: results};
  }

  root.GazeSource = {WebGazerSource, MouseSource, ScriptedSource, loadWebGazer, calibrate, validate, WEBGAZER_URLS};
})(typeof self !== "undefined" ? self : this);
