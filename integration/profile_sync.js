/* profile_sync.js - injected by hub.py after integration.js (web/index.html itself is NOT edited).
   Uses only the page's own globals (S, V, R, USERS, app, go, loadUser, onUser, persist, registerRecipes, esc, toast, stp, repeat).
     1. PROFILES  saved in the hub's SQLite database: loaded when the page opens, written back when anything changes,
                  so a cook finds saved recipes, history and the cooking step exactly where they were left
     2. FACE ID   the camera worker identifies the face on the login screens; this file shows the live status, the
                  camera picture and the "Register my face" form (with consent). A recognised face sends {"user":..}
                  and the page's own onUser() opens that cook's dashboard
     3. ACTIONS   {"action":..} messages from the $1 recogniser (stir / chop / confirm / wave) -> cooking-screen commands */
(function () {
  "use strict";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const until = async (fn, ms) => { const t0 = Date.now(); while (!fn() && Date.now() - t0 < ms) await sleep(100); return fn(); };

  const css = document.createElement("style");
  css.textContent = `
  .facepanel{max-width:560px;margin:22px auto 0;text-align:center;padding:16px}
  .facepanel img{display:block;margin:10px auto;width:min(320px,100%);aspect-ratio:4/3;object-fit:cover;border-radius:10px;background:var(--dk,#0b120e)}
  .facepanel .fmsg{font-weight:600;margin:6px 0}
  .facepanel .fform{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:10px}
  .facepanel input[type=text]{font:inherit;padding:8px 10px;border:2px solid var(--ln,#ccc);border-radius:10px;min-width:160px}
  .facepanel label{display:block;font-size:13px;margin-top:8px;text-align:left}
  .facepanel small{display:block;opacity:.75;margin-top:8px}`;
  document.head.appendChild(css);

  let ws = null, loaded = false, queue = Promise.resolve(), faceState = null, lastWho = null, lastSource = "";
  const recipeCache = new Map();
  const pendingSave = new Map(), lastSent = new Map();

  /* ================= 1. profiles ================= */
  async function idToIndex(id) {
    let i = R.findIndex((r) => r && r.id === id);
    if (i >= 0) return i;
    if (!recipeCache.has(id)) {
      recipeCache.set(id, (async () => {
        try {
          const r = await fetch("/recipes/detail?" + new URLSearchParams({ id }));
          if (!r.ok) return null;
          const list = await r.json();
          return list.length ? list : null;
        } catch (e) { return null; }
      })());
    }
    const list = await recipeCache.get(id);
    if (!list) return -1;
    i = R.findIndex((r) => r && r.id === id);
    return i >= 0 ? i : registerRecipes(list)[0];
  }

  async function applyProfiles(p) {
    await until(() => R.length >= builtInIds.length, 20000);        // the page's own recipe list must exist first (positions!)
    for (const [name, d] of Object.entries(p || {})) {
      if (name === S.user && S.user !== "Guest" && loaded) continue;  // never overwrite what the logged-in cook is doing now
      const saved = [];
      for (const id of d.saved || []) { const i = await idToIndex(id); if (i >= 0 && !saved.includes(i)) saved.push(i); }
      const hist = [];
      for (const [id, rating] of d.hist || []) { const i = await idToIndex(id); if (i >= 0) hist.push([i, rating]); }
      const ri = d.resume ? await idToIndex(d.resume.id) : -1;
      USERS[name] = { level: d.level || "New cook", first: !!d.first, saved, hist, pref: d.pref || [],
                      resume: ri >= 0 ? { r: ri, step: d.resume.step } : null };
    }
    loaded = true;
    if (S.view === "profile") V.profile();                           // the list of cooks may have changed
  }

  function snapshot() {
    if (!loaded || S.user === "Guest") return null;
    const u = USERS[S.user];
    if (!u) return null;
    const id = (i) => R[i] && R[i].id;
    return { name: S.user, saved: S.saved.map(id).filter(Boolean),
             hist: S.hist.map((h) => [id(h[0]), h[1]]).filter((h) => h[0]),
             resume: u.resume && id(u.resume.r) ? { id: id(u.resume.r), step: u.resume.step } : null, first: !!u.first };
  }
  function send(o) { if (ws && ws.readyState === 1) { ws.send(JSON.stringify(o)); return true; } return false; }
  function flush() {
    for (const [name, snap] of pendingSave) {
      const text = JSON.stringify(snap);
      if (lastSent.get(name) === text) { pendingSave.delete(name); continue; }
      if (send({ save_profile: snap })) { lastSent.set(name, text); pendingSave.delete(name); }
    }
  }
  const _persist = window.persist;
  window.persist = function () {
    _persist.apply(this, arguments);
    const snap = snapshot();                                         // taken NOW: loadUser() calls persist() just before it switches user
    if (snap) { pendingSave.set(snap.name, snap); clearTimeout(flush.t); flush.t = setTimeout(flush, 300); }
  };
  setInterval(() => { if (S.view === "cook") window.persist(); flush(); }, 3000);   // the cooking step is saved while cooking
  addEventListener("pagehide", () => { window.persist(); flush(); });

  /* the page must not log somebody in before their profile has arrived */
  const _onUser = window.onUser;
  window.onUser = function (u) {
    lastSource = (u && u.source) || "";
    const run = () => _onUser(u);
    if (loaded) run(); else Promise.race([queue, sleep(4000)]).then(run);
  };
  const _toast = window.toast;
  window.toast = function (t) {
    if (lastSource === "face" && typeof t === "string") t = t.replace("(Bluetooth)", "(Face ID)");
    return _toast(t);
  };

  /* the profile screen lists every cook of the database */
  V.profile = function () {
    const names = Object.keys(USERS).filter((n) => n !== "Guest").concat(["Guest"]);
    app.innerHTML = `<h1>Who is cooking today?</h1><p class="sub">Look at the camera to log in with your face, or point at a profile and pinch &amp; hold.</p><div class="grid">` +
      names.map((n) => `<button class="card" onclick="loadUser('${esc(n)}')"><div style="font:700 26px Georgia;color:var(--or)">${esc(n[0])}</div><b>${esc(n)}</b><small>${esc(USERS[n].level)}</small></button>`).join("") + `</div>`;
  };

  /* ================= 2. face login panel ================= */
  let regName = "", consent = false, frameUrl = "";
  const MSG = {
    searching: "Looking for your face… hold still and look at the camera.",
    no_face: "No face in view. Step in front of the camera.",
    nobody_registered: "No faces are registered yet. Register yours below, or pick a profile.",
    unknown: "I do not know this face. Register below, pick a profile, or continue as Guest.",
    unavailable: "Face login is not available on this computer. Use Bluetooth, a profile or Guest.",
  };
  function faceText() {
    const f = faceState;
    if (!f) return "Face login: waiting for the camera…";
    if (f.state === "matched") return "Hello, " + f.name + "!";
    if (f.state === "enrolled") return "Registered " + f.name + ". Opening your dashboard…";
    if (f.state === "enrolling") return `Registering ${f.name}: ${f.count} of ${f.target}. Look at the camera and turn your head a little.` + (f.hint ? " " + f.hint : "");
    if (f.state === "error" || f.state === "unavailable") return f.message || MSG.unavailable;
    return MSG[f.state] || "";
  }
  function panelVisible() { return (S.view === "profile" || (S.view === "login" && !S.pend)); }
  function renderFace() {
    const p = document.getElementById("facePanel");
    if (!p) return;
    p.querySelector(".fmsg").textContent = faceText();
    const enrolling = faceState && faceState.state === "enrolling";
    const off = faceState && faceState.state === "unavailable";
    p.querySelector("#faceReg").disabled = enrolling || off || !consent || !regName.trim();
    p.querySelector("#faceCancel").hidden = !enrolling;
  }
  function ensurePanel() {
    if (!panelVisible()) return;
    if (document.getElementById("facePanel")) return;
    const p = document.createElement("div");
    p.id = "facePanel"; p.className = "card facepanel";
    p.innerHTML = '<b>🙂 Face login</b><img alt="What the camera sees" hidden><div class="fmsg" role="status" aria-live="polite"></div>' +
      '<div class="fform"><input type="text" id="faceName" maxlength="30" placeholder="Your name" aria-label="Your name"><button class="btn" id="faceReg" type="button">Register my face</button><button class="btn o" id="faceCancel" type="button" hidden>Cancel</button></div>' +
      '<label><input type="checkbox" id="faceOk"> I agree that numbers describing my face are stored on this computer.</label>' +
      '<small>No photos are saved. This is a convenience login, not a security lock: a photo of you could fool it.</small>';
    app.appendChild(p);
    const name = p.querySelector("#faceName"), ok = p.querySelector("#faceOk");
    name.value = regName; ok.checked = consent;
    name.oninput = () => { regName = name.value; renderFace(); };
    ok.onchange = () => { consent = ok.checked; renderFace(); };
    p.querySelector("#faceReg").onclick = () => { if (consent && regName.trim()) send({ face_enroll: regName.trim() }); };
    p.querySelector("#faceCancel").onclick = () => send({ face_cancel: true });
    renderFace();
  }
  let pulling = false;
  async function pullFrame() {
    const img = document.querySelector("#facePanel img");
    if (!img || pulling) return;
    pulling = true;
    try {
      const r = await fetch("/frame.jpg?t=" + Date.now(), { cache: "no-store" });
      if (r.status === 200) {
        const u = URL.createObjectURL(await r.blob()), old = frameUrl;
        frameUrl = u; img.src = u; img.hidden = false;
        if (old) setTimeout(() => URL.revokeObjectURL(old), 400);
      } else img.hidden = true;
    } catch (e) { /* next tick */ }
    pulling = false;
  }
  setInterval(pullFrame, 250);
  new MutationObserver(ensurePanel).observe(app, { childList: true });
  setInterval(ensurePanel, 500);

  /* ================= 3. $1 actions ================= */
  const ACTIONS = {
    stir: () => typeof repeat === "function" && repeat(),                       // object circle = same as the Circle gesture
    chop: () => typeof stp === "function" && stp(1),                            // object zig-zag / back-and-forth = next step
    wave: () => typeof stp === "function" && stp(-1),                           // hand zig-zag / back-and-forth = previous step
    confirm: () => S.prompt && S.prompt.yes && S.prompt.yes(),                  // hand tick = yes on a question
  };
  function handleAction(a) {
    if (S.view !== "cook" || S.paused || !ACTIONS[a.name]) return;
    toast("Action: " + a.name + " (" + a.source + ")");
    try { ACTIONS[a.name](); } catch (e) { /* the page must never break because of an action */ }
  }

  /* ================= socket ================= */
  function connect() {
    try {
      ws = new WebSocket("ws://" + (location.hostname || "localhost") + ":18768");
      ws.onmessage = (e) => {
        let m; try { m = JSON.parse(e.data); } catch (x) { return; }
        if (m.profiles) queue = queue.then(() => applyProfiles(m.profiles)).catch(() => { loaded = true; });
        if (m.face) { faceState = m.face; renderFace(); }
        if (m.action) handleAction(m.action);
      };
      ws.onopen = () => { lastWho = null; };
      ws.onclose = () => setTimeout(connect, 3000);
    } catch (x) { setTimeout(connect, 3000); }
  }
  connect();
  setInterval(() => { if (S.user !== lastWho && send({ who: S.user })) lastWho = S.user; }, 500);   // for the action log
})();
