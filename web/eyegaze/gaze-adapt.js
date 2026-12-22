/* After Stop, adapts whatever sits in the most-viewed screen quadrant. Only adds classes; Restore removes them. */
(function () {
  "use strict";
  const MIN_SAMPLES = 10, MIN_SECONDS = 3, MIN_LEAD = 0.10;
  const PLACES = ["top left", "top right", "bottom left", "bottom right"];
  const UNITS = ".card,.li,section.cook-timer,h1,.row,button.crumb,button.btn";
  let dominant = null, key = "", ws;

  document.body.insertAdjacentHTML("beforeend",
    '<div id="gabox" hidden><div id="gainfo" role="status"></div><button type="button" class="btn o" id="garestore">Restore original</button></div>');
  const info = document.getElementById("gainfo"), button = document.getElementById("garestore");
  const box = document.getElementById("gabox");
  // One bar in normal page flow holds the gaze panel and Restore, so neither floats over content.
  const dock = Object.assign(document.createElement("div"), { id: "gadock" });
  document.querySelector("header").after(dock);
  dock.append(document.getElementById("qz"), box);
  document.head.insertAdjacentHTML("beforeend", `<style>
    #gadock{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:6px 12px;border-bottom:2px solid var(--ln)}
    #gadock #qz{position:static;width:auto;max-width:100%;padding:2px 8px}
    #gadock #qz summary{float:left;margin:10px 8px 0 0}
    #gadock #qz button{min-height:36px;padding:2px 8px}
    #gadock #qzmap{display:inline-grid;grid-template-columns:repeat(4,auto);vertical-align:middle;font-size:12px}
    #gadock #qzmsg{display:inline-block;vertical-align:middle;margin-left:8px;overflow-wrap:anywhere}
    #gabox{display:flex;flex-wrap:wrap;gap:8px;align-items:center;max-width:100%;font-size:13px;color:var(--gr)}
    #gabox[hidden]{display:none}
    #gabox button{min-height:36px;padding:2px 10px}
    :is(#app,#gadock,header) :is(button,input,select,textarea,summary,a):focus-visible{outline:4px solid var(--bl)!important;outline-offset:3px}
    .ga{outline:4px solid var(--or)!important;outline-offset:3px;border-radius:12px;box-shadow:0 0 0 9px rgba(232,89,12,.18);
        animation:ga-in .4s ease;transition:box-shadow .3s,background-color .3s}
    @keyframes ga-in{from{outline-color:transparent;box-shadow:0 0 0 0 transparent}}
    .ga.card{font-size:1.15em;padding:24px!important}
    .ga.card *{opacity:1!important}
    .ga.card b,.ga.card h3{font-size:1.25em}
    h1.ga{font-size:2.4rem!important;line-height:1.3}
    .ga button,button.ga{min-height:64px!important;font-size:1.2rem!important;padding:12px 22px!important;font-weight:700}
    .ga.cook-timer .timer{font-size:4.5rem!important}
    .ga-list{display:flex!important;flex-direction:column;gap:14px}
    .ga-list>.li{flex-direction:column!important;align-items:flex-start!important;gap:8px;font-size:1.3rem;font-weight:600;margin:0}
    @media (prefers-reduced-motion:reduce){.ga{animation:none;transition:none}}
  </style>`);

  // Layout: CSS only, so the DOM order the page relies on never changes. Removed together with the visual classes.
  const LAYOUT = ["dashboard", "details", "ingredients"];
  const LAY_CLASSES = ["lay", "lay-left", "lay-right", "lay-top", "lay-bottom", "has-resume", ...LAYOUT.map((v) => "lay-" + v)];
  document.head.insertAdjacentHTML("beforeend", `<style>
    @media (min-width:900px){
      /* dashboard: the card looked at becomes a 2x2 feature card in that corner */
      #app.lay-dashboard .grid{grid-template-columns:repeat(4,minmax(0,1fr));grid-auto-flow:row dense}
      #app.lay-dashboard .ga-feature{grid-row:1/span 2;min-height:290px!important;font-size:1.35em;display:flex;flex-direction:column;justify-content:center}
      #app.lay-dashboard.lay-left .ga-feature{grid-column:1/span 2}
      #app.lay-dashboard.lay-right .ga-feature{grid-column:3/span 2}
      #app.lay-dashboard.lay-bottom .ga-feature,#app.lay-dashboard.lay-top.has-resume .ga-feature{grid-row:2/span 2}
      #app.lay-dashboard.lay-bottom.has-resume .ga-feature{grid-row:3/span 2}
      /* details and ingredients: the working column gets more room, on the side looked at */
      #app.lay-details .recipe-detail,#app.lay-ingredients .two{grid-template-columns:minmax(0,1fr) minmax(0,1.6fr)}
      #app.lay-left.lay-details .recipe-detail,#app.lay-left.lay-ingredients .two{grid-template-columns:minmax(0,1.6fr) minmax(0,1fr)}
      #app.lay-top.lay-ingredients .two>div{grid-row:1}
      #app.lay-left.lay-top.lay-ingredients .two>div:nth-child(2){grid-column:1}
      #app.lay-left.lay-top.lay-ingredients .two>div:nth-child(1){grid-column:2}
      #app.lay-details .recipe-detail>div{grid-row:1}
      #app.lay-left.lay-details .recipe-detail>div:nth-child(2){grid-column:1}
      #app.lay-left.lay-details .recipe-detail>div:nth-child(1){grid-column:2}
    }
    /* recipe details: actions directly under the title (top quadrants) */
    #app.lay-details.lay-top .recipe-detail>div:nth-child(2){display:grid;grid-template-columns:minmax(0,1fr);align-content:start}
    #app.lay-details.lay-top .recipe-detail>div:nth-child(2)>h1{grid-row:1}
    #app.lay-details.lay-top .recipe-detail>div:nth-child(2)>.row{grid-row:2;margin:0 0 12px}
    /* ingredients, top quadrants: scan and continue above the columns */
    #app.lay-ingredients.lay-top{display:grid;grid-template-columns:minmax(0,1fr);align-content:start}
    #app.lay-ingredients.lay-top>.crumb{justify-self:start}
    #app.lay-ingredients.lay-top>.row{grid-row:4;margin:0 0 16px}
    #app.lay-ingredients.lay-top>.two{grid-row:5}
    @media (min-width:900px){
      /* bottom quadrants: scan and continue stay in view in the camera's column, so they never cover the list */
      #app.lay-ingredients.lay-bottom{display:grid;align-content:start;column-gap:24px;grid-template-rows:auto auto auto auto 1fr;
        grid-template-columns:minmax(0,1.6fr) minmax(0,1fr)}
      #app.lay-ingredients.lay-bottom .cam{max-height:22vh;min-height:0;overflow:hidden}
      #app.lay-ingredients.lay-bottom .cam img{max-height:22vh;object-fit:contain}
      #app.lay-ingredients.lay-bottom.lay-right{grid-template-columns:minmax(0,1fr) minmax(0,1.6fr)}
      #app.lay-bottom.lay-ingredients>*{grid-column:1/-1}
      #app.lay-bottom.lay-ingredients>.crumb{justify-self:start}
      #app.lay-bottom.lay-ingredients>.two{display:contents}
      #app.lay-bottom.lay-ingredients .two>div:nth-child(1){grid-row:4;grid-column:2}
      #app.lay-bottom.lay-ingredients .two>div:nth-child(2){grid-row:4/span 2;grid-column:1}
      #app.lay-bottom.lay-ingredients>.row{grid-row:5;grid-column:2;position:sticky;top:12px;align-self:start;margin:0;padding:4px 0;gap:8px}
      #app.lay-ingredients.lay-bottom>.row button{padding:6px 10px!important;min-height:52px!important;font-size:1.05rem!important}
      #app.lay-bottom.lay-right.lay-ingredients .two>div:nth-child(1),#app.lay-bottom.lay-right.lay-ingredients>.row{grid-column:1}
      #app.lay-bottom.lay-right.lay-ingredients .two>div:nth-child(2){grid-column:2}
    }
  </style>`);

  /* Which dashboard card to feature: the one in the dominant quadrant nearest that corner (original layout). */
  function featureCard() {
    const x = dominant % 2 ? innerWidth : 0, y = dominant > 1 ? innerHeight : 0;
    const distance = (e) => { const r = e.getBoundingClientRect(); return Math.hypot(r.left + r.width / 2 - x, r.top + r.height / 2 - y); };
    return [...app.querySelectorAll(".grid>.card:not(.resume):not(.dash)")].sort((a, b) => distance(a) - distance(b))[0];
  }
  function layout(feature) {
    if (!LAYOUT.includes(S.view)) return;
    app.classList.add("lay", "lay-" + S.view, dominant % 2 ? "lay-right" : "lay-left", dominant > 1 ? "lay-bottom" : "lay-top");
    app.classList.toggle("has-resume", !!app.querySelector(".grid>.resume"));
    if (feature) feature.classList.add("ga-feature");
  }

  function decide(result) {
    const s = result && result.seconds;
    if (!Array.isArray(s) || s.length !== 4 || !s.every((v) => Number.isFinite(v) && v >= 0) || !(result.samples >= MIN_SAMPLES))
      return { q: null, why: "No valid gaze data. Layout unchanged." };
    const total = s.reduce((a, b) => a + b, 0);
    if (total < MIN_SECONDS) return { q: null, why: `Under ${MIN_SECONDS} s of attention. Layout unchanged.` };
    const order = [0, 1, 2, 3].sort((a, b) => s[b] - s[a]);
    if ((s[order[0]] - s[order[1]]) / total < MIN_LEAD)
      return { q: null, why: `Q${order[0] + 1} and Q${order[1] + 1} are too close. Layout unchanged.` };
    const q = order[0];
    return { q, why: `Adapted Q${q + 1} (${PLACES[q]}), ${Math.round((100 * s[q]) / total)}% of attention.` };
  }
  const clear = () => {
    app.classList.remove(...LAY_CLASSES);
    for (const cls of ["ga", "ga-list", "ga-feature"]) app.querySelectorAll("." + cls).forEach((e) => e.classList.remove(cls));
    app.querySelectorAll(".li").forEach((e) => { e.style.order = ""; });
  };
  // items still to be confirmed come first (visual order only: the page's own code reads the DOM order)
  function sortList() {
    app.querySelectorAll(".ga-list>.li").forEach((row) => {
      const order = /manually/i.test(row.textContent) ? "0" : "1";
      if (row.style.order !== order) row.style.order = order;
    });
  }
  const viewKey = () => [S.user, S.view, S.cur, S.step, innerWidth, innerHeight].join("|");
  function apply() {
    clear();                                                      // always measure the original layout
    key = viewKey();
    if (S.view === "login" || S.view === "profile") return;       // never carry it to the sign-in screens
    const feature = S.view === "dashboard" ? featureCard() : null;
    const units = [...app.querySelectorAll(UNITS)];
    units.forEach((e) => { e.dataset.gaSeen = "1"; });
    const inQuadrant = (e, maxY) => {
      const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
      return r.width && x >= 0 && x < innerWidth && y >= 0 && y < maxY &&
        (x > innerWidth / 2) + 2 * (y > innerHeight / 2) === dominant;
    };
    let chosen = units.filter((e) => inQuadrant(e, innerHeight));
    // nothing visible in a bottom quadrant: use what sits just below the fold there (the gaze bar can push it down)
    if (!chosen.length && dominant > 1) chosen = units.filter((e) => inQuadrant(e, innerHeight * 1.25));
    for (const e of chosen) {
      if (chosen.some((o) => o !== e && o.contains(e))) continue;
      if (S.view === "ingredients" && e.matches(".li")) e.parentElement.classList.add("ga-list");
      e.classList.add("ga");
    }
    sortList();
    layout(feature);
  }
  function restore(message) {
    dominant = null; clear(); info.textContent = message || ""; box.hidden = !message; button.hidden = true;
  }
  function handle(result) {
    const d = decide(result);
    restore(d.why);
    if (d.q === null) return;
    dominant = d.q; button.hidden = false;
    apply();
  }
  // Attention is counted per page: the tracker's running totals minus what they were when this page was opened.
  const pageKey = () => [S.user, S.view, ["details", "ingredients", "cook"].includes(S.view) ? S.cur : ""].join("|");
  let page = pageKey(), base = null, latest = [0, 0, 0, 0];
  function sync() {
    if (pageKey() === page) return false;
    page = pageKey();
    base = null;                                  // the next report from the tracker becomes this page's zero
    restore("");                                  // never reuse another page's dominant quadrant
    return true;
  }
  new MutationObserver(() => {
    if (sync() || dominant === null) return;
    if (viewKey() !== key || app.querySelector(UNITS.split(",").map((u) => u + ":not([data-ga-seen])").join(","))) apply();
    else sortList();
  }).observe(app, { childList: true, subtree: true, characterData: true });
  addEventListener("resize", () => { if (dominant !== null) apply(); });
  const FOCUSABLE = "button,input,select,textarea,summary,a[href],[tabindex]";
  const usable = (e) => e.tabIndex >= 0 && !e.disabled && e.getClientRects().length > 0;
  const byPosition = (a, b) => {
    const p = a.getBoundingClientRect(), q = b.getBoundingClientRect(), dy = p.top + p.height / 2 - (q.top + q.height / 2);
    return Math.abs(dy) > 20 ? dy : p.left - q.left;
  };
  function visualOrder() {                        // column by column, top to bottom
    const all = [...app.querySelectorAll(FOCUSABLE)].filter(usable);
    const columns = [...app.querySelectorAll(".recipe-detail>div,.two>div")]
      .sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
    if (!columns.length) return all.sort(byPosition);
    const inside = (parent) => all.filter((e) => parent.contains(e)).sort(byPosition);
    const actions = S.view === "ingredients" ? app.querySelector(":scope>.row") : null;
    const pinned = actions && app.classList.contains("lay-bottom") && getComputedStyle(actions).position === "sticky";
    const top = actions && app.classList.contains("lay-top");
    const first = all.filter((e) => e.matches(".crumb"));
    const order = [...first, ...(top ? inside(actions) : [])];
    for (const column of columns) {
      order.push(...inside(column));
      if (pinned && column === columns.find((c) => c === app.querySelector(".two>div"))) order.push(...inside(actions));
    }
    return [...order, ...all.filter((e) => !order.includes(e)).sort(byPosition)];
  }
  addEventListener("keydown", (event) => {
    if (event.key !== "Tab" || event.altKey || event.ctrlKey || event.metaKey || !app.classList.contains("lay")) return;
    if (document.activeElement && document.activeElement.closest("#md,#qzcal")) return;
    const all = [...document.querySelectorAll(FOCUSABLE)].filter(usable);
    const at = all.findIndex((e) => app.contains(e));
    if (at < 0) return;
    const rest = all.filter((e) => !app.contains(e));
    const sequence = [...rest.slice(0, at), ...visualOrder(), ...rest.slice(at)];
    const now = sequence.indexOf(document.activeElement);
    const next = sequence[now < 0 ? (event.shiftKey ? sequence.length - 1 : 0) : now + (event.shiftKey ? -1 : 1)];
    if (next) { event.preventDefault(); next.focus(); }
  }, true);
  button.onclick = () => restore("Original layout restored.");
  for (const id of ["qzstart", "qzcalib", "qzreset"]) document.getElementById(id).addEventListener("click", () => restore(""));
  document.getElementById("qzstart").addEventListener("click", () => { page = pageKey(); base = [0, 0, 0, 0]; latest = [0, 0, 0, 0]; });

  window.GazeAdapt = { decide, restore, handle(result) { page = pageKey(); handle(result); } };
  (function connect() {
    ws = new WebSocket("ws://" + location.hostname + ":18768");    // listens to the tracker's result, sends nothing
    ws.onclose = () => setTimeout(connect, 3000);
    ws.onmessage = (e) => {
      let m; try { m = JSON.parse(e.data); } catch (x) { return; }
      if (!m.quad_state && !m.quad_result) return;
      sync();
      if (m.quad_state) {
        latest = m.quad_state.seconds;
        if (base === null) base = latest.slice();
      } else {
        const total = m.quad_result.seconds;
        const seconds = base === null ? [0, 0, 0, 0] : total.map((v, i) => Math.max(0, v - base[i]));
        window.GazeAdapt.handle({ ...m.quad_result, seconds });
      }
    };
  })();
})();
