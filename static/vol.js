/* Volatility tab: one stock's implied-volatility surface in 3D, from the same Yahoo option chains the Options tab reads
   (scanner/options.py works out the volatilities). US market only: Yahoo lists no option chains for the other markets. */
(() => {
"use strict";
const {$, $$, api, esc, num, plot, stat, MKT} = window.APP;
if (!(MKT.tabs || []).includes("vol")) return;
let LOADED = false;

async function load() {
  const t = $("#volTicker").value.trim().toUpperCase();
  if (!t) return;
  $("#volMsg").textContent = "Reading the option chains… (one request per expiry)"; $("#volGo").disabled = true;
  const r = await api("/api/options?t=" + encodeURIComponent(t)).catch(e => ({error: String(e)}));
  $("#volGo").disabled = false; $("#volMsg").textContent = "";
  const exps = (r.exps || []).filter(e => e.rows.some(x => x.iv));
  if (r.error || !exps.length) return void ($("#volOut").innerHTML = `<div class="card"><p class="neg" style="max-width:none">${esc(r.error || (r.notes || []).join(" ") || "No option quotes came back.")}</p></div>`);
  try { localStorage.setItem("ss2_vol_t", t); } catch {}
  const pts = exps.flatMap(e => e.rows.filter(x => x.iv).map(x => [x.k, e.dte, x.iv]));
  const term = exps.filter(e => e.atm), near = term[0], far = term[term.length - 1];
  const wing = e => { const lo = e.rows.filter(x => x.iv && x.k < e.fwd * 0.93).pop(), hi = e.rows.find(x => x.iv && x.k > e.fwd * 1.07); return lo && hi ? lo.iv - hi.iv : null; };
  const m = term.reduce((a, e) => Math.abs(e.dte - 30) < Math.abs(a.dte - 30) ? e : a, term[0] || exps[0]), skew = wing(m);
  $("#volOut").innerHTML = `<div class="card"><h3>${esc(r.t)} <span class="muted">${esc(r.name || "")} · price ${num(r.spot, 2)} · ${exps.length} expiries, ${pts.length} quotes · as of ${esc(r.at)}</span>${r.demo ? ' <span class="tag r">Demo data</span>' : ""}</h3>
    <div class="mstats">${stat("Volatility, about a month out", r.iv == null ? "–" : num(r.iv, 1) + "%", "at the money, a year")}${near && far && near !== far ? stat("Near vs far", `${num(near.atm, 1)}% → ${num(far.atm, 1)}%`, near.atm > far.atm ? "near-term fear is priced higher" : "calm now, more later", near.atm > far.atm ? "--bad" : null) : ""}${skew == null ? "" : stat("Skew", (skew > 0 ? "+" : "") + num(skew, 1) + " pts", "7% below the price minus 7% above, " + m.dte + " days out")}${r.earn ? stat("Next earnings", esc(r.earn), "expiries after it carry the jump") : ""}</div>
    <canvas id="volSurf" style="width:100%;height:460px;cursor:grab;touch-action:none;margin-top:8px"></canvas>
    <p class="hint" style="max-width:none">Implied volatility (height, % a year) by strike (left to right) and days to expiry (front to back). Green is low, red is high. Each expiry uses its out-of-the-money side: puts below the price, calls above. Drag to turn it.</p>
    <h4 style="margin:10px 0 4px">At-the-money volatility by expiry</h4><div id="volTerm"></div>
    <p class="hint" style="max-width:none">${(r.notes || []).map(esc).join(" ")} The volatilities are worked out here from the quoted prices (Black's model on the forward); thinly traded strikes can be off.</p></div>`;
  window.SURFACE($("#volSurf"), pts);
  if (term.length > 1) plot($("#volTerm"), {h: 220, x: {cat: term.map(e => e.dte + "d")}, y: {fmt: v => num(v, 1) + "%"}, series: [{name: "ATM volatility", pts: term.map((e, i) => [i, e.atm])}]});
}
/* The map: every liquid symbol as a tile, coloured by how much it has moved lately (20-bar realised volatility), by sector. */
async function loadMap() {
  const r = await api("/api/volmap").catch(() => ({rows: []})), rows = r.rows;
  if (rows.length < 3) return void ($("#volMap").innerHTML = `<div class="card muted">The volatility map needs a scan first.</div>`);
  const sorted = rows.map(x => x.rv20).sort((a, b) => a - b), rank = v => sorted.findIndex(x => x >= v) / (sorted.length - 1), med = a => a.slice().sort((x, y) => x - y)[Math.floor(a.length / 2)];
  const by = {}; rows.forEach(x => (by[x.sector] ||= []).push(x));
  const sectors = Object.entries(by).map(([s, l]) => ({s, l: l.sort((a, b) => b.rv20 - a.rv20), m: med(l.map(x => x.rv20))})).sort((a, b) => b.m - a.m);
  const both = rows.filter(x => x.rv60), rising = both.filter(x => x.rv20 > x.rv60).length;
  const tile = x => `<span class="vt" data-t="${esc(x.t)}" title="${esc(x.name || x.t)}&#10;20 bars: ${num(x.rv20, 1)}% a year${x.rv60 ? `&#10;60 bars: ${num(x.rv60, 1)}%` : ""}${x.chg == null ? "" : `&#10;today: ${x.chg > 0 ? "+" : ""}${num(x.chg, 1)}%`}" style="background:hsl(${140 - 140 * rank(x.rv20)} 55% 30%)">${esc(x.t.replace(/\.(L|NS)$|=X$|USDT$/, ""))}<small>${num(x.rv20, 0)}</small></span>`;
  $("#volMap").innerHTML = `<div class="card"><h3>Volatility map <span class="muted">· ${rows.length} most-traded symbols, coloured by how much each has moved over the last 20 bars</span>${r.demo ? ' <span class="tag r">Demo data</span>' : ""}</h3>
    <div class="mstats">${stat("Typical symbol", num(med(sorted), 1) + "%", "realised volatility a year, median")}${stat("Getting wilder", both.length ? num(rising / both.length * 100, 0) + "%" : "–", "of symbols move more over 20 bars than over 60", both.length && rising / both.length > 0.6 ? "--bad" : null)}${stat("Wildest group", esc(sectors[0].s), num(sectors[0].m, 0) + "% median")}${stat("Calmest group", esc(sectors[sectors.length - 1].s), num(sectors[sectors.length - 1].m, 0) + "% median")}</div>
    <style>.vt{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;width:62px;height:40px;margin:2px;border-radius:4px;font-size:11px;font-weight:600;color:#fff;cursor:default;overflow:hidden}.vt small{font-weight:400;opacity:.8;font-size:10px}.vmg{margin:10px 0 2px;font-size:12px}</style>
    ${sectors.map(g => `<div class="vmg"><b>${esc(g.s)}</b> <span class="muted">· ${g.l.length} symbols · median ${num(g.m, 0)}%</span></div><div>${g.l.map(tile).join("")}</div>`).join("")}
    <p class="hint" style="max-width:none">Green is calm and red is wild, relative to the other symbols on this map; the small number is the volatility in % a year (the standard deviation of daily moves over 20 bars, scaled to a year). Hover a tile for the 60-bar figure${MKT.id === "us" ? "; click one to see its option surface above" : ""}. This is what prices have done, from the scan's own cache; the surface above is what option buyers expect.</p></div>`;
  if (MKT.id === "us") $$(".vt", $("#volMap")).forEach(el => { el.style.cursor = "pointer"; el.onclick = () => { $("#volTicker").value = el.dataset.t; load(); window.scrollTo({top: 0, behavior: "smooth"}); }; });
}
function show() {
  if (LOADED) return;
  LOADED = true;
  loadMap();
  if (MKT.id !== "us") return void ($("#volSurfCard").hidden = true);      // Yahoo lists option chains for US symbols only
  let t = "SPY"; try { t = localStorage.getItem("ss2_vol_t") || t; } catch {}
  $("#volTicker").value = t;
  $("#volGo").onclick = load;
  $("#volTicker").onkeydown = e => { if (e.key === "Enter") load(); };
  load();
}
window.VOLTAB = {show};
})();
