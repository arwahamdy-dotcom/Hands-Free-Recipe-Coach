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
  .check-actions{display:flex;flex-wrap:wrap;align-items:center;justify-content:flex-end;gap:8px}
  .check-actions small{font-size:14px}
  .check-actions button,.why-btn,.xai-box button{cursor:pointer;font:inherit;font-weight:600;font-size:15px;color:#185533;background:#eff8ef;border:2px solid #90bba1;border-radius:12px;min-height:46px;padding:7px 13px}
  .check-actions button.hv,.why-btn.hv,.xai-box button.hv{outline:4px solid var(--or)}
  .xai-box{padding:15px;border:1px solid var(--ln);border-radius:16px;background:var(--sf);font-size:15px;line-height:1.5;margin:8px 0 16px}
  .xai-box img{display:block;width:100%;border-radius:8px}
  .xai-box figure{margin:0;width:min(100%,360px)}
  .xai-box figcaption{display:flex;justify-content:space-around;font-weight:bold}
  .xai-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:3px;max-width:270px;margin:10px 0;background:#fff9e9;border-radius:6px}
  .xai-grid strong{padding:6px;text-align:center;border-radius:5px;color:#2e2317}
  .auto-hint{position:fixed;left:50%;transform:translateX(-50%);z-index:20;background:#163e34;color:white;border-radius:24px;padding:9px 18px;font-size:15px;pointer-events:none}
  .ingredient-feed{display:flex;flex-wrap:wrap;gap:7px;align-items:center;margin:10px 0 16px;font-size:15px;text-align:left}
  .ingredient-feed b{font-size:14px;display:block;width:100%}
  .live-labels{display:flex;flex-wrap:wrap;gap:6px;width:100%}
  .ingredient-feed span{border:1px solid #8fc5a6;background:#ecf8ef;color:#164c30;border-radius:12px;padding:5px 9px}
  .ingredient-feed span.low{border-color:#e3bb72;background:#fff5df;color:#714811}
  #free-scan{max-width:700px;margin:auto}
  #free-scan .cam.live,.two .cam.live:has(+.ingredient-feed){aspect-ratio:16/9}
  #free-scan .cam.live img,.two .cam.live:has(+.ingredient-feed) img{object-fit:contain}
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
  .scroll-controls{position:fixed;right:6px;top:48%;transform:translateY(-50%);display:flex;flex-direction:column;gap:8px;padding:8px;background:var(--sf);border:2px solid var(--ln);border-radius:14px;z-index:6}
  .scroll-controls button{min-height:58px;width:48px;padding:2px;font-size:24px}
  @media(min-width:701px){.coach-layout{max-width:min(1320px,calc(100% - 80px))!important;margin-right:auto;padding-right:58px}}
  .scroll-controls[hidden]{display:none}
  .ingredient-feed .zoom-btn{padding:8px 12px;min-height:46px}
  .check-actions{min-width:0}
  .two:has(.check-actions) .li{flex-wrap:wrap;gap:6px}
  .two:has(.check-actions) .li>span{flex:1 0 78px}
  .check-actions button{white-space:nowrap}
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
    .scroll-controls{display:none}
    .two:has(.cam.live){grid-template-columns:1fr}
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
    preview.hidden = ["login", "profile", "tutorial", "ingredients", "checkRecipes"].includes(S.view);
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
  scrollControls.innerHTML = '<button type="button" class="btn o" aria-label="Scroll up" title="Scroll up">↑</button>' +
    '<button type="button" class="btn o" aria-label="Scroll down" title="Scroll down">↓</button>';
  document.body.append(scrollControls);
  const [scrollUp, scrollDown] = scrollControls.querySelectorAll("button");
  const footer = document.getElementById("foot");
  function updateScrollControls() {
    scrollControls.hidden = document.scrollingElement.scrollHeight <= innerHeight + 2;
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
  let tracks = [], trackBackend = "", handFocus = false, centerZoom = false;
  let explainId = 0, pendingWhy = null;
  function explainTrack(t) {
    const box = document.getElementById("explanation");
    if (!box) return;
    box.hidden = false;
    box.textContent = "Checking which parts affect the prediction…";
    const requestId = ++explainId;
    pendingWhy = {requestId, box, label:t.label};
    send({explainTrack:t.id,requestId});
    setTimeout(()=>{
      if (pendingWhy?.requestId === requestId) {
        box.textContent = "No response. Hold the ingredient in view and try again.";
        pendingWhy = null;
      }
    },10000);
  }
  function showReason(msg){
    if (!pendingWhy || pendingWhy.requestId !== msg.requestId) return;
    const {box,label} = pendingWhy, info = msg.explanation;
    pendingWhy = null;
    if (!box.isConnected) return;
    if (info.error || info.label!==label) {
      box.textContent = info.error || "The label changed. Try again.";
      return;
    }
    const delta = info.scores.map(v=>(info.base-v)*100);
    const peak = Math.max(...delta), pos = delta.indexOf(peak);
    const place = ["top left","top middle","top right","middle left","center","middle right","bottom left","bottom middle","bottom right"][pos];
    box.innerHTML = '<button style="float:right">Close</button><b>Why '+esc(info.label)+'? · #'+Number(info.id)+'</b>'+
      '<p>Last matching frame · '+(100*info.base).toFixed(1)+'% confidence</p>'+
      '<figure><img alt="Ingredient crop and EigenCAM feature map"><figcaption><span>Object</span><span>EigenCAM</span></figcaption></figure>'+
      '<p>Warm colors show stronger activity in this feature map. The map is not specific to one class.</p>'+
      '<b>Occlusion sensitivity</b><p>We covered each area in turn. Numbers show the drop in confidence in percentage points. A missing match counts as zero confidence.</p>'+
      '<div class="xai-grid">'+delta.map(v=>'<strong style="background:rgba(253,156,50,'+(.08+.78*Math.max(0,v)/Math.max(peak,.1))+')">'+v.toFixed(1)+'</strong>').join("")+'</div>'+
      (peak>.05 ? 'Largest drop at the '+place+' ('+peak.toFixed(1)+' points).' : 'No clear drop in this frame.')+
      ' This explains the detector score, not the final vote or whether the ingredient is correct.';
    box.querySelector("img").src="data:image/jpeg;base64,"+info.image;
    box.querySelector("button").onclick=()=>{box.hidden=true;box.replaceChildren();};
  }
  function renderTracks() {
    const panel = document.getElementById("ingredient-feed");
    if (!panel) return;
    const title = !camState || camState !== "on" ? "Waiting for camera" :
      S.paused ? "Tracking paused" : !trackBackend ? "Starting ingredient tracking…" :
      trackBackend + (handFocus ? (centerZoom ? " · Center zoom" : " · Hand zoom") : "") + " · " + tracks.length + " in view";
    const html = "<b>" + esc(title) + "</b>" +
      (camState === "on" && !S.paused ? tracks.map(t =>
        '<span class="' + (t.conf < .60 ? 'low' : '') + '">' + esc(t.label) +
        ' #' + Number(t.id) + ' · ' + (t.raw === t.label ? Math.round(100*t.conf)+'%' : 'voted') + '</span>').join("") : "");
    let summary = panel.querySelector(".live-labels");
    if (!summary) {
      summary=document.createElement("div");summary.className="live-labels"; panel.append(summary);
      const zoom=document.createElement("button"); zoom.className="btn o zoom-btn";
      function syncZoom(){
        zoom.textContent=centerZoom?"Use auto hand zoom":"Zoom center";
        zoom.setAttribute("aria-pressed",String(centerZoom));
      }
      zoom.onclick=()=>{centerZoom=!centerZoom;syncZoom();send({centerZoom});};
      syncZoom(); panel.append(zoom);
      const box=document.createElement("div");box.id="explanation";box.hidden=true;box.className="xai-box";panel.after(box);
    }
    if (panel.dataset.last !== html) { panel.dataset.last = html; summary.innerHTML = html; }
    const items = camState==="on" && !S.paused ? tracks : [];
    const choices = JSON.stringify(items.map(t=>[t.id,t.label]));
    if(panel.dataset.choices!==choices){
      panel.dataset.choices=choices;
      panel.querySelectorAll(".why-btn").forEach(b=>b.remove());
      for(const t of items){
        const btn=document.createElement("button");btn.className="why-btn";
        btn.textContent="Explain "+t.label+" #"+t.id;
        btn.onclick=()=>explainTrack(t);panel.append(btn);
      }
    }
  }
  const checks = new Map();
  function keyOf(name) {return JSON.stringify([S.user,S.cur,name]);}
  const baseLoad=window.loadUser;
  window.loadUser=function(...args){checks.clear();det=null;return baseLoad(...args);};                       // "recipe:ingredient" -> true (user said yes)

  /* ---------- socket to the hub (second connection, extra messages only) ---------- */
  function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
  function connect() {
    try {
      ws = new WebSocket("ws://" + (location.hostname || "localhost") + ":18768");
      ws.onmessage = (e) => {
        let m; try { m = JSON.parse(e.data); } catch (x) { return; }
        if (m.explanation) showReason(m);
        if (m.camera) { camState = m.camera; syncCamera(); }
        if (m.pointer) onPointer(m.pointer);
        if (m.detections && m.scanView === S.view) {
          handFocus = !!m.handFocus; tracks = m.tracks || []; trackBackend = m.backend || "";
          if (S.view === "ingredients") {
            det = m.detections; detBackend = trackBackend;
            for (const [name,d] of Object.entries(det)) {
              if (d.status==="detected" && !checks.has(keyOf(name))) checks.set(keyOf(name),{kind:"camera",conf:d.conf});
            }
            applyDetections();
          }
          renderTracks();
        }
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
  const hint=document.createElement("div");
  hint.hidden=true;hint.className="auto-hint";document.body.append(hint);
  let scrollDir=0,since=0,lastSeen=0;
  function stopDwell(){scrollDir=0;hint.hidden=true;}
  function dwell(p){
    const now=performance.now();
    const d=p.y<=.21?-1:p.y>=.79?1:0;
    if(!d || p.ended || S.paused || S.prompt || document.hidden || S.view==="tutorial" || p.hold>0 ||
      document.getElementById("md")?.classList.contains("show") ||
      (d<0?scrollUp:scrollDown).disabled) return stopDwell();
    if (d!==scrollDir || now-lastSeen>280){
      scrollDir=d; since=now;hint.hidden=false;
      hint.style.top=d<0?"12%":"80%";hint.textContent=d<0?"↑ Hold to scroll up":"↓ Hold to scroll down";
    }
    lastSeen=now;
    if (now-since>550){
      window.scrollBy({top:d*Math.min(38,innerHeight*.035),behavior:"instant"});
      hint.textContent="Move to the middle to stop";
    }
  }
  setInterval(()=>{if(performance.now()-lastSeen>280)stopDwell();},100);
  function onPointer(p) {
    // Scrolling handled in the hands-free layer.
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
    if (camState === "off") { tracks = []; trackBackend = ""; }
    renderTracks();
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
    if (["ingredients","cook","checkRecipes"].includes(S.view) && !document.getElementById("ingredient-feed")) {
      if (lastCtx.split("|")[0] !== S.view) { tracks=[];trackBackend="";handFocus=false; }
      const feed = document.createElement("div");
      feed.className = "ingredient-feed"; feed.id = "ingredient-feed";
      if (S.view === "checkRecipes") {
        const section = document.createElement("section");
        section.id = "free-scan";
        section.innerHTML = '<div class="cam"></div>';
        section.append(feed);
        app.querySelector(".grid")?.before(section);
      } else if (S.view === "ingredients") {
        const cam = app.querySelector(".cam");
        if (cam) {
          const wrap = document.createElement("div");
          cam.before(wrap); wrap.append(cam,feed);
        }
      } else app.querySelector(".cook h1")?.before(feed);
      renderTracks();
    }
    updatePreview();
    app.querySelectorAll(".cam:not(.live)").forEach((el) => { el.classList.add("live"); el.dataset.orig = el.innerHTML; fill(el); });
  }

  /* ---------- 3. Ingredient Check statuses ---------- */
  function applyDetections() {
    if(S.view!=="ingredients") return;
    obs.disconnect();
    app.querySelectorAll(".li").forEach(row=>{
      const name=row.children[0]?.textContent.trim(), key=keyOf(name), saved=checks.get(key), d=det?.[name];
      let action=row.children[1];
      if(!action?.classList.contains("check-actions")){
        const node=document.createElement("div");node.className="check-actions";
        node.innerHTML="<small></small><button type=button></button>";
        if(action) action.replaceWith(node);else row.append(node);
        action=node;
        action.lastChild.onclick=()=>{
          const value=checks.get(key);
          checks.set(key,value && value.kind!=="off" ? {kind:"off"} : {kind:"manual"});
          applyDetections();
        };
      }
      const checked=!!saved && saved.kind!=="off";
      const badge=action.firstChild, btn=action.lastChild;
      badge.className=checked?"ok":"";
      badge.textContent=saved?.kind==="manual"?"✓ Confirmed by you":
        saved?.kind==="camera"?"✓ Detected "+Math.round(saved.conf*100)+"%":
        saved?.kind==="off"?"Unchecked":d?.why?"Manual only":
        d?.status==="unsure"?"Low confidence":d?"Not seen yet":"Waiting for scan";
      btn.textContent=checked?"Undo":"Check manually";
      btn.setAttribute("aria-label",btn.textContent+" "+name);
      btn.setAttribute("aria-pressed",String(checked));
    });
    obs.observe(app,{childList:true,subtree:true});
  }
  const rescanBase=window.rescan;
  window.rescan=function(){
    for(const n of recipeIngredients(R[S.cur])) if(checks.get(keyOf(n))?.kind==="off")checks.delete(keyOf(n));
    send({scan_reset:1});det=null;tracks=[];return rescanBase();
  };
  const originalReview=V.review;
  V.review=function(){
    originalReview();
    let camera=0,manual=0,waiting=0;
    for(const n of recipeIngredients(R[S.cur])){
      const kind=checks.get(keyOf(n))?.kind;
      if(kind==="manual") manual++;else if(kind==="camera")camera++;else waiting++;
    }
    const first=app.querySelector(".li span");
    if(first)first.innerHTML="<b>"+camera+"</b> available · <b>"+manual+"</b> confirmed by you · <b>"+waiting+"</b> need attention";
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
    if (S.view==="finish" || S.view==="login" || S.view==="profile") { checks.clear(); centerZoom=false; }
    const ing = S.view === "ingredients" ? recipeIngredients(R[S.cur]) : [];
    const ctx = S.view + "|" + S.cur + "|" + JSON.stringify(ing);
    if (ctx !== lastCtx && ws && ws.readyState === 1) { lastCtx = ctx; tracks = []; trackBackend = ""; renderTracks(); if(S.view !== "review") det = null; send({ view: S.view, ingredients: ing, centerZoom }); }
    const risky = !!(S.hover && S.hover.hasAttribute("data-risky"));     // 1.2 s hold on Remove / Exit / Skip
    if (risky !== lastRisky && ws && ws.readyState === 1) { lastRisky = risky; send({ hover_risky: risky }); }
  }, 120);

  const obs = new MutationObserver(() => { scanPanels(); applyDetections(); loginHelp(); });
  obs.observe(app, { childList: true, subtree: true });
  scanPanels(); loginHelp();
})();
;(() => {
 const native = window.dispatch, hud=document.createElement("div");
 hud.style.cssText="position:fixed;top:6px;left:50%;transform:translateX(-50%);z-index:99999;pointer-events:none;background:#133e34;color:white;padding:7px 14px;border-radius:18px;font:600 15px system-ui;white-space:nowrap";
 document.body.append(hud);
 const style=document.createElement('style');
 style.textContent='button.hv{outline:5px solid #ff851b!important;outline-offset:2px}#ghelp{display:none!important}';
 document.head.append(style);
 let target=null,start=0,last=0,lock=null,dir=0,scrollSince=0,clicked=0,anchor=null;
 hud.id='gesture-feedback';
 hud.setAttribute('role','status');
 hud.style.maxWidth='min(94vw,620px)';
 hud.style.whiteSpace='normal';
 hud.style.textAlign='center';
 let noticeUntil=0, shownView='', lastReject=-5000;
 function help(){
   if(S.paused)return 'Paused · Open palm for 1 second to resume';
   if(S.prompt&&!S.prompt.practice)return S.view==='finish'?'👍 Like · 👎 Dislike':'👍 Yes · 👎 No';
   if(document.querySelector('#md.show'))return 'Point at a button and pinch to select';
   switch(S.view){
     case 'tutorial':return 'Practice · Point with one finger, draw one loop, then stop';
     case 'ingredients':return 'Circle to rescan · Point and hold to check or undo';
     case 'browse':return 'Swipe left or right to change category';
     case 'details':return 'Swipe left or right to change recipe';
     case 'cook':return 'Swipe ← previous · → next · Circle to repeat'+(musicThumbsAvailable()?' · 👍 Play · 👎 Pause':'');
     default:return '☝ Point and hold still · or pinch to select';
   }
 }
 function hint(){
   if(S.paused||shownView!==S.view)noticeUntil=0;
   shownView=S.view;
   if(performance.now()>=noticeUntil && hud.textContent!==help())hud.textContent=help();
 }
 function notice(message){
   shownView=S.view;
   noticeUntil=performance.now()+1850;
   hud.textContent=message;
 }
 function rejection(reason){
   const hints=[
    ['left the pointer','Keep only your index finger extended until you stop'],
    ['too slow','Draw one loop a little faster, then stop'],
    ['too fast','Slow down and pause after one loop'],
    ['too big','Make a smaller loop inside the camera view'],
    ['too small','Try a wider loop'],
    ['more than one','Draw just one loop, then stop'],
    ['not round','Try a rounder loop'],
    ['wobbly','Trace one smooth loop without reversing direction']
   ];
   return hints.find(([part])=>reason.includes(part))?.[1]||'Return to the starting point and pause briefly';
 }
 hint();
 setInterval(()=>{if(!last||S.paused)hint()},350);
 const clear=()=>{target=null;dir=0;anchor=null;S.hover?.classList.remove('hv');S.hover=null;ring(0);hint()};
 const active=b=>b?.isConnected&&!b.disabled&&b.getClientRects().length;
 function safe(b){
   return !S.prompt&&!b.matches('[data-risky]')&&!b.closest('#md')&&(
    b.matches('#btGuest,.check-actions button,.why-btn,.scroll-controls button')||
    /^(go\('(dashboard|checkRecipes|details|browse|ingredients|cook|tutorial|mine|history)'|stp\(|repeat\()/.test(b.getAttribute('onclick')||'')||
    /^(skip tutorial|continue|back|check ingredients|start ingredient check|start cooking|next →|explain|zoom center|use auto hand zoom)$/i.test(b.innerText.trim()));
 }
 function choose(b,now){
   if(!active(b)||S.paused||document.hidden||lock||now-clicked<650)return;
   lock=anchor||[0,0];clicked=now;S.hover=b;
   try{native({gesture:"select"})}finally{clear();hud.textContent="✓ Selected · move to your next choice"}
 }
 window.dispatch=function(m){
   const now=performance.now(),p=m.pointer;
   if(m.circleHint){
     if(!document.hidden&&!S.paused&&S.view===m.hintView&&allowed('circle')&&
        !document.querySelector('#md.show')&&now-lastReject>2300&&!target){
       lastReject=now;
       notice('Circle · '+rejection(String(m.circleHint)));
     }
     return;
   }
   if(m.gesture==="select"){
     if(!lock && now-last<450 && active(target))choose(target,now);
     return;
   }
   if(!p){
     const accepted=m.gesture&&allowed(m.gesture)&&!S.paused;
     const previous=S.view;
     const result=native(m);
     if(m.status?.startsWith("hand_lost")||S.paused||m.status==="gestures_resumed"||m.gesture)clear();
     if(accepted&&m.gesture==='circle'){
       notice(previous==='cook'?'Circle ✓ Repeating step':previous==='ingredients'?'Circle ✓ Scanning again':'Circle ✓ Recognized');
     }else if(accepted&&/^(swipe_|thumbs_)/.test(m.gesture)){
       notice('✓ '+m.gesture.replace('_',' ')+' · '+help());
     }
     return result;
   }
   if(p.ended||S.paused||document.hidden){clear();last=0;return}
   const x=Math.max(2,Math.min(innerWidth-2,p.x*innerWidth)),y=Math.max(2,Math.min(innerHeight-2,p.y*innerHeight));
   if(now-last>450){clear();lock=null}
   last=now;
   native({pointer:{...p,x:x/innerWidth,y:y/innerHeight}});
   if(lock){
     if(!p.hold&&now-clicked>650&&Math.hypot(x-lock[0],y-lock[1])>45)lock=null;
     else {clear();hud.textContent="✓ Move your finger to re-arm";return}
   }
   let b=S.hover;
   if(p.hold&&active(target))b=target;
   if(!b&&!S.prompt)for(const [dx,dy] of [[0,12],[0,-12],[12,0],[-12,0]]){
     const near=document.elementFromPoint(x+dx,y+dy)?.closest("button");
     if(near&&safe(near)){b=near;break}
   }
   if(!active(b))b=null;
   if(b!==S.hover){S.hover?.classList.remove('hv');S.hover=b;b?.classList.add('hv')}
   if(b!==target||!anchor||(!p.hold&&Math.hypot(x-anchor[0],y-anchor[1])>55)){
     start=now;target=b;anchor=[x,y];
   }
   if(b){
     dir=0;
     if(now<noticeUntil&&!p.hold){start=now;return}
     if(p.hold||!safe(b)){
       start=now;hud.textContent="Pinch and hold · "+(b.hasAttribute('data-risky')?"1.2":"0.6")+" s";return;
     }
     const progress=Math.min(1,(now-start)/1150);
     ring(progress);hud.textContent="Hold still · "+Math.round(progress*100)+"%";
     if(progress>=1)choose(b,now);
     return;
   }
   const d=p.hold||S.prompt||document.querySelector('#md.show')?0:p.y<.18?-1:p.y>.82?1:0;
   if(d!==dir){dir=d;scrollSince=now}
   if(!d)return hint();
   hud.textContent=d>0?"↓ Hold to scroll down":"↑ Hold to scroll up";
   if(now-scrollSince>550)window.scrollBy({top:d*25,behavior:'instant'});
 };
 setInterval(()=>{if(last&&performance.now()-last>450){last=0;clear()}},150);
 document.addEventListener("visibilitychange",clear);
})();
