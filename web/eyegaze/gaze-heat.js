/* Hotspots and element attention. Shown automatically after Stop; no clicks needed; nothing is stored or uploaded. */
(function () {
  "use strict";
  const MIN_SECONDS = 2, SURE = 0.5;
  const PARTS = ".card,.li,.cam,section.cook-timer,h1,button,input,.thumb";
  let ws, spread = null, tracking = false, pageId = "", visit = null;
  const overall = {};                                              // user -> page label -> totals (memory only)

  const report = document.createElement("section");
  report.id = "gaheat"; report.hidden = true; report.setAttribute("aria-label", "Gaze hotspots");
  document.getElementById("foot").before(report);                  // in page flow, below the content
  document.head.insertAdjacentHTML("beforeend", `<style>
    #gaheat{width:100%;max-width:1000px;margin:0 auto;padding:12px 20px;color:var(--gr)}
    #gaheat[hidden]{display:none}
    #gaheat canvas{display:block;max-width:100%;height:auto;max-height:70vh;border:2px solid var(--ln);border-radius:12px}
    #gaheat li{margin-left:20px}
  </style>`);

  const label = () => S.view + (["details", "ingredients", "cook"].includes(S.view) && R[S.cur] ? " " + R[S.cur].n : "");
  const newVisit = () => ({ fixes: [], elements: {}, seconds: 0, parts: [] });
  const send = (o) => { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); };
  function sync() {
    const id = S.user + "|" + label();
    if (id === pageId) return;
    pageId = id; visit = newVisit(); report.hidden = true;         // the previous page's data never carries over
    send({ quad_cmd: "page", page: label() });
  }

  function nameOf(e) {
    if (e.matches(".cam,.thumb")) return e.matches(".cam") ? "Camera preview" : "Recipe picture";
    if (e.matches("section.cook-timer")) return "Step timer";
    if (e.matches(".li")) return "Ingredient: " + (e.firstElementChild || e).textContent.trim();
    if (e.matches("input")) return "Field: " + (e.getAttribute("aria-label") || e.placeholder || e.id || "input");
    const text = (e.querySelector("b,h3") || e).innerText.trim().split("\n")[0];
    return text.slice(0, 40);
  }
  const erf = (z) => {
    const t = 1 / (1 + 0.3275911 * Math.abs(z));
    const v = 1 - t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429)))) * Math.exp(-z * z);
    return z < 0 ? -v : v;
  };
  const inside = (mean, low, high, sd) => (erf((high - mean) / (sd * Math.SQRT2)) - erf((low - mean) / (sd * Math.SQRT2))) / 2;
  function pageParts() {
    return [...app.querySelectorAll(PARTS)].map((e) => {
      const r = e.getBoundingClientRect();
      return { name: nameOf(e), x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height };
    }).filter((p) => p.w && p.name);
  }
  /* The smallest element that probably (>= 50%) contains the gaze, given the uncertainty; otherwise none. */
  function elementAt(x, y, parts) {
    const sx = Math.max(spread * innerWidth, 1), sy = Math.max(spread * innerHeight, 1);
    const sure = parts.filter((p) => inside(x, p.x, p.x + p.w, sx) * inside(y, p.y, p.y + p.h, sy) >= SURE);
    return sure.sort((a, b) => a.w * a.h - b.w * b.h)[0] || null;
  }

  function addFix(fix) {
    if (!tracking || spread === null || document.hidden) return;
    sync();
    if (fix.page !== label()) return;                              // late message from the page just left
    const x = fix.x * innerWidth + scrollX, y = fix.y * innerHeight + scrollY;
    visit.parts = pageParts();
    const part = elementAt(x, y, visit.parts), name = part ? part.name : null;
    visit.fixes.push({ x, y, seconds: fix.seconds });
    visit.seconds += fix.seconds;
    const total = ((overall[S.user] ||= {})[label()] ||= { seconds: 0, quadrants: [0, 0, 0, 0], elements: {} });
    total.seconds += fix.seconds;
    total.quadrants[(fix.x > 0.5) + 2 * (fix.y > 0.5)] += fix.seconds;
    if (name) {
      visit.elements[name] = (visit.elements[name] || 0) + fix.seconds;
      total.elements[name] = (total.elements[name] || 0) + fix.seconds;
    }
  }

  function draw(v) {
    const width = Math.max(innerWidth, ...v.parts.map((p) => p.x + p.w)), height = Math.max(innerHeight, ...v.parts.map((p) => p.y + p.h));
    const canvas = Object.assign(document.createElement("canvas"), { width, height });
    const c = canvas.getContext("2d");
    c.fillStyle = "#14201a"; c.fillRect(0, 0, width, height);
    const k = 4, w = Math.ceil(width / k), h = Math.ceil(height / k), density = new Float32Array(w * h);
    const sx = Math.max(spread * innerWidth, 40) / k, sy = Math.max(spread * innerHeight, 40) / k;
    let max = 0;
    for (const f of v.fixes)
      for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
        const d = ((i - f.x / k) / sx) ** 2 + ((j - f.y / k) / sy) ** 2;
        if (d < 9) max = Math.max(max, (density[j * w + i] += f.seconds * Math.exp(-d / 2)));
      }
    const heat = Object.assign(document.createElement("canvas"), { width: w, height: h });
    const img = heat.getContext("2d").createImageData(w, h);
    for (let i = 0; i < density.length; i++) {
      const t = max ? density[i] / max : 0;
      img.data.set([255 * Math.min(1, Math.max(0, 3 * t - 1)), 255 * Math.min(1, t < 0.7 ? 2.5 * t : (1 - t) * 3.3),
                    255 * Math.max(0, 1 - 2.5 * t), t < 0.03 ? 0 : 60 + 150 * t], i * 4);
    }
    heat.getContext("2d").putImageData(img, 0, 0);
    c.drawImage(heat, 0, 0, w * k, h * k);
    c.strokeStyle = "#cfe3d5"; c.fillStyle = "#fff"; c.font = "14px system-ui";
    for (const p of v.parts) { c.strokeRect(p.x, p.y, p.w, p.h); c.fillText(p.name, p.x + 4, p.y + 16, p.w - 6); }
    c.setLineDash([8, 8]); c.beginPath();
    c.moveTo(innerWidth / 2, 0); c.lineTo(innerWidth / 2, height); c.moveTo(0, innerHeight / 2); c.lineTo(width, innerHeight / 2); c.stroke();
    return canvas;
  }
  const text = (tag, value) => Object.assign(document.createElement(tag), { textContent: value });
  function show() {
    report.replaceChildren(text("h2", "Gaze hotspots: this page"));
    report.hidden = false;
    if (spread === null)
      return report.append(text("p", "Gaze coordinates are not reliable enough for hotspots. Only quadrant results are shown. Improve the light and calibrate again."));
    if (visit.seconds < MIN_SECONDS) return report.append(text("p", `Under ${MIN_SECONDS} s of steady gaze on this page: no hotspot map.`));
    report.append(text("p", `Estimate only. Uncertainty about ${Math.round(spread * innerWidth)} px across and ${Math.round(spread * innerHeight)} px down.`), draw(visit));
    const ranked = Object.entries(visit.elements).sort((a, b) => b[1] - a[1]).slice(0, 6);
    const list = document.createElement("ul");
    for (const [name, s] of ranked) list.append(text("li", `${name}: ${Math.round((100 * s) / visit.seconds)}%`));
    const rest = 1 - Object.values(visit.elements).reduce((a, b) => a + b, 0) / visit.seconds;
    list.append(text("li", `Not clearly on one element: ${Math.round(100 * rest)}%`));
    report.append(list);
  }

  document.getElementById("qzstart").addEventListener("click", () => { tracking = true; pageId = ""; sync(); });
  document.getElementById("qzcalib").addEventListener("click", () => { tracking = false; report.hidden = true; });
  document.getElementById("qzreset").addEventListener("click", () => {
    tracking = false; spread = null; report.hidden = true; visit = newVisit(); delete overall[S.user];
  });
  new MutationObserver(() => { if (pageId) sync(); }).observe(app, { childList: true, subtree: true });
  window.GazeHeat = { summary: (user = S.user) => structuredClone(overall[user] || {}), elementAt };
  (function connect() {
    ws = new WebSocket("ws://" + location.hostname + ":18768");
    ws.onclose = () => setTimeout(connect, 3000);
    ws.onmessage = (e) => {
      let m; try { m = JSON.parse(e.data); } catch (x) { return; }
      if (m.quad_fit) spread = m.quad_fit.ok ? m.quad_fit.spread : null;
      if (m.quad_fix) addFix(m.quad_fix);
      if (m.quad_result && tracking) { tracking = false; sync(); show(); }
    };
  })();
})();
