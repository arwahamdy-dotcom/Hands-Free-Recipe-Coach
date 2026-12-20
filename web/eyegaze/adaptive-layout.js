/* adaptive-layout.js - gaze-adaptive REORDERING of independent panels (Members 4 + 5).
 *
 * Why this file exists: integration.js sorts the recipe cards by a raw counter that never
 * decays (attention[key] += .25, threshold >= 2, every card re-sorted every time). That is not
 * evidence-based and it can loop: moving a card changes where people look. This module replaces
 * that rule with the one the spec asks for:
 *
 *   score      = (dwell seconds, fixations, revisits) / sqrt(area / 10000)   -> big panels do not win for free
 *   priority   = running average across sessions, per participant and per page
 *   evidence   = at least MIN_SESSIONS sessions of data for a component before it may move
 *   margin     = the best component must beat the runner-up by ADVANTAGE before anything moves
 *   limit      = at most MAX_MOVES reorders per visit, each explained to the user
 *   feedback   = a component that moved in a visit is excluded from that visit's average
 *   safety     = only elements inside a reorderable group can move. Navigation, recipe steps,
 *                forms and the cooking regions are never reordered.
 *
 * It listens to the same "hfrc:gaze-sample" events adaptive-view.js already dispatches, so it needs
 * no camera code of its own and no edits to the tested gaze files.
 */
(function () {
  "use strict";

  const CFG = {
    minSessions: 3,        // evidence threshold
    maxMoves: 2,           // 1-2 moves per visit
    advantage: 1.35,       // best must beat the runner-up by this factor
    fixDispersionPx: 45,
    fixationGapMs: 120,
    revisitGapMs: 400,
    minDwellMs: 250,       // a component needs this much dwell before it counts at all
    weights: { dwell: 1.0, fixations: 0.35, revisits: 0.6 },
    storePrefix: "hfrc_layout_",
    // This module owns the recipe card grid. integration.js's old counter-based sorter checks
    // window.__hfrcAdaptiveLayoutActive and stands down, so the two rules never fight.
    ownRecipeCards: true,
  };

  const state = {
    enabled: true,
    participant: "Guest",
    pageKey: null,
    stats: new Map(),      // id -> {dwell, fixations, revisits, area}
    fixation: null,
    lastId: null,
    lastSeenAt: new Map(),
    moves: [],
    original: new Map(),
    simplify: false,       // emotion layer: reduced complexity suspends reordering
    toastHost: null,
  };

  const listeners = new Set();
  const api = { state, onMove: (fn) => { listeners.add(fn); return () => listeners.delete(fn); } };


  /* ---------------------------------------------------------------- dock
     One docked column on the right that holds every panel this workstream adds: the adaptive
     layout controls and, from study.js, the study controls. It sits above the page's bottom strip
     (gaze panel, legend line, scroll buttons) so it never covers them, collapses to a single slim
     header row by default, remembers that state, and expands only when the header is clicked.
     z-index 90000 keeps it above the page but below the calibration overlay (100000).
  */
  const DOCK_KEY = "hfrc_dock_v1";
  const dockState = (() => {
    try { return Object.assign({ open: {}, compact: true }, JSON.parse(localStorage.getItem(DOCK_KEY) || "{}")); }
    catch (e) { return { open: {}, compact: true }; }
  })();
  function saveDock() { try { localStorage.setItem(DOCK_KEY, JSON.stringify(dockState)); } catch (e) { /* ignore */ } }

  const Dock = (function () {
    let host = null;
    function css() {
      if (document.getElementById("hfrc-dock-style")) return;
      const st = document.createElement("style");
      st.id = "hfrc-dock-style";
      st.textContent = `
        /* Collapsed: a slim vertical tab flush with the right edge, clear of the page content at
           every size tested. Open: one docked column above the page's bottom strip (gaze panel,
           legend line, scroll buttons), never over them. */
        #hfrc-dock{position:fixed;right:14px;bottom:96px;z-index:90000;width:264px;
          max-width:calc(100vw - 28px);max-height:calc(100vh - 210px);overflow:auto;overscroll-behavior:contain;
          display:flex;flex-direction:column;gap:6px;font:13px system-ui,Arial,sans-serif}
        body.hfrc-dock-compact #hfrc-dock{display:none}
        #hfrc-dock-tab{position:fixed;right:0;top:50%;transform:translateY(-50%);z-index:90000;
          width:16px;height:76px;padding:0;display:none;align-items:center;justify-content:center;
          background:rgba(14,22,18,.92);color:#dfeee5;border:1px solid #2f4a3a;border-right:none;
          border-radius:8px 0 0 8px;cursor:pointer;writing-mode:vertical-rl;text-orientation:mixed;
          font:700 9.5px system-ui,Arial;letter-spacing:.8px;opacity:.85}
        #hfrc-dock-tab:hover{opacity:1}
        body.hfrc-dock-compact #hfrc-dock-tab{display:flex}
        #hfrc-dock .hfrc-dockhead{display:flex;align-items:center;gap:8px;padding:6px 10px;
          background:rgba(14,22,18,.96);color:#eaf3ee;border:1px solid #2f4a3a;border-radius:9px;
          box-shadow:0 6px 18px rgba(0,0,0,.35);font:700 11.5px system-ui,Arial;letter-spacing:.5px;white-space:nowrap}
        #hfrc-dock .hfrc-dockhead .hfrc-count{font-weight:600;opacity:.75;letter-spacing:0;overflow:hidden;
          text-overflow:ellipsis;max-width:120px}
        #hfrc-dock .hfrc-dockhead button{margin-left:auto;border:1px solid #3d5a48;background:#1b2a22;color:#eaf3ee;
          border-radius:6px;padding:3px 8px;font:600 11px system-ui;cursor:pointer}
        @media (max-width:1100px){#hfrc-dock{width:238px}}
        @media (max-width:940px){#hfrc-dock{width:226px;bottom:92px}}
        #hfrc-dock .hfrc-dp{background:rgba(14,22,18,.96);color:#eaf3ee;border:1px solid #2f4a3a;
          border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.38);overflow:hidden}
        #hfrc-dock .hfrc-dp>summary{cursor:pointer;padding:7px 11px;font-weight:700;font-size:12px;
          letter-spacing:.4px;list-style:none;display:flex;align-items:center;gap:8px}
        #hfrc-dock .hfrc-dp>summary::-webkit-details-marker{display:none}
        #hfrc-dock .hfrc-dp>summary::before{content:"▸";font-size:11px;opacity:.8}
        #hfrc-dock .hfrc-dp[open]>summary::before{content:"▾"}
        #hfrc-dock .hfrc-dp .hfrc-db{padding:2px 11px 10px;line-height:1.5;font-size:12.5px}
        #hfrc-dock .hfrc-dp button{border:1px solid #3d5a48;background:#1b2a22;color:#eaf3ee;border-radius:7px;
          padding:5px 9px;font:600 12px system-ui;cursor:pointer}
        #hfrc-dock .hfrc-dp button:hover{background:#24382d}
        #hfrc-dock .hfrc-row{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:4px 0}
        #hfrc-dock .hfrc-muted{opacity:.75;font-size:11.5px}
      `;
      document.head.appendChild(st);
    }
    function ensure() {
      css();
      if (host) return host;
      host = document.getElementById("hfrc-dock");
      if (!host) {
        host = document.createElement("div");
        host.id = "hfrc-dock";
        document.body.appendChild(host);
      }
      let tab = document.getElementById("hfrc-dock-tab");
      if (!tab) {
        tab = document.createElement("button");
        tab.id = "hfrc-dock-tab";
        tab.type = "button";
        tab.textContent = "STUDY";
        tab.title = "Open the study and adaptive-layout controls";
        tab.addEventListener("click", () => setCompact(false));
        document.body.appendChild(tab);
      }
      if (host && !host.querySelector(".hfrc-dockhead")) {
        const head = document.createElement("div");
        head.className = "hfrc-dockhead";
        head.innerHTML = '<span>STUDY TOOLS</span><span class="hfrc-count" id="hfrc-dock-count"></span>' +
          '<button type="button" id="hfrc-dock-hide" title="Collapse">✕</button>';
        head.querySelector("#hfrc-dock-hide").addEventListener("click", () => setCompact(true));
        host.appendChild(head);
      }
      applyCompact();

      return host;
    }
    function panel(id, title) {
      ensure();
      let el = document.getElementById("hfrc-dp-" + id);
      if (el) return el.__api;
      el = document.createElement("details");
      el.id = "hfrc-dp-" + id;
      el.className = "hfrc-dp";
      const sum = document.createElement("summary");
      sum.textContent = title;
      const body = document.createElement("div");
      body.className = "hfrc-db";
      el.appendChild(sum);
      el.appendChild(body);
      el.open = dockState.open[id] !== false;
      el.addEventListener("toggle", () => { dockState.open[id] = el.open; saveDock(); });
      host.appendChild(el);
      const api = { el, body, setTitle: (t) => { sum.textContent = t; }, open: () => { el.open = true; } };
      el.__api = api;
      return api;
    }
    // Inline styles, not a body class: the host page rewrites document.body.className on every
    // render, which would silently drop a class-based state.
    function applyCompact() {
      const on = !!dockState.compact;
      document.body.classList.toggle("hfrc-dock-compact", on);
      if (host) host.style.display = on ? "none" : "flex";
      const tab = document.getElementById("hfrc-dock-tab");
      if (tab) tab.style.display = on ? "flex" : "none";
    }
    function setCompact(on) {
      dockState.compact = !!on;
      saveDock();
      applyCompact();
    }
    function setCount(text) {
      const c = document.getElementById("hfrc-dock-count");
      if (c) c.textContent = text ? "· " + text : "";
    }
    return { ensure, panel, setCompact, setCount };
  })();
  window.HfrcDock = Dock;

  /* ---------------------------------------------------------------- helpers */
  function toast(msg) {
    if (typeof window.toast === "function") { try { window.toast(msg); return; } catch (e) { /* fall through */ } }
    if (!state.toastHost) {
      state.toastHost = document.createElement("div");
      state.toastHost.id = "hfrc-layout-toast";
      state.toastHost.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:100001;display:flex;" +
        "flex-direction:column;gap:8px;max-width:320px;font:14px system-ui,Arial,sans-serif";
      document.body.appendChild(state.toastHost);
    }
    const t = document.createElement("div");
    t.textContent = msg;
    t.style.cssText = "background:#17331f;color:#eafff1;border:1px solid #2f6b45;border-left:4px solid #49c46a;" +
      "padding:10px 14px;border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.35)";
    state.toastHost.appendChild(t);
    setTimeout(() => t.remove(), 6000);
  }

  function pageKey() {
    const view = (typeof S !== "undefined" && S && S.view) ? S.view : "page";
    // Only screens that belong to one specific recipe are keyed by it. Browse, dashboard etc. are the
    // same page every time; including S.cur there split the evidence into a new bucket each time a
    // different recipe was opened (browse:1, browse:2, ...), so it never reached minSessions.
    const perRecipe = view === "details" || view === "cook" || view === "ingredients";
    const cur = perRecipe && (typeof S !== "undefined" && S && typeof S.cur !== "undefined") ? S.cur : "";
    return view + ":" + cur;
  }

  /* A reorderable group is either an element with [data-gaze-group] whose children are marked
     [data-reorderable="true"], or the recipe result grid, whose cards are independent panels. */
  function groups() {
    const out = new Map();
    document.querySelectorAll("[data-gaze-group]").forEach((host) => {
      const members = Array.from(host.children).filter((el) => el.getAttribute("data-reorderable") === "true");
      if (members.length > 1) out.set(host.dataset.gazeGroup || "group", { host, members });
    });
    // index.html renders #online-recipe-cards as: <p class="sub">N recipes</p>, <div class="grid">
    // (one <button class="card"> per recipe), and optionally a "Show more" row. Only the cards inside
    // the grid are independent panels; the heading and the Show more row must never move.
    const grid = CFG.ownRecipeCards ? document.querySelector("#online-recipe-cards > .grid") : null;
    if (grid) {
      const members = Array.from(grid.children).filter((el) =>
        el.classList.contains("card") && el.getAttribute("data-reorderable") !== "false");
      if (members.length > 1) out.set("recipe-cards", { host: grid, members });
    }
    return out;
  }

  function idOf(el, index) {
    if (el.dataset.gazeId) return el.dataset.gazeId;
    if (!el.dataset.gazeLayoutId) {
      // Label only: an index in the id changes whenever the card order or the search results
      // change, so the same recipe would not accumulate evidence across sessions.
      const label = (el.querySelector("h1,h2,h3,h4,b") || el).textContent.trim().slice(0, 60);
      const slug = label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40);
      el.dataset.gazeLayoutId = slug || ("c" + index);
    }
    return el.dataset.gazeLayoutId;
  }

  function labelOf(el) {
    const h = el.querySelector("h1,h2,h3,h4,b");
    if (h && h.textContent.trim()) return h.textContent.trim();
    return (el.textContent || "").trim().split("\n")[0].slice(0, 40) || "panel";
  }

  /* ---------------------------------------------------------------- attention */
  function stat(id, area) {
    if (!state.stats.has(id)) state.stats.set(id, { dwell: 0, fixations: 0, revisits: 0, area: Math.max(1, area) });
    return state.stats.get(id);
  }

  function score(id) {
    const s = state.stats.get(id);
    if (!s) return 0;
    const w = CFG.weights;
    const raw = (s.dwell / 1000) * w.dwell + s.fixations * w.fixations + s.revisits * w.revisits;
    return raw / Math.sqrt(s.area / 10000);
  }

  function onSample(ev) {
    if (!state.enabled) return;
    const d = ev && ev.detail;
    if (!d || d.valid !== true || !isFinite(d.x) || !isFinite(d.y)) return;
    const x = d.x, y = d.y, t = d.t || performance.now();
    const el = document.elementFromPoint(x, y);
    const target = el ? el.closest("#online-recipe-cards > .grid > .card, [data-reorderable='true'], [data-gaze-region]") : null;
    const id = target ? idOf(target, 0) : null;
    if (target && !state.stats.has(id)) {
      const r = target.getBoundingClientRect();
      stat(id, r.width * r.height);
    }

    // Dwell = time the gaze spends on a component, counted sample to sample. It must not depend on
    // forming a tight fixation: iris-ratio gaze jitters by well over fixDispersionPx, so tying
    // dwell to fixations left every score near zero.
    const dt = t - (state.lastT || t);
    if (id && dt > 0 && dt < 300) stat(id, 1).dwell += Math.min(120, dt);
    state.lastT = t;

    if (!state.fixation) { startFixation(x, y, t, id); return; }
    const f = state.fixation;
    if (Math.hypot(x - f.x, y - f.y) > CFG.fixDispersionPx || t - f.lastT > CFG.fixationGapMs) {
      closeFixation();
      startFixation(x, y, t, id);
      return;
    }
    f.lastT = t; f.n++;
    f.x += (x - f.x) / Math.min(f.n, 10);
    f.y += (y - f.y) / Math.min(f.n, 10);
  }

  function startFixation(x, y, t, id) {
    state.fixation = { x, y, t, lastT: t, n: 1, id };
    if (!id) return;
    if (state.lastId && state.lastId !== id &&
        state.lastSeenAt.has(id) && t - (state.lastSeenAt.get(id) || 0) > CFG.revisitGapMs) {
      stat(id, 1).revisits++;
    }
    state.lastSeenAt.set(id, t);
    state.lastId = id;
  }

  function closeFixation() {
    const f = state.fixation;
    if (f && f.id && f.lastT - f.t >= 100) stat(f.id, 1).fixations++;
    state.fixation = null;
  }

  /* ---------------------------------------------------------------- persistence */
  function prioKey() { return CFG.storePrefix + state.participant + "_" + state.pageKey; }
  function loadPrio() {
    try { return JSON.parse(localStorage.getItem(prioKey()) || "{}"); } catch (e) { return {}; }
  }
  function savePrio(obj) {
    try { localStorage.setItem(prioKey(), JSON.stringify(obj)); } catch (e) { /* storage full */ }
  }

  // The canonical (non-adapted) order of each page is captured once and kept, so that "Reset
  // layout" always returns to the real original order even after several adapted visits.
  function orderKey() { return CFG.storePrefix + "order_" + state.pageKey; }
  function captureOrder() {
    const current = {};
    groups().forEach((g, name) => { current[name] = g.members.map((el, i) => idOf(el, i)); });
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(orderKey()) || "null"); } catch (e) { saved = null; }
    if (saved && Object.keys(saved).length) {
      state.original = new Map(Object.entries(saved));
      // merge in any group that did not exist when the order was first saved
      Object.keys(current).forEach((name) => { if (!state.original.has(name)) state.original.set(name, current[name]); });
    } else {
      state.original = new Map(Object.entries(current));
      try { localStorage.setItem(orderKey(), JSON.stringify(current)); } catch (e) { /* storage full */ }
    }
  }

  function beginPage() {
    const key = pageKey();
    if (key !== state.pageKey || !state.original.size) {
      state.pageKey = key;
      captureOrder();
    }
    state.stats = new Map();
    state.fixation = null;
    state.lastId = null;
    state.lastSeenAt = new Map();
    state.moves = [];
  }

  function endPage() {
    if (!state.pageKey || !state.enabled) return;
    closeFixation();
    const prio = loadPrio();
    const moved = new Set(state.moves.map((m) => m.id));
    state.stats.forEach((s, id) => {
      if (s.dwell < CFG.minDwellMs) return;
      if (moved.has(id)) return;                    // no feedback loop
      const sc = score(id);
      if (!isFinite(sc) || sc <= 0) return;
      const rec = prio[id] || { sum: 0, n: 0 };
      rec.sum += sc; rec.n += 1;
      prio[id] = rec;
    });
    savePrio(prio);
  }

  /* ---------------------------------------------------------------- apply */
  function apply() {
    if (!state.enabled || !state.pageKey || state.simplify) return [];
    const prio = loadPrio();
    const applied = [];
    for (const [name, g] of groups()) {
      if (applied.length >= CFG.maxMoves) break;
      const rows = g.members.map((el, i) => {
        const id = idOf(el, i);
        const rec = prio[id];
        return { el, id, mean: rec && rec.n >= CFG.minSessions ? rec.sum / rec.n : null, n: rec ? rec.n : 0 };
      });
      const ready = rows.filter((r) => r.mean !== null).sort((a, b) => b.mean - a.mean);
      if (ready.length < 1) continue;
      const best = ready[0];
      // The runner-up is the next component WITH enough evidence; a component with too little
      // evidence counts as 0. Requiring two components to each have 3+ sessions meant that a
      // person who consistently looks at one panel could never trigger a move.
      const secondMean = ready.length > 1 ? ready[1].mean : 0;
      if (best.mean < CFG.advantage * secondMean) continue;
      if (g.members[0] === best.el) continue;                 // already first
      const from = g.members.indexOf(best.el);
      g.host.insertBefore(best.el, g.members[0]);
      const label = labelOf(best.el);
      const move = { group: name, id: best.id, label, from, to: 0, sessions: best.n, mean: Number(best.mean.toFixed(2)) };
      state.moves.push(move);
      applied.push(move);
      best.el.classList.add("gaze-moved");
      setTimeout(() => best.el.classList.remove("gaze-moved"), 4000);
      toast("Moved " + label + " up based on your viewing (learned over " + best.n + " sessions).");
    }
    listeners.forEach((fn) => fn(applied));
    return applied;
  }

  function resetLayout() {
    state.original.forEach((ids, name) => {
      const g = groups().get(name);
      if (!g) return;
      const byId = new Map(g.members.map((el, i) => [idOf(el, i), el]));
      ids.forEach((id) => { const el = byId.get(id); if (el) g.host.appendChild(el); });
    });
    state.moves = [];
    toast("Layout reset to the original order.");
  }

  function clearLearned() {
    try { localStorage.removeItem(prioKey()); } catch (e) { /* ignore */ }
    toast("Learned priorities cleared for this page.");
  }

  function setEnabled(on) {
    state.enabled = !!on;
    if (!on) resetLayout();
    renderPanel();
  }
  function setParticipant(p) { state.participant = p || "Guest"; beginPage(); }
  function setSimplify(on) { state.simplify = !!on; if (on) resetLayout(); }

  /* ---------------------------------------------------------------- panel */
  let panelBuilt = false, panelInfo = null;
  function renderPanel() {
    const p = Dock.panel("layout", "Adaptive layout");
    if (!panelBuilt) {
      panelBuilt = true;
      p.body.innerHTML = '<div class="hfrc-row">' +
        '<label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="hfrc-layout-on"> on</label>' +
        '<button type="button" id="hfrc-layout-reset">Reset layout</button>' +
        '<button type="button" id="hfrc-layout-clear">Clear learned</button></div>' +
        '<div class="hfrc-muted" id="hfrc-layout-info"></div>';
      p.body.querySelector("#hfrc-layout-on").addEventListener("change", (e) => setEnabled(e.target.checked));
      p.body.querySelector("#hfrc-layout-reset").addEventListener("click", resetLayout);
      p.body.querySelector("#hfrc-layout-clear").addEventListener("click", clearLearned);
      panelInfo = p.body.querySelector("#hfrc-layout-info");
    }
    const on = p.body.querySelector("#hfrc-layout-on");
    if (on) on.checked = state.enabled;
    const prio = loadPrio();
    const ready = Object.values(prio).filter((r) => r.n >= CFG.minSessions).length;
    const total = Object.keys(prio).length;
    if (panelInfo) panelInfo.textContent = state.pageKey + " · " + ready + "/" + total + " components have " +
      CFG.minSessions + "+ sessions";
    Dock.setCount("reorder " + (state.enabled ? "on" : "off"));
  }

  /* ---------------------------------------------------------------- wiring */
  let lastKey = null, lastSig = "";
  // The set of reorderable components currently on screen (order-independent). When it changes,
  // e.g. a new search renders new recipe cards, the learned order is applied to the new set.
  function memberSig() {
    const ids = [];
    groups().forEach((g, name) => g.members.forEach((el, i) => ids.push(name + "/" + idOf(el, i))));
    return ids.sort().join("|");
  }
  function tick() {
    const k = pageKey();
    if (k !== lastKey) {
      if (lastKey) endPage();
      lastKey = k;
      beginPage();
      lastSig = memberSig();
      apply();
    } else {
      const sig = memberSig();
      if (sig !== lastSig) { lastSig = sig; apply(); }
    }
    renderPanel();
  }

  addEventListener("hfrc:gaze-sample", onSample);
  addEventListener("pagehide", () => { endPage(); });
  document.addEventListener("visibilitychange", () => { if (document.hidden) endPage(); });
  window.__hfrcAdaptiveLayoutActive = true;   // integration.js checks this and stops its own sort

  window.GazeAdaptiveLayout = {
    CFG, state, beginPage, endPage, apply, resetLayout, clearLearned,
    setEnabled, setParticipant, setSimplify,
    summary: () => ({
      pageKey: state.pageKey,
      enabled: state.enabled,
      moves: state.moves.slice(),
      components: Array.from(state.stats.entries()).map(([id, s]) => ({
        id, score: Number(score(id).toFixed(3)), dwellMs: Math.round(s.dwell),
        fixations: s.fixations, revisits: s.revisits, area: Math.round(s.area),
      })),
    }),
  };

  // start once the page shell exists
  if (document.readyState === "loading") {
    addEventListener("DOMContentLoaded", () => { beginPage(); lastKey = state.pageKey; apply(); renderPanel(); });
  } else {
    beginPage(); lastKey = state.pageKey; apply(); renderPanel();
  }
  setInterval(tick, 1500);
})();