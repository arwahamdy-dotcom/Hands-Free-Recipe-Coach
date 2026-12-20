/* study.js - the study layer the project was missing: consent, participant ID, counterbalanced
 * conditions A/B/C, three timed tasks per condition, one log row per participant x condition x task,
 * and a CSV export that analysis/analyze.py reads directly.
 *
 * It drives the two gaze modules that already exist instead of duplicating them:
 *   GazeAdaptive        (web/eyegaze/adaptive-view.js)  - tracking, calibration, timer enlargement
 *   GazeAdaptiveLayout  (web/eyegaze/adaptive-layout.js) - evidence-based reordering
 * Gaze samples are read from the "hfrc:gaze-sample" events the page already dispatches, so the
 * camera, the calibration and the privacy rules stay in one place.
 *
 * Conditions (repeated measures: every participant does all three, order counterbalanced)
 *   A  static interface            adaptive off, reordering off
 *   B  gaze-adaptive interface     adaptive on,  reordering on
 *   C  emotion-adaptive interface  reduced-complexity mode, reordering suspended
 */
(function () {
  "use strict";

  const COLUMNS = [
    "participant_id", "session_id", "condition", "condition_order", "condition_position",
    "task_id", "task_name", "started_at", "ended_at", "completion_time_ms",
    "errors", "target_component", "time_to_target_ms",
    "gaze_valid_samples", "gaze_invalid_samples", "calibration_quality",
    "adaptive_enabled", "reorder_enabled", "adaptive_moves", "adaptive_move_detail", "simplified",
    "notes",
  ];

  const CONDITIONS = ["A", "B", "C"];
  const LABELS = {
    A: "static interface (baseline)",
    B: "gaze-adaptive interface",
    C: "emotion-adaptive interface (reduced complexity)",
  };
  const ORDERS = [
    ["A", "B", "C"], ["A", "C", "B"], ["B", "A", "C"],
    ["B", "C", "A"], ["C", "A", "B"], ["C", "B", "A"],
  ];
  const TASKS = [
    { id: "T1", name: "Open a recipe and start cooking", target: "#online-recipe-cards",
      instruction: "Go to the recipe list and open any recipe, so the cooking screen appears." },
    { id: "T2", name: "Find an ingredient amount", target: '[data-gaze-region="ingredients"]',
      instruction: "Find how much of an ingredient you need for this recipe." },
    { id: "T3", name: "Find the time left", target: '[data-gaze-region="timer"]',
      instruction: "Find out how much time is left on the step timer." },
  ];
  const STORE = "hfrc_study_rows_v1";

  const st = {
    participant: "", sessionId: "", order: [], condIndex: 0, condition: "A",
    taskIndex: 0, task: null, taskStart: 0, taskEnd: 0,
    targetAt: null, targetDwell: 0, lastT: 0, errors: 0,
    validSamples: 0, invalidSamples: 0, conditionRows: [], running: false, finished: false,
  };

  const $ = (id) => document.getElementById(id);
  const nowIso = () => new Date().toISOString();

  function orderFor(pid) {
    const m = String(pid).match(/(\d+)\s*$/);
    const n = m ? Math.max(0, parseInt(m[1], 10) - 1) : 0;
    return ORDERS[n % ORDERS.length].slice();
  }
  function sessionIdFor(pid) {
    const d = new Date();
    const p = (x) => String(x).padStart(2, "0");
    return pid + "-" + d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + "-" + p(d.getHours()) + p(d.getMinutes());
  }

  /* ---------------------------------------------------------------- rows */
  function loadRows() { try { return JSON.parse(localStorage.getItem(STORE) || "[]"); } catch (e) { return []; } }
  function saveRows(rows) { try { localStorage.setItem(STORE, JSON.stringify(rows.slice(-4000))); } catch (e) { /* full */ } }
  function allRows() {
    const key = (r) => [r.participant_id, r.session_id, r.condition, r.task_id].join("|");
    const map = new Map();
    loadRows().forEach((r) => map.set(key(r), r));
    st.conditionRows.forEach((r) => map.set(key(r), r));
    return Array.from(map.values());
  }
  function csvCell(v) {
    if (v === null || v === undefined) return "";
    const s = String(v);
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCSV(rows) {
    return COLUMNS.join(",") + "\n" + rows.map((r) => COLUMNS.map((c) => csvCell(r[c])).join(",")).join("\n") + "\n";
  }
  function download(name, text, mime) {
    const blob = new Blob([text], { type: mime || "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
  }

  /* ---------------------------------------------------------------- gaze hooks */
  const diag = { recent: [], lastValid: 0 };
  addEventListener("hfrc:gaze-sample", (ev) => {
    const d = ev.detail;
    if (!d) return;
    const now = performance.now();
    diag.recent.push(now);
    while (diag.recent.length && now - diag.recent[0] > 5000) diag.recent.shift();
    if (d.valid === true) diag.lastValid = now;
    if (!st.running || !st.task) return;
    if (d.valid !== true) { st.invalidSamples++; return; }
    st.validSamples++;
    if (st.targetAt !== null) return;
    const el = document.querySelector(st.task.target);
    if (!el) return;
    const r = el.getBoundingClientRect();
    const inside = d.x >= r.left && d.x <= r.right && d.y >= r.top && d.y <= r.bottom;
    if (!inside) { st.lastT = d.t || performance.now(); return; }
    const t = d.t || performance.now();
    st.targetDwell += st.lastT ? Math.min(150, t - st.lastT) : 60;
    st.lastT = t;
    if (st.targetDwell >= 180) st.targetAt = Math.round(t - st.taskStart);
  });

  // a click outside the task target is an error for that task
  document.addEventListener("click", (ev) => {
    if (!st.running || !st.task) return;
    if (ev.target.closest("#hfrc-study-panel, #hfrc-study-overlay, #hfrc-layout-panel, #gaze-tools")) return;
    const target = document.querySelector(st.task.target);
    if (!target) return;
    if (target.contains(ev.target) || ev.target.contains(target)) return;
    st.errors++;
  }, true);

  /* ---------------------------------------------------------------- conditions */
  function gazeApi() { return window.GazeAdaptive || null; }
  function layoutApi() { return window.GazeAdaptiveLayout || null; }

  function applyCondition(condition) {
    const gaze = gazeApi(), layout = layoutApi();
    document.body.classList.toggle("study-simplify", condition === "C");
    if (gaze) {
      gaze.setAdaptive(condition === "B");
      if (condition === "B" && !gaze.state.tracking) {
        note("Condition B needs eye tracking. Open the Eye gaze panel and press Start eye tracking (or Practice with mouse).");
      }
    }
    if (layout) {
      layout.setSimplify(condition === "C");
      layout.setEnabled(condition !== "A" && condition !== "C");
      if (layout.setParticipant) layout.setParticipant(st.participant);
    }
  }

  function conditionFlags() {
    const gaze = gazeApi(), layout = layoutApi();
    return {
      adaptive_enabled: gaze && gaze.state && gaze.state.adaptive ? 1 : 0,
      reorder_enabled: layout && layout.state && layout.state.enabled ? 1 : 0,
      simplified: st.condition === "C" ? 1 : 0,
    };
  }

  /* ---------------------------------------------------------------- tasks */
  function startTask() {
    st.task = TASKS[st.taskIndex];
    st.taskStart = performance.now();
    st.taskEnd = 0;
    st.targetAt = null;
    st.targetDwell = 0;
    st.lastT = 0;
    st.errors = 0;
    st.validSamples = 0;
    st.invalidSamples = 0;
    updatePanel();
    note("Task " + (st.taskIndex + 1) + "/" + TASKS.length + ": " + st.task.instruction +
      "  (F2 = done, F3 = skip)");
  }

  function finishTask(reason) {
    if (!st.task) return;
    const task = st.task;
    const end = performance.now();
    const layout = layoutApi();
    const moves = (layout && layout.state.moves) ? layout.state.moves.slice() : [];
    const quality = (gazeApi() && gazeApi().state && gazeApi().state.quality) || "";
    const row = Object.assign({
      participant_id: st.participant,
      session_id: st.sessionId,
      condition: st.condition,
      condition_order: st.order.join(">"),
      condition_position: st.condIndex + 1,
      task_id: task.id,
      task_name: task.name,
      started_at: new Date(Date.now() - (end - st.taskStart)).toISOString(),
      ended_at: nowIso(),
      completion_time_ms: Math.round(end - st.taskStart),
      errors: st.errors,
      target_component: task.target,
      time_to_target_ms: st.targetAt === null ? "" : st.targetAt,
      gaze_valid_samples: st.validSamples,
      gaze_invalid_samples: st.invalidSamples,
      calibration_quality: quality,
      adaptive_moves: moves.length,
      adaptive_move_detail: moves.map((m) => m.id).join("|"),
      notes: reason === "skip" ? "skipped by participant" : "",
    }, conditionFlags());
    st.conditionRows.push(row);
    saveRows(allRows());
    st.task = null;
    st.taskIndex++;
    if (st.taskIndex < TASKS.length) { setTimeout(startTask, 600); }
    else { setTimeout(nextCondition, 700); }
    updatePanel();
  }

  /* ---------------------------------------------------------------- overlay UI */
  function overlay(html) {
    let o = $("hfrc-study-overlay");
    if (!o) {
      o = document.createElement("div");
      o.id = "hfrc-study-overlay";
      o.style.cssText = "position:fixed;inset:0;z-index:100002;background:rgba(8,14,11,.93);color:#eaf3ee;" +
        "display:flex;align-items:center;justify-content:center;padding:24px;font:15px system-ui,Arial,sans-serif";
      document.body.appendChild(o);
    }
    o.innerHTML = '<div style="max-width:720px;width:100%;background:#121a16;border:1px solid #2b4136;border-radius:14px;padding:24px 26px;max-height:88vh;overflow:auto">' + html + "</div>";
    o.style.display = "flex";
    return o;
  }
  function closeOverlay() { const o = $("hfrc-study-overlay"); if (o) o.style.display = "none"; }

  function consentScreen() {
    const o = overlay(
      "<h2 style='margin:0 0 8px'>Hands-Free Recipe Coach — study session</h2>" +
      "<ul style='line-height:1.6;padding-left:20px;color:#cfdcd5'>" +
      "<li>The webcam is used only to estimate where you look. Video is never recorded, stored or uploaded.</li>" +
      "<li>Only estimated screen coordinates and task timings are kept, in this browser and in a CSV on this computer.</li>" +
      "<li>You are identified by a participant ID, never by name.</li>" +
      "<li>A camera indicator is visible whenever tracking is on. You can stop at any time.</li>" +
      "<li>Gaze accuracy is approximate (about 100–200 px), so treat the numbers as indicative.</li>" +
      "</ul>" +
      "<label style='display:flex;gap:10px;align-items:flex-start;margin:14px 0'><input type='checkbox' id='hfrc-consent'>" +
      "<span>I have read the above and I agree to take part.</span></label>" +
      "<div style='display:flex;gap:10px'><button id='hfrc-consent-go' disabled>Continue</button>" +
      "<button id='hfrc-consent-cancel'>Cancel</button></div>");
    o.querySelector("#hfrc-consent").addEventListener("change", (e) => {
      o.querySelector("#hfrc-consent-go").disabled = !e.target.checked;
    });
    o.querySelector("#hfrc-consent-cancel").addEventListener("click", closeOverlay);
    o.querySelector("#hfrc-consent-go").addEventListener("click", () => { closeOverlay(); setupScreen(); });
  }

  function setupScreen() {
    const o = overlay(
      "<h2 style='margin:0 0 10px'>Session setup</h2>" +
      "<label style='display:block;margin:10px 0'>Participant ID" +
      "<input id='hfrc-pid' placeholder='e.g. P01' style='display:block;width:100%;margin-top:6px;padding:10px;" +
      "border-radius:8px;border:1px solid #2b4136;background:#0c120f;color:#eaf3ee;font:inherit'></label>" +
      "<p id='hfrc-order' style='color:#9fb2a8'>Condition order: A → B → C</p>" +
      "<p style='color:#9fb2a8;line-height:1.6'>Conditions: A static interface (baseline), B gaze-adaptive, " +
      "C emotion-adaptive (reduced complexity). Each condition has 3 short tasks and a questionnaire.</p>" +
      "<div style='display:flex;gap:10px'><button id='hfrc-start'>Start session</button>" +
      "<button id='hfrc-setup-cancel'>Cancel</button></div>");
    const pid = o.querySelector("#hfrc-pid");
    pid.addEventListener("input", () => {
      o.querySelector("#hfrc-order").textContent = "Condition order for " + (pid.value.trim() || "P01") + ": " + orderFor(pid.value.trim() || "P01").join(" → ");
    });
    o.querySelector("#hfrc-setup-cancel").addEventListener("click", closeOverlay);
    o.querySelector("#hfrc-start").addEventListener("click", () => {
      const id = pid.value.trim() || "P01";
      closeOverlay();
      startSession(id);
    });
  }

  /* ---------------------------------------------------------------- session */
  function startSession(participantId) {
    st.participant = participantId;
    st.sessionId = sessionIdFor(participantId);
    st.order = orderFor(participantId);
    st.condIndex = 0;
    st.running = true;
    st.finished = false;
    st.conditionRows = [];
    const layout = layoutApi();
    if (layout && layout.setParticipant) layout.setParticipant(participantId);
    startCondition();
  }

  function startCondition() {
    st.condition = st.order[st.condIndex];
    st.taskIndex = 0;
    st.conditionRows = [];
    applyCondition(st.condition);
    note("Condition " + st.condition + ": " + LABELS[st.condition] + ". Three tasks, then a questionnaire.");
    startTask();
  }

  function nextCondition() {
    st.condIndex++;
    if (st.condIndex < st.order.length) startCondition();
    else finishSession();
  }

  function finishSession() {
    st.running = false;
    st.finished = true;
    const rows = allRows().filter((r) => String(r.participant_id) === st.participant && r.session_id === st.sessionId);
    download("hfc_study_" + st.participant + "_" + st.sessionId + ".csv", toCSV(rows));
    // save any pending local heatmaps through the page's own export button
    const saveBtn = document.getElementById("gaze-save-heatmaps");
    if (saveBtn) { try { saveBtn.click(); } catch (e) { /* not fatal */ } }
    overlay("<h2 style='margin:0 0 8px'>Session complete</h2>" +
      "<p style='color:#cfdcd5;line-height:1.6'>" + rows.length + " task rows saved for participant <b>" + st.participant +
      "</b>. The CSV downloaded to this computer. Heatmaps, if any, are under <code>data/heatmaps/</code>.</p>" +
      "<p style='color:#9fb2a8'>Analysis: <code>python analysis/analyze.py --data " + st.participant + ".csv</code></p>" +
      "<div style='display:flex;gap:10px;margin-top:14px'><button id='hfrc-done-close'>Close</button>" +
      "<button id='hfrc-done-all'>Download all participants</button></div>");
    const o = $("hfrc-study-overlay");
    o.querySelector("#hfrc-done-close").addEventListener("click", closeOverlay);
    o.querySelector("#hfrc-done-all").addEventListener("click", () => {
      download("hfc_study_ALL_" + Date.now() + ".csv", toCSV(allRows()));
    });
    updatePanel();
  }

  /* ---------------------------------------------------------------- panel */
  let panelBuilt = false, panelWhere = null, panelNote = null, panelExtra = null, panelDone = null, panelSkip = null;
  function note(msg) {
    if (panelNote) panelNote.textContent = msg;
  }

  // Keyboard shortcuts so the facilitator never has to reach for the panel mid-task:
  // F2 marks the current task done, F3 skips it.
  addEventListener("keydown", (ev) => {
    if (!st.running || !st.task) return;
    if (ev.key === "F2") { ev.preventDefault(); finishTask("done"); }
    else if (ev.key === "F3") { ev.preventDefault(); finishTask("skip"); }
  });

  function buildPanel() {
    if (panelBuilt) return;
    const host = window.HfrcDock ? window.HfrcDock.panel("study", "Study") : null;
    let body;
    if (host) { body = host.body; }
    else {
      const p = document.createElement("div");
      p.id = "hfrc-study-panel";
      p.style.cssText = "position:fixed;right:14px;bottom:14px;z-index:90000;max-width:320px;background:rgba(14,22,18,.96);" +
        "color:#eaf3ee;border:1px solid #2f4a3a;border-radius:12px;padding:10px 14px;font:13px system-ui,Arial,sans-serif";
      document.body.appendChild(p);
      body = p;
    }
    body.innerHTML =
      '<div class="hfrc-row"><b style="font-size:12px;letter-spacing:.5px">STUDY</b>' +
      '<span id="hfrc-study-where" class="hfrc-muted"></span></div>' +
      '<div class="hfrc-row">' +
      '<button type="button" id="hfrc-study-open">Open study panel</button>' +
      '<button type="button" id="hfrc-study-done" style="display:none">Task done</button>' +
      '<button type="button" id="hfrc-study-skip" style="display:none">Skip</button></div>' +
      '<div id="hfrc-study-note" class="hfrc-muted"></div>' +
      '<div id="hfrc-study-extra" class="hfrc-muted"></div>';
    panelBuilt = true;
    panelWhere = body.querySelector("#hfrc-study-where");
    panelNote = body.querySelector("#hfrc-study-note");
    panelExtra = body.querySelector("#hfrc-study-extra");
    panelDone = body.querySelector("#hfrc-study-done");
    panelSkip = body.querySelector("#hfrc-study-skip");
    body.querySelector("#hfrc-study-open").addEventListener("click", () => {
      if (st.running) return;
      consentScreen();
    });
    panelDone.addEventListener("click", () => finishTask("done"));
    panelSkip.addEventListener("click", () => finishTask("skip"));
  }

  function updatePanel() {
    buildPanel();
    if (st.running && st.task) {
      panelWhere.textContent = st.participant + " · cond " + st.condition + " · task " + (st.taskIndex + 1) + "/" + TASKS.length;
      panelDone.style.display = ""; panelSkip.style.display = "";
    } else if (st.running) {
      panelWhere.textContent = st.participant + " · cond " + st.condition;
      panelDone.style.display = "none"; panelSkip.style.display = "none";
    } else {
      panelWhere.textContent = st.finished ? "session complete" : "not running";
      panelDone.style.display = "none"; panelSkip.style.display = "none";
    }
    if (window.HfrcDock) window.HfrcDock.setCount(st.running ? (st.participant + " " + st.condition + " task " + (st.taskIndex + 1) + "/3") : "study idle");
    const layout = layoutApi();
    if (panelExtra && layout && layout.state) {
      const rate = diag.recent.length;
      const gaze = gazeApi();
      const tracking = gaze && gaze.state && gaze.state.tracking;
      let warn = "";
      if (tracking && rate === 0) warn = " · NO GAZE SAMPLES for 5 s: check the camera, the lighting, or that the face model loaded (see the browser console)";
      else if (tracking && !diag.lastValid) warn = " · no valid sample yet";
      panelExtra.textContent = "reorder " + (layout.state.enabled ? "on" : "off") +
        " · moves this visit " + (layout.state.moves ? layout.state.moves.length : 0) +
        " · gaze " + rate + " samples/5 s" + warn;
    }
  }
  setInterval(updatePanel, 1000);

  /* T1 finishes by itself as soon as the cooking screen is open. */
  const watch = setInterval(() => {
    if (!st.running || !st.task || st.task.id !== "T1") return;
    if (typeof S !== "undefined" && S && S.view === "cook") finishTask("auto");
  }, 400);

  addEventListener("pagehide", () => { clearInterval(watch); });

  /* public hooks for the automated checks and for a facilitator */
  window.GazeStudy = {
    state: st, COLUMNS, TASKS, ORDERS, LABELS,
    start: startSession, startCondition, nextCondition, startTask, finishTask,
    applyCondition, consentScreen, setupScreen,
    exportCSV: () => {
      const rows = allRows().filter((r) => String(r.participant_id) === st.participant && r.session_id === st.sessionId);
      const csv = toCSV(rows);
      download("hfc_study_" + st.participant + "_" + st.sessionId + ".csv", csv);
      return csv;
    },
    csv: () => toCSV(allRows()),
    rows: allRows,
    finishSession,
  };

  buildPanel();
  updatePanel();
})();
