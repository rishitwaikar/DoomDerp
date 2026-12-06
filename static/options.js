/* Options tab: the position designer for one ticker.
   Data: GET /api/options?t=TICKER (scanner/options.py, Yahoo option chains). Charts are plain SVG drawn here. */
(() => {
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ok = v => v != null && isFinite(v);
const num = (x, d = 1) => !ok(x) ? "–" : Number(x).toLocaleString(undefined, {minimumFractionDigits: d, maximumFractionDigits: d});
const sgn = (x, d = 1, unit = "%") => !ok(x) ? "–" : `<span class="${x > 0 ? "pos" : x < 0 ? "neg" : ""}">${x > 0 ? "+" : ""}${num(x, d)}${unit}</span>`;
const store = {
  get(k, d) { try { const v = localStorage.getItem("ms_" + k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("ms_" + k, JSON.stringify(v)); } catch {} },
};
const PAL = ["var(--accent)", "#f5a742", "#5bc8e6", "#b48ead", "#8fbf6f", "#e0304e", "#d9c45a", "#7f9cf5", "#c97b63", "#6fbfa8", "#9aa0a6"];
function Ncdf(x) { const t = 1 / (1 + 0.2316419 * Math.abs(x)), d = 0.3989422804014327 * Math.exp(-x * x / 2);
  const p = d * t * (0.319381530 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429)))); return x >= 0 ? 1 - p : p; }
const RATE = 0.04;
function black(cp, f, k, t, v, df) {            // call (cp=1) or put (cp=-1) from the forward price
  if (!(v > 0) || !(t > 0)) return df * Math.max(cp * (f - k), 0);
  const sd = v * Math.sqrt(t), d1 = (Math.log(f / k) + sd * sd / 2) / sd;
  return df * cp * (f * Ncdf(cp * d1) - k * Ncdf(cp * (d1 - sd)));
}

// ------------------------------------------------------------------ SVG charts
function ticks(lo, hi, n = 5) {
  const span = (hi - lo) || 1, p = Math.pow(10, Math.floor(Math.log10(span / n))), m = span / n / p, step = p * (m >= 5 ? 5 : m >= 2 ? 2 : 1), out = [];
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(+v.toFixed(10));
  return out;
}
/* plot(el, {series: [{name, pts: [[x, y]], type: "line" | "dots" | "bars" | "band" ([x, lo, hi]), color, dash, w}],
             x: {label, cat: [labels by index], fmt}, y: {label, fmt, zero}, hlines: [{y, label, color}], vlines: [{x, label}], h}) */
function plot(el, cfg) {
  if (!el) return;
  const ser = (cfg.series || []).map((s, i) => Object.assign({color: PAL[i % PAL.length], type: "line"}, s)).filter(s => s.pts && s.pts.some(p => ok(p[1])));
  if (!ser.length) { el.innerHTML = `<div class="muted dz-empty">${esc(cfg.empty || "No data for this chart.")}</div>`; return; }
  const W = Math.max(320, el.clientWidth || 560), H = cfg.h || 250, xc = cfg.x || {}, yc = cfg.y || {};
  const m = {l: yc.label ? 68 : 58, r: 14, t: 8, b: xc.label ? 40 : 24};
  let xs = [], ys = [];
  ser.forEach(s => s.pts.forEach(p => { xs.push(p[0]); ys.push(p[1]); if (s.type === "band") ys.push(p[2]); }));
  (cfg.hlines || []).forEach(h => ys.push(h.y)); (cfg.vlines || []).forEach(v => xs.push(v.x));
  xs = xs.filter(ok); ys = ys.filter(ok);
  let x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const bars = ser.filter(s => s.type === "bars");
  if (yc.zero || bars.length) { y0 = Math.min(y0, 0); y1 = Math.max(y1, 0); }
  const py = (y1 - y0) * 0.07 || Math.abs(y1) * 0.1 || 1; y1 += py; if (y0 !== 0 || !(yc.zero || bars.length)) y0 -= py;
  let bw = 0;
  if (bars.length) { const bx = [...new Set(bars[0].pts.map(p => p[0]))].sort((a, b) => a - b);
    const gap = bx.length > 1 ? Math.min(...bx.slice(1).map((v, i) => v - bx[i])) : 1; x0 -= gap * 0.6; x1 += gap * 0.6; bw = gap; }
  if (x0 === x1) { x0 -= 1; x1 += 1; }
  const X = v => m.l + (v - x0) / (x1 - x0) * (W - m.l - m.r), Y = v => H - m.b - (v - y0) / (y1 - y0) * (H - m.t - m.b);
  const yf = yc.fmt || (v => num(v, Math.abs(y1 - y0) < 5 ? 1 : 0)), xf = xc.cat ? (v => xc.cat[Math.round(v)] ?? "") : (xc.fmt || (v => num(v, Math.abs(x1 - x0) < 5 ? 2 : 0)));
  const g = [];
  ticks(y0, y1, 5).forEach(v => g.push(`<line x1="${m.l}" x2="${W - m.r}" y1="${Y(v)}" y2="${Y(v)}" class="dz-grid"/><text x="${m.l - 6}" y="${Y(v) + 4}" text-anchor="end" class="dz-ax">${esc(yf(v))}</text>`));
  const xt = xc.cat ? [...new Set(Array.from({length: 6}, (_, i) => Math.round(x0 + (x1 - x0) * i / 5)))].filter(v => xc.cat[v] != null) : ticks(x0, x1, 6);
  xt.forEach(v => g.push(`<text x="${X(v)}" y="${H - m.b + 15}" text-anchor="middle" class="dz-ax">${esc(xf(v))}</text>`));
  if (y0 < 0 && y1 > 0) g.push(`<line x1="${m.l}" x2="${W - m.r}" y1="${Y(0)}" y2="${Y(0)}" class="dz-zero"/>`);
  if (xc.label) g.push(`<text x="${(m.l + W - m.r) / 2}" y="${H - 6}" text-anchor="middle" class="dz-ax">${esc(xc.label)}</text>`);
  if (yc.label) g.push(`<text transform="translate(12 ${(m.t + H - m.b) / 2}) rotate(-90)" text-anchor="middle" class="dz-ax">${esc(yc.label)}</text>`);
  const nb = bars.length;
  ser.forEach(s => {
    const P = s.pts.filter(p => ok(p[0]));
    if (s.type === "band") { const q = P.filter(p => ok(p[1]) && ok(p[2])); if (q.length > 1)
      g.push(`<path d="M${q.map(p => `${X(p[0])},${Y(p[2])}`).join("L")}L${q.slice().reverse().map(p => `${X(p[0])},${Y(p[1])}`).join("L")}Z" fill="${s.color}" opacity="${s.opacity || 0.16}"/>`); }
    else if (s.type === "bars") { const j = bars.indexOf(s), w = Math.max(1, (X(x0 + bw) - X(x0)) * 0.78 / nb);
      P.forEach(p => { if (!ok(p[1])) return; const xx = X(p[0]) - w * nb / 2 + j * w, a = Y(Math.max(p[1], 0)), b = Y(Math.min(p[1], 0));
        g.push(`<rect x="${xx}" y="${a}" width="${Math.max(1, w - 1)}" height="${Math.max(0.5, b - a)}" fill="${p[2] || s.color}" opacity="${s.opacity || 0.9}"/>`); }); }
    else if (s.type === "dots") P.forEach(p => { if (ok(p[1])) g.push(`<circle cx="${X(p[0])}" cy="${Y(p[1])}" r="${s.r || 2.6}" fill="${s.color}" opacity="${s.opacity || 0.75}"/>`); });
    else { let d = "", pen = false; P.forEach(p => { if (!ok(p[1])) { pen = false; return; } d += (pen ? "L" : "M") + X(p[0]) + "," + Y(p[1]); pen = true; });
      g.push(`<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${s.w || 1.8}"${s.dash ? ` stroke-dasharray="${s.dash}"` : ""}/>`);
      if (s.marks) P.forEach(p => { if (ok(p[1])) g.push(`<circle cx="${X(p[0])}" cy="${Y(p[1])}" r="2.6" fill="${s.color}"/>`); }); }
  });
  (cfg.hlines || []).forEach(h => { if (!ok(h.y)) return; g.push(`<line x1="${m.l}" x2="${W - m.r}" y1="${Y(h.y)}" y2="${Y(h.y)}" stroke="${h.color || "var(--ink-2)"}" stroke-dasharray="5 4"/>` +
    (h.label ? `<text x="${W - m.r - 4}" y="${Y(h.y) - 4}" text-anchor="end" class="dz-ax" fill="${h.color || "var(--ink-2)"}">${esc(h.label)}</text>` : "")); });
  (cfg.vlines || []).forEach(v => { if (!ok(v.x)) return; g.push(`<line x1="${X(v.x)}" x2="${X(v.x)}" y1="${m.t}" y2="${H - m.b}" stroke="${v.color || "var(--ink-2)"}" stroke-dasharray="4 4"/>` +
    (v.label ? `<text x="${X(v.x) + 4}" y="${m.t + 10}" class="dz-ax">${esc(v.label)}</text>` : "")); });
  const named = ser.filter(s => s.name);
  el.innerHTML = (named.length > 1 || cfg.legend ? `<div class="dz-leg">${named.map(s => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>` : "") +
    `<div class="dz-plot"><svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img">${g.join("")}<line class="dz-cross" y1="${m.t}" y2="${H - m.b}" hidden/><rect class="dz-hit" x="${m.l}" y="${m.t}" width="${W - m.l - m.r}" height="${H - m.t - m.b}" fill="transparent"/></svg><div class="dz-tip" hidden></div></div>`;
  const hit = $(".dz-hit", el), tip = $(".dz-tip", el), cross = $(".dz-cross", el);
  hit.addEventListener("mousemove", ev => {
    const box = el.querySelector("svg").getBoundingClientRect(), sx = W / (box.width || W), xv = x0 + ((ev.clientX - box.left) * sx - m.l) / (W - m.l - m.r) * (x1 - x0);
    let near = null;
    ser.forEach(s => s.pts.forEach(p => { if (ok(p[1]) && (near == null || Math.abs(p[0] - xv) < Math.abs(near - xv))) near = p[0]; }));
    if (near == null) return;
    const lines = ser.filter(s => s.name).map(s => { let b = null; s.pts.forEach(p => { if (ok(p[1]) && (!b || Math.abs(p[0] - near) < Math.abs(b[0] - near))) b = p; });
      return b && Math.abs(b[0] - near) <= (x1 - x0) / 40 + 1e-9 ? `<div><i style="background:${s.color}"></i>${esc(s.name)} <b>${esc(s.type === "band" ? yf(b[1]) + " to " + yf(b[2]) : yf(b[1]))}</b></div>` : ""; }).join("");
    tip.innerHTML = `<div class="muted">${esc((xc.tip || xf)(near))}</div>${lines}`; tip.hidden = false;
    cross.setAttribute("x1", X(near)); cross.setAttribute("x2", X(near)); cross.removeAttribute("hidden");
    const left = (X(near) / sx); tip.style.left = Math.min(Math.max(left + 12, 0), (box.width || W) - 170) + "px"; tip.style.top = "6px";
  });
  hit.addEventListener("mouseleave", () => { tip.hidden = true; cross.setAttribute("hidden", ""); });
}
const card = (title, sub, body, cls = "") => `<div class="card ${cls}"><h3>${esc(title)}${sub ? ` <span class="muted">· ${sub}</span>` : ""}</h3>${body}</div>`;
const stat = (k, v, s = "") => `<div class="stat"><div class="k">${esc(k)}</div><div class="v">${v}</div><div class="s">${s}</div></div>`;

// ------------------------------------------------------------------ state and loading
const D = {t: store.get("dash_t", "AAPL"), data: {}};
const cur = () => D.data[D.t];
async function fetchT(t, exps) {
  const r = await fetch("/api/options?t=" + encodeURIComponent(t) + (exps ? "&exps=" + exps.join(",") : "")).then(r => r.json()).catch(e => ({error: String(e)}));
  if (!r.error) D.data[t] = r;
  return r;
}
async function load(force) {
  const t = ($("#dzT").value || "").toUpperCase().replace(/[^A-Z0-9.\-]/g, "");
  if (!t) return;
  D.t = t; store.set("dash_t", t);
  if (force || !D.data[t]) { $("#dzMsg").textContent = `Loading ${t}… (a few Yahoo requests per expiration)`; const r = await fetchT(t); if (r.error) { $("#dzMsg").innerHTML = `<span class="neg">${esc(r.error)}</span>`; return; } }
  DES.legs = null;
  render();
}
function render() {
  const d = cur(); if (!d) return;
  $("#dzMsg").innerHTML = `<b>${esc(d.t)}</b>${d.name ? " · " + esc(d.name) : ""}${ok(d.spot) ? ` · $${num(d.spot, 2)}` : ""} · ${d.demo ? '<span class="neg">demo option data</span>' : "Yahoo (delayed), read at " + esc(d.at)}`;
  $("#dzNotes").innerHTML = (d.notes || []).map(n => `<div class="ptext neg">${esc(n)}</div>`).join("");
  pageDes(d);
}

// ------------------------------------------------------------------ Position designer
const DES = {legs: null, tpl: store.get("des_tpl", "long_call_vert"), exp: null};
/* Common option strategies as data. legs: [quantity, c/p/s, strike, expiration]
   strike: a call delta (a 30-delta put is 0.70) | {s: i} the same strike as leg i | {m: [a, b, f, base]} = strike[base] + f x (strike[b] - strike[a])
   expiration: 0 the chosen one, 1 two expirations later, 2 about four months later. */
const G = (n, g, legs) => ({n, g, legs});
const TPL = {
  covered_call: G("Covered call", "Bullish", [[100, "s"], [-1, "c", 0.3]]),
  long_call_vert: G("Long call vertical spread", "Bullish", [[1, "c", 0.6], [-1, "c", 0.4]]),
  call_zebra: G("Call ZEBRA", "Bullish", [[2, "c", 0.7], [-1, "c", 0.5]]),
  pmcc: G("Poor man's covered call", "Bullish", [[1, "c", 0.8, 2], [-1, "c", 0.3]]),
  call_calendar: G("Call calendar spread", "Bullish", [[-1, "c", 0.4], [1, "c", {s: 0}, 1]]),
  call_butterfly: G("Call butterfly", "Bullish", [[1, "c", 0.5], [-2, "c", 0.36], [1, "c", {m: [0, 1, 1]}]]),
  big_lizard: G("Big lizard", "Bullish", [[-1, "p", 0.5], [-1, "c", {s: 0}], [1, "c", 0.36]]),
  covered_put: G("Covered put", "Bearish", [[-100, "s"], [-1, "p", 0.7]]),
  long_put_vert: G("Long put vertical spread", "Bearish", [[1, "p", 0.4], [-1, "p", 0.6]]),
  put_zebra: G("Put ZEBRA", "Bearish", [[2, "p", 0.3], [-1, "p", 0.5]]),
  pmcp: G("Poor man's covered put", "Bearish", [[1, "p", 0.2, 2], [-1, "p", 0.7]]),
  put_calendar: G("Put calendar spread", "Bearish", [[-1, "p", 0.6], [1, "p", {s: 0}, 1]]),
  put_butterfly: G("Put butterfly", "Bearish", [[1, "p", 0.5], [-2, "p", 0.64], [1, "p", {m: [0, 1, 1]}]]),
  rev_big_lizard: G("Reverse big lizard", "Bearish", [[-1, "c", 0.5], [-1, "p", {s: 0}], [1, "p", 0.64]]),
  put_ratio: G("Put front-ratio spread", "Omnidirectional", [[1, "p", 0.65], [-2, "p", 0.78]]),
  call_ratio: G("Call front-ratio spread", "Omnidirectional", [[1, "c", 0.35], [-2, "c", 0.22]]),
  put_bwb: G("Put broken wing butterfly", "Omnidirectional", [[1, "p", 0.5], [-2, "p", 0.62], [1, "p", {m: [0, 1, 2]}]]),
  call_bwb: G("Call broken wing butterfly", "Omnidirectional", [[1, "c", 0.5], [-2, "c", 0.38], [1, "c", {m: [0, 1, 2]}]]),
  call_heart: G("Call broken heart butterfly", "Omnidirectional", [[1, "c", 0.42], [-1, "c", 0.36], [-1, "c", 0.22], [1, "c", {m: [0, 1, 2, 2]}]]),
  put_heart: G("Put broken heart butterfly", "Omnidirectional", [[1, "p", 0.58], [-1, "p", 0.64], [-1, "p", 0.78], [1, "p", {m: [0, 1, 2, 2]}]]),
  short_strangle: G("Short strangle", "Neutral", [[-1, "p", 0.84], [-1, "c", 0.16]]),
  short_straddle: G("Short straddle", "Neutral", [[-1, "p", 0.5], [-1, "c", {s: 0}]]),
  iron_condor: G("Iron condor", "Neutral", [[-1, "p", 0.8], [1, "p", 0.88], [-1, "c", 0.2], [1, "c", {m: [1, 0, 1, 2]}]]),
  dyn_condor: G("Dynamic width iron condor", "Neutral", [[-1, "p", 0.8], [1, "p", 0.92], [-1, "c", 0.2], [1, "c", 0.08]]),
  iron_fly: G("Iron fly", "Neutral", [[-1, "p", 0.5], [-1, "c", {s: 0}], [1, "p", 0.8], [1, "c", {m: [2, 0, 1, 0]}]]),
  short_put: G("Short naked put", "Neutral to bullish", [[-1, "p", 0.7]]),
  short_put_vert: G("Short put vertical spread", "Neutral to bullish", [[-1, "p", 0.7], [1, "p", 0.82]]),
  jade_lizard: G("Jade lizard", "Neutral to bullish", [[-1, "p", 0.75], [-1, "c", 0.25], [1, "c", 0.18]]),
  short_call: G("Short naked call", "Neutral to bearish", [[-1, "c", 0.3]]),
  short_call_vert: G("Short call vertical spread", "Neutral to bearish", [[-1, "c", 0.3], [1, "c", 0.18]]),
  rev_jade: G("Reverse jade lizard", "Neutral to bearish", [[-1, "c", 0.25], [-1, "p", 0.75], [1, "p", 0.82]]),
  long_call: G("Long call", "Basic", [[1, "c", 0.5]]), long_put: G("Long put", "Basic", [[1, "p", 0.5]]),
  long_straddle: G("Long straddle", "Basic", [[1, "p", 0.5], [1, "c", {s: 0}]]), long_strangle: G("Long strangle", "Basic", [[1, "p", 0.75], [1, "c", 0.25]]),
  risk_reversal: G("Risk reversal (sell put, buy call)", "Basic", [[-1, "p", 0.75], [1, "c", 0.25]]),
};
if (!TPL[DES.tpl]) DES.tpl = "long_call_vert";
const expOf = (d, x) => (d.exps || []).find(e => e.exp === x);
function nearest(e, delta) { const rs = e.rows.filter(r => r.d && r.iv); return rs.length ? rs.reduce((b, r) => Math.abs(r.d - delta) < Math.abs(b.d - delta) ? r : b) : e.rows[Math.floor(e.rows.length / 2)]; }
const rowK = (e, k) => e.rows.reduce((b, r) => Math.abs(r.k - k) < Math.abs(b.k - k) ? r : b);
function legFrom(d, e, k, type, qty) {
  const r = e.rows.find(r => r.k === k) || rowK(e, k), q = type === "c" ? r.c : r.p;
  return {qty, type, exp: e.exp, k: r.k, price: q.mid ?? (ok(q.bid) && ok(q.ask) ? (q.bid + q.ask) / 2 : 0), iv: r.iv || q.iv || e.atm || d.iv || 30, bid: q.bid, ask: q.ask};
}
function laterExp(ex, i, off) {
  if (!off) return ex[i];
  if (off === 1) return ex[Math.min(i + 2, ex.length - 1)];
  const want = ex[i].dte + 120; return ex.slice(i + 1).reduce((b, e) => !b || Math.abs(e.dte - want) < Math.abs(b.dte - want) ? e : b, null) || ex[i];
}
function applyTpl(d) {
  const ex = d.exps || [], i = Math.max(0, ex.findIndex(e => e.exp === DES.exp)), t = TPL[DES.tpl], ks = [];
  if (!t) return;
  DES.legs = t.legs.map(([qty, type, sel, off]) => {
    if (type === "s") { ks.push(d.spot); return {qty, type, price: d.spot}; }
    const e = laterExp(ex, i, off || 0);
    const want = typeof sel === "number" ? nearest(e, sel).k : sel.s != null ? ks[sel.s] : ks[sel.m[3] ?? sel.m[1]] + sel.m[2] * (ks[sel.m[1]] - ks[sel.m[0]]);
    const k = rowK(e, want).k; ks.push(k); return legFrom(d, e, k, type, qty); });
}
/* Value of the whole position (dollars) with the stock at s, `days` from now, volatility shifted by dv points. */
function valueAt(d, legs, s, days, dv = 0) {
  return legs.reduce((sum, L) => {
    if (L.type === "s") return sum + L.qty * s;
    const e = expOf(d, L.exp); if (!e) return sum;
    const t = Math.max(e.dte - days, 0) / 365;
    const fwd = t > 0 ? s * Math.pow(e.fwd / d.spot, t / (e.dte / 365 || 1)) : s;        // carry shrinks to nothing at expiration
    return sum + L.qty * 100 * black(L.type === "c" ? 1 : -1, fwd, L.k, t, (L.iv + dv) / 100, Math.exp(-RATE * t));
  }, 0);
}
function analyse(d, legs) {
  const cost = legs.reduce((s, L) => s + L.qty * (L.type === "s" ? 1 : 100) * L.price, 0);          // + = you pay
  const opts = legs.filter(L => L.type !== "s").map(L => expOf(d, L.exp)).filter(Boolean);
  if (!opts.length && !legs.length) return null;
  const h = opts.length ? Math.min(...opts.map(e => e.dte)) : 30, he = opts.find(e => e.dte === h), iv = ((he && he.atm) || d.iv || 30) / 100, T = Math.max(h, 0.5) / 365, sd = iv * Math.sqrt(T);
  const lo = d.spot * Math.exp(-3.2 * sd), hi = d.spot * Math.exp(3.2 * sd), N = 400, xs = [], atExp = [], today = [];
  for (let i = 0; i <= N; i++) { const s = lo + (hi - lo) * i / N; xs.push(s); atExp.push(valueAt(d, legs, s, h) - cost); today.push(valueAt(d, legs, s, 0) - cost); }
  const far = s => valueAt(d, legs, s, h) - cost, dnEnd = far(0.0001), size = legs.reduce((n, L) => n + Math.abs(L.qty) * (L.type === "s" ? 1 : 100), 0);
  const upSlope = (far(d.spot * 20) - far(d.spot * 10)) / (d.spot * 10), open = Math.abs(upSlope) > 0.02 * size;      // dollars per $1 far above every strike
  const maxP = open && upSlope > 0 ? Infinity : Math.max(...atExp, dnEnd), maxL = open && upSlope < 0 ? -Infinity : Math.min(...atExp, dnEnd);
  const be = []; for (let i = 1; i <= N; i++) if ((atExp[i - 1] < 0) !== (atExp[i] < 0)) be.push(xs[i - 1] + (xs[i] - xs[i - 1]) * (0 - atExp[i - 1]) / (atExp[i] - atExp[i - 1]));
  const F = he ? he.fwd : d.spot, cdf = k => k <= 0 ? 0 : Ncdf((Math.log(k / F) + sd * sd / 2) / sd);      // chance the stock ends below k
  const edges = [0, ...be, Infinity]; let pop = 0;
  for (let i = 0; i < edges.length - 1; i++) { const a = edges[i], b = edges[i + 1], m = b === Infinity ? Math.max(a * 1.5, d.spot * 5) : (a + b) / 2;
    if (far(m || 0.0001) > 0) pop += (b === Infinity ? 1 : cdf(b)) - cdf(a); }
  const v0 = valueAt(d, legs, d.spot, 0), ds = d.spot * 0.005;
  const g = {delta: (valueAt(d, legs, d.spot + ds, 0) - valueAt(d, legs, d.spot - ds, 0)) / (2 * ds), gamma: (valueAt(d, legs, d.spot + ds, 0) - 2 * v0 + valueAt(d, legs, d.spot - ds, 0)) / (ds * ds),
    theta: valueAt(d, legs, d.spot, 1) - v0, vega: valueAt(d, legs, d.spot, 0, 1) - v0};
  return {cost, h, xs, atExp, today, maxP, maxL, be, pop: pop * 100, g, model: v0, sdMove: sd * 100};
}
function pageDes(d) {
  const el = $("#dzBody"), ex = d.exps || [];
  if (!ex.length) { el.innerHTML = card("Position designer", "", '<div class="muted dz-empty">No option chain: Yahoo lists no options for this ticker, or the request failed.</div>'); return; }
  if (!DES.exp || !expOf(d, DES.exp)) DES.exp = (ex.filter(e => e.dte >= 25)[0] || ex[ex.length - 1]).exp;
  if (!DES.legs) { if (DES.tpl === "custom") DES.tpl = "long_call_vert"; applyTpl(d); }
  const groups = [...new Set(Object.values(TPL).map(t => t.g))];
  el.innerHTML = `<div class="filters" style="margin-bottom:12px"><label>Start from<select id="dsTpl">${DES.tpl === "custom" ? '<option value="custom" selected>Custom position</option>' : ""}${groups.map(g => `<optgroup label="${esc(g)}">${Object.entries(TPL).filter(([, v]) => v.g === g).map(([k, v]) => `<option value="${k}"${k === DES.tpl ? " selected" : ""}>${esc(v.n)}</option>`).join("")}</optgroup>`).join("")}</select></label>
    <label>Expiration<select id="dsExp">${ex.map(e => `<option value="${e.exp}"${e.exp === DES.exp ? " selected" : ""}>${e.exp} (${e.dte}d)</option>`).join("")}</select></label>
    <button class="btn sm" id="dsStock">Add 100 shares</button><button class="btn sm" id="dsHedge" title="Add or resize a share position so the whole thing has no delta">Delta-hedge with shares</button><div class="muted itm-status">Nothing here places an order.</div></div>
    ${card("Legs", "prices start at the middle of bid and ask; type over them to test your own fill", '<div class="tablewrap"><table class="grid" id="dsLegs"></table></div>')}
    <div class="card mstats dz-stats" id="dsSum"></div>
    ${card("Profit and loss", "", '<div id="dsPay"></div><p class="hint" id="dsNote"></p>')}
    <div id="desChart"></div>`;
  if (window.DESCHART) window.DESCHART.designerChart($("#desChart"), d.t, () => DES.legs);      // candles under the trade (static/deschart.js)
  $("#dsTpl").onchange = e => { DES.tpl = e.target.value; store.set("des_tpl", DES.tpl); applyTpl(d); pageDes(d); };
  $("#dsExp").onchange = e => { DES.exp = e.target.value; applyTpl(d); pageDes(d); };
  $("#dsStock").onclick = () => { DES.legs.push({qty: 100, type: "s", price: d.spot}); pageDes(d); };

  $("#dsHedge").onclick = () => { const opts = DES.legs.filter(L => L.type !== "s"), a0 = opts.length ? analyse(d, opts) : null; if (!a0) return;
    DES.legs = opts; const n = -Math.round(a0.g.delta); if (n) DES.legs.push({qty: n, type: "s", price: d.spot}); pageDes(d); };
  $("#dsLegs").innerHTML = `<thead><tr><th class="l">Buy / sell</th><th>Quantity</th><th class="l">Type</th><th class="l">Expiration</th><th>Strike</th><th>Price</th><th>Bid × ask</th><th>IV</th><th></th></tr></thead><tbody>` +
    DES.legs.map((L, i) => { const e = L.type === "s" ? null : expOf(d, L.exp);
      return `<tr data-i="${i}"><td class="l"><select data-f="side"><option value="1"${L.qty > 0 ? " selected" : ""}>Buy</option><option value="-1"${L.qty < 0 ? " selected" : ""}>Sell</option></select></td>
      <td><input type="number" data-f="qty" min="1" step="1" value="${Math.abs(L.qty)}" style="width:70px"></td>
      <td class="l">${L.type === "s" ? "Shares" : `<select data-f="type"><option value="c"${L.type === "c" ? " selected" : ""}>Call</option><option value="p"${L.type === "p" ? " selected" : ""}>Put</option></select>`}</td>
      <td class="l">${e ? `<select data-f="exp">${ex.map(x => `<option value="${x.exp}"${x.exp === L.exp ? " selected" : ""}>${x.exp} (${x.dte}d)</option>`).join("")}</select>` : "–"}</td>
      <td>${e ? `<select data-f="k">${e.rows.map(r => `<option value="${r.k}"${r.k === L.k ? " selected" : ""}>${num(r.k, r.k % 1 ? 2 : 0)}${r.d ? ` · ${num(L.type === "c" ? r.d : r.d - 1, 2)}Δ` : ""}</option>`).join("")}</select>` : "–"}</td>
      <td><input type="number" data-f="price" step="0.01" min="0" value="${Number(L.price).toFixed(2)}" style="width:86px"></td>
      <td>${e ? `${num(L.bid, 2)} × ${num(L.ask, 2)}` : "–"}</td><td>${e ? num(L.iv, 1) + "%" : "–"}</td><td><button class="btn sm" data-f="rm" title="Remove this leg">✕</button></td></tr>`; }).join("") + "</tbody>";
  $$("#dsLegs [data-f]").forEach(inp => { const i = +inp.closest("tr").dataset.i, f = inp.dataset.f, L = DES.legs[i];
    const h = () => { if (f === "rm") DES.legs.splice(i, 1);
      else if (f === "side") L.qty = Math.abs(L.qty) * +inp.value;
      else if (f === "qty") L.qty = Math.sign(L.qty || 1) * Math.max(1, Math.round(+inp.value || 1));
      else if (f === "price") { L.price = Math.max(0, +inp.value || 0); return summary(d); }
      else { const e = expOf(d, f === "exp" ? inp.value : L.exp), k = f === "k" ? +inp.value : (e.rows.find(r => r.k === L.k) || nearest(e, 0.5)).k;
        DES.legs[i] = legFrom(d, e, k, f === "type" ? inp.value : L.type, L.qty); }
      pageDes(d); };
    if (f === "rm") inp.onclick = h; else inp.onchange = h; });
  summary(d);
}
function summary(d) {
  const a = DES.legs.length ? analyse(d, DES.legs) : null, usd = v => v === Infinity || v === -Infinity ? "Unlimited" : (v < 0 ? "−$" : "$") + num(Math.abs(v), 0);
  if (!a) { $("#dsSum").innerHTML = '<div class="muted">Add a leg.</div>'; $("#dsPay").innerHTML = ""; return; }
  $("#dsSum").innerHTML = [stat(a.cost >= 0 ? "You pay" : "You receive", "$" + num(Math.abs(a.cost), 0), a.cost >= 0 ? "net debit" : "net credit"),
    stat("Most you can make", `<span class="pos">${usd(a.maxP)}</span>`, `at the ${a.h}-day expiration`), stat("Most you can lose", `<span class="neg">${usd(a.maxL)}</span>`, a.maxL === -Infinity ? "undefined risk" : "defined risk"),
    stat("Breakeven", a.be.length ? a.be.map(b => "$" + num(b, 2)).join(" · ") : "–", a.be.length ? a.be.map(b => sgn((b / d.spot - 1) * 100, 1)).join(" · ") + " from here" : "none in range"),
    stat("Chance of a profit", num(a.pop, 0) + "%", `at expiration, from ${num(a.sdMove, 1)}% implied move`),
    stat("Greeks", `Δ ${num(a.g.delta, 0)}`, `gamma ${num(a.g.gamma, 2)} · theta ${num(a.g.theta, 0)}/day · vega ${num(a.g.vega, 0)}`)].join("");
  plot($("#dsPay"), {x: {label: "Stock price", fmt: v => "$" + num(v, v < 20 ? 1 : 0)}, y: {fmt: v => (v < 0 ? "−$" : "$") + num(Math.abs(v), 0), zero: true}, h: 320, series: [
    {name: `At expiration (${a.h} days)`, pts: a.xs.map((x, i) => [x, a.atExp[i]])}, {name: "Today", pts: a.xs.map((x, i) => [x, a.today[i]]), color: "var(--ink-2)", dash: "5 4"}],
    vlines: [{x: d.spot, label: "now $" + num(d.spot, 2)}, ...a.be.map(b => ({x: b, color: "#f5a742"}))]});
  $("#dsNote").innerHTML = `Delta is the dollar change for a $1 move in the stock; theta is the change over one day; vega for 1 point of implied volatility. The chance of a profit assumes a lognormal move at the first expiration's implied volatility and ignores early exercise, fills and fees. ` +
    (Math.abs(a.model - a.cost) > Math.max(5, Math.abs(a.cost) * 0.03) ? "Your prices differ from the model's value of the position, so the Today line does not start at zero." : "");
}

// ------------------------------------------------------------------ wiring
function toDesigner(t, legs) { D.t = t; $("#dzT").value = t; store.set("dash_t", t); window.showTab("options"); load(false).then(() => { if (legs && cur()) { DES.legs = legs; DES.tpl = "custom"; pageDes(cur()); } }); }
const sec = $("#tab-options");
if (sec) {
  $("#dzT").value = D.t;
  $("#dzGo").onclick = () => load(true);
  $("#dzT").addEventListener("keydown", e => { if (e.key === "Enter") load(true); });
  $$('.tabs button[data-tab="options"]').forEach(b => b.addEventListener("click", () => { if (!cur()) load(false); else render(); }));
  if (sec.classList.contains("active")) load(false);
}
window.DASH = {D, DES, TPL, analyse, valueAt, black, plot, load, render, toDesigner, stat, card};
})();