/* DoomTerminal - dashboard logic (vanilla JS, no build step). */
(() => {
"use strict";

// ------------------------------------------------------------------ utils
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num = (x, d = 1) => {
  if (!Number.isInteger(d) || d < 0 || d > 20) d = Number.isFinite(+d) ? Math.max(0, Math.min(20, Math.trunc(+d))) : 1;
  if (x == null || !(typeof x === "number" ? Number.isFinite(x) : Number.isFinite(+x))) return "–";
  const v = Math.abs(x) < 0.5 * Math.pow(10, -d) ? 0 : Number(x);
  return v.toLocaleString(undefined, {minimumFractionDigits: d, maximumFractionDigits: d});
};
const pct = (x, d = 1) => {
  if (x == null || isNaN(x)) return "–";
  if (Math.abs(x) < 0.5 * Math.pow(10, -d)) x = 0;
  return `<span class="${x > 0 ? "pos" : x < 0 ? "neg" : ""}">${x > 0 ? "+" : ""}${num(x, d)}%</span>`;
};
const fmtBig = v => v == null ? "–" : Math.abs(v) >= 1e9 ? `${num(v / 1e9, 2)}B` : Math.abs(v) >= 1e6 ? `${num(v / 1e6, 1)}M` : num(v, 0);
const money = x => x == null ? "–" : x >= 1000 ? `$${num(x / 1000, 1)}B` : `$${num(x, x < 10 ? 1 : 0)}M`;
const usd0 = v => v == null ? "–" : (v < 0 ? "−$" : "$") + num(Math.abs(v), 0);
const badge = (txt, cls) => cls ? `<span class="badge ${cls}">${esc(txt)}</span>` : esc(txt);
// the market picked in the Markets menu (scanner/markets.py), from /api/market.js
const MKT = window.MKT || {id: "us", name: "US Stock Market", stocks: true, tabs: null, bench: [], source: "Yahoo Finance", unit: "shares", all: []};
const NOUN = MKT.stocks ? "stocks" : "symbols", US = MKT.id === "us", PRE = "ss2_" + (US ? "" : MKT.id + "_");          // each market remembers its own filters and tab
// prices: 2 decimals for stocks; more for currency pairs and small coins
const px = x => x == null || isNaN(x) ? "–" : num(x, MKT.stocks || Math.abs(x) >= 10 ? 2 : Math.abs(x) >= 0.01 ? 4 : 8);
const store = {
  get(k, d) { try { const v = localStorage.getItem(PRE + k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(PRE + k, JSON.stringify(v)); } catch {} },
};
async function api(path, body) {
  const opt = body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)};
  const r = await fetch(path, opt);
  return r.json();
}
function toast(msg, ms = 2600) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => t.hidden = true, ms);
}
function cssVar(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); }
const plot = (el, cfg) => window.DASH.plot(el, cfg);          // the SVG line / bar chart from options.js
const stat = (k, v, s = "", col) => `<div class="stat"><div class="k">${k}</div><div class="v"${col ? ` style="color:var(${col})"` : ""}>${v}</div><div class="s">${s}</div></div>`;

// ------------------------------------------------------------------ state
const RANKS = [["m1", "1M"], ["m3", "3M"], ["m6", "6M"], ["y1", "12M"], ["mom", "12-1"], ["dvol_m", "$ volume"]];
const BASE_F = {minPrice: MKT.stocks ? 5 : null, minDvol: MKT.stocks ? 1 : null, maxFromHigh: null, stage: "", industry: "", q: ""};
const S = {
  data: null, rows: [], filtered: [], f: Object.assign({}, BASE_F, store.get("filters", {})),
  view: store.get("view", "ranks"),                         // "ranks" or "stage": the two Screens chips
  ranks: store.get("ranks", ["m3", "m6"]), sort: store.get("sort", ["rank", -1]),
  settings: null, status: null, selected: null, extra: {},
};
let SORTED_ROWS = null, SORTED_SOURCE = null, SORTED_KEY = "";
if (!S.f || typeof S.f !== "object" || Array.isArray(S.f)) S.f = Object.assign({}, BASE_F);
for (const k of ["minPrice", "minDvol", "maxFromHigh"]) if (S.f[k] != null && !Number.isFinite(+S.f[k])) S.f[k] = BASE_F[k];
for (const k of ["stage", "industry", "q"]) if (typeof S.f[k] !== "string") S.f[k] = BASE_F[k];
// saved browser state is untrusted input: fall back to defaults if it has the wrong shape
if (!Array.isArray(S.ranks)) S.ranks = ["m3", "m6"];
if (!Array.isArray(S.sort) || S.sort.length !== 2) S.sort = ["rank", -1];
if (S.view !== "ranks" && S.view !== "stage") S.view = "ranks";

// ------------------------------------------------------------------ tabs
$$(".tabs button").forEach(b => b.onclick = () => b.dataset.href ? (location.href = b.dataset.href) : showTab(b.dataset.tab));
function showTab(t) {
  if (!$("#tab-" + t) || (MKT.tabs && t !== "settings" && !MKT.tabs.includes(t))) t = (MKT.tabs || []).find(x => x !== "notes" && $("#tab-" + x)) || "screens";
  $$(".tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === t));
  $$(".tab").forEach(s => s.classList.toggle("active", s.id === "tab-" + t));
  store.set("tab", t);
  if (t === "market") renderMarket();
  if (t === "insiders") loadInsiders();
  if (t === "value") window.VALUE?.show();
  if (t === "obb") window.OBBTAB?.show();
  if (t === "vol") window.VOLTAB?.show();
  if (t === "tv") window.TVTAB?.show();
  if (t === "screens" || t === "settings") tvState();      // Television may have been started or stopped since the page loaded
  if (t === "credit") loadCredit();
  if (t === "portfolio") loadPortfolio();
  if (t === "calendar" && !CALDATA) loadCalendar();
  if (MKT.bot && t !== "settings" && t !== "tv") window.BOT?.show(t);          // DoomBot tabs (bot.js)
}
window.showTab = showTab;

// ------------------------------------------------------------------ data
async function loadResults() {
  try { S.data = await api("/api/results"); } catch (e) { S.data = {rows: [], error: String(e)}; }
  if (!S.data || typeof S.data !== "object" || Array.isArray(S.data)) S.data = {};
  S.rows = Array.isArray(S.data.rows) ? S.data.rows.filter(r => r && typeof r === "object" && !Array.isArray(r)) : [];
  S.rows.forEach(r => { r.stage_ord = r.st && Number.isFinite(+r.st.ord) ? +r.st.ord + Math.min(+r.st.days || 0, 999) / 1000 : null; r.st_days = Number.isFinite(+r.st?.days) ? +r.st.days : null; r.st_slope = Number.isFinite(+r.st?.ma_slope) ? +r.st.ma_slope : null; r.st_ext = Number.isFinite(+r.st?.ext) ? +r.st.ext : null; r.st_res = Number.isFinite(+r.st?.to_resistance) ? +r.st.to_resistance : null; });
  computeRank();
  const inds = [...new Set(S.rows.map(r => r.industry).filter(Boolean))].sort();
  $('[data-f="industry"]').innerHTML = `<option value="">All</option>` + inds.map(i => `<option${i === S.f.industry ? " selected" : ""}>${esc(i)}</option>`).join("");
  const g = S.data.generated;
  $("#genInfo").textContent = g ? `Last scan ${new Date(g).toLocaleString()} · ${S.rows.length.toLocaleString()} ${NOUN} · ${S.settings?.mock ? "demo data" : esc(MKT.source)}` : "No scan yet";
  if (MKT.bot) $("#genInfo").textContent = "DoomBot: an AI agent proposes strategies, and each one is tested against shuffled histories";
  renderScreens(); renderMarket();
  if (INS.data && $("#tab-insiders").classList.contains("active")) renderInsiders();
  if (CALDATA) { renderCalendar(); renderEventStrip(); }
}
function computeRank() {             // the average of the ticked 1-99 ranks
  SORTED_ROWS = null;
  const ks = S.ranks.length ? S.ranks : ["m3"];
  S.rows.forEach(r => { const v = ks.map(k => r["r_" + k]).filter(x => x != null && Number.isFinite(+x)); r.rank = v.length === ks.length ? v.reduce((a, b) => a + +b, 0) / v.length : null; });
}

// ------------------------------------------------------------------ screens
const STAGE_CLS = {"1": "b", "2A": "g", "2": "g", "3": "w", "4": "r"};
const stageTag = st => st ? `<span class="tag ${STAGE_CLS[st.stage] || "w"}" title="${esc(st.name || "Stage") } · ${num(st.days, 0)} sessions · 150-day SMA ${num(st.ma_slope, 1)}% over 20 sessions">${esc(st.stage || "?")}</span>` : `<span class="muted" title="Needs about 8 months of prices">–</span>`;
const maDots = st => st ? [50, 100, 150, 200].map(k => { const a = st.above["s" + k]; return `<span class="ma ${a == null ? "" : a ? "y" : "n"}" title="${a == null ? "No" : a ? "Above the" : "Below the"} ${k}-day SMA">${k}</span>`; }).join("") : "";
// stocks: the ticker with its industry underneath; other markets: the name (Gold, EUR/USD, BTC) with the symbol and group underneath
const tkCell = r => MKT.stocks ? `<td class="l"><div class="tk">${esc(r.t)}</div><div class="nm" title="${esc(r.name)}">${esc(r.industry || "")}</div></td>`
  : `<td class="l"><div class="tk">${esc(r.name || r.t)}</div><div class="nm">${esc(r.t)} · ${esc(r.sector || "")}</div></td>`;
const COLS = {
  ranks: [
    {k: MKT.stocks ? "t" : "name", l: MKT.stocks ? "Ticker" : "Name", cls: "l", cell: tkCell},
    {k: "rank", l: "Rank", tip: "Average of the ticked 1–99 ranks against every stock in the scan (99 = best)", cell: r => `<td><span class="score"><i style="width:${Math.round((Number.isFinite(+r.rank) ? r.rank : 0) / 100 * 36)}px"></i>${num(r.rank, 0)}</span></td>`},
    ...RANKS.map(([k, l]) => ({k: "r_" + k, l: l + " rank", tip: `1–99 rank of the ${l === "$ volume" ? "20-day average dollar volume" : l + " return"}`, cell: r => `<td>${num(r["r_" + k], 0)}</td>`})),
    {k: "price", l: "Price", cell: r => `<td>${px(r.price)}</td>`}, {k: "chg", l: "Day", cell: r => `<td>${pct(r.chg)}</td>`},
    {k: "w1", l: "1W", cell: r => `<td>${pct(r.w1, 0)}</td>`}, {k: "m1", l: "1M", cell: r => `<td>${pct(r.m1, 0)}</td>`}, {k: "m3", l: "3M", cell: r => `<td>${pct(r.m3, 0)}</td>`},
    {k: "m6", l: "6M", cell: r => `<td>${pct(r.m6, 0)}</td>`}, {k: "y1", l: "12M", cell: r => `<td>${pct(r.y1, 0)}</td>`},
    {k: "dvol_m", l: "$ vol / day", cell: r => `<td>${money(r.dvol_m)}</td>`}, {k: "mcap_b", l: "Mkt cap", cell: r => `<td>${r.mcap_b ? "$" + num(r.mcap_b, 1) + "B" : "–"}</td>`},
    {k: "from_high", l: "Off high", tip: "% below the 52-week high", cell: r => `<td>${r.from_high == null ? "–" : num(r.from_high, 1) + "%"}</td>`},
    {k: "stage_ord", l: "Stage", cell: r => `<td>${stageTag(r.st)}</td>`},
  ],
  stage: [
    {k: MKT.stocks ? "t" : "name", l: MKT.stocks ? "Ticker" : "Name", cls: "l", cell: tkCell},
    {k: "stage_ord", l: "Stage", tip: "Early Stage 2 first, then 1, 2, 3, 4; newest first within a stage", cell: r => `<td>${stageTag(r.st)} <span class="muted">${esc((r.st?.name || "").split(" · ")[1] || "")}</span></td>`},
    {k: "st_days", l: "Sessions", tip: "Sessions in a row in this stage", cell: r => `<td>${r.st_days ?? "–"}</td>`},
    {k: "st_slope", l: "150d slope", tip: "% change of the 150-day SMA over 20 sessions", cell: r => `<td>${pct(r.st_slope)}</td>`},
    {k: "st_ext", l: "vs 150d", tip: "Price above or below the 150-day SMA", cell: r => `<td>${pct(r.st_ext)}</td>`},
    {k: "st_res", l: "To 6M high", tip: "Distance to the six-month high (the top of the base)", cell: r => `<td>${r.st_res == null ? "–" : num(r.st_res, 1) + "%"}</td>`},
    {k: "ma", l: "Above SMAs", cls: "l", sort: false, cell: r => `<td class="l">${maDots(r.st)}</td>`},
    {k: "price", l: "Price", cell: r => `<td>${px(r.price)}</td>`}, {k: "chg", l: "Day", cell: r => `<td>${pct(r.chg)}</td>`},
    {k: "m3", l: "3M", cell: r => `<td>${pct(r.m3, 0)}</td>`}, {k: "m6", l: "6M", cell: r => `<td>${pct(r.m6, 0)}</td>`},
    {k: "dvol_m", l: "$ vol / day", cell: r => `<td>${money(r.dvol_m)}</td>`},
    {k: "from_high", l: "Off high", cell: r => `<td>${r.from_high == null ? "–" : num(r.from_high, 1) + "%"}</td>`},
  ],
};
if (!MKT.stocks) COLS.ranks = COLS.ranks.filter(c => c.k !== "mcap_b");
function setView(v) {
  S.view = v; store.set("view", v);
  S.sort = v === "stage" ? ["stage_ord", 1] : ["rank", -1]; store.set("sort", S.sort);
  if (v === "stage" && !S.f.stage) S.f.stage = "1,2A";
  if (v !== "stage") S.f.stage = "";
  store.set("filters", S.f); syncFilters(); renderScreens();
}
function syncFilters() {
  $$("#filters [data-f]").forEach(el => { const v = S.f[el.dataset.f]; el.value = v ?? ""; });
  $("#stageSel").hidden = S.view !== "stage"; $("#rankBox").hidden = S.view !== "ranks";
  $("#presets").innerHTML = [["ranks", "Ranks", "Every stock ranked 1–99 on the measures you tick"], ["stage", "Stage Analysis", "Stage 1 bases and early Stage 2 advances on daily bars"]]
    .map(([id, l, tip]) => `<button class="chip ${S.view === id ? "on" : ""}" data-v="${id}" title="${tip}">${l}</button>`).join("");
  $$("#presets .chip").forEach(b => b.onclick = () => setView(b.dataset.v));
  $("#rankUse").innerHTML = RANKS.map(([k, l]) => `<label class="chk"><input type="checkbox" data-r="${k}"${S.ranks.includes(k) ? " checked" : ""}> ${l}</label>`).join("");
  $$("#rankUse input").forEach(c => c.onchange = () => { S.ranks = $$("#rankUse input:checked").map(x => x.dataset.r); store.set("ranks", S.ranks); computeRank(); renderScreens(); });
  $("#screensHint").innerHTML = S.view === "stage"
    ? "Stage analysis on <b>daily</b> bars: the 150-day simple moving average (about 30 weeks) and how the 50 / 100 / 150 / 200-day averages are stacked. 1 = basing, 2 = advancing (2A = the advance began within 40 sessions and is no more than 25% above the 150-day), 3 = topping, 4 = declining. The thresholds are plain approximations in <code>scanner/stage.py</code>: always look at the chart."
    : "Tick one rank to list the stocks highest on it, or several to rank by their average. Each rank is a 1–99 percentile against every stock in your scan: returns over 1, 3, 6 and 12 months, 12-1 (12 months ago to 1 month ago), and average dollar volume.";
}
let filterRenderTimer = null;
$$("#filters [data-f]").forEach(el => el.oninput = () => {
  const k = el.dataset.f; S.f[k] = el.type === "number" ? (el.value === "" ? null : +el.value) : el.value;
  store.set("filters", S.f);
  if (k === "q" && S.rows.length > 1000) { clearTimeout(filterRenderTimer); filterRenderTimer = setTimeout(() => { filterRenderTimer = null; renderScreens(); }, 40); }
  else renderScreens();
});
function passes(r) {
  const f = S.f;
  if (f.minPrice != null && !(r.price >= f.minPrice)) return false;
  if (f.minDvol != null && !(r.dvol_m >= f.minDvol)) return false;
  if (f.maxFromHigh != null && !(r.from_high <= f.maxFromHigh)) return false;
  if (S.view === "stage" && !r.st) return false;
  if (typeof f.stage === "string" && f.stage && !f.stage.split(",").includes(r.st?.stage)) return false;
  if (typeof f.industry === "string" && f.industry && r.industry !== f.industry) return false;
  if (typeof f.q === "string" && f.q) { const q = f.q.toLowerCase(), t = typeof r.t === "string" ? r.t : "", name = typeof r.name === "string" ? r.name : ""; if (!t.toLowerCase().includes(q) && !name.toLowerCase().includes(q)) return false; }
  return true;
}
function renderScreens() {
  const has = S.rows.length > 0;
  $("#emptyScreens").hidden = has; $("#tblScreens").parentElement.hidden = !has;
  if (!has) { $("#count").textContent = ""; return; }
  const [sk, sd] = S.sort, cols = COLS[S.view];
  const sortKey = `${sk}:${sd}`;
  if (!SORTED_ROWS || SORTED_SOURCE !== S.rows || SORTED_KEY !== sortKey) {
    SORTED_SOURCE = S.rows; SORTED_KEY = sortKey; SORTED_ROWS = [...S.rows];
    const first = SORTED_ROWS.find(r => r[sk] != null)?.[sk];
    if (typeof first === "string") SORTED_ROWS.sort((a, b) => { const x = a[sk], y = b[sk]; return x == null ? y == null ? 0 : 1 : y == null ? -1 : sd * String(x).localeCompare(String(y)); });
    else SORTED_ROWS.sort((a, b) => { const x = a[sk], y = b[sk], xn = x != null && Number.isFinite(+x), yn = y != null && Number.isFinite(+y); return !xn ? yn ? 1 : 0 : !yn ? -1 : sd * (+x - +y); });
  }
  S.filtered = SORTED_ROWS.filter(passes);
  const shown = S.filtered.slice(0, 500);
  $("#count").innerHTML = `<b>${S.filtered.length.toLocaleString()}</b> matches of ${S.rows.length.toLocaleString()} ${NOUN}` + (S.filtered.length > 500 ? " · showing the top 500" : "");
  if (S.view === "stage") {         // how the whole scan splits across the stages
    const k = {"1": 0, "2": 0, "3": 0, "4": 0}; let n = 0;
    S.rows.forEach(r => { if (r.st) { k[r.st.stage === "2A" ? "2" : r.st.stage]++; n++; } });
    if (n) $("#count").innerHTML += " · whole scan: " + ["1", "2", "3", "4"].map(x => `<span class="tag ${STAGE_CLS[x]}" title="Share of stocks in Stage ${x}">${x}: ${Math.round(k[x] / n * 100)}%</span>`).join(" ");
  }
  $("#tblScreens").innerHTML = "<thead><tr><th>#</th>" + cols.map(c => `<th class="${c.cls || ""}" data-k="${c.k}" ${c.tip ? `title="${esc(c.tip)}"` : ""}>${c.l}${sk === c.k ? `<span class="arr">${sd < 0 ? " ▼" : " ▲"}</span>` : ""}</th>`).join("") + "</tr></thead><tbody>" +
    shown.map((r, i) => `<tr data-t="${esc(r.t)}" class="${S.selected === r.t ? "sel" : ""}"><td class="muted">${i + 1}</td>${cols.map(c => c.cell(r)).join("")}</tr>`).join("") + "</tbody>";
  $$("#tblScreens th[data-k]").forEach(th => { const c = cols.find(x => x.k === th.dataset.k); if (!c || c.sort === false) return;
    th.onclick = () => { S.sort = [c.k, S.sort[0] === c.k ? -S.sort[1] : (["t", "name", "from_high", "stage_ord", "st_res", "st_days"].includes(c.k) ? 1 : -1)]; store.set("sort", S.sort); renderScreens(); }; });
  $$("#tblScreens tbody tr").forEach(tr => tr.onclick = () => openDrawer(tr.dataset.t));
}
$("#btnCopy").onclick = async () => {
  const s = S.filtered.slice(0, 500).map(r => r.t).join(",");
  try { await navigator.clipboard.writeText(s); toast(`Copied ${Math.min(500, S.filtered.length)} tickers`); } catch { prompt("Copy these tickers:", s); }
};
async function sendTv(what, msg) {                     // Television (scanner/television.py): the live app, or the rows on screen as a snapshot
  const r = await api("/api/television", what === "live" ? {what} : {what, tickers: S.filtered.slice(0, 100).map(x => x.t)}).catch(e => ({error: String(e)}));
  const text = r.error || (r.created ? "On Television now, in the DoomTerminal channel." : "Updated on Television.");
  if (msg) msg.innerHTML = r.error ? `<span class="neg">${esc(text)}</span>` : esc(text); else toast(text, r.error ? 7000 : 3000);
}
$("#btnTv").onclick = () => sendTv("screen");
$("#btnTvLive").onclick = () => sendTv("live", $("#tvMsg"));
$("#btnTvScreen").onclick = () => sendTv("screen", $("#tvMsg"));
$("#btnTvClear").onclick = async () => { const r = await api("/api/television", {what: "clear"}).catch(e => ({error: String(e)})); $("#tvMsg").innerHTML = r.error ? `<span class="neg">${esc(r.error)}</span>` : `Removed ${r.removed} artifact${r.removed === 1 ? "" : "s"} from the channel.`; };
async function tvState() {                             // the Screens button only appears while Television is running
  const t = await api("/api/television").catch(() => ({}));
  $("#btnTv").hidden = !t.healthy;
  $("#tvState").textContent = t.healthy ? "· running" + (t.ours ? "" : " (not started by DoomTerminal)") : t.installed ? "· installed, not running" + (t.error ? " (" + t.error + ")" : "") : "· not installed: needs Node.js 22.12+, then python3 run.py";
  $("#btnTvLive").disabled = $("#btnTvScreen").disabled = $("#btnTvClear").disabled = !t.healthy;
  $("#btnTvPower").disabled = !t.installed || (t.healthy && !t.ours); $("#btnTvPower").textContent = t.healthy ? "Stop Television" : "Start Television"; $("#btnTvPower").dataset.on = t.healthy ? "1" : "";
  $("#tvAuto").checked = !!t.autostart; $("#tvAuto").disabled = !t.installed;
  $("#tvLinkRow").hidden = !t.link; $("#tvLink").value = t.link || "";
}
$("#btnTvPower").onclick = async e => {
  const stop = !!e.target.dataset.on; e.target.disabled = true; $("#tvMsg").textContent = stop ? "Stopping…" : "Starting… (up to 15 seconds)";
  const r = await api("/api/television", {what: stop ? "stop" : "start"}).catch(x => ({error: String(x)}));
  $("#tvMsg").innerHTML = r.error ? `<span class="neg">${esc(r.error)}</span>` : ""; await new Promise(ok => setTimeout(ok, stop ? 800 : 0)); tvState();
};
$("#tvAuto").onchange = e => api("/api/television", {what: "autostart", on: e.target.checked});
$("#btnTvCopy").onclick = async () => { try { await navigator.clipboard.writeText($("#tvLink").value); toast("Connect link copied"); } catch { $("#tvLink").select(); } };
tvState();
$("#btnCsv").onclick = () => {
  const cols = ["t", "name", "industry", "sector", "rank", ...RANKS.map(r => "r_" + r[0]), "price", "chg", "w1", "m1", "m3", "m6", "y1", "mom", "dvol_m", "mcap_b", "from_high"];
  const lines = [cols.concat("stage").join(",")].concat(S.filtered.map(r => cols.map(c => r[c]).concat(r.st?.stage).map(v => {
    if (v == null) return ""; const s = typeof v === "number" ? (Math.round(v * 100) / 100).toString() : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : /^[=+\-@]/.test(s) ? "'" + s : s; }).join(",")));       // ' in front of =+-@ so a spreadsheet never runs a name as a formula
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([lines.join("\n")], {type: "text/csv"}));
  a.download = `scan_${new Date().toISOString().slice(0, 10)}.csv`; a.click(); URL.revokeObjectURL(a.href);
};

// ------------------------------------------------------------------ market
let IND_SORT = ["m3", -1];
function renderMarket() {
  const m = S.data?.market || {}, ix = m.indexes || {};
  const names = Object.fromEntries(MKT.bench);
  const row = (x, k, label) => x[k] == null ? "" : `<li><span class="${x["d" + k.slice(1)] >= 0 ? "ok" : "no"}">${x["d" + k.slice(1)] >= 0 ? "▲" : "▼"}</span>${x["d" + k.slice(1)] >= 0 ? "Above" : "Below"} ${label} <span class="muted">${px(x[k])} (${x["d" + k.slice(1)] >= 0 ? "+" : ""}${num(x["d" + k.slice(1)], 1)}%)</span></li>`;
  const stackTag = x => x.stack === "bull" ? '<span class="tag g">SMAs stacked up: price &gt; 10 &gt; 21 &gt; 50</span>' : x.stack === "bear" ? '<span class="tag r">SMAs stacked down: price &lt; 10 &lt; 21 &lt; 50</span>' : '<span class="tag w">SMAs mixed</span>';
  const v = m.vix;
  $("#marketCards").innerHTML = (MKT.bench.map(b => b[0]).filter(s => ix[s]).map(s => { const x = ix[s]; return `<div class="card">
    <div class="muted">${esc(names[s])}</div><div class="big">${px(x.price)} <span style="font-size:14px">${pct(x.chg)}</span></div>
    <div class="muted">1M ${pct(x.m1)} · ${num(x.from_high)}% off high · as of ${esc(x.asof)}</div>
    <div style="margin:6px 0 2px">${stackTag(x)}</div>
    <ul class="checks">${row(x, "e10", "10 SMA")}${row(x, "e21", "21 SMA")}${row(x, "e50", "50 SMA")}${row(x, "s200", "200 SMA")}</ul></div>`; }).join("") +
    (v ? `<div class="card"><div class="muted">VIX</div><div class="big" style="color:var(--${v.band === "stressed" ? "bad" : v.band === "elevated" ? "warn" : "good"})">${num(v.last, 2)} <span style="font-size:14px">${v.chg > 0 ? "+" : ""}${num(v.chg, 2)}</span></div>
      <div class="muted">${esc(v.band)} · as of ${esc(v.asof)}</div>
      <ul class="checks"><li><span class="${v.last <= v.sma20 ? "ok" : "no"}">${v.last <= v.sma20 ? "▼" : "▲"}</span>${v.last <= v.sma20 ? "Below" : "Above"} its 20-day average <span class="muted">${num(v.sma20, 2)}</span></li>
      <li><span class="unk">◆</span>Higher than ${num(v.pctile, 0)}% of the last year</li><li><span class="unk">◆</span>1-year range ${num(v.lo, 1)} to ${num(v.hi, 1)}</li></ul></div>` : "")) || `<div class="card muted">Run a scan first.</div>`;
  $("#vixCard").hidden = !v;
  if (!$("#tab-market").classList.contains("active")) return;        // charts need the tab's width
  if (v) { $("#vixInfo").textContent = `· ${num(v.last, 2)} · ${v.band}`;
    plot($("#vixChart"), {h: 220, x: {cat: v.d}, series: [{name: "VIX", pts: v.c.map((y, i) => [i, y])}], hlines: [{y: 20, label: "20"}, {y: 30, label: "30", color: "var(--bad)"}, {y: v.sma20, label: "20-day avg", color: "var(--muted)"}]}); }
  const b = m.breadth, bh = m.breadth_hist;
  $("#breadthInfo").textContent = b ? `· ${b.count.toLocaleString()} ${NOUN}` : "";
  const col = p => p == null ? null : p >= 60 ? "--good" : p <= 40 ? "--bad" : "--warn";
  $("#breadthNow").innerHTML = b ? [["pct20", "Above the 20-day SMA", "short term"], ["pct50", "Above the 50-day SMA", "medium term"], ["pct200", "Above the 200-day SMA", "long term"]]
    .map(([k, l, s]) => stat(l, b[k] == null ? "–" : num(b[k], 0) + "%", s, col(b[k]))).join("") : `<div class="muted">Run a scan first.</div>`;
  if (bh) plot($("#breadthChart"), {h: 260, x: {cat: bh.d}, y: {fmt: y => num(y, 0) + "%"}, hlines: [{y: 50}],
    series: [["p20", "% above 20-day"], ["p50", "% above 50-day"], ["p200", "% above 200-day"]].map(([k, n]) => ({name: n, pts: bh[k].map((y, i) => [i, y])}))});
  // industries: median returns of each industry's liquid stocks
  const g = {};
  S.rows.filter(r => (r.dvol_m >= 1 || !MKT.stocks) && r.industry && r.industry !== "Unknown").forEach(r => (g[r.industry] ||= {industry: r.industry, sector: r.sector, rows: []}).rows.push(r));
  const med = a => { const s = a.filter(x => x != null).sort((x, y) => x - y); return s.length ? s[Math.floor(s.length / 2)] : null; };
  const inds = Object.values(g).filter(x => x.rows.length >= (MKT.stocks ? 5 : 2)).map(x => Object.assign(x, {n: x.rows.length, m1: med(x.rows.map(r => r.m1)), m3: med(x.rows.map(r => r.m3)), m6: med(x.rows.map(r => r.m6)),
    s2: Math.round(100 * x.rows.filter(r => ["2", "2A"].includes(r.st?.stage)).length / x.rows.length), top: [...x.rows].sort((a, c) => (c.m3 ?? -999) - (a.m3 ?? -999)).slice(0, 4).map(r => r.t).join(", ")}));
  const [ik, id] = IND_SORT;
  inds.sort((a, c) => typeof a[ik] === "string" ? id * a[ik].localeCompare(c[ik]) : id * ((a[ik] ?? -999) - (c[ik] ?? -999)));
  const H = [["industry", "Industry", "l"], ["sector", "Sector", "l"], ["n", "Stocks"], ["m1", "1M"], ["m3", "3M"], ["m6", "6M"], ["s2", "In Stage 2"], ["top", "Strongest over 3M", "l"]];
  $("#tblInd").innerHTML = inds.length ? `<thead><tr>${H.map(([k, l, c]) => `<th class="${c || ""}" data-k="${k}">${l}${ik === k ? (id < 0 ? " ▼" : " ▲") : ""}</th>`).join("")}</tr></thead><tbody>` +
    inds.map(x => `<tr data-ind="${esc(x.industry)}"><td class="l">${esc(x.industry)}</td><td class="l muted">${esc(x.sector || "")}</td><td>${x.n}</td><td>${pct(x.m1)}</td><td>${pct(x.m3)}</td><td>${pct(x.m6)}</td><td>${x.s2}%</td><td class="l muted">${esc(x.top)}</td></tr>`).join("") + "</tbody>"
    : `<tbody><tr><td class="l muted">Run a scan first.</td></tr></tbody>`;
  $$("#tblInd th").forEach(th => th.onclick = () => { IND_SORT = [th.dataset.k, IND_SORT[0] === th.dataset.k ? -IND_SORT[1] : (["industry", "sector", "top"].includes(th.dataset.k) ? 1 : -1)]; renderMarket(); });
  $$("#tblInd tbody tr[data-ind]").forEach(tr => tr.onclick = () => { S.f = Object.assign({}, BASE_F, {industry: tr.dataset.ind}); store.set("filters", S.f); S.view = "ranks"; syncFilters(); renderScreens(); showTab("screens"); });
}
window.addEventListener("resize", () => { clearTimeout(renderMarket._t); renderMarket._t = setTimeout(() => $("#tab-market").classList.contains("active") && renderMarket(), 200); });

// ------------------------------------------------------------------ scan control + status
$("#btnScan").onclick = () => startScan("update");
$("#btnFull").onclick = () => startScan("full");
$("#btnQuick").onclick = () => startScan("quick");
$("#btnStop").onclick = () => api("/api/stop", {});
async function startScan(mode) {
  const r = await api("/api/scan", {mode});
  toast(r.started ? "Scan started" : "A scan is already running"); pollStatus();
}
let lastPhase = null;
async function pollStatus() {
  clearTimeout(pollStatus._t);
  try {
    const s = S.status = await api("/api/status");
    if (s.ui) { if (!S.uiVer) S.uiVer = s.ui; else if (s.ui !== S.uiVer && !$("#uiReload")) {      // the app's files changed since this page was opened
      document.body.insertAdjacentHTML("beforeend", `<div id="uiReload" class="toast" style="display:block;cursor:pointer">The app was updated: click here to reload the page</div>`);
      $("#uiReload").onclick = () => location.reload(); } }
    const run = s.running;
    $("#btnFull").disabled = $("#btnScan").disabled = $("#btnQuick").disabled = run; $("#btnStop").hidden = !run; $("#progress").hidden = !run && !s.error;
    $("#progBar").style.width = (run && s.total ? Math.round(100 * s.done / s.total) : 100) + "%";
    const eta = s.eta ? (s.eta > 90 ? Math.round(s.eta / 60) + " min left" : s.eta + "s left") : "";
    const phase = {universe: "Loading the stock list", prices: "Downloading prices", metrics: "Computing", enrich: "Fundamentals", done: "Done", stopped: "Stopped", error: "Error"}[s.phase] || s.phase;
    $("#progText").textContent = s.error ? s.error : `${phase} ${s.total ? `${s.done.toLocaleString()}/${s.total.toLocaleString()}` : ""} ${eta ? "· " + eta : ""} · ${s.requests ?? 0} requests (${s.req_hour ?? 0} in the last hour${s.rate ? ", " + s.rate + "/s" : ""})${s.paused ? ` · cooling down ${s.paused}s` : ""}`;
    $("#logbox").textContent = (s.log || []).join("\n") || "No activity yet.";
    if (lastPhase && lastPhase !== s.phase && ["done", "stopped"].includes(s.phase)) { await loadResults(); toast(s.phase === "done" ? "Scan complete" : "Scan stopped, partial data kept"); }
    lastPhase = s.phase;
    pollStatus._t = setTimeout(pollStatus, run ? 1200 : 8000);
  } catch (e) {
    $("#progText").textContent = "Lost connection to the local server. Is app.py still running?"; $("#progress").hidden = false;
    pollStatus._t = setTimeout(pollStatus, 5000);
  }
}

// ------------------------------------------------------------------ drawer: chart, daily moves, fundamentals
$("#dClose").onclick = closeDrawer;
document.addEventListener("keydown", e => {
  if (e.key === "Escape") closeDrawer();
  if (!$("#drawer").classList.contains("open") || !["ArrowDown", "ArrowUp", "j", "k"].includes(e.key)) return;
  if (document.activeElement && ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
  const n = S.filtered.findIndex(r => r.t === S.selected) + (e.key === "ArrowDown" || e.key === "j" ? 1 : -1);
  if (S.filtered[n]) { e.preventDefault(); openDrawer(S.filtered[n].t); }
});
function closeDrawer() { $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); S.selected = null; $$("#tblScreens tr.sel").forEach(t => t.classList.remove("sel")); }
async function openDrawer(t) {
  S.selected = t;
  $$("#tblScreens tbody tr").forEach(tr => tr.classList.toggle("sel", tr.dataset.t === t));
  $("#drawer").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false");
  const known = S.rows.find(x => x.t === t);
  $("#dTicker").textContent = t; $("#dName").textContent = known ? `${known.name || ""} · ${known.industry || ""}` : "Loading…";
  $("#dBody").innerHTML = `<p class="muted">Loading…</p>`; drawChart(null);
  const stageView = S.view === "stage" && $("#tab-screens").classList.contains("active");
  const d = await api("/api/stock", {t, stage: stageView});
  if (S.selected !== t) return;
  if (d.error || !d.row) { $("#dBody").innerHTML = `<p class="neg">${esc(d.error || "No data for " + t)}</p>`; return; }
  const r = Object.assign(known || {}, d.row);
  $("#dTicker").innerHTML = `${esc(t)} <span style="font-size:15px;font-weight:600">${px(r.price)} ${pct(r.chg)}</span>`;
  $("#dName").textContent = [r.name, r.industry, r.mcap_b ? `$${num(r.mcap_b, 1)}B` : ""].filter(Boolean).join(" · ");
  $("#dLinks").innerHTML = (MKT.id === "crypto" ? [[`https://www.tradingview.com/chart/?symbol=BINANCE:${encodeURIComponent(t)}`, "TradingView"]] : [[`https://finance.yahoo.com/quote/${encodeURIComponent(t)}`, "Yahoo"], ...(US ? [[`https://www.tradingview.com/chart/?symbol=${encodeURIComponent(t.replace("-", "."))}`, "TradingView"]] : []),
    [`https://www.google.com/search?q=${encodeURIComponent((r.name || t) + (MKT.stocks ? " stock" : "") + " news")}&tbm=nws`, "News"]]).map(([u, l]) => `<a href="${u}" target="_blank" rel="noopener">${l} ↗</a>`).join("") +
    `<a href="#" id="dOptions"${US ? "" : " hidden"}>Options ›</a><button class="btn primary sm" id="dResearch">Research ${esc(t)} ›</button>`;
  $("#dResearch").onclick = () => { closeDrawer(); showTab("search"); runResearch(t); };
  $("#dOptions").onclick = ev => { ev.preventDefault(); closeDrawer(); window.DASH.toDesigner(t); };
  drawChart(d.chart);
  $("#dBody").innerHTML = dailyMoves(d.chart) + fundHtml(r);
}
const DM_COL = document.documentElement.dataset.theme === "evil" ? ["76,175,80", "233,30,99"] : ["31,191,31", "232,32,42"];      // up, down
function dailyMoves(c) {            // one square per session, coloured by that day's % move
  if (!c?.c || c.c.length < 3) return "";
  const n = Math.min(126, c.c.length - 1), mv = [];
  for (let i = c.c.length - n; i < c.c.length; i++) mv.push({d: c.d[i], v: (c.c[i] / c.c[i - 1] - 1) * 100});
  const up = mv.filter(x => x.v > 0), dn = mv.filter(x => x.v < 0), best = mv.reduce((a, b) => b.v > a.v ? b : a), worst = mv.reduce((a, b) => b.v < a.v ? b : a);
  const avg = mv.reduce((s, x) => s + Math.abs(x.v), 0) / mv.length, col = v => { const k = Math.min(1, Math.abs(v) / (2.5 * avg || 1)), a = (0.18 + 0.82 * k).toFixed(2); return `rgba(${DM_COL[v >= 0 ? 0 : 1]},${a})`; };
  return `<div class="card"><h3>Daily moves % <span class="muted">· last ${n} sessions, oldest first · hover a square</span></h3>
    <div style="display:grid;grid-template-columns:repeat(21,1fr);gap:2px">${mv.map(x => `<span title="${x.d}: ${x.v >= 0 ? "+" : ""}${x.v.toFixed(2)}%" style="aspect-ratio:1;background:${col(x.v)}"></span>`).join("")}</div>
    <div class="kv" style="margin-top:10px"><span>Up days / down days</span><span>${up.length} / ${dn.length}</span><span>Average daily move</span><span>${num(avg, 2)}%</span>
    <span>Biggest up day</span><span>${pct(best.v, 1)} <span class="muted">${best.d}</span></span><span>Biggest down day</span><span>${pct(worst.v, 1)} <span class="muted">${worst.d}</span></span>
    <span>Last 5 sessions</span><span>${mv.slice(-5).map(x => pct(x.v, 1)).join(" ")}</span></div></div>`;
}
function fundHtml(r) {
  const f = r.fund;
  if (!MKT.stocks) return `<div class="card"><h3>Range</h3><div class="kv"><span>52-week range</span><span>${px(r.low52)} – ${px(r.high52)}</span><span>Below the 52-week high</span><span>${r.from_high == null ? "–" : num(r.from_high, 1) + "%"}</span><span>Group</span><span>${esc(r.sector || "–")}</span></div></div>`;
  return `<div class="card"><h3>Fundamentals <span class="muted">· Yahoo Finance</span></h3>${f ? `<div class="kv">
    <span>EPS growth (qtr, y/y)</span><span>${pct(f.eps_growth_q, 0)}</span><span>Revenue growth (qtr, y/y)</span><span>${pct(f.rev_growth_q, 0)}</span>
    <span>Return on equity</span><span>${f.roe != null ? num(f.roe, 0) + "%" : "–"}</span><span>Float</span><span>${f.float_m ? num(f.float_m, 0) + "M" : "–"}</span>
    <span>Short % of float</span><span>${f.short_pct != null ? num(f.short_pct) + "%" : "–"}</span><span>Institutions own</span><span>${f.inst_pct != null ? num(f.inst_pct, 0) + "%" : "–"}</span>
    <span>Market cap</span><span>${r.mcap_b ? "$" + num(r.mcap_b, 1) + "B" : "–"}</span><span>52-week range</span><span>${num(r.low52, 2)} – ${num(r.high52, 2)}</span>
    <span>Next earnings</span><span>${esc(f.next_earnings || "–")}</span></div>` : `<p class="muted">Yahoo returned no fundamentals for this ticker.</p>`}</div>`;
}

// ------------------------------------------------------------------ chart (canvas): candles and volume; moving averages only in the Stage Analysis view
let CH = null;
const MA_COL = {s50: "#5bc8e6", s100: "#e0304e", s150: "#f5a742", s200: "#e8e8e8"};
function drawChart(d) {
  const cv = $("#chart");
  if (!d || !d.c) { cv.getContext("2d").clearRect(0, 0, cv.width, cv.height); $("#chartLegend").innerHTML = ""; CH = null; return; }
  CH = d;
  const series = d.ma || [];
  $("#chartLegend").innerHTML = series.map(([k, l]) => `<span><i style="background:${MA_COL[k]}"></i>${l}</span>`).join("") + `<span class="muted">Daily bars · ${esc(MKT.source)}</span>`;
  const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  const x = cv.getContext("2d"); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, W, H);
  const padR = 58, padL = 4, gap = 10, pH = H * 0.74, vH = H - pH - gap - 22, pTop = 4, vTop = pTop + pH + gap;
  const n = d.c.length, cw = (W - padL - padR) / n, X = i => padL + cw * i + cw / 2;
  const lo = Math.min(...d.l.filter(v => v != null)), hi = Math.max(...d.h.filter(v => v != null));
  const Y = v => pTop + pH - (Math.log(v) - Math.log(lo)) / (Math.log(hi) - Math.log(lo) || 1) * pH;
  const grid = cssVar("--line"), muted = cssVar("--muted"), up = cssVar("--good-mark"), dn = cssVar("--bad-mark");
  x.font = "11px sans-serif"; x.fillStyle = muted; x.textBaseline = "middle";
  for (let k = 0; k <= 4; k++) { const v = Math.exp(Math.log(lo) + (Math.log(hi) - Math.log(lo)) * k / 4), yy = Y(v);
    x.strokeStyle = grid; x.lineWidth = 1; x.beginPath(); x.moveTo(padL, yy); x.lineTo(W - padR, yy); x.stroke(); x.fillText(v >= 100 ? v.toFixed(0) : px(v), W - padR + 6, yy); }
  x.textBaseline = "top"; let lastM = "";
  d.d.forEach((ds, i) => { const m = ds.slice(0, 7); if (m === lastM) return; lastM = m; if (i < 3) return;
    x.strokeStyle = grid; x.beginPath(); x.moveTo(X(i), pTop); x.lineTo(X(i), vTop + vH); x.stroke();
    x.fillText(new Date(ds + "T12:00").toLocaleString(undefined, {month: "short"}), X(i) + 3, vTop + vH + 3); });
  const bw = Math.max(1, cw * 0.62);
  for (let i = 0; i < n; i++) { const o = d.o[i], c = d.c[i]; if (c == null) continue;
    const col = c >= o ? up : dn; x.strokeStyle = col; x.fillStyle = col;
    x.beginPath(); x.moveTo(X(i), Y(d.h[i])); x.lineTo(X(i), Y(d.l[i])); x.stroke();
    const y1 = Y(Math.max(o, c)), y2 = Y(Math.min(o, c)); x.fillRect(X(i) - bw / 2, y1, bw, Math.max(1, y2 - y1)); }
  for (const [k] of series) { const a = d[k]; if (!a) continue;
    x.strokeStyle = MA_COL[k]; x.lineWidth = 1.6; x.beginPath(); let st = false;
    a.forEach((val, i) => { if (val == null || val < lo || val > hi) { st = false; return; } st ? x.lineTo(X(i), Y(val)) : x.moveTo(X(i), Y(val)); st = true; }); x.stroke(); }
  const vmax = Math.max(...d.v) || 1; x.globalAlpha = 0.45;
  for (let i = 0; i < n; i++) { const hh = d.v[i] / vmax * vH; x.fillStyle = d.c[i] >= d.o[i] ? up : dn; x.fillRect(X(i) - bw / 2, vTop + vH - hh, bw, hh); }
  x.globalAlpha = 1; x.fillStyle = muted; x.textBaseline = "middle"; x.fillText("Vol", W - padR + 6, vTop + vH / 2);
  CH.geom = {cw, padL, n};
}
(function chartHover() {
  const cv = $("#chart"), tip = $("#chartTip");
  cv.addEventListener("mousemove", e => {
    if (!CH?.geom) return;
    const rect = cv.getBoundingClientRect(), mx = e.clientX - rect.left, i = Math.max(0, Math.min(CH.geom.n - 1, Math.floor((mx - CH.geom.padL) / CH.geom.cw)));
    const v = k => CH[k]?.[i] != null ? px(CH[k][i]) : "–";
    tip.innerHTML = `<b>${CH.d[i]}</b>${i ? " " + pct((CH.c[i] / CH.c[i - 1] - 1) * 100, 2) : ""}<br>O ${v("o")} H ${v("h")} L ${v("l")} C ${v("c")}<br>${(CH.ma || []).map(([k, l]) => `${l.split("-")[0]} ${v(k)}`).join(" · ")}${CH.ma ? "<br>" : ""}Vol ${(CH.v[i] / 1e6).toFixed(2)}M`;
    tip.hidden = false; tip.style.left = (Math.min(mx + 14, rect.width - tip.offsetWidth - 4) + 16) + "px"; tip.style.top = (e.clientY - rect.top + 30) + "px";
  });
  cv.addEventListener("mouseleave", () => tip.hidden = true);
  window.addEventListener("resize", () => CH && drawChart(CH));
})();

// ------------------------------------------------------------------ settings
async function loadSettings() {
  const s = S.settings = await api("/api/settings");
  $("#profiles").innerHTML = Object.entries(s.profiles).map(([k, p]) => `<label class="prof ${s.profile === k ? "on" : ""}"><input type="radio" name="prof" value="${k}"${s.profile === k ? " checked" : ""}> <b>${k}</b><span class="muted">${p.rate} req/s · cap ${p.hourly_cap.toLocaleString()}/h</span></label>`).join("");
  $$("#profiles input").forEach(r => r.onchange = async () => { await api("/api/settings", {profile: r.value}); loadSettings(); toast("Speed: " + r.value); });
  for (const k of ["min_price", "min_mcap_m", "enrich_top"]) $("#s_" + k).value = s[k] ?? "";
  $("#s_tg_timezone").value = s.tg_timezone || "";
  $$("#s_tabs input").forEach(c => c.checked = !(s.tabs_off || []).includes(c.dataset.tab));
  applyTabs(s.tabs_off || []);
  $("#s_ai_provider").innerHTML = Object.entries(s.ai_providers).map(([k, l]) => `<option value="${k}"${k === s.ai_provider ? " selected" : ""}>${esc(l)}</option>`).join("");
  $("#s_ai_model").value = s.ai_model || ""; $("#s_ai_base_url").value = s.ai_base_url || ""; $("#s_ai_api_key").value = "";
  $("#aiBaseWrap").hidden = s.ai_provider !== "openai";
  $("#aiState").textContent = s.ai_api_key_set ? `· key saved (${s.ai_api_key_hint})` : "· no key";
  $("#s_data_source").value = s.data_source || "yahoo"; $("#s_openbb_provider").value = s.openbb_provider || "";
  $("#s_edgar_identity").value = s.edgar_identity || ""; $("#edgarState").textContent = s.edgar ? (s.edgar.installed ? (s.edgar.on ? `· on (edgartools ${s.edgar.version})` : "· off: type it to switch on") : "· edgartools is not installed: run python3 run.py") : "";
  $("#s_fred_api_key").value = ""; $("#fredState").textContent = s.fred_api_key_set ? `· saved (${s.fred_api_key_hint})` : "· none";
  $("#srcState").textContent = "· prices now: " + (s.markets?.source || "");
  tgShow(s.telegram);
  TGB.s = JSON.parse(JSON.stringify(s.tg_schedules || [])); TGB.c = JSON.parse(JSON.stringify(s.tg_commands || [])); TGB.blocks = s.tg_blocks || {};
  tgBuild();
  $("#demoBar").hidden = !s.mock || MKT.bot; $("#demoBar").style.display = s.mock && !MKT.bot ? "flex" : "none";
  $("#btnGoLive").hidden = !s.auto_demo; $("#btnGoQuick").hidden = !s.auto_demo || !US; if (s.mock && !s.auto_demo) $("#demoMsg").textContent = "Started with SCANNER_MOCK=1: start the app without it for real data.";
}
function applyTabs(off) { $$(".tabs button[data-tab]").forEach(b => { if (b.dataset.tab !== "settings") b.hidden = off.includes(b.dataset.tab) || (MKT.tabs && !MKT.tabs.includes(b.dataset.tab)); });
  $$("#s_tabs input").forEach(c => c.closest("label").hidden = MKT.tabs && !MKT.tabs.includes(c.dataset.tab)); }
$$("#s_tabs input").forEach(c => c.onchange = async () => { const off = $$("#s_tabs input").filter(x => !x.checked).map(x => x.dataset.tab); applyTabs(off); await api("/api/settings", {tabs_off: off}); });
$("#btnSaveSettings").onclick = async () => {
  await api("/api/settings", {min_price: $("#s_min_price").value, min_mcap_m: $("#s_min_mcap_m").value, enrich_top: $("#s_enrich_top").value});
  $("#saveMsg").textContent = "Saved"; setTimeout(() => $("#saveMsg").textContent = "", 2500);
};
$("#s_theme").value = document.documentElement.dataset.theme || "evil";
$("#s_theme").onchange = e => { try { localStorage.setItem("dd_theme", e.target.value); } catch {} location.reload(); };      // charts read the colours when drawn
const srcSave = $("#btnSrcSave").onclick = async () => {
  const r = await api("/api/settings", {data_source: $("#s_data_source").value, openbb_provider: $("#s_openbb_provider").value.trim().toLowerCase() || "yfinance", fred_api_key: $("#s_fred_api_key").value, fred_clear: !!srcSave.clear, edgar_identity: $("#s_edgar_identity").value});
  srcSave.clear = false; CR = null;
  if (r.restarting) {                                  // the app restarts to load the source; OpenBB's first start can take a minute
    $("#srcMsg").textContent = "Switching… (the first time with OpenBB can take a minute)"; $("#btnSrcSave").disabled = true;
    await new Promise(ok => setTimeout(ok, 1500));
    for (let i = 0; i < 120; i++) { if (await api("/api/settings").catch(() => null)) break; await new Promise(ok => setTimeout(ok, 1500)); }
    $("#btnSrcSave").disabled = false;
  }
  await loadSettings(); const err = r.source_error || S.settings?.source_error;
  $("#srcMsg").innerHTML = err ? `<span class="neg">${esc(err)}</span> Prices stay on Yahoo for now.` : "Saved. Press Full scan to rebuild prices from this source.";
};
$("#btnFredClear").onclick = () => { srcSave.clear = true; srcSave(); };
$("#s_ai_provider").onchange = e => { $("#aiBaseWrap").hidden = e.target.value !== "openai"; };
$("#btnAiSave").onclick = async () => { await api("/api/settings", {ai_provider: $("#s_ai_provider").value, ai_api_key: $("#s_ai_api_key").value, ai_model: $("#s_ai_model").value.trim(), ai_base_url: $("#s_ai_base_url").value.trim()}); await loadSettings(); $("#aiMsg").textContent = "Saved. Ask something in the Notes tab to try it."; };
$("#btnAiClear").onclick = async () => { await api("/api/settings", {ai_clear: true}); await loadSettings(); $("#aiMsg").textContent = "Key removed"; };

// ---- Telegram: connect a bot, then build scheduled messages and commands out of blocks
const TGB = {s: [], c: [], blocks: {}};
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
function tgShow(t) {
  if (!t) return;
  $("#tgState").textContent = t.paired ? `· connected (${t.token_hint})` : t.configured ? "· waiting for the pairing code" : "· not connected";
  $("#tgMsg").innerHTML = t.error ? `<span class="neg">${esc(t.error)}</span>` : t.pair_code ? `Send <b style="font-size:16px;letter-spacing:.1em">${esc(t.pair_code)}</b> to your bot in Telegram.` : esc(t.msg || "");
  if (t.configured && !t.paired) { clearTimeout(tgShow._t); tgShow._t = setTimeout(async () => tgShow((await api("/api/settings")).telegram), 4000); }
}
$("#btnTgSave").onclick = async () => { const tz = $("#s_tg_timezone").value.trim(); if (tz) await api("/api/settings", {tg_timezone: tz});
  if ($("#s_tg_token").value.trim()) { tgShow(await api("/api/telegram", {token: $("#s_tg_token").value})); $("#s_tg_token").value = ""; } else toast("Time zone saved"); };
$("#btnTgOff").onclick = async () => tgShow(await api("/api/telegram", {off: true}));
function tgBuild() {
  const boxes = (sel, kind, i) => Object.entries(TGB.blocks).map(([k, l]) => `<label class="chk" title="${esc(l)}"><input type="checkbox" data-kind="${kind}" data-i="${i}" data-b="${k}"${sel.includes(k) ? " checked" : ""}> ${esc(k)}</label>`).join(" ");
  const acts = (kind, i) => `<button class="btn sm" data-act="preview" data-kind="${kind}" data-i="${i}">Preview</button> <button class="btn sm" data-act="send" data-kind="${kind}" data-i="${i}">Send now</button> <button class="btn sm ghost" data-act="rm" data-kind="${kind}" data-i="${i}" title="Delete">✕</button>`;
  $("#tgSched").innerHTML = `<thead><tr><th class="l">On</th><th class="l">Name</th><th class="l">Time</th><th class="l">Days</th><th class="l">Blocks</th><th class="l">Your own text</th><th></th></tr></thead><tbody>` +
    (TGB.s.map((s, i) => `<tr><td class="l"><input type="checkbox" data-kind="s" data-i="${i}" data-f="on"${s.on ? " checked" : ""} aria-label="On"></td>
      <td class="l"><input type="text" data-kind="s" data-i="${i}" data-f="name" value="${esc(s.name)}" style="width:130px"></td>
      <td class="l"><input type="time" data-kind="s" data-i="${i}" data-f="time" value="${esc(s.time)}"></td>
      <td class="l" style="white-space:normal">${DAYS.map((d, j) => `<label class="chk"><input type="checkbox" data-kind="s" data-i="${i}" data-day="${j}"${s.days.includes(j) ? " checked" : ""}>${d}</label>`).join(" ")}</td>
      <td class="l" style="white-space:normal">${boxes(s.blocks, "s", i)}</td>
      <td class="l"><textarea data-kind="s" data-i="${i}" data-f="text" rows="2" style="width:180px">${esc(s.text)}</textarea></td><td>${acts("s", i)}</td></tr>`).join("") || `<tr><td class="l muted" colspan="7">None yet.</td></tr>`) + "</tbody>";
  $("#tgCmds").innerHTML = `<thead><tr><th class="l">Command</th><th class="l">Blocks</th><th class="l">Your own text</th><th></th></tr></thead><tbody>` +
    (TGB.c.map((c, i) => `<tr><td class="l">/<input type="text" data-kind="c" data-i="${i}" data-f="name" value="${esc(c.name)}" style="width:120px" placeholder="name"></td>
      <td class="l" style="white-space:normal">${boxes(c.blocks, "c", i)}</td>
      <td class="l"><textarea data-kind="c" data-i="${i}" data-f="text" rows="2" style="width:220px">${esc(c.text)}</textarea></td><td>${acts("c", i)}</td></tr>`).join("") || `<tr><td class="l muted" colspan="4">None yet.</td></tr>`) + "</tbody>";
  const item = el => TGB[el.dataset.kind][+el.dataset.i];
  $$("#tgSched [data-f], #tgCmds [data-f]").forEach(el => el.onchange = () => { item(el)[el.dataset.f] = el.type === "checkbox" ? el.checked : el.value; });
  $$("#tgSched [data-day]").forEach(el => el.onchange = () => { const s = item(el), j = +el.dataset.day; s.days = el.checked ? [...new Set([...s.days, j])].sort() : s.days.filter(x => x !== j); });
  $$("#tgSched [data-b], #tgCmds [data-b]").forEach(el => el.onchange = () => { const x = item(el), b = el.dataset.b; x.blocks = el.checked ? [...x.blocks, b] : x.blocks.filter(k => k !== b); });
  $$("#tgSched [data-act], #tgCmds [data-act]").forEach(el => el.onclick = async () => {
    const x = item(el), a = el.dataset.act;
    if (a === "rm") { TGB[el.dataset.kind].splice(+el.dataset.i, 1); return tgBuild(); }
    const r = await api("/api/telegram", {[a]: {blocks: x.blocks, text: x.text}});
    if (a === "preview") { $("#tgPreview").hidden = false; $("#tgPreview").textContent = r.text || r.error || ""; }
    else toast(r.error || "Sent", 4000);
  });
}
$("#tgAddS").onclick = () => { TGB.s.push({id: "s" + Date.now(), name: "New message", time: "09:00", days: [0, 1, 2, 3, 4], blocks: ["market"], text: "", on: false}); tgBuild(); };
$("#tgAddC").onclick = () => { TGB.c.push({name: "", blocks: ["market"], text: ""}); tgBuild(); };
$("#tgSaveAll").onclick = async () => { const s = await api("/api/settings", {tg_schedules: TGB.s, tg_commands: TGB.c});
  TGB.s = s.tg_schedules; TGB.c = s.tg_commands; tgBuild(); $("#tgMsg2").textContent = `Saved ${TGB.s.length} messages and ${TGB.c.length} commands`; setTimeout(() => $("#tgMsg2").textContent = "", 3000); };

// ---- Markets menu: the server saves the choice and restarts on that market's own data
$("#marketSel").innerHTML = (MKT.bot ? '<option selected disabled hidden>DoomBot</option>' : "") + (MKT.all.length ? MKT.all : [[MKT.id, MKT.name]]).filter(([id]) => id !== "bot").map(([id, n]) => `<option value="${esc(id)}"${id === MKT.id ? " selected" : ""}>${esc(n)}</option>`).join("");
async function switchMarket(id) {
  const sel = $("#marketSel"), r = await api("/api/market", {id}).catch(() => ({error: "The app is not answering."}));
  if (r.error) { toast(r.error, 5000); if (!MKT.bot) sel.value = MKT.id; return; }
  sel.disabled = $("#btnBot").disabled = true; toast("Switching market… (up to a minute with OpenBB as the data source)", 120000);
  for (let i = 0; i < 120; i++) { await new Promise(ok => setTimeout(ok, 1000));      // OpenBB takes most of a minute to load on some computers
    const s = await api("/api/settings").catch(() => null);
    if (s && s.markets?.id === id) return location.assign("/"); }
  toast("The app did not come back: start it again with python3 run.py.", 15000);
}
$("#marketSel").onchange = e => switchMarket(e.target.value);
if (!MKT.bot) try { localStorage.setItem("dd_last_market", MKT.id); } catch {}          // the 🤖 button returns here
$("#btnBot").classList.toggle("primary", !!MKT.bot);
$("#btnBot").onclick = () => { let back = "us"; try { back = localStorage.getItem("dd_last_market") || "us"; } catch {} switchMarket(MKT.bot ? back : "bot"); };
if (MKT.bot) ["#btnScan", "#btnQuick", "#btnFull"].forEach(q => $(q).hidden = true);      // bots read the other markets' prices: nothing to scan here
if (!US) {                                              // wording and buttons that only fit US stocks
  $("#btnQuick").hidden = true;
  $("#btnScan").title = `Download the days missing since the last scan (${MKT.source})`; $("#btnFull").title = `Re-read the ${MKT.name} list and download everything again where needed`;
  $("#demoText").innerHTML = `<b>Demo data.</b> The ${esc(MKT.name)} symbols are real but these prices are made up, so you can try every tab right away.`;
  $("#btnGoLive").title = `Switches to ${MKT.source} and downloads about 2 years of daily prices. A few minutes at most.`;
  $("#emptyText").innerHTML = `Press <b>Full scan</b> to download ${esc(MKT.name)} prices from ${esc(MKT.source)}.`;
  $("#indTitle").textContent = "· median return of each group · click a heading to sort, a row to list its symbols";
  $("#rsTicker").placeholder = "e.g. " + (MKT.bench[0]?.[0] || "");
  $("#pfHint").innerHTML = `Entry price and entry date are optional: with them the table shows each position's profit or loss and how long you have held it. <b>Acts like</b> = beta-weighted exposure: how many ${esc(MKT.unit)} of ${esc(MKT.bench[0]?.[0] || "the benchmark")} the whole portfolio behaves like, with each beta measured against it over the last year of daily closes. Values are in each instrument's own quote currency. The what-if table is a straight line. Nothing here connects to a broker or an exchange.`;
}

async function goLive(mode) {                        // leave the demo: the server restarts on real data, then the scan starts
  $("#btnGoLive").disabled = $("#btnGoQuick").disabled = true; $("#demoMsg").textContent = "Switching to real data…";
  const r = await api("/api/go_live", {}); if (r.error) { $("#demoMsg").textContent = r.error; return; }
  for (let i = 0; i < 80; i++) { await new Promise(ok => setTimeout(ok, 1500));
    const s = await api("/api/settings").catch(() => null);
    if (s && !s.mock) { await api("/api/scan", {mode}); return location.reload(); } }
  $("#demoMsg").textContent = "The app did not come back: start it again with python3 run.py, then press Full scan.";
}
$("#btnGoLive").onclick = () => goLive("full");
$("#btnGoQuick").onclick = () => goLive("quick");

// ------------------------------------------------------------------ search (single-stock research)
let RES = null;
$("#rsForm").onsubmit = e => { e.preventDefault(); runResearch($("#rsTicker").value); };
$("#rsRefresh").onclick = () => runResearch($("#rsTicker").value, true);
$("#rsChart").onclick = () => { const t = $("#rsTicker").value.trim().toUpperCase(); if (t) openDrawer(t); };
async function runResearch(t, refresh) {
  t = String(t || "").trim().toUpperCase(); if (!t) return;
  $("#rsTicker").value = t; $("#rsInfo").textContent = MKT.stocks ? "Loading… (about 12–15 requests the first time)" : "Loading…"; $("#rsOut").innerHTML = "";
  try { RES = await api("/api/research", {ticker: t, refresh: !!refresh}); } catch (e) { $("#rsInfo").textContent = "Failed: " + e; return; }
  $("#rsInfo").textContent = RES.error ? "" : `${RES.cached ? "cached · " : ""}fetched ${new Date(RES.generated).toLocaleString()}`;
  renderResearch();
}
function renderResearch() {
  const d = RES, out = $("#rsOut"); if (!d) return;
  const links = k => (d.links?.[k] || []).map(([l, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(l)} ↗</a>`).join(" · ");
  const sec = (title, key, body) => `<div class="card"><h3>${title} <span class="muted">· ${esc(d.sources?.[key] || "no data")}</span></h3>${body}<p class="hint" style="margin-top:8px">Check yourself: ${links(key)}</p></div>`;
  const tbl = (head, rows) => rows.length ? `<div class="tablewrap" style="max-height:360px"><table class="grid"><thead><tr>${head.map(h => `<th class="${h[1] || ""}">${h[0]}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>` : `<p class="muted">Nothing returned.</p>`;
  if (d.error) { out.innerHTML = `<div class="card"><p class="neg">${esc(d.error)}</p><p class="hint">${Object.keys(d.links || {}).map(links).join(" · ")}</p></div>`; return; }
  if (d.basic) {                    // a coin, a future or a currency pair: no company to research, so prices only
    const r = d.row || {}, st = d.stage;
    out.innerHTML = `<div class="card"><h3>${esc(d.ticker)} <span class="muted">${esc(d.name || "")}${d.group ? " · " + esc(d.group) : ""} · ${esc(MKT.source)}</span></h3>
      <div class="kv"><span>Price</span><span>${px(r.price)} ${pct(r.chg)}</span><span>1 week</span><span>${pct(r.w1)}</span><span>1 month</span><span>${pct(r.m1)}</span><span>3 months</span><span>${pct(r.m3)}</span>
      <span>6 months</span><span>${pct(r.m6)}</span><span>12 months</span><span>${pct(r.y1)}</span><span>52-week range</span><span>${px(r.low52)} – ${px(r.high52)}</span>
      <span>Below the 52-week high</span><span>${r.from_high == null ? "–" : num(r.from_high, 1) + "%"}</span><span>Above the 20 / 50 / 200-day SMA</span><span>${["a20", "a50", "a200"].map(k => r[k] == null ? "–" : r[k] ? "yes" : "no").join(" / ")}</span>
      <span>Stage (daily bars)</span><span>${st ? `${stageTag(st)} ${esc(st.name.split(" · ")[1])} · ${st.days} sessions` : "–"}</span></div>
      <p class="hint" style="margin-top:8px">Company research (financials, estimates, analysts) only exists for stock markets. Press Chart for the candles. docs/SETUP.md explains how to add your own sources for this market.</p></div>`;
    return; }
  const p = d.profile || {}, f = d.financials || {}, e = d.estimates || {}, o = d.ownership || {}, a = d.analysts || {}, st = d.stage, pr = d.price || {};
  const pc = v => v == null ? "–" : pct(v * 100, 1), big = v => v == null ? "–" : fmtBig(v);
  let h = `<div class="card"><h3>${esc(d.ticker)} <span class="muted">${esc(p.longName || p.shortName || "")}${p.industry ? " · " + esc(p.industry) : ""}</span></h3>
    <div class="kv"><span>Price</span><span>${num(pr.price ?? p.currentPrice ?? p.regularMarketPrice, 2)}</span><span>Market cap</span><span>${p.marketCap ? "$" + big(p.marketCap) : "–"}</span>
    <span>52-week range</span><span>${num(p.fiftyTwoWeekLow, 2)} – ${num(p.fiftyTwoWeekHigh, 2)}</span><span>Next earnings</span><span>${esc(p.next_earnings || "–")}</span>
    <span>Stage (daily bars)</span><span>${st ? `${stageTag(st)} ${esc(st.name.split(" · ")[1])} · ${st.days} sessions` : "–"}</span>
    <span>Gap after the last report</span><span>${pr.last_gap != null ? `${pct(pr.last_gap)} on ${esc(pr.last_gap_date)}` : "–"}</span></div>
    ${p.longBusinessSummary ? `<p class="hint" style="margin-top:10px;max-width:none">${esc(p.longBusinessSummary.slice(0, 600))}${p.longBusinessSummary.length > 600 ? "…" : ""}</p>` : ""}
    ${(d.errors || []).length ? `<p class="hint neg">${d.errors.slice(0, 4).map(esc).join(" · ")}</p>` : ""}
    <p><button class="btn sm" id="rsOpt">Options ›</button></p></div>`;
  const cur = f.currency && f.currency !== "USD" ? ` (${esc(f.currency)})` : "";
  h += sec("Financials" + cur, "financials", `<b>Quarters</b>` + tbl([["Quarter end", "l"], ["Revenue"], ["y/y"], ["EPS diluted"], ["y/y"], ["Net income"], ["Gross margin"], ["Operating margin"]],
    (f.quarters || []).map(q => `<tr><td class="l">${esc(q.end)}</td><td>${big(q.revenue)}</td><td>${pct(q.rev_yoy, 0)}</td><td>${num(q.eps_diluted, 2)}${q.eps_derived ? " ≈" : ""}</td><td>${pct(q.eps_yoy, 0)}</td><td>${big(q.net_income)}</td><td>${q.gross_margin == null ? "–" : num(q.gross_margin, 1) + "%"}</td><td>${q.op_margin == null ? "–" : num(q.op_margin, 1) + "%"}</td></tr>`)) +
    `<b style="display:block;margin-top:10px">Years</b>` + tbl([["Year end", "l"], ["Revenue"], ["y/y"], ["EPS diluted"], ["y/y"], ["Net income"]],
    (f.annual || []).map(q => `<tr><td class="l">${esc(q.end)}</td><td>${big(q.revenue)}</td><td>${pct(q.rev_yoy, 0)}</td><td>${num(q.eps_diluted, 2)}</td><td>${pct(q.eps_yoy, 0)}</td><td>${big(q.net_income)}</td></tr>`)));
  h += sec("Estimates", "estimates", `<div class="kv"><span>EPS revisions up, 30 days</span><span>${e.revisions_up_30d ?? "–"}</span><span>EPS revisions down, 30 days</span><span>${e.revisions_down_30d ?? "–"}</span></div>
    <b style="display:block;margin-top:10px">Beat / miss history</b>` + tbl([["Quarter", "l"], ["EPS estimate"], ["EPS actual"], ["Surprise"]],
    (e.history || []).map(x => `<tr><td class="l">${esc(String(x.quarter || "").slice(0, 10))}</td><td>${num(x.epsEstimate, 2)}</td><td>${num(x.epsActual, 2)}</td><td>${pc(x.surprisePercent)}</td></tr>`)) +
    `<b style="display:block;margin-top:10px">Forward estimates</b>` + tbl([["Period", "l"], ["EPS avg"], ["EPS growth"], ["Revenue avg"], ["Revenue growth"], ["Analysts"]],
    (e.eps || []).map(x => { const r = (e.revenue || []).find(y => y.period === x.period) || {}; return `<tr><td class="l">${esc(x.period)}</td><td>${num(x.avg, 2)}</td><td>${pc(x.growth)}</td><td>${big(r.avg)}</td><td>${pc(r.growth)}</td><td>${x.numberOfAnalysts ?? "–"}</td></tr>`; })));
  h += sec("Headlines", "catalysts", (d.catalysts || []).length ? `<ul class="checks">${d.catalysts.slice(0, 25).map(n => `<li><span class="muted" style="min-width:86px">${esc(n.date || "")}</span><span>${/^https?:\/\//i.test(n.url || "") ? `<a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.title)}</a>` : esc(n.title)} <span class="muted">${esc(n.source || "")}</span> ${(n.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join(" ")}</span></li>`).join("")}</ul>` : `<p class="muted">Nothing returned.</p>`);
  h += sec("Ownership and short interest", "ownership", `<div class="kv"><span>Short % of float</span><span>${pc(o.short_pct_float)}</span><span>Days to cover</span><span>${num(o.short_ratio, 1)}</span>
    <span>Shares short</span><span>${big(o.shares_short)} <span class="muted">(prior month ${big(o.shares_short_prior)})</span></span><span>Float</span><span>${big(o.float)}</span>
    <span>Institutions own</span><span>${pc(o.inst_pct)}</span><span>Insiders own</span><span>${pc(o.insider_pct)}</span></div>
    <b style="display:block;margin-top:10px">Largest holders</b>` + tbl([["Holder", "l"], ["% held"], ["Shares"], ["Change"], ["Reported", "l"]],
    (o.institutions || []).map(x => `<tr><td class="l">${esc(x.Holder || "")}</td><td>${pc(x.pctHeld)}</td><td>${big(x.Shares)}</td><td>${pc(x.pctChange)}</td><td class="l">${esc(String(x["Date Reported"] || "").slice(0, 10))}</td></tr>`)));
  const pt = a.price_targets || {};
  h += sec("Analysts", "analysts", `<div class="kv"><span>Price target (mean)</span><span>${num(pt.mean, 2)} <span class="muted">low ${num(pt.low, 2)} · high ${num(pt.high, 2)}</span></span>
    <span>Target raises, 90 days</span><span>${a.pt_raises_90d ?? "–"}</span><span>Upgrades, 90 days</span><span>${a.upgrades_90d ?? "–"}</span><span>Analysts covering</span><span>${p.numberOfAnalystOpinions ?? "–"}</span></div>` +
    tbl([["Date", "l"], ["Firm", "l"], ["Action", "l"], ["Rating", "l"], ["Price target"]],
    (a.actions || []).slice(0, 30).map(x => `<tr><td class="l">${esc(String(x.date || "").slice(0, 10))}</td><td class="l">${esc(x.Firm || "")}</td><td class="l">${esc(x.Action || "")} ${esc(x.priceTargetAction || "")}</td><td class="l">${esc(x.FromGrade ? x.FromGrade + " → " : "")}${esc(x.ToGrade || "")}</td><td>${x.priorPriceTarget ? num(x.priorPriceTarget, 0) + " → " : ""}${num(x.currentPriceTarget, 0)}</td></tr>`)));
  out.innerHTML = h;
  $("#rsOpt").onclick = () => window.DASH.toDesigner(d.ticker);
}

// ------------------------------------------------------------------ credit
let CR = null;
async function loadCredit() {
  if (CR) return;
  try { CR = await api("/api/credit"); } catch (e) { $("#crMsg").textContent = "Failed: " + e; return; }
  $("#crDemo").innerHTML = CR.demo ? `<b>Example data.</b> The two gauges below show made-up readings so you can see the layout. ${CR.error ? `OpenBB could not load the real ones (${esc(CR.error)}). They need a free FRED API key: paste it in Settings → Data source.` : "Set Settings → Data source to OpenBB for real ones."} The ticker lookup above is real (Yahoo).`
    : `Gauges: ${esc(CR.source || "")}. The ticker lookup above uses Yahoo.`;
  $("#crDemo").classList.toggle("neg", !!CR.demo);
  $("#crGauges").innerHTML = (CR.gauges || []).map(g => `<div class="card"><div class="muted">${esc(g.name)} · ${esc(g.what)}</div>
    <div class="big">${g.value == null ? "–" : num(g.value, 2) + (g.unit === "%" ? "%" : " pts")} ${g.label ? `<span class="tag ${/Cheap/.test(g.label) ? "g" : /Rich/.test(g.label) ? "r" : "w"}">${esc(g.label)}</span>` : ""}</div>
    <div class="muted">${g.pct == null ? "" : `Higher than ${g.pct}% of days since ${esc(g.since)} · `}as of ${esc(g.asof || "–")}</div>
    ${g.pct == null ? "" : `<div class="bar" style="margin:8px 0"><span style="width:${g.pct}%"></span></div>`}
    ${g.note ? `<div>${esc(g.note)}</div>` : ""}
    <div class="kv" style="margin-top:8px">${(g.extra || []).map(x => `<span>${esc(x.name)}</span><span>${num(x.value, 2)}${x.pct != null ? ` <span class="muted">(${x.pct}th percentile)</span>` : ""}</span>`).join("")}</div></div>`).join("");
}
async function crLookup() {
  const t = $("#crTicker").value.trim().toUpperCase(); if (!t) return;
  $("#crCompany").innerHTML = `<p class="muted">Loading ${esc(t)}…</p>`;
  const d = await api("/api/credit?t=" + encodeURIComponent(t)).catch(e => ({error: String(e)}));
  if (d.error) { $("#crCompany").innerHTML = `<p class="neg">${esc(d.error)}</p>`; return; }
  const x = (v, suf = "×") => v == null ? "–" : num(v, 1) + suf, tone = (v, good, bad, lowIsGood) => v == null ? "" : (lowIsGood ? v <= good : v >= good) ? "pos" : (lowIsGood ? v >= bad : v <= bad) ? "neg" : "";
  $("#crCompany").innerHTML = `<h3 style="margin-top:14px">${esc(d.ticker)} <span class="muted">${esc(d.name || "")}${d.sector ? " · " + esc(d.sector) : ""} · fiscal year to ${esc(d.fy || "–")}</span></h3><div class="kv">
    <span title="Operating profit ÷ interest expense">Interest cover</span><span class="${tone(d.cover, 5, 1.5)}">${d.cover == null ? "no interest expense reported" : x(d.cover)}</span>
    <span title="(Debt − cash) ÷ EBITDA">Net debt ÷ EBITDA</span><span class="${tone(d.lev, 2, 4, true)}">${d.net_debt <= 0 ? "more cash than debt" : x(d.lev)}</span>
    <span>Debt ÷ operating cash flow</span><span>${x(d.debt_ocf)}</span><span>Current ratio</span><span class="${tone(d.current, 1.5, 1)}">${x(d.current)}</span>
    <span>Debt ÷ equity</span><span>${x(d.debt_equity)}</span>
    <span title="Above 3 is the safe zone, below 1.8 the distress zone (manufacturers)">Altman Z-score</span><span class="${tone(d.z, 3, 1.8)}">${d.z == null ? "–" : num(d.z, 2)}</span>
    <span>Total debt / cash</span><span>$${fmtBig(d.debt)} / $${fmtBig(d.cash)}</span>
    <span title="Net income ÷ market value">Earnings yield</span><span>${d.ey == null ? "–" : num(d.ey, 1) + "%"}${d.y10 != null ? ` <span class="muted">vs 10-year Treasury ${num(d.y10, 2)}%</span>` : ""}</span></div>`;
}
$("#crForm").onsubmit = e => { e.preventDefault(); crLookup(); };

// ------------------------------------------------------------------ portfolio: positions typed in, beta-weighted delta, hedges
let PF = null, PFE = null;
async function loadPortfolio() { if (!PF) pfShow(await api("/api/portfolio")); }
const bq = v => MKT.stocks || Math.abs(v) >= 100 ? 0 : 4;          // decimals for a quantity of the benchmark (0.3712 BTC)
function pfShow(d) {
  PF = d;
  if (!PFE) PFE = (d.positions || []).map(p => ({und: p.und, kind: p.kind, side: p.qty < 0 ? "short" : "long", qty: Math.abs(p.qty), avg: p.avg ?? "", opened: p.opened ?? "", strike: p.strike ?? "", exp: p.exp ?? ""}));
  pfEdit();
  const t = d.totals;
  $("#pfMsg").innerHTML = d.error ? `<span class="neg">${esc(d.error)}</span>` : "";
  if (!t || !(d.positions || []).length) { $("#pfStats").innerHTML = `<div class="muted">Add your positions above and press Save.</div>`; ["#pfWhatif", "#pfHedges", "#pfTable"].forEach(q => $(q).innerHTML = ""); return; }
  $("#pfStats").innerHTML = stat("Acts like", `${t.bwd > 0 ? "+" : ""}${num(t.bwd, bq(t.bwd))} ${esc(t.bench)} ${esc(t.unit)}`, US ? "beta-weighted delta" : "beta-weighted exposure", t.bwd > 0 ? "--good" : t.bwd < 0 ? "--bad" : null) +
    stat("Market exposure", usd0(t.bwd_dollars), `${esc(t.bench)} at ${px(t.spy)}`) + stat("Positions' value", usd0(t.value), `${d.positions.length} positions`) + (t.pl == null ? "" : stat("Open profit / loss", `${t.pl >= 0 ? "+" : ""}${usd0(t.pl)}`, "positions with an entry price", t.pl >= 0 ? "--good" : "--bad")) + (US ? stat("Time decay", usd0(t.theta) + " / day", "options only, estimated") : "");
  $("#pfWhatif").innerHTML = `<div class="kv">${d.whatif.map(w => `<span>Market ${w.move > 0 ? "+" : ""}${w.move}%</span><span class="${w.pl >= 0 ? "pos" : "neg"}">${w.pl >= 0 ? "+" : ""}${usd0(w.pl)}</span>`).join("")}</div>`;
  $("#pfHedges").innerHTML = d.hedges.map(h => `<div style="margin-bottom:10px"><b>${esc(h.title)}</b>${h.cost ? ` <span class="tag">≈ ${usd0(h.cost)}</span>` : ""}<div class="muted">${esc(h.detail)}</div></div>`).join("");
  $("#pfTable").innerHTML = `<thead><tr><th class="l">Position</th><th class="l">Side</th><th>Quantity</th><th>Entry</th><th>Price</th><th>Profit / loss</th><th class="l">Opened</th><th>Beta</th><th>Delta</th><th>Delta (shares)</th><th>Acts like (${esc(t.bench)} ${esc(t.unit)})</th><th>Value</th><th>Days left</th></tr></thead><tbody>` +
    d.positions.map(p => p.error ? `<tr><td class="l">${esc(p.und)}</td><td colspan="12" class="l neg">${esc(p.error)}</td></tr>` :
      `<tr><td class="l"><span class="tk">${esc(p.label)}</span></td><td class="l">${badge(p.qty < 0 ? "Short" : "Long", p.qty < 0 ? "r" : "g")}</td><td>${num(Math.abs(p.qty), Number.isInteger(p.qty) ? 0 : 4)}</td><td>${p.avg != null ? px(p.avg) : "–"}</td><td>${px(p.est ?? p.price)}</td>
       <td>${p.pl == null ? "–" : `<span class="${p.pl >= 0 ? "pos" : "neg"}">${p.pl >= 0 ? "+" : ""}${usd0(p.pl)}</span> ${pct(p.pl_pct)}`}</td><td class="l">${p.opened ? `${esc(p.opened)} <span class="muted">${p.days_held}d</span>` : "–"}</td>
       <td>${num(p.beta, 2)}</td><td>${p.delta != null ? num(p.delta, 2) : "1.00"}</td><td>${num(p.delta_sh, Number.isInteger(p.delta_sh) ? 0 : 4)}</td><td><b>${num(p.bwd, Math.max(1, bq(p.bwd)))}</b></td><td>${usd0(p.value)}</td><td>${p.dte ?? "–"}</td></tr>`).join("") + "</tbody>";
}
function pfEdit() {
  $("#pfEdit").innerHTML = `<thead><tr><th class="l">Ticker</th><th class="l">Type</th><th class="l">Long / short</th><th class="l" title="Shares, or option contracts">Quantity</th><th class="l" title="What you paid or received per share (per option share for options). Optional: used for profit and loss">Entry price</th><th class="l" title="The day you opened it. Optional">Entry date</th><th class="l">Strike</th><th class="l">Expiration</th><th></th></tr></thead><tbody>` +
    (PFE.map((p, i) => `<tr data-i="${i}"><td class="l"><input type="text" data-f="und" value="${esc(p.und)}" style="width:90px;text-transform:uppercase" placeholder="${US ? "AAPL" : esc(MKT.bench[0]?.[0] || "")}" aria-label="Ticker"></td>
      <td class="l"><select data-f="kind" aria-label="Type">${(US ? ["stock", "call", "put"] : ["stock"]).map(k => `<option value="${k}"${k === p.kind ? " selected" : ""}>${US ? k : "spot"}</option>`).join("")}</select></td>
      <td class="l"><select data-f="side" aria-label="Long or short">${["long", "short"].map(k => `<option${k === p.side ? " selected" : ""}>${k}</option>`).join("")}</select></td>
      <td class="l"><input type="number" data-f="qty" value="${esc(p.qty)}" min="0" step="any" style="width:90px" aria-label="Quantity"></td>
      <td class="l"><input type="number" data-f="avg" value="${esc(p.avg)}" min="0" step="any" style="width:100px" aria-label="Entry price"></td>
      <td class="l"><input type="date" data-f="opened" value="${esc(p.opened)}" aria-label="Entry date"></td>
      <td class="l"><input type="number" data-f="strike" value="${esc(p.strike)}" step="0.5" style="width:90px" aria-label="Strike"${p.kind === "stock" ? " disabled" : ""}></td>
      <td class="l"><input type="date" data-f="exp" value="${esc(p.exp)}" aria-label="Expiration"${p.kind === "stock" ? " disabled" : ""}></td>
      <td><button class="btn sm ghost" data-f="rm" title="Remove">✕</button></td></tr>`).join("") || `<tr><td class="l muted" colspan="9">No positions yet.</td></tr>`) + "</tbody>";
  $$("#pfEdit [data-f]").forEach(el => { const i = +el.closest("tr").dataset.i, f = el.dataset.f;
    if (f === "rm") el.onclick = () => { PFE.splice(i, 1); pfEdit(); };
    else el.onchange = () => { PFE[i][f] = el.value; if (f === "kind") pfEdit(); }; });
}
$("#pfAdd").onclick = () => { PFE = PFE || []; PFE.push({und: "", kind: "stock", side: "long", qty: US ? 100 : 1, avg: "", opened: "", strike: "", exp: ""}); pfEdit(); };
$("#pfSave").onclick = async () => { $("#pfMsg").textContent = "Calculating…"; const d = await api("/api/portfolio", {positions: PFE || []}); PFE = null; pfShow(d); toast("Portfolio saved"); };

// ------------------------------------------------------------------ events calendar
// ------------------------------------------------------------------ events calendar
const CAL = Object.assign({impact: "medium", days: 120, my: true, past: false}, store.get("cal", {}));
let CALDATA = null;
const ET_FMT = new Intl.DateTimeFormat("en-US", {timeZone: "America/New_York", hourCycle: "h23",
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit"});
function etToDate(d, tm) {             // "2026-10-14", "08:30" (ET) -> Date
  const guess = new Date(`${d}T${tm || "09:30"}:00Z`);
  const p = Object.fromEntries(ET_FMT.formatToParts(guess).map(x => [x.type, x.value]));
  const asUtc = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour % 24, +p.minute);
  return new Date(guess.getTime() + (guess.getTime() - asUtc));
}
const localTz = Intl.DateTimeFormat().resolvedOptions().timeZone;
const isEtLocal = /New_York|Detroit|Toronto|Indiana\/Indianapolis/.test(localTz);
function fmtEvTime(e) {
  if (!e.time) return e.code === "HOLIDAY" ? "all day" : e.code === "EARN" ? '<span class="muted">before open / after close: check</span>' : "";
  const [h, m] = e.time.split(":").map(Number);
  const et = `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"} ET`;
  if (isEtLocal) return et;
  const loc = etToDate(e.date, e.time).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
  return `${et} <span class="muted">(${loc} local)</span>`;
}
const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const dayDiff = d => Math.round((new Date(d + "T12:00") - new Date(todayIso() + "T12:00")) / 864e5);
const relDay = n => n === 0 ? "today" : n === 1 ? "tomorrow" : n === -1 ? "yesterday" : n > 0 ? `in ${n}d` : `${-n}d ago`;

function myEarnings() {            // earnings dates the app already knows for your lists (no extra requests)
  const out = {};
  const add = (t, d, why) => { if (t && d && !out[t]) out[t] = {date: String(d).slice(0, 10), why}; };
  [...(S.rows || [])].sort((a, b) => (b.rank || 0) - (a.rank || 0)).slice(0, 60)
    .forEach(r => add(r.t, r.fund?.next_earnings, "Screens"));
  return out;
}

function calEvents() {
  if (!CALDATA) return [];
  let ev = [...CALDATA.events];
  if (CAL.my) {
    const have = new Set(ev.filter(e => e.code === "EARN").map(e => e.ticker));
    for (const [t, v] of Object.entries(myEarnings())) if (!have.has(t))
      ev.push({date: v.date, time: "", code: "EARN", type: "Earnings", label: `${t} earnings`, ticker: t, impact: "medium",
               note: `High on your ${v.why} list. Expect a gap on the report.`, mine: true});
  }
  return ev;
}

function calFilter(e) {
  const n = dayDiff(e.date);
  if (n < (CAL.past ? -7 : 0) || n > CAL.days) return false;
  if (CAL.impact === "high") return e.impact === "high" || e.code === "HOLIDAY";
  if (CAL.impact === "medium") return e.impact !== "low";
  return true;
}

async function loadCalendar(refresh = false) {
  $("#calInfo").textContent = refresh ? "refreshing earnings…" : "loading…";
  try {
    const d = await api("/api/events", {days: 400, refresh});
    if (!Array.isArray(d.events)) throw new Error(d.error || "restart app.py to load the calendar");
    CALDATA = d;
  } catch (e) { $("#calInfo").textContent = "could not load: " + (e.message || e); return; }
  $("#calInfo").textContent = `official dates checked ${CALDATA.verified}` + (CALDATA.error ? ` · earnings: ${CALDATA.error}` : "");
  renderCalendar(); renderEventStrip();
}

function renderCalendar() {
  const ord = {high: 0, medium: 1, low: 2, info: 3};
  const ev = calEvents().filter(calFilter).sort((a, b) => a.date.localeCompare(b.date) || (a.time || "99").localeCompare(b.time || "99") || ord[a.impact] - ord[b.impact]);
  const out = $("#calOut");
  if (!CALDATA) { out.innerHTML = ""; return; }
  if (!ev.length) { out.innerHTML = `<div class="card muted">No events in this range.</div>`; return; }
  const weeks = {};
  for (const e of ev) {
    const d = new Date(e.date + "T12:00"); const mon = new Date(d); mon.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    const k = mon.toISOString().slice(0, 10);
    ((weeks[k] ||= {})[e.date] ||= []).push(e);
  }
  const t0 = todayIso();
  out.innerHTML = (CALDATA.warning ? `<div class="warnbox">${esc(CALDATA.warning)}</div>` : "") +
    Object.entries(weeks).map(([wk, days]) => {
      const highs = Object.values(days).flat().filter(e => e.impact === "high").length;
      const wd = new Date(wk + "T12:00");
      const title = dayDiff(wk) <= 0 && dayDiff(wk) > -7 ? "This week" : dayDiff(wk) > 0 && dayDiff(wk) <= 7 ? "Next week" : `Week of ${wd.toLocaleDateString([], {month: "short", day: "numeric"})}`;
      return `<div class="card calweek"><h3>${title} ${highs ? `<span class="tag ${highs >= 3 ? "r" : "w"}">${highs} high-impact</span>` : ""}</h3>` +
        Object.entries(days).map(([d, list]) => {
          const n = dayDiff(d), dt = new Date(d + "T12:00");
          return `<div class="calday ${d === t0 ? "today" : n < 0 ? "past" : ""}">
            <div class="dlabel">${dt.toLocaleDateString([], {weekday: "short", month: "short", day: "numeric"})}<small>${relDay(n)}</small></div>
            <div>${list.map(e => `<div class="calev"><span class="imp ${e.impact}" title="${e.impact} impact"></span>
              <span class="tm">${fmtEvTime(e)}</span>
              <span class="nm">${e.ticker ? `<a href="#" data-research="${esc(e.ticker)}" style="font-size:inherit">${esc(e.label)}</a>` : esc(e.label)}</span>
              ${e.sep ? '<span class="tag b">dot plot</span>' : ""}${e.mine ? '<span class="tag b">my stock</span>' : ""}
              ${e.src ? `<a href="${esc(e.src)}" target="_blank" rel="noopener">source ↗</a>` : ""}
              <span class="note">${esc(e.note || "")}</span></div>`).join("")}</div></div>`;
        }).join("") + `</div>`;
    }).join("");
  $$("[data-research]", out).forEach(a => a.onclick = ev => { ev.preventDefault(); runResearch(a.dataset.research); showTab("search"); });
}

function renderEventStrip() {          // "next 7 days" summary, shown only inside the Calendar tab
  const box = $("#calWeekRisk");
  if (!box || !CALDATA) return;
  const now = new Date();
  const up = calEvents().filter(e => (e.impact === "high" || e.code === "HOLIDAY" || e.code === "EARLY") && dayDiff(e.date) >= 0 && dayDiff(e.date) <= 7)
    .filter(e => !(dayDiff(e.date) === 0 && e.time && etToDate(e.date, e.time) < new Date(now - 3 * 3600e3)))
    .filter(e => !e.mine)
    .sort((a, b) => a.date.localeCompare(b.date) || (a.time || "").localeCompare(b.time || ""));
  if (!up.length) { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="card"><b>Next 7 days, high impact:</b><div class="eventlist">` + up.slice(0, 8).map(e => {
    const n = dayDiff(e.date);
    const tm = e.time ? " " + fmtEvTime(e).replace(/ <span.*$/, "") : "";
    return `<span class="ev"><span class="imp ${e.impact}"></span> <b>${n <= 1 ? relDay(n) : new Date(e.date + "T12:00").toLocaleDateString([], {weekday: "short", month: "short", day: "numeric"})}</b>${tm} · ${esc(e.label)}</span>`;
  }).join("") + `</div></div>`;
}

try {
$("#calImpact").value = CAL.impact; $("#calDays").value = String(CAL.days); $("#calMy").checked = CAL.my; $("#calPast").checked = CAL.past;
const calSave = () => { CAL.impact = $("#calImpact").value; CAL.days = +$("#calDays").value; CAL.my = $("#calMy").checked; CAL.past = $("#calPast").checked; store.set("cal", CAL); renderCalendar(); renderEventStrip(); };
["#calImpact", "#calDays", "#calMy", "#calPast"].forEach(id => $(id).onchange = calSave);
$("#calRefresh").onclick = () => loadCalendar(true);
setInterval(renderEventStrip, 10 * 60e3);
setInterval(() => loadCalendar(false), 6 * 3600e3);
} catch (e) { console.error("calendar init", e); }


// ------------------------------------------------------------------ Insiders tab (scanner/insiders.py)
// corp rows:     [ticker, filed, traded, owner, title, code P|S, shares, price, value, sharesAfter, src]
// congress rows: [ticker, filed, traded, member, district, type P|S|S*|E, amtLo, amtHi, owner, asset, doc]
const INS = {data: null, days: 90, ticker: null, tdata: null, poll: null, loadedDays: null};
const INSF = Object.assign({src: "all", side: "all", min: 0, scan: false, days: 90}, store.get("ins", {}));
const usdBig = v => v == null ? "–" : v >= 1e9 ? "$" + num(v / 1e9, 2) + "B" : v >= 1e6 ? "$" + num(v / 1e6, 1) + "M" : v >= 1e3 ? "$" + num(v / 1e3, 0) + "K" : "$" + num(v, 0);
const congMid = r => r[6] == null ? null : r[7] == null ? r[6] : (r[6] + r[7]) / 2;
let INS_IDX = {rows: null, map: null};
const insRow = t => { if (INS_IDX.rows !== S.rows) INS_IDX = {rows: S.rows, map: new Map(S.rows.map(r => [r.t, r]))}; return INS_IDX.map.get(t); };
// sector / industry for any stock: your scan first, otherwise whatever the data source supplied
const insSecInd = t => { const r = insRow(t); if (r) return r; const i = INS.data?.info?.[t] || INS.tdata?.info?.[t];
  return i ? {sector: i[0], industry: i[1]} : null; };
const insName = t => insRow(t)?.name || INS.data?.names?.[t] || INS.tdata?.names?.[t] || "";
function insWeek(d) {                      // Monday of that week, as YYYY-MM-DD
  const x = new Date(d + "T12:00"); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x.toISOString().slice(0, 10);
}
// all trades as one normalised list: {t, filed, traded, who, role, side, shares, price, value, lo, hi, after, src, kind}
function insTrades(d) {
  const out = [];
  if (INSF.src !== "cong") for (const r of d.corp || []) out.push({t: r[0], filed: r[1], traded: r[2], who: r[3], role: r[4], side: r[5], shares: r[6],
    price: r[7], value: r[8], after: r[9], src: r[10], bad: !!r[11], kind: "corp"});
  if (INSF.src !== "corp") for (const r of d.congress || []) out.push({t: r[0], filed: r[1], traded: r[2], who: r[3], role: "House · " + (r[4] || ""),
    side: r[5][0] === "S" ? "S" : r[5][0] === "P" ? "P" : "E", partial: r[5] === "S*", lo: r[6], hi: r[7], value: congMid(r), owner: r[8], asset: r[9], doc: r[10], src: "House", kind: "cong"});
  return out;
}
function insFiltered(list) {
  const cut = new Date(); cut.setDate(cut.getDate() - INSF.days); const c = cut.toISOString().slice(0, 10);
  return list.filter(x => !x.bad && (x.filed || x.traded || "") >= c && (INSF.side === "all" || x.side === INSF.side) &&
    (!INSF.min || (x.kind === "cong" ? (x.lo ?? 0) : (x.value ?? 0)) >= INSF.min) && (!INSF.scan || insRow(x.t)));
}
async function loadInsiders(force) {
  const days = Math.max(INSF.days, 90);
  if (!force && INS.data && INS.loadedDays >= days) return renderInsiders();
  $("#insStatus").textContent = "Loading…";
  try { INS.data = await api(`/api/insiders?days=${days}`); INS.loadedDays = days; } catch (e) { $("#insStatus").textContent = "Couldn't load insider data: " + e; return; }
  renderInsiders();
  clearTimeout(INS.poll); if (INS.data.status?.loading) INS.poll = setTimeout(() => $("#tab-insiders").classList.contains("active") && loadInsiders(true), 6000);      // still fetching in the background
}
const insStatusText = d => d && !d.demo ? `Company insiders' open-market purchases and sales through ${esc(d.via || "OpenBB")}${d.status?.covered ? `, for your watchlist and the strongest stocks in the scan (${d.status.covered} tickers)` : ""}. Type a ticker for any other stock. No Congress trades: neither source has a feed for them.${d.status?.loading ? ` <b>Loading ${d.status.loading} more…</b>` : ""}${d.status?.error ? ` <span class="neg">${esc(d.status.error)}</span>` : ""}`
  : `<b class="neg">Example data.</b> These trades and names are made up to show what the tab looks like; nothing is downloaded. See <code>scanner/insiders.py</code> to plug in a real source.`;
function insSyncInputs() {
  $("#insSrc").value = INSF.src; $("#insDays").value = String(INSF.days); $("#insSide").value = INSF.side;
  $("#insMin").value = INSF.min || ""; $("#insScan").checked = !!INSF.scan;
}
for (const [id, k, conv] of [["insSrc", "src", String], ["insDays", "days", Number], ["insSide", "side", String], ["insMin", "min", v => +v || 0], ["insScan", "scan", null]])
  $("#" + id).onchange = e => { INSF[k] = conv ? conv(e.target.value) : e.target.checked; store.set("ins", INSF); k === "days" ? loadInsiders() : renderInsiders(); };
$("#insGo").onclick = () => showInsiders($("#insTicker").value);
$("#insTicker").onkeydown = e => { if (e.key === "Enter") showInsiders(e.target.value); };
$("#insClear").onclick = () => { INS.ticker = null; INS.tdata = null; $("#insTicker").value = ""; renderInsiders(); };
// open the Insiders tab on one stock (from the Search tab, the stock drawer, or a click in this tab)
async function showInsiders(t) {
  t = String(t || "").trim().toUpperCase(); if (!t) return;
  showTab("insiders"); $("#insTicker").value = t; INS.ticker = t;
  if (!INS.data) await loadInsiders();
  try { INS.tdata = await api("/api/insiders?t=" + encodeURIComponent(t)); } catch (e) { INS.tdata = null; }
  renderInsiders();
  $("#insTickerCard").scrollIntoView({behavior: "smooth", block: "start"});
}
function insWho(x) {
  return x.kind === "cong" ? `<b>${esc(x.who)}</b> <span class="muted">${esc(x.role)}${x.owner ? " · " + esc({SP: "spouse", JT: "joint", DC: "child"}[x.owner] || x.owner) : ""}</span>`
    : `${esc(x.who)} <span class="muted">${esc(x.role || "")}</span>`;
}
function insTable(list, limit = 600) {
  return `<thead><tr><th class="l">Filed</th><th class="l">Traded</th><th class="l">Stock</th><th class="l">Who</th><th>Side</th><th>Shares</th><th>Price</th><th>Value</th><th title="Company insiders: how much this trade changed their holding">Holding change</th><th class="l">Source</th></tr></thead><tbody>` +
    list.slice(0, limit).map(x => {
      const r = insRow(x.t), buy = x.side === "P";
      const before = x.after == null ? null : buy ? x.after - x.shares : x.after + x.shares;
      const chg = x.kind === "corp" && before != null && x.shares ? (buy ? x.shares / Math.max(1, before) : -x.shares / Math.max(1, before)) * 100 : null;
      const chgTxt = chg == null ? "–" : buy && (before <= 0 || chg > 1000) ? `<span class="pos">new stake</span>` : pct(chg, 0);
      const val = x.kind === "cong" ? (x.hi ? `${usdBig(x.lo)}–${usdBig(x.hi)}` : x.lo ? `${usdBig(x.lo)}+` : "–") : usdBig(x.value);
      return `<tr data-t="${esc(x.t)}" class="${x.bad ? "" : buy ? "rowg" : x.side === "S" ? "rowr" : ""}"${x.bad ? ` title="Price or value looks like a filing error (e.g. a price in another currency): left out of the totals and charts"` : ""}><td class="l">${esc(x.filed || "")}</td><td class="l">${esc(x.traded || "")}</td>
        <td class="l"><span class="tk">${esc(x.t)}</span> <span class="nm" title="${esc(insName(x.t))}">${esc(insSecInd(x.t)?.industry || insName(x.t) || (x.kind === "cong" ? x.asset || "" : ""))}</span></td>
        <td class="l">${insWho(x)}</td><td>${badge(buy ? "Buy" : x.side === "S" ? (x.partial ? "Sell (part)" : "Sell") : "Exchange", buy ? "g" : x.side === "S" ? "r" : "")}</td>
        <td>${x.shares ? fmtBig(x.shares) : "–"}</td><td>${x.price ? num(x.price, 2) : "–"}</td><td><b>${val}</b>${x.bad ? ` <span class="tag w">filing error?</span>` : ""}</td>
        <td>${chgTxt}</td><td class="l muted">${x.kind === "cong" ? "example" : esc(x.src)}</td></tr>`;
    }).join("") + `</tbody>`;
}
function insBindRows(sel) { $$(sel + " tbody tr[data-t]").forEach(tr => tr.onclick = e => { if (e.target.closest("a")) return; showInsiders(tr.dataset.t); }); }
function renderInsiders() {
  insSyncInputs();
  const d = INS.data; if (!d) return;
  $("#insStatus").innerHTML = insStatusText(d);
  const all = insTrades(d), list = insFiltered(all);
  const buys = list.filter(x => x.side === "P"), sells = list.filter(x => x.side === "S");
  // ---- headline numbers
  const co = a => new Set(a.map(x => x.t)).size, sum = a => a.reduce((s, x) => s + (x.value || 0), 0);
  const cb = co(buys.filter(x => x.kind === "corp")), cs = co(sells.filter(x => x.kind === "corp"));
  const clusters = insClusters(buys.filter(x => x.kind === "corp"));
  const cg = list.filter(x => x.kind === "cong"), cgB = cg.filter(x => x.side === "P").length, cgS = cg.filter(x => x.side === "S").length;
  const ratio = cs ? cb / cs : null;
  const yr = insTrades(Object.assign({}, d, {congress: []})).filter(x => x.kind === "corp");
  const wk = insWeekly(yr), avgRatio = wk.length ? wk.reduce((s, w) => s + (w.cs ? w.cb / w.cs : 0), 0) / wk.length : null;
  const per = {30: "1 month", 90: "3 months", 180: "6 months", 365: "1 year"}[INSF.days] || INSF.days + " days";
    $("#insStats").innerHTML =
    stat("Companies with insider buying", cb.toLocaleString(), `${buys.filter(x => x.kind === "corp").length.toLocaleString()} purchases · ${usdBig(sum(buys.filter(x => x.kind === "corp")))} · ${per}`, "--good") +
    stat("Buyers ÷ sellers", ratio == null ? "–" : num(ratio, 2), `${cb} companies bought vs ${cs} sold${avgRatio ? ` · weekly average ${num(avgRatio, 2)}` : ""}`, ratio == null ? null : avgRatio && ratio > avgRatio * 1.25 ? "--good" : avgRatio && ratio < avgRatio * 0.75 ? "--bad" : null) +
    stat("Cluster buys", clusters.length.toLocaleString(), "stocks with 2+ insiders buying", clusters.length ? "--good" : null) +
    stat("Congress trades", `${cgB} / ${cgS}`, `buys / sells reported (House) · ${per}`, null);
  // ---- one stock
  insTickerCard();
  // ---- tables
  $("#tblInsCluster").innerHTML = clusters.length ? `<thead><tr><th class="l">Stock</th><th>Insiders</th><th>Bought</th><th>Avg price</th><th>Now</th><th class="l">Last buy</th></tr></thead><tbody>` +
    clusters.slice(0, 60).map(c => { const r = insRow(c.t), since = r?.price && c.avg ? (r.price / c.avg - 1) * 100 : null;
      return `<tr data-t="${esc(c.t)}"><td class="l"><span class="tk">${esc(c.t)}</span> <span class="nm">${esc(insSecInd(c.t)?.industry || insName(c.t))}</span></td><td><b>${c.n}</b></td><td>${usdBig(c.usd)}</td>
        <td>${c.avg ? num(c.avg, 2) : "–"}</td><td>${r?.price ? num(r.price, 2) : "–"} ${since != null ? pct(since, 0) : ""}</td><td class="l">${c.last}</td></tr>`; }).join("") + "</tbody>"
    : `<tbody><tr><td class="l muted">No cluster buys in this period.</td></tr></tbody>`;
  // one line per buyer and stock (a big holder often files a purchase every few days)
  const tg = {};
  for (const x of buys) { if (!x.value) continue; const k = x.t + "|" + x.who, g = tg[k];
    if (!g) tg[k] = Object.assign({}, x, {n: 1}); else { g.value += x.value; g.n++; if (x.kind === "cong") { g.lo = (g.lo || 0) + (x.lo || 0); g.hi = g.hi != null && x.hi != null ? g.hi + x.hi : null; } if (x.filed > g.filed) g.filed = x.filed; } }
  const top = Object.values(tg).sort((a, b) => b.value - a.value).slice(0, 40);
  $("#tblInsTop").innerHTML = top.length ? `<thead><tr><th class="l">Stock</th><th class="l">Who</th><th>Bought</th><th class="l">Last filed</th></tr></thead><tbody>` +
    top.map(x => `<tr data-t="${esc(x.t)}"><td class="l"><span class="tk">${esc(x.t)}</span> <span class="nm">${esc((insSecInd(x.t)?.industry || insName(x.t)).slice(0, 28))}</span></td><td class="l">${insWho(x)}</td><td><b>${x.kind === "cong" ? (x.hi ? `${usdBig(x.lo)}–${usdBig(x.hi)}` : usdBig(x.lo) + "+") : usdBig(x.value)}</b>${x.n > 1 ? ` <span class="muted">${x.n} buys</span>` : ""}</td><td class="l">${x.filed}</td></tr>`).join("") + "</tbody>"
    : `<tbody><tr><td class="l muted">No purchases in this period.</td></tr></tbody>`;
  $("#insCount").textContent = `· ${list.length.toLocaleString()} trades${list.length > 600 ? " (newest 600 shown)" : ""}`;
  $("#tblIns").innerHTML = list.length ? insTable(list) : `<tbody><tr><td class="l muted">No trades match. ${d.meta?.corp_rows ? "Loosen the filters." : "Press Update data to load them."}</td></tr></tbody>`;
  ["#tblIns", "#tblInsCluster", "#tblInsTop"].forEach(insBindRows);
}
function insWeekly(list) {
  const g = {};
  for (const x of list) { if (!x.filed) continue; const w = (g[insWeek(x.filed)] ||= {week: insWeek(x.filed), b: new Set(), s: new Set(), usd: 0, nb: 0, ns: 0});
    if (x.side === "P") { w.b.add(x.t); w.usd += x.value || 0; w.nb++; } else if (x.side === "S") { w.s.add(x.t); w.ns++; } }
  return Object.values(g).sort((a, b) => a.week < b.week ? -1 : 1).map(w => ({week: w.week, cb: w.b.size, cs: w.s.size, usd: w.usd, nb: w.nb, ns: w.ns}));
}
function insClusters(buys) {
  // an insider counts when they bought $10K+ in total: leaves out automatic employee-plan purchases of a few shares
  const per = {};
  for (const x of buys) { const k = x.t + "|" + x.who; (per[k] ||= {t: x.t, who: x.who, usd: 0, sh: 0, last: ""}); per[k].usd += x.value || 0; per[k].sh += x.shares || 0; if (x.filed > per[k].last) per[k].last = x.filed; }
  const g = {};
  for (const p of Object.values(per)) { if (p.usd < 1e4) continue; const c = (g[p.t] ||= {t: p.t, who: new Set(), usd: 0, sh: 0, last: ""});
    c.who.add(p.who); c.usd += p.usd; c.sh += p.sh; if (p.last > c.last) c.last = p.last; }
  return Object.values(g).filter(c => c.who.size >= 2).map(c => ({t: c.t, n: c.who.size, usd: c.usd, avg: c.sh ? c.usd / c.sh : null, last: c.last}))
    .sort((a, b) => b.n - a.n || b.usd - a.usd);
}
async function insTickerCard() {
  const card = $("#insTickerCard"), t = INS.ticker, td = INS.tdata;
  $("#insClear").hidden = !t; card.hidden = !t;
  if (!t) return;
  if (!td) { card.innerHTML = `<h3>${esc(t)}</h3><p class="muted">Loading…</p>`; return; }
  const list = insTrades(td).sort((a, b) => (b.filed || "") < (a.filed || "") ? -1 : 1);
  const row = td.row || insRow(t);
  const yb = list.filter(x => x.side === "P" && !x.bad), ys = list.filter(x => x.side === "S" && !x.bad), nBad = list.filter(x => x.bad).length;
  const sum = a => a.reduce((s, x) => s + (x.value || 0), 0);
  card.innerHTML = `<div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:flex-start">
      <div><h3 style="margin:0">${esc(t)} <span class="muted">${esc(row?.name || td.names?.[t] || "")}${(row?.industry || td.info?.[t]?.[1]) ? " · " + esc(row?.industry || td.info[t][1]) : ""}</span></h3>
        <div class="muted" style="margin-top:4px">Last 13 months: <b class="pos">${yb.length} buy(s) · ${usdBig(sum(yb))}</b> · <b class="neg">${ys.length} sale(s) · ${usdBig(sum(ys))}</b>
        ${nBad ? ` · <span class="tag w">${nBad} filing(s) with an implausible price left out</span>` : ""}</div></div>
      <div class="rslinks">${row ? `<button class="btn sm" id="insOpen">Open chart</button>` : ""} <button class="btn sm primary" id="insResearch">Research ${esc(t)} in Search ›</button></div></div>
    <div class="tablewrap" style="max-height:360px;margin-top:10px"><table class="grid" id="tblInsT">${list.length ? insTable(list, 400) : `<tbody><tr><td class="l muted">No open-market insider or Congress trades stored for ${esc(t)}.</td></tr></tbody>`}</table></div>`;
  $("#insOpen")?.addEventListener("click", () => openDrawer(t));
  $("#insResearch").onclick = () => { showTab("search"); runResearch(t); };
}


// ------------------------------------------------------------------ boot
syncFilters();
(async () => {
  await loadSettings().catch(e => console.error("settings", e));
  await loadResults().catch(e => console.error("results", e));
  pollStatus();
  const q = new URLSearchParams(location.search);          // /?tab=search&t=NVDA (links from the Notes page)
  showTab(q.get("tab") || store.get("tab", "screens"));
  if (q.get("t")) runResearch(q.get("t"));
})();
window.APP = {$, $$, api, esc, num, pct, plot, stat, toast, MKT};
})();
