/* Quadrant gaze controls. Tracking, timing and saving happen in integration/quadrant_gaze.py. */
(function () {
  "use strict";
  const DOTS = [[25, 25], [75, 25], [25, 75], [75, 75]];
  let ws, ready = false, tracking = false, point = -1, timer = 0;
  document.body.insertAdjacentHTML("beforeend", `
    <style>
      #qz{position:fixed;right:8px;bottom:64px;z-index:8;width:230px;padding:8px;background:var(--sf);color:var(--gr);border:2px solid var(--ln);border-radius:12px;font-size:13px}
      #qz button{min-height:40px;margin:2px;padding:4px 8px}
      #qz button:disabled{opacity:.5}
      #qzmap{display:grid;grid-template-columns:1fr 1fr;gap:2px;text-align:center}
      #qzmap span{padding:4px;border:1px solid var(--ln)}
      #qzmap span.on{border:3px solid var(--or)}
      #qzcal{position:fixed;inset:0;z-index:40;background:#111;color:#fff;text-align:center}
      #qzcal[hidden]{display:none}
      #qzcal p{position:absolute;top:46%;width:100%}
      #qzcal i{position:absolute;width:22px;height:22px;margin:-11px;border-radius:50%;background:var(--or);border:4px solid #fff}
    </style>
    <aside id="qz" aria-label="Quadrant gaze"><details open><summary><b>Quadrant gaze</b></summary>
      <button type="button" class="btn o" id="qzstart">Start</button><button type="button" class="btn o" id="qzstop">Stop</button>
      <button type="button" class="btn o" id="qzcalib">Calibrate</button><button type="button" class="btn o" id="qzreset">Reset</button>
      <div id="qzmap"><span></span><span></span><span></span><span></span></div>
      <div id="qzmsg" role="status">Calibrate first.</div></details></aside>
    <div id="qzcal" hidden><p></p><i></i></div>`);
  const $ = (id) => document.getElementById(id);
  const say = (t) => { $("qzmsg").textContent = t; };
  const send = (o) => { if (ws && ws.readyState === 1) { ws.send(JSON.stringify(o)); return true; } return false; };
  function show(seconds, on) {
    const total = seconds.reduce((a, b) => a + b, 0);
    [...$("qzmap").children].forEach((cell, i) => {
      const share = total ? seconds[i] / total : 0;
      cell.textContent = `Q${i + 1}: ${seconds[i].toFixed(1)} s, ${Math.round(share * 100)}%`;
      cell.style.background = total ? `rgba(232,89,12,${share * .8})` : "";
      cell.className = i === on ? "on" : "";
    });
  }
  function refresh() {
    $("qzstart").disabled = !ready || tracking || point >= 0;
    $("qzstop").disabled = !tracking && point < 0;
    $("qzcalib").disabled = tracking || point >= 0;
  }
  function end(message) {
    clearTimeout(timer); point = -1; $("qzcal").hidden = true;
    if (message) say(message);
    refresh();
  }
  function calibrate(i) {
    point = i;
    $("qzcal").hidden = false;
    $("qzcal").querySelector("p").textContent = `Keep your head still and look at the dot (${i + 1} of 4). Esc cancels.`;
    Object.assign($("qzcal").querySelector("i").style, { left: DOTS[i][0] + "%", top: DOTS[i][1] + "%" });
    if (!send({ quad_cmd: "calibrate", point: i })) return end("Not connected.");
    clearTimeout(timer);
    timer = setTimeout(() => end("No answer from the camera. Wait for it to start, then retry."), 8000);
    refresh();
  }
  function stop() {
    if (point >= 0) { send({ quad_cmd: "stop" }); return end("Calibration cancelled."); }
    if (tracking && send({ quad_cmd: "stop" })) { tracking = false; say("Saving…"); refresh(); }
  }
  $("qzcalib").onclick = () => { ready = false; calibrate(0); };
  $("qzstart").onclick = () => { if (send({ quad_cmd: "start" })) { tracking = true; show([0, 0, 0, 0]); say("Tracking…"); refresh(); } };
  $("qzstop").onclick = stop;
  $("qzreset").onclick = () => { send({ quad_cmd: "reset" }); ready = tracking = false; show([0, 0, 0, 0]); end("Reset. Calibrate first."); };
  addEventListener("keydown", (e) => { if (e.key === "Escape" && point >= 0) stop(); });
  // the calibration belongs to one window size
  addEventListener("resize", () => { if (ready || point >= 0) { stop(); ready = false; end(); say("Window resized. Calibrate again."); } });
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  addEventListener("pagehide", () => send({ quad_cmd: "reset" }));
  function connect() {
    ws = new WebSocket("ws://" + location.hostname + ":18768");
    ws.onclose = () => { ready = tracking = false; end("Connection lost."); setTimeout(connect, 3000); };
    ws.onopen = () => say("Calibrate first.");
    ws.onmessage = (e) => {
      let m; try { m = JSON.parse(e.data); } catch (x) { return; }
      if (m.quad_point === point && point >= 0 && point < 3) calibrate(point + 1);
      if (m.quad_fit && point >= 0) { ready = m.quad_fit.ok; end(ready ? "Calibrated. Press Start." : m.quad_fit.message); }
      if (m.quad_state && tracking) {
        show(m.quad_state.seconds, m.quad_state.q);
        say(m.quad_state.skip ? "Skipping: " + m.quad_state.skip : "Tracking…");
      }
      if (m.quad_result) {
        const r = m.quad_result;
        show(r.seconds);
        say(r.folder ? "Saved to " + r.folder : r.error ? "Not saved: " + r.error : "Not saved: fewer than 10 valid samples.");
      }
      if (m.quad_error) { ready = tracking = false; end("Gaze stopped: " + m.quad_error); }
    };
  }
  show([0, 0, 0, 0]);
  connect();
  refresh();
})();

// Adaptive interface (separate file, served by the hub's existing /eyegaze/ route). Tracking above is unchanged.
document.body.appendChild(Object.assign(document.createElement("script"), { src: "/eyegaze/gaze-adapt.js" }));
document.body.appendChild(Object.assign(document.createElement("script"), { src: "/eyegaze/gaze-heat.js" }));
