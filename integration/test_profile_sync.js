// test_profile_sync.js - runs profile_sync.js against a stub page (no browser): node test_profile_sync.js
const fs = require("fs"), vm = require("vm");
let pass = 0, fail = 0;
const check = (n, ok) => { ok ? pass++ : fail++; console.log(`  [${ok ? "PASS" : "FAIL"}] ${n}`); };
const stubEl = () => { const e = { style: {}, dataset: {}, children: [], hidden: false, disabled: false, textContent: "", innerHTML: "",
  appendChild() {}, querySelector() { return stubEl(); }, querySelectorAll() { return []; }, set oninput(v) {}, set onchange(v) {}, set onclick(v) {} }; return e; };
const sent = [], timers = [];
const sock = { readyState: 1, send: (t) => sent.push(JSON.parse(t)) };
const ctx = {
  console, URLSearchParams, JSON, Promise, Date, Math, Object,
  setTimeout: (f, ms) => { timers.push(f); return timers.length; }, clearTimeout() {}, setInterval() { return 1; },
  addEventListener() {}, fetch: async (u) => ({ ok: true, status: 200, json: async () => (u.includes("id=77") ? [{ id: "77", n: "Extra", steps: [] }] : []) }),
  WebSocket: function () { setTimeout(() => {}, 0); Object.assign(this, sock); ctx.__ws = this; },
  MutationObserver: function () { this.observe = () => {}; },
  document: { createElement: stubEl, head: { appendChild() {} }, getElementById: () => null, querySelector: () => null },
  location: { hostname: "localhost" },
  URL: { createObjectURL: () => "blob:x", revokeObjectURL() {} },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(`
var calls = [];
const builtInIds = ["9","13","5","3","10","11"];
const R = builtInIds.map(id => ({id, n:"r"+id, steps:[1,2,3]}));
const S = {user:"Guest", view:"login", saved:[], hist:[], paused:false, prompt:null, pend:null};
const USERS = {Guest:{level:"No history",first:true,saved:[],hist:[],pref:[],resume:null}};
const app = {appendChild(){}, innerHTML:""};
const V = {profile(){}};
const esc = x => String(x);
function registerRecipes(l){ return l.map(r => { const i=R.findIndex(x=>x&&x.id===r.id); return i>=0?i:R.push(r)-1; }); }
function persist(){ const u=USERS[S.user]; if(!u||S.user=="Guest")return; u.saved=S.saved; u.hist=S.hist; if(S.view=="cook")u.resume={r:S.cur,step:S.step}; }
function whoIs(u){ const k=String(u.user_id||u.name||"").toLowerCase(); return Object.keys(USERS).find(n=>n!="Guest"&&n.toLowerCase()==k)||"Guest"; }
function loadUser(n){ persist(); const u=USERS[n]; S.user=n; S.saved=u.saved; S.hist=u.hist; S.step=u.resume?u.resume.step:0; S.view="dashboard"; }
function onUser(u){ const n=whoIs(u); loadUser(n); calls.push("login:"+n); }
function toast(t){ calls.push("toast:"+t); }
function stp(d){ calls.push("stp:"+d); }
function repeat(){ calls.push("repeat"); }
`, ctx);
vm.runInContext(fs.readFileSync(__dirname + "/profile_sync.js", "utf8"), ctx);

(async () => {
  const msg = (o) => ctx.__ws.onmessage({ data: JSON.stringify(o) });
  msg({ profiles: { Salma: { level: "Cook", first: false, pref: ["Dinner"], saved: ["13", "77", "999"], hist: [["13", "👍"], ["5", "Not now"]], resume: { id: "13", step: 2 } },
                    Omar: { level: "Beginner", first: true, pref: [], saved: [], hist: [], resume: null } } });
  vm.runInContext('onUser({ user_id: "salma", name: "Salma", source: "face" })', ctx);   // the page calls onUser BEFORE the profiles are applied
  await new Promise((r) => setTimeout.call(null, r, 400));
  const g = (e) => vm.runInContext(e, ctx);
  check("profiles are loaded; ids become page positions", JSON.stringify(g("USERS.Salma.saved")) === "[1,6]");      // "13" -> 1, "77" fetched -> 6, "999" dropped
  check("history and resume position are converted", JSON.stringify(g("USERS.Salma.hist")) === "[[1,\"👍\"],[2,\"Not now\"]]" && JSON.stringify(g("USERS.Salma.resume")) === '{"r":1,"step":2}');
  check("a login that arrives early waits for the profiles, then opens Salma", g("calls").includes("login:Salma") && g("S.user") === "Salma");
  g("calls.length=0"); g('toast("Welcome back, Salma (Bluetooth)")');
  check("the toast after a face login says Face ID, not Bluetooth", g("calls").includes("toast:Welcome back, Salma (Face ID)"));
  // changes are saved
  g("S.saved.push(3); S.view='cook'; S.cur=1; S.step=4;");
  g("persist()");
  ctx.__ws && timers.forEach((f) => f());
  const save = sent.find((m) => m.save_profile);
  check("persist() sends the profile with recipe IDS, not positions", save && save.save_profile.name === "Salma" && JSON.stringify(save.save_profile.saved) === '["13","77","3"]' && JSON.stringify(save.save_profile.resume) === '{"id":"13","step":4}');
  g("USERS.Omar.first=true");
  g("loadUser('Omar')");                                                        // persist() of Salma happens just before the switch
  check("Guest is never saved", (() => { sent.length = 0; g("S.user='Guest'; persist();"); timers.forEach((f) => f()); return !sent.some((m) => m.save_profile); })());
  // actions
  g("calls.length=0; S.view='cook'; S.paused=false;");
  msg({ action: { name: "chop", source: "object", score: 0.9 } });
  msg({ action: { name: "stir", source: "object", score: 0.9 } });
  msg({ action: { name: "wave", source: "skeleton", score: 0.9 } });
  check("chop -> next step, stir -> repeat, wave -> previous step", ["stp:1", "repeat", "stp:-1"].every((c) => g("calls").includes(c)));
  g("calls.length=0; S.view='dashboard';"); msg({ action: { name: "chop", source: "object", score: 0.9 } });
  check("actions do nothing outside the cooking screen", !g("calls").some((c) => c.startsWith("stp")));
  g("S.view='cook'; S.paused=true; calls.length=0;"); msg({ action: { name: "chop", source: "object", score: 0.9 } });
  check("actions do nothing while gestures are paused", !g("calls").some((c) => c.startsWith("stp")));
  g("S.paused=false; S.prompt={yes(){calls.push('yes')},no(){}}; calls.length=0;"); msg({ action: { name: "confirm", source: "skeleton", score: 0.9 } });
  check("confirm answers 'yes' to a question", g("calls").includes("yes"));
  msg({ face: { state: "unknown" } });
  check("face messages do not break the page", (() => { try { msg({ face: { state: "enrolling", name: "A", count: 2, target: 8 } }); return true; } catch (e) { return false; } })());
  console.log(`${pass} / ${pass + fail} checks passed`);
  process.exit(fail ? 1 : 0);
})();
