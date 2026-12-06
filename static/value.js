/* Value tab (scanner/value.py): a list of stocks against six plain cheapness and safety checks, and a button that sends the
   list to the Bot market to be backtested as an equal-money basket. Stock markets only (US, UK, India). */
(() => {
"use strict";
const {$, $$, api, esc, num, pct, stat, toast, MKT} = window.APP;
if (!(MKT.tabs || []).includes("value")) return;
const KEY = "ss2_value_" + MKT.id;
let LOADED = false;
const saved = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; } };
const typed = () => $("#valTickers").value.toUpperCase().split(/[\s,;]+/).filter(Boolean).slice(0, 40);
const n1 = (v, suffix = "") => v == null ? "–" : num(v, 1) + suffix;

async function load(tickers) {
  $("#valMsg").textContent = "Loading fundamentals…";
  const r = await api("/api/value", {tickers}).catch(e => ({error: String(e)}));
  $("#valMsg").textContent = "";
  if (r.error) { $("#valMsg").innerHTML = `<span class="neg">${esc(r.error)}</span>`; return; }
  if (!tickers.length) $("#valTickers").value = r.rows.map(x => x.t).join(", ");
  const m = r.median, sample = !tickers.length || tickers.join() === r.sample.join();
  $("#valOut").innerHTML = `<div class="card"><h3>${sample ? "Sample value portfolio" : "Your value portfolio"} <span class="muted">· ${r.rows.length} stocks · medians below</span></h3>
    ${sample ? `<p class="hint" style="max-width:none"><b>An example, not a recommendation.</b> These are large, long-listed companies picked so the tab has something to show. Replace them with your own list above.</p>` : ""}
    <div class="mstats">${stat("P/E", n1(m.pe), "price ÷ yearly earnings")}${stat("Price / book", n1(m.pb), "price ÷ net assets")}${stat("EV / EBITDA", n1(m.ev_ebitda), "whole company ÷ operating profit")}${stat("Dividend yield", n1(m.div_yield, "%"), "a year")}${stat("Free-cash-flow yield", n1(m.fcf_yield, "%"), "cash left after investment ÷ value")}${stat("Checks passed", n1(m.passed), `of ${r.checks.length}, median`)}</div>
    <div class="tablewrap" style="max-height:640px;margin-top:12px"><table class="grid"><thead><tr><th class="l">Stock</th><th>Price</th><th>12M</th><th>P/E</th><th title="On next year's expected earnings">Fwd P/E</th><th>P/B</th><th>EV/EBITDA</th><th>Div yield</th><th>FCF yield</th><th>Debt/equity</th><th>Margin</th><th>ROE</th><th title="${esc(r.checks.join(" · "))}">Checks</th></tr></thead><tbody>
    ${r.rows.map(x => `<tr title="${esc(x.missing ? "No fundamentals came back for this symbol" : x.why.join(" · ") || "No check passed")}"><td class="l"><span class="tk">${esc(x.t)}</span> <span class="nm">${esc(x.name)}</span></td><td>${x.price == null ? "–" : num(x.price, 2)}</td><td>${x.y1 == null ? "–" : pct(x.y1, 0)}</td>
      <td>${n1(x.pe)}</td><td>${n1(x.fpe)}</td><td>${n1(x.pb)}</td><td>${n1(x.ev_ebitda)}</td><td>${n1(x.div_yield, "%")}</td><td>${n1(x.fcf_yield, "%")}</td><td>${x.de == null ? "–" : num(x.de, 0) + "%"}</td><td>${n1(x.margin, "%")}</td><td>${n1(x.roe, "%")}</td>
      <td>${x.known ? `<span class="tag ${x.passed >= 4 ? "g" : x.passed <= 1 ? "r" : ""}">${x.passed} / ${x.known}</span>` : "–"}</td></tr>`).join("")}</tbody></table></div>
    <p class="hint" style="max-width:none">The checks: ${r.checks.map(esc).join(" · ")}. Hover a row to see which ones it passed; change the thresholds in <code>scanner/value.py</code>. A cheap stock can stay cheap or be cheap for a reason: these numbers are a first filter, not advice. Fundamentals are Yahoo's, cached for three days; a blank means Yahoo has no figure.${r.sec && r.sec.length ? ` For ${r.sec.length} of these stocks, P/E, P/B, margin and free-cash-flow yield are instead worked out from the company's own SEC filings (through edgartools) at the latest scan price.` : ""}${r.sec_error ? ` <span class="neg">SEC filings failed for some: ${esc(r.sec_error)}</span>` : ""}</p></div>`;
}
function show() {
  if (LOADED) return;
  LOADED = true;
  $("#valTickers").value = saved().join(", ");
  $("#valGo").onclick = () => { const t = typed(); try { localStorage.setItem(KEY, JSON.stringify(t)); } catch {} load(t); };
  $("#valSample").onclick = () => { try { localStorage.removeItem(KEY); } catch {} $("#valTickers").value = ""; load([]); };
  $("#valBacktest").onclick = async () => {
    const r = await api("/api/value/backtest", {tickers: typed()}).catch(() => ({error: "The app is not answering."}));
    if (r.error) return toast(r.error, 5000);
    toast("Opening the Bot market to backtest this portfolio…", 20000);
    for (let i = 0; i < 120; i++) { await new Promise(ok => setTimeout(ok, 1000));
      const s = await api("/api/settings").catch(() => null);
      if (s && s.markets?.id === "bot") return location.assign("/?tab=bbacktest"); }
    toast("The app did not come back: start it again with python3 run.py.", 15000);
  };
  load(saved());
}
window.VALUE = {show};
})();
