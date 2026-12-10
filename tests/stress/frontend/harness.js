// Minimal browser stand-in so static/app.js and static/bot.js run under node:vm. No packages, no network.
"use strict";
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const STATIC = path.join(__dirname, "..", "..", "..", "static");

class El {
  constructor(reg, sel) {
    this.reg = reg; this.sel = sel; this.innerHTML = ""; this.textContent = ""; this.value = ""; this.hidden = false; this.disabled = false;
    this.style = {}; this.dataset = {}; this.children = {}; this.clientWidth = 900; this.offsetWidth = 100; this.checked = false; this.type = "";
    this.classList = {toggle() {}, add() {}, remove() {}, contains: () => false};
    this.ctx = null;
  }
  querySelector(s) { return this.children[s] ||= new El(this.reg, s); }
  querySelectorAll(s) { return this.reg.list(s); }
  addEventListener() {} removeEventListener() {} replaceChildren() {} appendChild() {} after() {} prepend() {} focus() {} click() {}
  insertAdjacentHTML(where, h) { this.innerHTML = where === "afterbegin" ? h + this.innerHTML : this.innerHTML + h; }
  getBoundingClientRect() { return {left: 0, top: 0, width: 900, height: 300}; }
  get parentElement() { return this.querySelector("::parent"); }
  getContext() { return this.ctx ||= this.reg.makeCtx(); }
}

function makeEnv(opts = {}) {
  const els = {}, lists = opts.lists || {}, store = new Map(Object.entries(opts.storage || {})), timers = new Map(); let tid = 1;
  const reg = {
    lists: {},
    list: s => { const v = lists[s]; return typeof v === "function" ? v() : v || []; },
    makeCtx: () => {
      const calls = [], bad = [];
      const g = new Proxy({calls, bad}, {
        get(t, k) { if (k in t) return t[k]; return (...a) => { calls.push([k, a]); if (a.some(x => typeof x === "number" && !Number.isFinite(x))) bad.push([k, a]); }; },
        set(t, k, v) { t[k] = v; if (typeof v === "number" && !Number.isFinite(v)) bad.push([k, v]); return true; },
      });
      return g;
    },
  };
  const sel = s => {
    if (s === "#bxOut #bx1") return /id="bx1"/.test(sel("#bxOut").innerHTML) ? (els[s] ||= new El(reg, s)) : null;      // exists only once drawn
    return els[s] ||= new El(reg, s);
  };
  const fetchLog = [];
  const env = {
    els, sel, timers, fetchLog, store, reg,
    fetchImpl: opts.fetch || (async () => ({})),
  };
  const document = {
    addEventListener() {}, querySelector: sel, querySelectorAll: s => reg.list(s), documentElement: {dataset: {}}, body: sel("body"),
    createElement: t => { const e = new El(reg, t); e.type = t; return e; },
  };
  const window = {MKT: opts.MKT, devicePixelRatio: opts.dpr, addEventListener() {}, DASH: {plot() {}}};
  const sandbox = {
    document, window, console: opts.console || console, URLSearchParams, Math, JSON, Promise, Number, String, Object, Array, Set, Map, Date, isNaN, parseFloat, Error,
    location: {search: "", href: "", reload() {}},
    localStorage: {getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => { store.set(k, String(v)); }, removeItem: k => store.delete(k)},
    getComputedStyle: () => ({getPropertyValue: () => "#888"}),
    fetch: async (p, o) => { fetchLog.push([p, o]); const r = await env.fetchImpl(p, o); return {ok: true, json: async () => { if (r instanceof Error) throw r; return r; }}; },
    setTimeout: (f, ms) => { const id = tid++; timers.set(id, {f, ms}); return id; },
    clearTimeout: id => timers.delete(id), setInterval: () => 0, clearInterval() {},
  };
  sandbox.window.window = sandbox.window;
  env.ctx = vm.createContext(sandbox);
  env.runFile = f => vm.runInContext(fs.readFileSync(path.join(STATIC, f), "utf8"), env.ctx, {filename: "static/" + f});
  env.flush = async (n = 30) => { for (let i = 0; i < n; i++) await new Promise(r => setImmediate(r)); };
  env.runTimers = async () => { const t = [...timers]; timers.clear(); for (const [, x] of t) await x.f(); await env.flush(); };
  return env;
}

// the routes a healthy server answers; tests override per case
const OK_SETTINGS = {profiles: {}, profile: "", ai_providers: {}, telegram: {}, tabs_off: []};
async function bootApp(opts = {}) {
  const rows = opts.rows ?? [];
  const env = makeEnv(Object.assign({MKT: opts.MKT}, opts));
  const routes = Object.assign({
    "/api/results": {rows, generated: "2026-01-01T00:00:00"}, "/api/settings": OK_SETTINGS, "/api/status": {running: false, phase: "done"},
  }, opts.routes);
  env.routes = routes;
  env.fetchImpl = async (p, o) => { const r = routes[p]; if (typeof r === "function") return r(p, o); if (r === undefined) throw new Error("no route " + p); return r; };
  const errs = []; env.errs = errs;
  env.ctx.console = {log() {}, error: (...a) => errs.push(a.join(" ")), warn() {}};
  const uncaught = []; env.uncaught = uncaught;
  const onRej = e => uncaught.push(e); process.on("unhandledRejection", onRej); env.dispose = () => process.off("unhandledRejection", onRej);
  env.runFile("app.js"); await env.flush();
  return env;
}
module.exports = {makeEnv, bootApp, El};
