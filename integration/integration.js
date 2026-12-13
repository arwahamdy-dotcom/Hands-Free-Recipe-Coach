/* integration.js - injected by hub.py into web/index.html (the file itself is NOT edited).
   It only uses the page's own globals (S, V, R, USERS, BT_MAP, go, unsure, rescan, whoIs ...) and adds:
   1. the LIVE camera (with hand skeleton / ingredient boxes) in every ".cam" panel
   2. screen context -> camera worker (current screen, ingredients, risky-hold targets)
   3. live Ingredient Check statuses from the detector, and the Review counters
   4. Bluetooth users that are not in the built-in profile list get their own profile
   5. camera lost -> the page falls back to its simulator (mouse + keys) automatically */
(function () {
  "use strict";
  const css = document.createElement("style");
  css.textContent = `
  main:has(.two .cam.live){max-width:1320px}
  .two:has(.cam.live){grid-template-columns:1.8fr 1fr}
  .cam.live{padding:0;position:relative;overflow:hidden;display:block;min-height:0;aspect-ratio:4/3;background:#0b120e}
  .cam.live img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
  .cam.live .zone{position:absolute;left:4%;top:8%;width:92%;height:78%;border:3px dashed #fff;border-radius:16px;pointer-events:none;box-shadow:0 0 0 2px #0008, inset 0 0 0 2px #0006}
  .cam.live .zlab{position:absolute;left:50%;top:8%;transform:translate(-50%,-50%);background:#fff;color:#111;padding:2px 14px;border-radius:12px;font-size:13px;font-weight:700;pointer-events:none}
  #loginBtn{margin-right:8px;cursor:pointer;border:2px solid var(--or);background:transparent;color:var(--or);border-radius:20px;padding:5px 14px;font:600 13px inherit;font-family:inherit}
  #loginBtn:hover{background:var(--or);color:#fff}
  .cam.live .cap{position:absolute;left:10px;bottom:10px;right:10px;background:#000b;color:#fff;padding:5px 12px;border-radius:12px;font-size:13px;text-align:left}
  .cam.live .tag{position:absolute;left:10px;top:10px;background:#1f6f35;color:#fff;padding:3px 10px;border-radius:12px;font-size:12px;font-weight:600}
  .cam.live .tag.off{background:#a52f23}
  .cam .nocam{padding:20px;color:#cfe8c9}
  .scroll-controls{position:fixed;right:16px;bottom:calc(16px + var(--visible-footer, 0px));display:flex;gap:8px;padding:8px;background:var(--sf);border:2px solid var(--ln);border-radius:14px;z-index:6}
  .scroll-controls button{min-height:44px;padding:6px 10px;font-size:14px}
  .scroll-controls button:disabled{opacity:.65}
  .coach-layout{flex:1;width:100%;max-width:1320px;margin:auto;display:flex;align-items:flex-start}
  .coach-layout>main{min-width:0;order:-1}
  .preview{width:216px;flex:none;margin:24px 20px 0 0;padding:12px;position:sticky;top:12px}
  .preview[hidden],.preview-frame[hidden]{display:none}
  .preview-toggle{width:100%;padding:6px 8px}
  .preview-frame{margin-top:8px}
  .preview-frame img[hidden]{display:none}
  .preview-frame img{width:100%;aspect-ratio:4/3;object-fit:contain;background:var(--dk);border-radius:8px;display:block}
  .preview-frame small{margin-top:6px}
  @media(max-width:700px){
    .coach-layout{flex-direction:column}
    .coach-layout>main{order:0}
    .preview{position:static;width:min(184px,calc(100% - 40px));margin:12px 20px 0 auto}
    .preview:not([hidden])+main{padding-top:12px}
    .two:has(.cam.live){grid-template-columns:1fr}
  }`;
  document.head.appendChild(css);

  const app = document.getElementById("app");
  const layout = document.createElement("div");
  layout.className = "coach-layout";
  const preview = document.createElement("aside");
  preview.className = "card preview";
  preview.setAttribute("aria-label", "Camera preview");
  preview.hidden = true;
  preview.innerHTML = '<button type="button" class="btn o preview-toggle" aria-controls="coach-camera-frame" aria-expanded="true">Hide camera</button>' +
    '<div class="preview-frame" id="coach-camera-frame"><img alt="Live view of you and your hand"><small role="status">Waiting for camera…</small></div>';
  const previewToggle = preview.querySelector("button");
  const previewFrame = preview.querySelector(".preview-frame");
  const previewImage = preview.querySelector("img");
  const previewStatus = preview.querySelector("small");
  previewImage.hidden = true;
  app.before(layout);
  layout.append(preview, app);
  previewToggle.onclick = () => {
    previewFrame.hidden = !previewFrame.hidden;
    previewToggle.textContent = previewFrame.hidden ? "Show camera" : "Hide camera";
    previewToggle.setAttribute("aria-expanded", String(!previewFrame.hidden));
    if (!previewFrame.hidden && frameUrl) previewImage.src = frameUrl;
  };
  function updatePreview() {
    preview.hidden = ["login", "profile", "tutorial", "ingredients"].includes(S.view);
    previewImage.hidden = camState !== "on" || !frameUrl;
    const status = camState === null ? "Waiting for camera…" : camState === "off" ? "Camera unavailable" :
      !frameUrl ? "Waiting for camera…" : S.paused ? "Gestures paused" :
      S.hand === "ok" ? "Hand tracked" : "Hand lost";
    if (previewStatus.textContent !== status) previewStatus.textContent = status;
  }

  const scrollControls = document.createElement("div");
  scrollControls.className = "scroll-controls";
  scrollControls.setAttribute("role", "group");
  scrollControls.setAttribute("aria-label", "Page scrolling");
  scrollControls.innerHTML = '<button type="button" class="btn o" aria-label="Scroll up" title="Scroll up">↑ Scroll up</button>' +
    '<button type="button" class="btn o" aria-label="Scroll down" title="Scroll down">↓ Scroll down</button>';
  document.body.append(scrollControls);
  const [scrollUp, scrollDown] = scrollControls.querySelectorAll("button");
  const footer = document.getElementById("foot");
  function updateScrollControls() {
    const visibleFooter = Math.max(0, innerHeight - Math.max(0, footer.getBoundingClientRect().top));
    scrollControls.style.setProperty("--visible-footer", visibleFooter + "px");
    const player = document.querySelector("#music-player iframe")?.getBoundingClientRect();
    const controls = scrollControls.getBoundingClientRect();
    const coversPlayer = player && controls.left < player.right && controls.right > player.left &&
      controls.top < player.bottom && controls.bottom > player.top;
    scrollControls.style.visibility = coversPlayer ? "hidden" : "";
    const page = document.scrollingElement;
    scrollUp.disabled = page.scrollTop < 2;
    scrollDown.disabled = page.scrollHeight - page.clientHeight - page.scrollTop < 2;
  }
  function scrollPage(direction) {
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollBy({top: direction * innerHeight * 0.65, behavior: reduced ? "instant" : "smooth"});
  }
  scrollUp.onclick = () => scrollPage(-1);
  scrollDown.onclick = () => scrollPage(1);
  addEventListener("scroll", updateScrollControls, {passive:true});
  const scrollObserver = new ResizeObserver(updateScrollControls);
  scrollObserver.observe(document.body);
  scrollObserver.observe(footer);
  addEventListener("resize", updateScrollControls);
  updateScrollControls();

  let camState = null, det = null, detBackend = "", ws = null, lastCtx = "", lastRisky = null;
  const confirmed = {};                       // "recipe:ingredient" -> true (user said yes)

  /* ---------- socket to the hub (second connection, extra messages only) ---------- */
  function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
  function connect() {
    try {
      ws = new WebSocket("ws://" + (location.hostname || "localhost") + ":8765");
      ws.onmessage = (e) => {
        let m; try { m = JSON.parse(e.data); } catch (x) { return; }
        if (m.camera) { camState = m.camera; syncCamera(); }
        if (m.pointer) onPointer(m.pointer);
        if (m.detections) { det = m.detections; detBackend = m.backend || ""; applyDetections(); }
      };
      ws.onclose = () => { camState = "off"; syncCamera(); setTimeout(connect, 3000); };
      ws.onopen = () => { lastCtx = ""; lastRisky = null; };
    } catch (x) { setTimeout(connect, 3000); }
  }
  connect();


  /* ---------- video: ONE frame per request (no long-lived stream to stall or leak) ---------- */
  let frameUrl = "", pulling = false;
  async function pull() {
    if (pulling || camState !== "on") return;
    if ((preview.hidden || previewFrame.hidden) && !app.querySelector(".cam.live img")) return;
    pulling = true;
    const ac = new AbortController(), to = setTimeout(() => ac.abort(), 1500);
    try {
      const r = await fetch("/frame.jpg?t=" + Date.now(), { cache: "no-store", signal: ac.signal });
      if (r.status === 200) {
        const u = URL.createObjectURL(await r.blob()), old = frameUrl;
        frameUrl = u;
        app.querySelectorAll(".cam.live img").forEach((im) => { im.src = u; });
        if (!preview.hidden && !previewFrame.hidden) previewImage.src = u;
        updatePreview();
        if (old) setTimeout(() => URL.revokeObjectURL(old), 400);
      }
    } catch (x) { /* next tick retries */ }
    clearTimeout(to); pulling = false;
  }
  setInterval(pull, 70);

  /* ---------- stuck "Gestures paused"? click the banner or press R ---------- */
  function forceResume() {
    if (!S.paused) return;
    send({ force_resume: 1 });
    if (typeof setPause === "function") setPause(false);
  }
  const bp = document.getElementById("bp");
  if (bp) {
    bp.style.cursor = "pointer";
    bp.textContent = "✋ Gestures paused. Hold an open palm for 1 s to resume (or click here / press R). Timers keep running.";
    bp.addEventListener("click", forceResume);
  }
  addEventListener("keydown", (e) => { if (!editingText(e) && (e.key === "r" || e.key === "R") && S.paused) forceResume(); });

  /* ---------- Bluetooth screen: sign-up + retry straight from the page ---------- */
  function loginHelp() {
    const box = app.querySelector(".login");
    if (!box || S.pend || box.querySelector("#btHelp")) return;
    const d = document.createElement("div");
    d.id = "btHelp";
    d.style.cssText = "margin-top:18px;display:flex;gap:10px;justify-content:center;flex-wrap:wrap";
    d.innerHTML = '<button class="btn" id="btSignup">Not registered? Create account</button>' +
                  '<button class="btn o" id="btGuest">Continue as guest</button>' +
                  '<div id="btNote" style="width:100%;font-size:13px;opacity:.75"></div>';
    box.appendChild(d);
    d.querySelector("#btSignup").onclick = async () => {
      const n = d.querySelector("#btNote");
      try { const r = await (await fetch("/signup")).json(); n.textContent = r.started ? "Sign-up window opened. Pick your phone there; you are logged in a few seconds after you finish." : "Could not open the sign-up window."; }
      catch (x) { n.textContent = "Could not reach the hub."; }
    };
    d.querySelector("#btGuest").onclick = () => { if (typeof loadUser === "function") loadUser("Guest"); };
  }


  /* ---------- tutorial: "Point" never arrived as a message, so tick it from the pointer stream ---------- */
  let ptrMoves = 0, lastPtr = null;
  function onPointer(p) {
    if (S.view !== "tutorial" || S.done.point || S.paused) return;
    if (lastPtr && Math.hypot(p.x - lastPtr.x, p.y - lastPtr.y) > 0.012) ptrMoves++;
    lastPtr = p;
    if (ptrMoves >= 12) {
      S.done.point = 1; ptrMoves = 0;
      if (typeof hit === "function") hit("point");
      V.tutorial();
    }
  }

  /* ---------- always-visible Login button (header) -> the team's Bluetooth login window ---------- */
  function addLoginButton() {
    if (document.getElementById("loginBtn")) return;
    const hdr = document.querySelector("header > span:last-child") || document.querySelector("header");
    if (!hdr) return;
    const b = document.createElement("button");
    b.id = "loginBtn"; b.type = "button"; b.textContent = "🔑 Login with Bluetooth";
    b.onclick = async () => {
      b.textContent = "Opening…";
      try { const r = await (await fetch("/signup")).json(); toast(r.started ? "Bluetooth login window opened. Choose your phone there." : "Could not open the login window"); }
      catch (x) { toast("Could not reach the hub"); }
      setTimeout(() => { b.textContent = "🔑 Login with Bluetooth"; }, 1500);
    };
    hdr.insertBefore(b, hdr.firstChild);
  }
  addLoginButton();

  /* ---------- 5. camera on/off -> real gestures or simulator ---------- */
  function syncCamera() {
    updatePreview();
    if (camState === null) return;
    const on = camState === "on";
    if (!on) {
      const tracking = document.getElementById("st");
      tracking.textContent = "Camera unavailable";
      tracking.className = "pill w";
    }
    S.sim = !on;                                         // simulator only when there is no camera
    const md = document.getElementById("md2");
    if (md) md.textContent = on ? "Camera gestures" : "Camera off · simulator";
    document.querySelectorAll(".cam.live").forEach(fill);
  }
  setInterval(syncCamera, 700);                          // the page resets S.sim on its own socket events

  /* ---------- 1. live camera in every .cam panel ---------- */
  function fill(el) {
    const on = camState === "on";
    const note = (el.dataset.orig || "");
    if (on) {
      if (el.dataset.mode === "on") return;
      el.dataset.mode = "on";
      const tut = S.view === "tutorial";
      el.innerHTML = `<img alt="Live camera"${frameUrl ? ` src="${frameUrl}"` : ""}>` + (tut ? '<div class="zone"></div><div class="zlab">PRACTICE ZONE: keep your hand inside</div>' : "") +
        `<span class="tag">● Live camera</span><div class="cap">${tut ? "Keep your whole hand inside the dashed zone, about an arm's length from the screen. Processed locally, never stored." : "Hold items steady, inside the frame."}</div>`;
    } else {
      if (el.dataset.mode === "off") return;
      el.dataset.mode = "off";
      el.innerHTML = `<div class="nocam"><b>📷 Camera not available</b><br><small>Gesture control is OFF. Check the cable, other apps using the camera, or macOS camera permission for the app running Python. Retrying automatically.<br>Meanwhile use the mouse and keys (see the bar below).</small></div>`;
    }
  }
  function scanPanels() {
    updatePreview();
    app.querySelectorAll(".cam:not(.live)").forEach((el) => { el.classList.add("live"); el.dataset.orig = el.innerHTML; fill(el); });
  }

  /* ---------- 3. Ingredient Check statuses ---------- */
  function applyDetections() {
    if (S.view !== "ingredients") return;
    obs.disconnect();
    app.querySelectorAll(".li").forEach((row) => {
      const name = (row.children[0] && row.children[0].textContent || "").trim();
      const key = S.cur + ":" + name;
      const d = det?.[name];
      if (!d && !confirmed[key]) return;
      const st = confirmed[key] ? "detected" : d.status;
      const sig = st + ":" + Math.round((d?.conf || 0) * 100) + (confirmed[key] ? "c" : "");
      const old = row.children[1];
      if (old && old.dataset.sig === sig) return;
      let el;
      if (st === "detected") { el = document.createElement("span"); el.className = "ok"; el.textContent = confirmed[key] ? "Confirmed by you" : "Detected " + Math.round(d.conf * 100) + "%"; }
      else if (st === "absent") { el = document.createElement("span"); el.className = "no"; el.textContent = "Not detected in view"; }
      else { el = document.createElement("button"); el.className = "wn"; el.textContent = d.why ? "Confirm (manual)" : "Unsure? Confirm " + Math.round(d.conf * 100) + "%"; el.onclick = () => window.unsure(name); }
      el.dataset.sig = sig;
      old ? old.replaceWith(el) : row.appendChild(el);
    });
    obs.observe(app, { childList: true, subtree: true });
  }

  /* Wrap the page's own functions (global function declarations are writable) */
  const _unsure = window.unsure;
  window.unsure = function (x) {
    _unsure(x);
    const key = S.cur + ":" + x, mark = (v) => { if (v) confirmed[key] = true; else delete confirmed[key]; setTimeout(applyDetections, 50); };
    const b = document.querySelectorAll("#mb button");
    if (b[0]) b[0].addEventListener("click", () => mark(true));
    if (S.prompt) { const y = S.prompt.yes, n = S.prompt.no; S.prompt.yes = () => { mark(true); y(); }; S.prompt.no = () => { mark(false); n(); }; }
  };
  const _rescan = window.rescan;
  window.rescan = function () { send({ scan_reset: 1 }); det = null; return _rescan(); };

  /* Review counters from the real scan */
  const _review = V.review;
  V.review = function () {
    _review();
    const names = recipeIngredients(R[S.cur]); let a = 0, c = 0, n = 0;
    names.forEach((x) => { const d = det?.[x]; if (confirmed[S.cur + ":" + x]) c++; else if (d && d.status === "detected") a++; else n++; });
    const first = app.querySelector(".li span");
    if (first) first.innerHTML = `<b>${a}</b> available · <b>${c}</b> confirmed by you · <b>${n}</b> need attention (${esc(detBackend || "scan")})`;
  };

  /* ---------- 4. Bluetooth users get their own profile ---------- */
  const _who = window.whoIs;
  window.whoIs = function (u) {
    const n = _who(u);
    if (n === "Guest" && u && u.registered) {
      const raw = String(u.name || u.user_id || "").trim();
      if (raw) {
        const nm = raw[0].toUpperCase() + raw.slice(1);
        if (!USERS[nm]) USERS[nm] = { level: "New cook", first: true, saved: [], hist: [], pref: [], resume: null };
        BT_MAP[String(u.address || "").toUpperCase()] = nm;
        return nm;
      }
    }
    return n;
  };

  /* ---------- 2. screen context -> camera worker ---------- */
  setInterval(() => {
    const ing = S.view === "ingredients" ? (R[S.cur].cameraIngredients || R[S.cur].i) : [];
    const ctx = S.view + "|" + S.cur + "|" + ing.length;
    if (ctx !== lastCtx && ws && ws.readyState === 1) { lastCtx = ctx; det = null; send({ view: S.view, ingredients: ing }); }
    const risky = !!(S.hover && S.hover.hasAttribute("data-risky"));     // 1.2 s hold on Remove / Exit / Skip
    if (risky !== lastRisky && ws && ws.readyState === 1) { lastRisky = risky; send({ hover_risky: risky }); }
  }, 120);

  const obs = new MutationObserver(() => { scanPanels(); applyDetections(); loginHelp(); });
  obs.observe(app, { childList: true, subtree: true });
  scanPanels(); loginHelp();
})();
