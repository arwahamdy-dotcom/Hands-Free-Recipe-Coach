/* Existing Hands-Free Recipe Coach integration + calibrated gaze features.
   Gaze comes from the Python camera worker (same webcam as the hand gestures) through the hub.
   Calibration and attention stay in browser storage; exported heatmaps are saved locally by the hub. */
(function () {
  "use strict";
  const css = document.createElement("style");
  css.textContent = `
  main:has(.two .cam.live){max-width:1320px}
  .two:has(.cam.live){grid-template-columns:1.8fr 1fr}
  .cam.live{padding:0;position:relative;overflow:hidden;display:block;min-height:0;aspect-ratio:4/3;background:#0b120e}
  .cam.live img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
  .cam.live .zone{position:absolute;left:4%;top:8%;width:92%;height:78%;border:3px dashed #fff;border-radius:16px;pointer-events:none;box-shadow:0 0 0 2px #0008,inset 0 0 0 2px #0006}
  .cam.live .zlab{position:absolute;left:50%;top:8%;transform:translate(-50%,-50%);background:#fff;color:#111;padding:2px 14px;border-radius:12px;font-size:13px;font-weight:700;pointer-events:none}
  #loginBtn{margin-right:8px;cursor:pointer;border:2px solid var(--or);background:transparent;color:var(--or);border-radius:20px;padding:5px 14px;font:600 13px inherit;font-family:inherit}
  #loginBtn:hover{background:var(--or);color:#fff}
  .cam.live .cap{position:absolute;left:10px;bottom:10px;right:10px;background:#000b;color:#fff;padding:5px 12px;border-radius:12px;font-size:13px;text-align:left}
  .cam.live .tag{position:absolute;left:10px;top:10px;background:#1f6f35;color:#fff;padding:3px 10px;border-radius:12px;font-size:12px;font-weight:600}
  .cam.live .tag.off{background:#a52f23}.cam .nocam{padding:20px;color:#cfe8c9}
  .scroll-controls{position:fixed;right:16px;bottom:calc(16px + var(--visible-footer,0px));display:flex;gap:8px;padding:8px;background:var(--sf);border:2px solid var(--ln);border-radius:14px;z-index:6}
  .scroll-controls button{min-height:44px;padding:6px 10px;font-size:14px}.scroll-controls button:disabled{opacity:.65}
  .coach-layout{flex:1;width:100%;max-width:1320px;margin:auto;display:flex;align-items:flex-start}
  .coach-layout>main{min-width:0;order:-1}.preview{width:216px;flex:none;margin:24px 20px 0 0;padding:12px;position:sticky;top:12px}
  .preview[hidden],.preview-frame[hidden]{display:none}.preview-toggle{width:100%;padding:6px 8px}.preview-frame{margin-top:8px}
  .preview-frame img[hidden]{display:none}.preview-frame img{width:100%;aspect-ratio:4/3;object-fit:contain;background:var(--dk);border-radius:8px;display:block}.preview-frame small{margin-top:6px}
  @media(max-width:700px){.coach-layout{flex-direction:column}.coach-layout>main{order:0}.preview{position:static;width:min(184px,calc(100% - 40px));margin:12px 20px 0 auto}.preview:not([hidden])+main{padding-top:12px}.two:has(.cam.live){grid-template-columns:1fr}}
  #gaze-tools{position:fixed;left:14px;bottom:14px;z-index:30;display:flex;gap:7px;flex-wrap:wrap;max-width:min(520px,calc(100vw - 28px));padding:8px;background:#102019ed;border:1px solid #8ba995;border-radius:12px;box-shadow:0 3px 14px #0003}
  #gaze-tools button{border:1px solid #b9d0bf;border-radius:8px;padding:7px 10px;background:#f5fff6;color:#183321;font:600 12px inherit;cursor:pointer}
  #gaze-status{color:#fff;font:12px/1.4 inherit;align-self:center;padding:0 4px}
  #gaze-save-status{flex-basis:100%;color:#e5efe7;font:12px/1.35 inherit}
  #gaze-heatmap{position:fixed;inset:0;width:100vw;height:100vh;z-index:20;pointer-events:none;display:none}
  #gaze-calibration{position:fixed;inset:0;z-index:1000;background:#07110df2;color:white;display:none;align-items:center;justify-content:center;font:16px inherit}
  #gaze-calibration .instructions{position:absolute;top:7%;left:10%;right:10%;text-align:center;font-size:clamp(16px,2vw,22px)}
  #gaze-calibration .target{position:absolute;width:28px;height:28px;border:5px solid white;border-radius:50%;background:#f59e0b;box-shadow:0 0 0 8px #f59e0b55;transform:translate(-50%,-50%)}
  #gaze-calibration .target:after{content:"";position:absolute;inset:6px;border-radius:50%;background:white}
  `;
  document.head.appendChild(css);

  const app = document.getElementById("app");
  const layout = document.createElement("div"); layout.className = "coach-layout";
  const preview = document.createElement("aside"); preview.className = "card preview";
  preview.setAttribute("aria-label", "Camera preview"); preview.hidden = true;
  preview.innerHTML = '<button type="button" class="btn o preview-toggle" aria-controls="coach-camera-frame" aria-expanded="true">Hide camera</button>' +
    '<div class="preview-frame" id="coach-camera-frame"><img alt="Live view of you and your hand"><small role="status">Waiting for camera…</small></div>';
  const previewToggle = preview.querySelector("button"), previewFrame = preview.querySelector(".preview-frame");
  const previewImage = preview.querySelector("img"), previewStatus = preview.querySelector("small");
  previewImage.hidden = true; app.before(layout); layout.append(preview, app);
  previewToggle.onclick = () => { previewFrame.hidden = !previewFrame.hidden; previewToggle.textContent = previewFrame.hidden ? "Show camera" : "Hide camera"; previewToggle.setAttribute("aria-expanded", String(!previewFrame.hidden)); if (!previewFrame.hidden && frameUrl) previewImage.src = frameUrl; };

  let camState = null, det = null, detBackend = "", ws = null, lastCtx = "", lastRisky = null;
  const confirmed = {};
  let frameUrl = "", pulling = false;
  const scrollControls = document.createElement("div"); scrollControls.className = "scroll-controls";
  scrollControls.setAttribute("role", "group"); scrollControls.setAttribute("aria-label", "Page scrolling");
  scrollControls.innerHTML = '<button type="button" class="btn o" aria-label="Scroll up" title="Scroll up">↑ Scroll up</button><button type="button" class="btn o" aria-label="Scroll down" title="Scroll down">↓ Scroll down</button>';
  document.body.append(scrollControls);
  const [scrollUp, scrollDown] = scrollControls.querySelectorAll("button"), footer = document.getElementById("foot");
  function updateScrollControls() {
    const visibleFooter = Math.max(0, innerHeight - Math.max(0, footer.getBoundingClientRect().top));
    scrollControls.style.setProperty("--visible-footer", visibleFooter + "px");
    const player = document.querySelector("#music-player iframe")?.getBoundingClientRect(), controls = scrollControls.getBoundingClientRect();
    const coversPlayer = player && controls.left < player.right && controls.right > player.left && controls.top < player.bottom && controls.bottom > player.top;
    scrollControls.style.visibility = coversPlayer ? "hidden" : "";
    const page = document.scrollingElement; scrollUp.disabled = page.scrollTop < 2;
    scrollDown.disabled = page.scrollHeight - page.clientHeight - page.scrollTop < 2;
  }
  function scrollPage(direction) { const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches; window.scrollBy({top: direction * innerHeight * .65, behavior: reduced ? "instant" : "smooth"}); }
  scrollUp.onclick = () => scrollPage(-1); scrollDown.onclick = () => scrollPage(1);
  addEventListener("scroll", updateScrollControls, {passive:true});
  const scrollObserver = new ResizeObserver(updateScrollControls); scrollObserver.observe(document.body); if (footer) scrollObserver.observe(footer);
  addEventListener("resize", updateScrollControls); updateScrollControls();

  function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
  function connect() {
    try {
      ws = new WebSocket("ws://" + (location.hostname || "localhost") + ":8765");
      ws.onmessage = (e) => { let m; try { m = JSON.parse(e.data); } catch (_) { return; }
        if (m.camera) { camState = m.camera; syncCamera(); }
        if (m.pointer) onPointer(m.pointer);
        if (m.detections) { det = m.detections; detBackend = m.backend || ""; applyDetections(); }
        if (m.gaze) onGaze(m.gaze);
      };
      ws.onclose = () => { camState = "off"; syncCamera(); setTimeout(connect, 3000); };
      ws.onopen = () => { lastCtx = ""; lastRisky = null; };
    } catch (_) { setTimeout(connect, 3000); }
  }
  connect();

  function updatePreview() {
    preview.hidden = ["login", "profile", "tutorial", "ingredients"].includes(S.view);
    previewImage.hidden = camState !== "on" || !frameUrl;
    const status = camState === null ? "Waiting for camera…" : camState === "off" ? "Camera unavailable" : !frameUrl ? "Waiting for camera…" : S.paused ? "Gestures paused" : S.hand === "ok" ? "Hand tracked" : "Hand lost";
    if (previewStatus.textContent !== status) previewStatus.textContent = status;
  }
  async function pull() {
    if (pulling || camState !== "on") return;
    if ((preview.hidden || previewFrame.hidden) && !app.querySelector(".cam.live img")) return;
    pulling = true; const ac = new AbortController(), to = setTimeout(() => ac.abort(), 1500);
    try {
      const r = await fetch("/frame.jpg?t=" + Date.now(), {cache:"no-store", signal:ac.signal});
      if (r.status === 200) { const u = URL.createObjectURL(await r.blob()), old = frameUrl; frameUrl = u;
        app.querySelectorAll(".cam.live img").forEach(im => im.src = u);
        if (!preview.hidden && !previewFrame.hidden) previewImage.src = u;
        updatePreview(); if (old) setTimeout(() => URL.revokeObjectURL(old), 400);
      }
    } catch (_) { /* retry next tick */ }
    clearTimeout(to); pulling = false;
  }
  setInterval(pull, 70);

  function forceResume() { if (!S.paused) return; send({force_resume:1}); if (typeof setPause === "function") setPause(false); }
  const bp = document.getElementById("bp");
  if (bp) { bp.style.cursor = "pointer"; bp.textContent = "✋ Gestures paused. Hold an open palm for 1 s to resume (or click here / press R). Timers keep running."; bp.addEventListener("click", forceResume); }
  addEventListener("keydown", e => { if (!editingText(e) && (e.key === "r" || e.key === "R") && S.paused) forceResume(); });

  function loginHelp() {
    const box = app.querySelector(".login"); if (!box || S.pend || box.querySelector("#btHelp")) return;
    const d = document.createElement("div"); d.id = "btHelp"; d.style.cssText = "margin-top:18px;display:flex;gap:10px;justify-content:center;flex-wrap:wrap";
    d.innerHTML = '<button class="btn" id="btSignup">Not registered? Create account</button><button class="btn o" id="btGuest">Continue as guest</button><div id="btNote" style="width:100%;font-size:13px;opacity:.75"></div>';
    box.appendChild(d);
    d.querySelector("#btSignup").onclick = async () => { const n = d.querySelector("#btNote"); try { const r = await (await fetch("/signup")).json(); n.textContent = r.started ? "Sign-up window opened. Pick your phone there; you are logged in a few seconds after you finish." : "Could not open the sign-up window."; } catch (_) { n.textContent = "Could not reach the hub."; } };
    d.querySelector("#btGuest").onclick = () => { if (typeof loadUser === "function") loadUser("Guest"); };
  }
  let ptrMoves = 0, lastPtr = null;
  function onPointer(p) { if (S.view !== "tutorial" || S.done.point || S.paused) return; if (lastPtr && Math.hypot(p.x-lastPtr.x,p.y-lastPtr.y)>.012) ptrMoves++; lastPtr=p; if(ptrMoves>=12){S.done.point=1;ptrMoves=0;if(typeof hit==="function")hit("point");V.tutorial();} }
  function addLoginButton() {
    if (document.getElementById("loginBtn")) return;
    const hdr = document.querySelector("header > span:last-child") || document.querySelector("header"); if (!hdr) return;
    const b = document.createElement("button"); b.id="loginBtn"; b.type="button"; b.textContent="🔑 Login with Bluetooth";
    b.onclick=async()=>{b.textContent="Opening…";try{const r=await(await fetch("/signup")).json();toast(r.started?"Bluetooth login window opened. Choose your phone there.":"Could not open the login window");}catch(_){toast("Could not reach the hub");}setTimeout(()=>b.textContent="🔑 Login with Bluetooth",1500);};
    hdr.insertBefore(b,hdr.firstChild);
  }
  addLoginButton();
  function syncCamera() {
    updatePreview(); if (camState === null) return; const on = camState === "on";
    if (!on) { const tracking=document.getElementById("st"); if(tracking){tracking.textContent="Camera unavailable";tracking.className="pill w";} }
    S.sim=!on; const md=document.getElementById("md2"); if(md)md.textContent=on?"Camera gestures":"Camera off · simulator";
    document.querySelectorAll(".cam.live").forEach(fill);
  }
  setInterval(syncCamera,700);
  function fill(el) {
    const on=camState==="on"; if(on){if(el.dataset.mode==="on")return;el.dataset.mode="on";const tut=S.view==="tutorial";
      el.innerHTML=`<img alt="Live camera"${frameUrl?` src="${frameUrl}"`:""}>`+(tut?'<div class="zone"></div><div class="zlab">PRACTICE ZONE: keep your hand inside</div>':"")+`<span class="tag">● Live camera</span><div class="cap">${tut?"Keep your whole hand inside the dashed zone, about an arm's length from the screen. Processed locally, never stored.":"Hold items steady, inside the frame."}</div>`;
    }else{if(el.dataset.mode==="off")return;el.dataset.mode="off";el.innerHTML='<div class="nocam"><b>📷 Camera not available</b><br><small>Gesture control is OFF. Check the cable, other apps using the camera, or camera permission for Python. Retrying automatically.<br>Meanwhile use the mouse and keys.</small></div>';}
  }
  function scanPanels(){updatePreview();app.querySelectorAll(".cam:not(.live)").forEach(el=>{el.classList.add("live");el.dataset.orig=el.innerHTML;fill(el);});}
  function applyDetections() {
    if(S.view!=="ingredients")return;obs.disconnect();
    app.querySelectorAll(".li").forEach(row=>{const name=(row.children[0]&&row.children[0].textContent||"").trim(),key=S.cur+":"+name,d=det?.[name];if(!d&&!confirmed[key])return;
      const st=confirmed[key]?"detected":d.status,sig=st+":"+Math.round((d?.conf||0)*100)+(confirmed[key]?"c":""),old=row.children[1];if(old&&old.dataset.sig===sig)return;let el;
      if(st==="detected"){el=document.createElement("span");el.className="ok";el.textContent=confirmed[key]?"Confirmed by you":"Detected "+Math.round(d.conf*100)+"%";}
      else if(st==="absent"){el=document.createElement("span");el.className="no";el.textContent="Not detected in view";}
      else{el=document.createElement("button");el.className="wn";el.textContent=d.why?"Confirm (manual)":"Unsure? Confirm "+Math.round(d.conf*100)+"%";el.onclick=()=>window.unsure(name);}
      el.dataset.sig=sig;old?old.replaceWith(el):row.appendChild(el);
    });obs.observe(app,{childList:true,subtree:true});
  }
  const _unsure=window.unsure;
  window.unsure=function(x){_unsure(x);const key=S.cur+":"+x,mark=v=>{if(v)confirmed[key]=true;else delete confirmed[key];setTimeout(applyDetections,50);};const b=document.querySelectorAll("#mb button");if(b[0])b[0].addEventListener("click",()=>mark(true));if(S.prompt){const y=S.prompt.yes,n=S.prompt.no;S.prompt.yes=()=>{mark(true);y();};S.prompt.no=()=>{mark(false);n();};}};
  const _rescan=window.rescan;window.rescan=function(){send({scan_reset:1});det=null;return _rescan();};
  const _review=V.review;V.review=function(){_review();const names=recipeIngredients(R[S.cur]);let a=0,c=0,n=0;names.forEach(x=>{const d=det?.[x];if(confirmed[S.cur+":"+x])c++;else if(d&&d.status==="detected")a++;else n++;});const first=app.querySelector(".li span");if(first)first.innerHTML=`<b>${a}</b> available · <b>${c}</b> confirmed by you · <b>${n}</b> need attention (${esc(detBackend||"scan")})`;};
  const _who=window.whoIs;window.whoIs=function(u){const n=_who(u);if(n==="Guest"&&u&&u.registered){const raw=String(u.name||u.user_id||"").trim();if(raw){const nm=raw[0].toUpperCase()+raw.slice(1);if(!USERS[nm])USERS[nm]={level:"New cook",first:true,saved:[],hist:[],pref:[],resume:null};BT_MAP[String(u.address||"").toUpperCase()]=nm;return nm;}}return n;};

  /* Existing screen context and risky-target reporting. */
  setInterval(()=>{const ing=S.view==="ingredients"?(R[S.cur].cameraIngredients||R[S.cur].i):[];const ctx=S.view+"|"+S.cur+"|"+ing.length;if(ctx!==lastCtx&&ws&&ws.readyState===1){lastCtx=ctx;det=null;send({view:S.view,ingredients:ing});}const risky=!!(S.hover&&S.hover.hasAttribute("data-risky"));if(risky!==lastRisky&&ws&&ws.readyState===1){lastRisky=risky;send({hover_risky:risky});}},120);

  /* ---------------- calibrated gaze, local heatmaps, cautious adaptation ---------------- */
  // v2: calibration made with the Python iris-ratio gaze (old v1 calibrations are ignored)
  const STORE_KEY="hfrc_gaze_v2", HEAT_KEY="hfrc_heatmaps_v1", ATT_KEY="hfrc_attention_v1";
  let calibration=null, lastGaze=null, lastGazeAt=0, smoothScreen=null, lastHeatAt=0, heatVisible=false, adaptive=false;
  try{calibration=JSON.parse(localStorage.getItem(STORE_KEY)||"null");}catch(_){calibration=null;}
  let heatmaps={};try{heatmaps=JSON.parse(localStorage.getItem(HEAT_KEY)||"{}");}catch(_){heatmaps={};}
  let attention={};try{attention=JSON.parse(localStorage.getItem(ATT_KEY)||"{}");}catch(_){attention={};}
  const ADAPT_KEY="hfrc_adaptive_cards_v1";
  try{adaptive=localStorage.getItem(ADAPT_KEY)==="true";}catch(_){adaptive=false;}
  const sessionPts=Object.create(null), snapshots=Object.create(null), savingHeatmaps=new Set();
  let snap=null,snapInProgress=false,snapQueued=false,lastSessionKey="";
  const gazeTools=document.createElement("div");gazeTools.id="gaze-tools";
  gazeTools.innerHTML='<button type="button" id="gaze-calibrate">Calibrate gaze</button><button type="button" id="gaze-heat-toggle">Show heatmap</button><button type="button" id="gaze-adapt-toggle" aria-pressed="'+String(adaptive)+'">Adaptive cards: '+(adaptive?"on":"off")+'</button><button type="button" id="gaze-save-heatmaps">Save heatmaps</button><span id="gaze-status" role="status">Gaze: waiting for camera</span><span id="gaze-save-status" role="status" aria-live="polite">Heatmaps are saved only on this device.</span>';
  document.body.append(gazeTools);
  const gazeStatus=gazeTools.querySelector("#gaze-status"),heatSaveStatus=gazeTools.querySelector("#gaze-save-status"),heatCanvas=document.createElement("canvas");heatCanvas.id="gaze-heatmap";document.body.append(heatCanvas);
  const heatCtx=heatCanvas.getContext("2d");
  const cal=document.createElement("div");cal.id="gaze-calibration";cal.innerHTML='<div class="instructions">Look directly at the target and keep your head still.<br><small>Calibration uses five points. You can cancel at any time.</small></div><div class="target"></div><button type="button" id="gaze-cal-cancel" style="position:absolute;top:18px;right:18px;padding:10px 16px">Cancel</button>';document.body.append(cal);
  const calTarget=cal.querySelector(".target"),calCancel=cal.querySelector("#gaze-cal-cancel");
  const targets=[[.12,.14],[.88,.14],[.5,.5],[.12,.86],[.88,.86]];
  let calibrating=false,calIndex=0,calSamples=[],calPairs=[],calTimer=null;

  function pageKey(){return String(S.view||"unknown");}
  function fitAffine(pairs,axis){
    // Least-squares affine fit: target = a*rawX + b*rawY + c.
    const A=[[0,0,0],[0,0,0],[0,0,0]],B=[0,0,0];
    pairs.forEach(p=>{const v=[p.raw.x,p.raw.y,1],t=p.target[axis];for(let i=0;i<3;i++){B[i]+=v[i]*t;for(let j=0;j<3;j++)A[i][j]+=v[i]*v[j];}});
    for(let i=0;i<3;i++){let pivot=i;for(let r=i+1;r<3;r++)if(Math.abs(A[r][i])>Math.abs(A[pivot][i]))pivot=r;if(Math.abs(A[pivot][i])<1e-8)return null;[A[i],A[pivot]]=[A[pivot],A[i]];[B[i],B[pivot]]=[B[pivot],B[i]];const d=A[i][i];for(let j=i;j<3;j++)A[i][j]/=d;B[i]/=d;for(let r=0;r<3;r++)if(r!==i){const f=A[r][i];for(let j=i;j<3;j++)A[r][j]-=f*A[i][j];B[r]-=f*B[i];}}
    return B;
  }
  function mapGaze(raw){if(!calibration)return null;const x=calibration.x[0]*raw.x+calibration.x[1]*raw.y+calibration.x[2],y=calibration.y[0]*raw.x+calibration.y[1]*raw.y+calibration.y[2];if(!Number.isFinite(x)||!Number.isFinite(y))return null;return{x:Math.max(0,Math.min(1,x)),y:Math.max(0,Math.min(1,y))};}
  let gzN=0,gzT=Date.now(),gazeHz=0;   // live gaze rate, shown in the status line (about 20 Hz is healthy)
  function onGaze(g){
    if(!g||!g.valid){lastGaze=null;gazeStatus.textContent=calibrating?`Calibrating ${calIndex+1}/5 · keep looking at the target`:"Gaze: face/eyes not detected";return;}
    const raw={x:Number(g.x),y:Number(g.y)};if(!Number.isFinite(raw.x)||!Number.isFinite(raw.y))return;lastGaze=raw;lastGazeAt=Date.now();
    gzN++;if(lastGazeAt-gzT>=1000){gazeHz=Math.round(gzN*1000/(lastGazeAt-gzT));gzN=0;gzT=lastGazeAt;}
    if(calibrating){calSamples.push(raw);gazeStatus.textContent=`Calibrating ${calIndex+1}/5 · hold your gaze`;return;}
    const mapped=mapGaze(raw);if(!mapped){gazeStatus.textContent="Gaze: calibration needed";return;}
    smoothScreen=smoothScreen?{x:.55*mapped.x+.45*smoothScreen.x,y:.55*mapped.y+.45*smoothScreen.y}:mapped;
    gazeStatus.textContent="Gaze: calibrated and tracking"+(gazeHz?" · "+gazeHz+" Hz":"");recordHeat(smoothScreen);recordAttention(smoothScreen);
    // Share the calibrated sample (screen pixels) with the other gaze consumers (adaptive layout, study counters).
    // src:"hub" lets the listener below ignore our own event so it is not counted twice or fed back into onGaze.
    try{dispatchEvent(new CustomEvent("hfrc:gaze-sample",{detail:{t:performance.now(),x:smoothScreen.x*innerWidth,y:smoothScreen.y*innerHeight,valid:true,src:"hub"}}));}catch(_){}
  }
  function startCalibration(){
    if(Date.now()-lastGazeAt>1000){gazeStatus.textContent="No eye data yet. Sit facing the camera in good light.";return;}
    calibrating=true;calIndex=0;calPairs=[];smoothScreen=null;cal.style.display="flex";showCalibrationTarget();
  }
  function showCalibrationTarget(){
    if(!calibrating)return;
    if(calIndex>=targets.length){finishCalibration();return;}
    const t=targets[calIndex];calTarget.style.left=(t[0]*100)+"%";calTarget.style.top=(t[1]*100)+"%";calSamples=[];
    gazeStatus.textContent=`Calibration ${calIndex+1}/5 · look at the orange dot`;
    calTimer=setTimeout(()=>{
      const usable=calSamples.slice(-30);
      if(usable.length<5){gazeStatus.textContent="Not enough eye samples. Hold still and retrying this point…";showCalibrationTarget();return;}
      const raw={x:usable.reduce((s,p)=>s+p.x,0)/usable.length,y:usable.reduce((s,p)=>s+p.y,0)/usable.length};
      calPairs.push({raw,target:targets[calIndex]});calIndex++;showCalibrationTarget();
    },1500);
  }
  function finishCalibration(){
    const x=fitAffine(calPairs,0),y=fitAffine(calPairs,1);calibrating=false;cal.style.display="none";clearTimeout(calTimer);
    if(!x||!y){calibration=null;gazeStatus.textContent="Calibration failed. Please try again.";return;}
    calibration={x,y,created:Date.now()};localStorage.setItem(STORE_KEY,JSON.stringify(calibration));gazeStatus.textContent="Gaze: calibration saved";
  }
  function cancelCalibration(){calibrating=false;clearTimeout(calTimer);cal.style.display="none";gazeStatus.textContent=calibration?"Gaze: calibration retained":"Gaze: calibration cancelled";}
  gazeTools.querySelector("#gaze-calibrate").onclick=startCalibration;calCancel.onclick=cancelCalibration;

  function getHeat(){const k=pageKey();if(!heatmaps[k])heatmaps[k]={cols:24,rows:14,cells:Array(24*14).fill(0)};return heatmaps[k];}

  function recordHeat(p){
    const now=Date.now();if(now-lastHeatAt<100)return;lastHeatAt=now;
    if(!p||!Number.isFinite(p.x)||!Number.isFinite(p.y))return;
    const x=Math.max(0,Math.min(1,p.x)),y=Math.max(0,Math.min(1,p.y)),h=getHeat();
    const col=Math.min(h.cols-1,Math.floor(x*h.cols)),row=Math.min(h.rows-1,Math.floor(y*h.rows));
    h.cells[row*h.cols+col]++;
    const key=sessionKey(),points=sessionPts[key]||(sessionPts[key]=[]);
    if(points.length===0&&snap&&snap.key===key)snapshots[key]=snap;
    if(points.length<30000)points.push({x:Math.round(x*innerWidth+scrollX),y:Math.round(y*innerHeight+scrollY)});
    if(heatVisible)drawHeat();
  }

  function drawHeat(){const dpr=window.devicePixelRatio||1;heatCanvas.width=Math.round(innerWidth*dpr);heatCanvas.height=Math.round(innerHeight*dpr);heatCanvas.style.width=innerWidth+"px";heatCanvas.style.height=innerHeight+"px";heatCtx.setTransform(dpr,0,0,dpr,0,0);heatCtx.clearRect(0,0,innerWidth,innerHeight);const h=getHeat(),max=Math.max(1,...h.cells);h.cells.forEach((v,i)=>{if(!v)return;const x=((i%h.cols)+.5)/h.cols*innerWidth,y=(Math.floor(i/h.cols)+.5)/h.rows*innerHeight,r=18+Math.sqrt(v/max)*48;const g=heatCtx.createRadialGradient(x,y,2,x,y,r);g.addColorStop(0,`rgba(255,40,0,${.08+.30*v/max})`);g.addColorStop(1,"rgba(255,40,0,0)");heatCtx.fillStyle=g;heatCtx.beginPath();heatCtx.arc(x,y,r,0,Math.PI*2);heatCtx.fill();});}
  gazeTools.querySelector("#gaze-heat-toggle").onclick=()=>{heatVisible=!heatVisible;heatCanvas.style.display=heatVisible?"block":"none";gazeTools.querySelector("#gaze-heat-toggle").textContent=heatVisible?"Hide heatmap":"Show heatmap";if(heatVisible)drawHeat();};
  addEventListener("resize",()=>{if(heatVisible)drawHeat();});

  function sessionKey(){return pageKey()+"|"+String(typeof S.cur==="undefined"?"":S.cur)+"|"+(typeof S.user==="string"?S.user:"Guest");}
  function takeSnap(){
    if(typeof window.html2canvas!=="function"){heatSaveStatus.textContent="The local screenshot library did not load.";return Promise.resolve(false);}
    if(snapInProgress){snapQueued=true;return Promise.resolve(false);}
    snapInProgress=true;
    const key=sessionKey();
    // Skip things html2canvas can't draw reliably: live camera frames (blob: images), videos, iframes, WebGazer's own overlay, and our tool panels.
    const skip=e=>e.id==="gaze-tools"||e.id==="gaze-heatmap"||e.id==="gaze-calibration"
      ||(e.id&&e.id.indexOf("webgazer")===0)
      ||e.tagName==="IFRAME"||e.tagName==="VIDEO"
      ||(e.tagName==="IMG"&&/^blob:/.test(e.src))
      ||(e.classList&&e.classList.contains("preview"));
    return Promise.resolve().then(()=>window.html2canvas(document.body,{scale:.5,useCORS:true,logging:false,ignoreElements:skip}))
      .then(canvas=>{
        const image={key,img:canvas.toDataURL("image/jpeg",.7),vw:innerWidth,vh:innerHeight,
          pw:document.documentElement.scrollWidth,ph:document.documentElement.scrollHeight,
          recipe:(R[S.cur]&&String(R[S.cur].id||R[S.cur].n||S.cur))||"",
          user:typeof S.user==="string"?S.user:"Guest"};
        snap=image;
        if(sessionPts[key]&&sessionPts[key].length){
          snapshots[key]=image;
          if(key!==sessionKey()&&sessionPts[key].length>=10)saveHeat(key);
        }
        heatSaveStatus.textContent="Page snapshot ready for local heatmap export.";
        return true;
      })
      .catch(error=>{heatSaveStatus.textContent="Could not capture page screenshot: "+(error&&error.message||error);return false;})
      .finally(()=>{snapInProgress=false;if(snapQueued){snapQueued=false;takeSnap();}});
  }
  async function saveHeat(key,reportMissing){
    const points=sessionPts[key],image=snapshots[key];
    if(!points||points.length<10){if(reportMissing)heatSaveStatus.textContent="Need at least 10 gaze samples to save a heatmap.";return false;}
    if(!image){heatSaveStatus.textContent="No matching page screenshot is available yet.";return false;}
    if(savingHeatmaps.has(key))return false;
    savingHeatmaps.add(key);
    try{
      const view=key.slice(0,key.indexOf("|"));
      const response=await fetch("/save_heatmap",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({view,recipe:image.recipe,user:image.user,
          points,img:image.img,vw:image.vw,vh:image.vh,pw:image.pw,ph:image.ph})});
      const result=await response.json();
      if(!response.ok)throw new Error(result.error||"The hub rejected the heatmap.");
      delete sessionPts[key];delete snapshots[key];
      heatSaveStatus.textContent="Saved locally: "+result.saved;
      return true;
    }catch(error){
      heatSaveStatus.textContent="Could not save heatmap: "+(error&&error.message||error);
      return false;
    }finally{savingHeatmaps.delete(key);}
  }
  async function saveAllHeatmaps(){
    const keys=Object.keys(sessionPts);
    if(!keys.length){heatSaveStatus.textContent="No gaze samples to save.";return;}
    for(const key of keys)await saveHeat(key,true);
  }
  gazeTools.querySelector("#gaze-save-heatmaps").onclick=saveAllHeatmaps;
  // Optional: gaze samples dispatched by another source in the page (screen pixels). Not used by the Python gaze path.
  addEventListener("hfrc:gaze-sample",event=>{
    const sample=event.detail;
    if(!sample||sample.src==="hub")return;
    if(sample.valid!==true||!Number.isFinite(sample.x)||!Number.isFinite(sample.y))return;
    const point={x:sample.x/innerWidth,y:sample.y/innerHeight};
    lastGazeAt=Date.now();
    if(calibrating||calibration){onGaze({valid:true,x:point.x,y:point.y});return;}
    gazeStatus.textContent="Gaze: browser tracker is tracking";
    recordHeat(point);recordAttention(point);
  });
  lastSessionKey=sessionKey();
  takeSnap();
  setInterval(()=>{if(!document.hidden)takeSnap();},20000);   // html2canvas blocks the page for a moment; 6 s made gaze stutter
  setInterval(()=>{
    const current=sessionKey();
    if(current!==lastSessionKey){
      const previous=lastSessionKey;lastSessionKey=current;
      saveHeat(previous);takeSnap();
    }
  },300);

  function stableKey(el){if(!el.dataset.gazeKey){const s=(el.getAttribute("aria-label")||el.getAttribute("name")||el.id||el.getAttribute("placeholder")||el.textContent||el.tagName).trim().slice(0,80);let h=0;for(let i=0;i<s.length;i++)h=((h<<5)-h+s.charCodeAt(i))|0;el.dataset.gazeKey=String(h);}return el.dataset.gazeKey;}
  let lastAttentionAt=0;
  function recordAttention(p){const now=Date.now();if(now-lastAttentionAt<250)return;lastAttentionAt=now;const x=p.x*innerWidth,y=p.y*innerHeight,el=document.elementFromPoint(x,y);if(!el)return;
    const component=el.closest("button,a,input,select,textarea,[role=button],[data-gaze-region],.card");
    const card=el.closest("#online-recipe-cards > *"),targets=new Set([component,card].filter(Boolean));
    if(!targets.size)return;
    targets.forEach(target=>{const key=pageKey()+":"+stableKey(target);attention[key]=(attention[key]||0)+.25;});
    if(now%4000<300){try{localStorage.setItem(ATT_KEY,JSON.stringify(attention));}catch(_){heatSaveStatus.textContent="Could not store gaze attention scores in browser storage.";}}
    const catalog=document.getElementById("online-recipe-cards");
    if(adaptive&&catalog&&card&&attention[pageKey()+":"+stableKey(card)]>=2)applyAdaptiveOrder(catalog);
  }
  function applyAdaptiveOrder(catalog){
    // This is intentionally limited to recipe result cards; controls/forms are untouched.
    if(window.__hfrcAdaptiveLayoutActive)return;   // adaptive-layout.js owns card ordering when it is loaded
    const children=Array.from(catalog.children);if(children.length<2)return;
    const ordered=children.slice().sort((a,b)=>(attention[pageKey()+":"+stableKey(b)]||0)-(attention[pageKey()+":"+stableKey(a)]||0));
    if(ordered.some((el,i)=>el!==children[i]))ordered.forEach(el=>catalog.appendChild(el));
  }
  gazeTools.querySelector("#gaze-adapt-toggle").onclick=()=>{adaptive=!adaptive;const b=gazeTools.querySelector("#gaze-adapt-toggle");b.textContent="Adaptive cards: "+(adaptive?"on":"off");b.setAttribute("aria-pressed",String(adaptive));try{localStorage.setItem(ADAPT_KEY,String(adaptive));}catch(_){heatSaveStatus.textContent="Could not save the adaptive-order preference.";};if(adaptive){const c=document.getElementById("online-recipe-cards");if(c)applyAdaptiveOrder(c);}};

  const obs=new MutationObserver(()=>{scanPanels();applyDetections();loginHelp();if(adaptive){const c=document.getElementById("online-recipe-cards");if(c)applyAdaptiveOrder(c);}});obs.observe(app,{childList:true,subtree:true});scanPanels();loginHelp();
  if(adaptive){const c=document.getElementById("online-recipe-cards");if(c)applyAdaptiveOrder(c);}
  addEventListener("beforeunload",()=>{try{localStorage.setItem(HEAT_KEY,JSON.stringify(heatmaps));localStorage.setItem(ATT_KEY,JSON.stringify(attention));}catch(_){}});
})();