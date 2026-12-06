/* Backtest tab (scanner/backtest.py): pick a strategy, run it on Yahoo daily prices, see it against SPY. */
(() => {
"use strict";
const {$, api, esc, num, pct, plot, stat, toast} = window.APP;
let INFO = null;
const P = ["top", "min_price", "min_dvol_m", "cost_bps"];
async function info() {
  INFO = await api("/api/backtest/info");
  if (!$("#btSid").options.length) {
    $("#btSid").innerHTML = INFO.strategies.map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join("");
    P.forEach(k => $("#bt_" + k).value = INFO.defaults[k]);
  }
  const s = INFO.strategies.find(x => x.id === $("#btSid").value), d = INFO.download;
  $("#btDesc").textContent = s ? s.desc : "";
  $("#btData").innerHTML = (INFO.from ? `Prices: ${INFO.tickers.toLocaleString()} tickers, ${esc(INFO.from)} to ${esc(INFO.to)} (${INFO.long ? "the long download" : "the scan's 2-year cache; most strategies need a year of history before their first trade, so download more for a meaningful test"}).` : "No prices yet: run a scan first.") +
    (d.running ? ` <b>Downloading ${d.years} years: ${d.done}/${d.total}…</b>` : d.error ? ` <span class="neg">${esc(d.error)}</span>` : "");
  $("#btDl").disabled = d.running;
  if (d.running) setTimeout(info, 3000);
}
$("#btSid").onchange = info;
$("#btDl").onclick = async () => { const r = await api("/api/backtest/download", {years: 10}); toast(r.started ? "Download started (runs in the background)" : (r.download.error || "Already running"), 4000); info(); };
$("#btForm").onsubmit = async e => {
  e.preventDefault();
  $("#btMsg").textContent = "Running…"; $("#btRun").disabled = true;
  const r = await api("/api/backtest/run", {sid: $("#btSid").value, params: Object.fromEntries(P.map(k => [k, $("#bt_" + k).value]))}).catch(e => ({error: String(e)}));
  $("#btRun").disabled = false; $("#btMsg").textContent = "";
  if (r.error) { $("#btOut").innerHTML = `<div class="card"><p class="neg">${esc(r.error)}</p></div>`; return; }
  const row = (l, k, f) => `<tr><td class="l">${l}</td><td><b>${f(r.stats[k])}</b></td><td>${f(r.bench[k])}</td></tr>`, p1 = v => v == null ? "–" : pct(v, 1), n2 = v => v == null ? "–" : num(v, 2);
  $("#btOut").innerHTML = `<div class="card"><h3>${esc(r.name)} <span class="muted">· ${esc(r.from)} to ${esc(r.to)} · ${r.universe.toLocaleString()} stocks considered</span></h3>
    <div class="mstats">${stat("Return a year", p1(r.stats.cagr), `S&amp;P 500 (SPY): ${r.bench.cagr == null ? "–" : num(r.bench.cagr, 1) + "%"}`)}${stat("Worst fall", p1(r.stats.maxdd), `SPY: ${num(r.bench.maxdd, 1)}%`)}${stat("Sharpe", n2(r.stats.sharpe), `SPY: ${n2(r.bench.sharpe)} · no risk-free rate`)}${stat("Years tested", num(r.stats.years, 1), "the longer the better")}</div>
    <div id="btCurve" style="margin-top:12px"></div>
    <div class="tablewrap" style="max-height:none;margin-top:12px"><table class="grid"><thead><tr><th class="l"></th><th>Strategy</th><th>SPY</th></tr></thead><tbody>
      ${row("Total return", "total", p1)}${row("Return a year", "cagr", p1)}${row("Volatility a year", "vol", p1)}${row("Worst fall from a high", "maxdd", p1)}${row("Sharpe ratio", "sharpe", n2)}</tbody></table></div></div>
    <div class="card"><h3>Holdings <span class="muted">· at each rebalance, newest first</span></h3><div class="tablewrap" style="max-height:420px"><table class="grid"><thead><tr><th class="l">Date</th><th class="l">Held from the next session</th></tr></thead><tbody>
      ${r.holds.map(h => `<tr><td class="l">${esc(h.date)}</td><td class="l" style="white-space:normal">${h.tickers.map(esc).join(", ") || '<span class="muted">cash: nothing passed</span>'}</td></tr>`).join("")}</tbody></table></div></div>`;
  plot($("#btCurve"), {h: 300, x: {cat: r.curve.d}, y: {fmt: v => num(v, 2) + "×"}, series: [{name: r.name, pts: r.curve.eq.map((y, i) => [i, y])}, {name: "SPY", pts: r.curve.spy.map((y, i) => [i, y]), color: "var(--muted)"}]});
};
document.querySelector('.tabs button[data-tab="backtest"]').addEventListener("click", info);
info();
})();
