/* DoomBot (scanner/bots.py): Screens, Backtest and DoomBT (scanner/doombt.py) for rule-based bots on daily bars.
   The rules and statistics follow the Quant Math reference by Khairallah AL-Awady at OpenVibes (openvibes.si/quant-math). */
(() => {
"use strict";
const {$, $$, api, esc, num, pct, plot, stat, toast, MKT} = window.APP;
if (!MKT.bot) return;
const KEY = "ss2_bot_cfg";
let INFO = null, TAB = "bscreens";
const CFG = (() => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } })();      // {kind, markets: [], params: {kind: {}}, common: {}}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(CFG)); } catch {} };
const usd = v => v == null ? "–" : (v < 0 ? "−$" : "$") + num(Math.abs(v), 0);
const px = x => x == null ? "–" : num(x, Math.abs(x) >= 10 ? 2 : Math.abs(x) >= 0.01 ? 4 : 8);
const sigTag = s => `<span class="tag ${/^Long/.test(s) ? "g" : /^Short/.test(s) ? "r" : /^Watch/.test(s) ? "w" : ""}">${esc(s)}</span>`;
const CREDIT = `<p class="hint" style="max-width:none">The rules and statistics on this page follow the <a href="https://openvibes.si/quant-math" target="_blank" rel="noopener">Quant Math reference</a> by Khairallah AL-Awady at OpenVibes; each one is a note in this market's Notes tab. Daily bars, pretend money, no orders are placed. Not investment advice.</p>`;

function kind() { return INFO.kinds.find(k => k.id === CFG.kind) || INFO.kinds.find(k => k.id === "zscore") || INFO.kinds[0]; }
function body() {                                     // what every request sends
  const k = kind();
  return {kind: k.id, markets: CFG.markets, params: Object.assign({}, CFG.common, (CFG.params || {})[k.id], k.id === "basket" ? {basket: CFG.basket || []} : {})};
}
function drawCfg() {
  const k = kind(), vals = Object.assign({}, INFO.common, k.params, CFG.common, (CFG.params || {})[k.id]);
  const have = INFO.markets.filter(m => m.have);
  if (!CFG.markets) CFG.markets = have.map(m => m.id);
  const all = have.length && have.every(m => CFG.markets.includes(m.id));
  const inp = (key, common) => `<label>${esc(INFO.labels[key] || key)}<input type="number" step="any" min="0" data-p="${key}" data-c="${common ? 1 : ""}" value="${esc(vals[key])}" style="width:110px"></label>`;
  $("#botCfg").innerHTML = `<h3>Bot <span class="muted">· ${esc(k.desc)}</span></h3>
    <div class="form"><label>Rule<select id="botKind">${INFO.kinds.map(x => `<option value="${x.id}"${x.id === k.id ? " selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
      ${k.id === "basket" ? `<label>Symbols (as the market writes them)<input type="text" id="botBasket" value="${esc((CFG.basket || []).join(", "))}" placeholder="SHEL.L, BP.L, HSBA.L" style="width:420px;text-transform:uppercase"></label>` : ""}${Object.keys(k.params).map(key => inp(key)).join("")}${Object.keys(INFO.common).map(key => inp(key, true)).join("")}</div>
    <div style="margin:10px 0 4px"><b>Markets</b>
      <label class="chk" style="margin-left:10px"><input type="checkbox" id="botAll"${all ? " checked" : ""}> All markets</label>
      ${INFO.markets.map(m => `<label class="chk" style="margin-left:10px" title="${m.have ? m.symbols.toLocaleString() + " symbols cached" : "No prices yet: open this market in the Markets menu once"}"><input type="checkbox" data-m="${m.id}"${CFG.markets.includes(m.id) && m.have ? " checked" : ""}${m.have ? "" : " disabled"}> ${esc(m.name)}${m.have ? (m.demo ? ' <span class="muted">(demo data)</span>' : "") : ' <span class="muted">(not loaded)</span>'}</label>`).join("")}</div>
    ${TAB === "bdoombt" ? doomCfg(k) : ""}
    <div class="form" style="margin-top:8px">
      <button class="btn primary" id="botRun">${{bscreens: "Run screen", bbacktest: "Run backtest", bdoombt: "Run DoomBT"}[TAB]}</button> <span class="muted" id="botMsg"></span></div>
    ${TAB === "bbacktest" ? `<p class="hint" style="max-width:none;margin-top:8px"><button class="btn sm" id="botHist"${INFO.history.running ? " disabled" : ""}>Download 10 years of history</button> <span id="botHistMsg">${histText()}</span></p>` : ""}
    <p class="hint" style="max-width:none">Notes behind this rule: ${k.notes.map(esc).join(" · ")}. Bots use each ticked market's most-traded symbols from its cached prices; to refresh them, open that market and press Update prices.</p>`;
  $("#botKind").onchange = e => { CFG.kind = e.target.value; save(); drawCfg(); };
  $("#botAll").onchange = e => { CFG.markets = e.target.checked ? have.map(m => m.id) : []; save(); drawCfg(); };
  $$("#botCfg [data-m]").forEach(c => c.onchange = () => { CFG.markets = $$("#botCfg [data-m]:checked").map(x => x.dataset.m); save(); drawCfg(); });
  $$("#botCfg [data-p]").forEach(i => i.onchange = () => {
    if (i.dataset.c) (CFG.common ||= {})[i.dataset.p] = i.value; else ((CFG.params ||= {})[k.id] ||= {})[i.dataset.p] = i.value; save(); });
  $("#botRun").onclick = run;
  if (TAB === "bdoombt") { doomBind(k); $("#botRun").disabled = !INFO.doombt.ranges[k.id]; }
  if ($("#botBasket")) $("#botBasket").onchange = e => { CFG.basket = e.target.value.toUpperCase().split(/[\s,;]+/).filter(Boolean); save(); };
  if ($("#botHist")) $("#botHist").onclick = async () => {
    const r = await api("/api/bot/history", Object.assign(body(), {years: 10})).catch(e => ({error: String(e)}));
    INFO.history = r; drawCfg(); if (r.running) pollHist();
  };
}
const histText = () => { const h = INFO.history;
  return h.running ? `<b>Downloading ${h.years} years: ${h.done}/${h.total}…</b>` : h.error ? `<span class="neg">${esc(h.error)}</span>`
    : h.have.length ? `Long history on disk for: ${h.have.map(esc).join(", ")}. Backtests use it.` : "The scan caches hold about two years, which is too short for most of the tests below to clear. This fetches more for the ticked markets' bot symbols (1 request each, in the background; real data only)."; };
async function pollHist() { INFO = await api("/api/bot/info"); if (TAB === "bbacktest") drawCfg(); if (INFO.history.running) setTimeout(pollHist, 3000); }
async function run() {
  if (!CFG.markets.length) return toast("Tick at least one market");
  if (TAB === "bdoombt") return runDoom();
  $("#botMsg").textContent = "Working…"; $("#botRun").disabled = true;
  const path = {bscreens: "screen", bbacktest: "backtest"}[TAB];
  const r = await api("/api/bot/" + path, body()).catch(e => ({error: String(e)}));
  $("#botRun").disabled = false; $("#botMsg").textContent = "";
  if (r.error) { $("#botMsg").innerHTML = `<span class="neg">${esc(r.error)}</span>`; return; }
  ({bscreens: drawScreen, bbacktest: drawBacktest})[TAB](r);
}
const demoNote = d => d && d.length ? `<p class="hint neg" style="max-width:none"><b>Demo prices</b> for: ${d.map(esc).join(", ")}. Those markets have not been loaded for real yet, so these results are on made-up prices.</p>` : "";

// ---------------------------------------------------------------- Screens
function drawScreen(r) {
  const pair = r.kind === "pairs";
  $("#bsOut").innerHTML = `<div class="card"><h3>${esc(r.name)} <span class="muted">· as of ${esc(r.asof)} · ${r.symbols} symbols · would be ${num(r.gross, 0)}% invested, ${r.net > 0 ? "+" : ""}${num(r.net, 0)}% net</span> <button class="btn sm" id="bsBack" style="float:right" title="Test this rule, with these settings and markets, against the scorecard">Backtest this →</button></h3>${demoNote(r.demo)}
    <div class="tablewrap" style="max-height:640px"><table class="grid"><thead><tr><th class="l">${pair ? "Pair" : "Symbol"}</th><th class="l">Market</th><th class="l">Today</th><th>${esc(r.rows[0]?.ind_name || "Signal")}</th>
      ${pair ? "<th>Correlation</th><th>Hedge ratio</th><th title='Dickey-Fuller statistic: below -2.86 passes'>Stationarity</th><th>Half-life (bars)</th>" : "<th>Price</th><th>Yearly vol</th>"}<th>Target weight</th><th class="l">Why</th></tr></thead><tbody>
      ${r.rows.map(x => `<tr><td class="l"><span class="tk">${esc(x.label)}</span> <span class="nm">${esc(pair ? "" : x.name)}</span></td><td class="l muted">${esc(x.market)}</td><td class="l">${sigTag(x.signal)}</td><td>${x.ind == null ? "–" : num(x.ind, 2)}</td>
        ${pair ? `<td>${num(x.corr, 2)}</td><td>${num(x.beta, 2)}</td><td>${num(x.df, 2)}</td><td>${num(x.half_life, 1)}</td>` : `<td>${px(x.price)}</td><td>${x.vol == null ? "–" : x.vol + "%"}</td>`}
        <td>${x.weight ? pct(x.weight, 1) : "–"}${pair && x.weight_x ? ` / ${pct(x.weight_x, 1)}` : ""}</td><td class="l muted" style="white-space:normal">${esc(x.why)}</td></tr>`).join("") || `<tr><td class="l muted" colspan="9">${pair ? "No pair passes the correlation, stationarity and half-life tests right now." : "Nothing to show."}</td></tr>`}</tbody></table></div></div>${CREDIT}`;
  $("#bsBack").onclick = () => { window.showTab("bbacktest"); run(); };          // same settings card, so the backtest runs on what was screened
}

// ---------------------------------------------------------------- Agent (scanner/lab.py): an AI agent's hypotheses, each put through DoomBT
let LABT = null;
async function drawAgent() {
  clearTimeout(LABT);
  const s = await api("/api/bot/lab").catch(() => null);
  if (!s || TAB !== "bagent") return;
  const n2 = v => v == null ? "–" : num(v, 2), pv = v => v == null ? "–" : num(v * 100, 1) + "%", passed = s.runs.filter(r => r.status === "passed"), won = s.runs.filter(r => r.final && r.final.pass);
  const state = r => r.final ? (r.final.pass ? '<span class="tag g">Passed the final test</span>' : '<span class="tag r">Failed the final test</span>')
    : r.status === "passed" ? '<span class="tag b">Passed DoomBT</span>' : `<span class="tag r">Failed step ${r.stage}</span>`;
  const keep = $("#baRun") ? $("#baRun").dataset.id : "";
  $("#baOut").innerHTML = `<div class="card"><h3>Agent <span class="muted">· an AI agent proposes strategies, DoomBot tests them</span></h3>
    <div class="mstats">${stat("Hypotheses tested", s.tested, s.running ? `running: ${esc(s.running)}` : s.queued ? `${s.queued} waiting` : "none waiting")}${stat("Passed DoomBT", passed.length, "all four steps")}${stat("Passed the final test", won.length, "on bars nothing had seen")}${stat("Final tests left", `${s.slots} of ${s.of}`, `per ${s.days} days`)}</div>
    <p class="hint" style="max-width:none;margin-top:10px"><b>To connect an agent:</b> open this folder in Claude Cowork, Claude Code or any agent that can write files, and tell it: <code>Read docs/AGENT.md, then research trading strategies with DoomBot.</code> It writes each idea as a small recipe file into <code>${esc(s.inbox)}</code> and reads the verdict from <code>${esc(s.outbox)}</code>. It never runs code here and needs no key.</p>
    <p class="hint" style="max-width:none">Every recipe is swept, shuffle-tested and walked forward by DoomBT on the history <b>without its newest ${num(s.hold * 100, 0)}% of bars</b>. Those are locked: nothing is ever reported on them until a recipe that passed is sent for its one final test, and only ${s.of} final tests run per ${s.days} days. An agent that reads results and tries again would otherwise fit the test data by trial and error.</p></div>
    <div class="card"><h3>Hypotheses <span class="muted">· newest first · click one for its full DoomBT result</span></h3>
    <div class="tablewrap" style="max-height:520px"><table class="grid"><thead><tr><th class="l">Id</th><th class="l">Idea</th><th class="l">Rule</th><th class="l">Markets</th><th class="l">Result</th><th title="Profit factor of the best settings in-sample">In-sample</th><th title="In-sample permutation test: 1% or less passes">p</th><th title="Profit factor walking forward">Walk-fwd</th><th title="Walk-forward permutation test: 5% or less passes">p</th><th class="l">Final test</th></tr></thead><tbody>
    ${s.runs.map(r => `<tr data-run="${esc(r.id)}" style="cursor:pointer"><td class="l"><span class="tk">${esc(r.id)}</span>${r.demo && r.demo.length ? ' <span class="tag r">demo</span>' : ""}</td><td class="l muted" style="white-space:normal;min-width:220px">${esc(r.idea)}</td><td class="l">${esc((INFO.kinds.find(k => k.id === r.kind) || {}).name || r.kind)}</td><td class="l muted">${r.markets.map(esc).join(", ")}</td><td class="l">${state(r)}</td>
      <td>${n2(r.pf_in)}</td><td>${pv(r.p_in)}</td><td>${n2(r.pf_wf)}</td><td>${pv(r.p_wf)}</td><td class="l">${r.final ? `profit factor ${n2(r.final.pf)}, p ${pv(r.final.p)} <span class="muted">(needs ${pv(r.final.mark)})</span>` : r.status === "passed" ? `<button class="btn sm" data-final="${esc(r.id)}"${s.slots ? "" : " disabled"} title="Uses one of the ${s.of} final tests: walks forward into the locked bars, once">Run final test</button>` : ""}</td></tr>`).join("")
      || '<tr><td class="l muted" colspan="10">Nothing tested yet. Connect an agent as described above, or drop a recipe file into the inbox yourself.</td></tr>'}</tbody></table></div></div><div id="baRun" data-id="${esc(keep)}"></div>${CREDIT}`;
  const open = async id => { const r = await api("/api/bot/lab?id=" + encodeURIComponent(id)).catch(() => null); if (r && !r.error && TAB === "bagent") { $("#baRun").dataset.id = id; drawDoom(r, $("#baRun")); } };
  $$("#baOut [data-run]").forEach(tr => tr.onclick = e => { if (!e.target.closest("button")) open(tr.dataset.run).then(() => $("#baRun").scrollIntoView({behavior: "smooth", block: "start"})); });
  $$("#baOut [data-final]").forEach(b => b.onclick = async () => { b.disabled = true; const r = await api("/api/bot/lab", {final: b.dataset.final}).catch(e => ({error: String(e)})); toast(r.error || "Final test queued"); drawAgent(); });
  if (keep) open(keep);
  if (s.running || s.queued) LABT = setTimeout(drawAgent, 4000);
}

// ---------------------------------------------------------------- NautilusTrader
const mktSel = (id, pick) => `<label>Market<select id="${id}">${INFO.markets.filter(m => m.have).map(m => `<option value="${m.id}"${m.id === pick ? " selected" : ""}>${esc(m.name)}</option>`).join("")}</select></label>`;
async function fillSymbols(sel, inp, list) {         // the market's most-traded symbols, as suggestions
  const r = await api("/api/bot/symbols?market=" + encodeURIComponent($(sel).value)).catch(() => ({symbols: []}));
  $(list).innerHTML = r.symbols.map(s => `<option value="${esc(s.sym)}">${esc(s.name)}</option>`).join("");
  $(inp).value = r.symbols[0]?.sym || "";
}
function drawNautilus() {
  const n = INFO.nautilus;
  $("#bnOut").innerHTML = `<div class="card"><h3>NautilusTrader <span class="muted">· an event-driven engine: the same strategy code runs in a backtest and live</span> ${n.installed ? `<span class="tag g">Installed ${esc(n.version || "")}</span>` : '<span class="tag r">Not installed</span>'}</h3>
    ${n.installed ? `<div class="form">${mktSel("bnMkt")}<label>Symbol<input type="text" id="bnSym" list="bnList" style="width:140px;text-transform:uppercase"><datalist id="bnList"></datalist></label>
      <label>Fast average (bars)<input type="number" id="bnFast" value="20" min="2" style="width:100px"></label><label>Slow average (bars)<input type="number" id="bnSlow" value="100" min="3" style="width:100px"></label>
      <label>Pretend money ($)<input type="number" id="bnCash" value="100000" min="100" step="1000" style="width:130px"></label><button class="btn primary" id="bnRun">Run in NautilusTrader</button> <span class="muted" id="bnMsg"></span></div>
      <p class="hint" style="max-width:none">This runs NautilusTrader's own example strategy (EMA cross: buy when the fast average crosses above the slow one, sell and go short when it crosses below) on one symbol's cached daily bars, order by order, inside its simulated exchange. It is a first step: write your own strategies in <code>scanner/nautilus.py</code>, where the instrument is a simplified stand-in (whole units, US dollars, no fees).</p>`
      : `<p>NautilusTrader is not installed in this app's environment. <code>python3 run.py</code> installs it when it starts (it needs Python 3.12 or newer and is a large download). To install it by hand:</p><pre>.venv/bin/pip install nautilus_trader        (Windows: .venv\\Scripts\\pip install nautilus_trader)</pre><p class="muted">Then start the app again.</p>`}
    <p class="hint" style="max-width:none">NautilusTrader is open source under the LGPL-3.0 licence, by Nautech Systems: <a href="https://nautilustrader.io" target="_blank" rel="noopener">nautilustrader.io</a>. DoomTerminal only calls it; none of its code is included here.</p></div><div id="bnRes"></div>`;
  if (!n.installed) return;
  $("#bnMkt").onchange = () => fillSymbols("#bnMkt", "#bnSym", "#bnList"); fillSymbols("#bnMkt", "#bnSym", "#bnList");
  $("#bnRun").onclick = async () => {
    $("#bnMsg").textContent = "Running…";
    const r = await api("/api/bot/nautilus", {market: $("#bnMkt").value, symbol: $("#bnSym").value.trim().toUpperCase(), fast: $("#bnFast").value, slow: $("#bnSlow").value, cash: $("#bnCash").value}).catch(e => ({error: String(e)}));
    $("#bnMsg").innerHTML = r.error ? `<span class="neg">${esc(r.error)}</span>` : "";
    if (r.error) return;
    $("#bnRes").innerHTML = `<div class="card"><h3>${esc(r.sym)} <span class="muted">· ${esc(r.from)} to ${esc(r.to)} · ${r.bars} daily bars · ${esc(r.engine)}</span></h3>${demoNote(r.demo)}
      <div class="mstats">${stat("Ending money", usd(r.end), `started with ${usd(r.start)}`)}${stat("Return", pct(r.ret, 1), "", r.ret >= 0 ? "--good" : "--bad")}${stat("Orders filled", r.orders, `${num(r.size, 0)} units each`)}${stat("Closed positions", r.positions, `${r.wins} made money`)}</div>
      <h4 style="margin:12px 0 4px">Fills <span class="muted">· newest first</span></h4><div class="tablewrap" style="max-height:320px"><table class="grid"><thead><tr><th class="l">Date</th><th class="l">Side</th><th>Units</th><th>Price</th></tr></thead><tbody>
      ${r.fills.map(f => `<tr><td class="l">${esc(f.time)}</td><td class="l">${sigTag(/BUY/i.test(f.side) ? "Long" : "Short").replace(/Long|Short/, esc(f.side))}</td><td>${num(f.qty, 0)}</td><td>${px(f.price)}</td></tr>`).join("") || '<tr><td class="l muted" colspan="4">No orders: the averages never crossed.</td></tr>'}</tbody></table></div></div>`;
  };
}
// ---------------------------------------------------------------- Backtest
function drawBacktest(r) {
  const s = r.stats, p1 = v => v == null ? "–" : pct(v, 1), n2 = v => v == null ? "–" : num(v, 2);
  const verdict = [];
  if (s.t != null) verdict.push(Math.abs(s.t) < 2 ? `The average daily result is not distinguishable from zero (t = ${n2(s.t)}; below 2 is noise).` : `The average daily result is ${Math.abs(s.t) >= 3 ? "clearly" : "weakly"} different from zero (t = ${n2(s.t)}; 2 is weak evidence, 3 is what you want after trying several ideas).`);
  if (s.sharpe != null && s.sharpe_lo != null) verdict.push(`Sharpe ${n2(s.sharpe)}, but with ${num(s.years, 1)} years of data the honest range is about ${n2(s.sharpe_lo)} to ${n2(s.sharpe_hi)}.`);
  if (s.psr != null) verdict.push(`Chance the true Sharpe is above zero: ${num(s.psr, 0)}% (ask for 95% before trusting it).`);
  verdict.push(`This is backtest number ${s.trials} of this rule on this computer. With ${s.trials} ${s.trials === 1 ? "try" : "tries"}, the chance that at least one worthless variant looks significant is ${s.fake}%.`);
  if (s.cost_drag != null) verdict.push(`It trades ${num(s.turnover, 1)}× its capital a year, which costs about ${num(s.cost_drag, 2)}% a year at ${num(r.params.cost_bps, 1)} bps a trade (already taken off the results).`);
  if (s.kelly != null) verdict.push(s.kelly > 0 ? `Kelly ceiling: growth peaks at ${num(s.kelly, 1)}× leverage; half of that or less is the usual practice, and the estimate is shaky.` : "Kelly says do not bet on this: its average return is not positive.");
  $("#bbOut").innerHTML = `<div class="card"><h3>${esc(r.name)} <span class="muted">· ${esc(r.from)} to ${esc(r.to)} · ${r.symbols} symbols · after costs</span></h3>${demoNote(r.demo)}
    <h4 style="margin:4px 0 6px">${r.qualifies ? '<span class="tag g">Qualifies as a solid strategy</span>' : `<span class="tag r">Does not qualify yet</span> <span class="muted">${r.checks.filter(c => !c.pass).length} of ${r.checks.length} checks failed</span>`}</h4>
    <ul class="checks" style="margin:0 0 12px">${r.checks.map(c => `<li title="Note: ${esc(c.note)}"><span class="${c.pass ? "ok" : "no"}">${c.pass ? "✓" : "✗"}</span>${esc(c.name)} <span class="muted">· ${esc(c.detail)}</span></li>`).join("")}</ul>
    <div class="mstats">${stat("Return a year", p1(s.cagr), s.bench_cagr == null ? "" : `${esc(r.bench)}: ${num(s.bench_cagr, 1)}%`)}${stat("Sharpe", n2(s.sharpe), s.bench_sharpe == null ? "" : `benchmark ${n2(s.bench_sharpe)}`)}${stat("Worst fall", s.maxdd == null ? "–" : pct(-s.maxdd, 1), s.bench_maxdd == null ? "" : `benchmark −${num(s.bench_maxdd, 1)}%`)}${stat("t-statistic", n2(s.t), "2 = weak, 3 = solid")}</div>
    <div id="bbCurve" style="margin-top:12px"></div>
    <ul class="checks" style="margin:10px 0">${verdict.map(v => `<li><span class="unk">◆</span>${esc(v)}</li>`).join("")}</ul>
    <div class="kv">${[["Total return", p1(s.total)], ["Volatility a year", s.vol == null ? "–" : num(s.vol, 1) + "%"], ["Sortino", n2(s.sortino)], ["Calmar (return ÷ worst fall)", n2(s.calmar)], ["Beta to the benchmark", n2(s.beta)], ["Alpha a year", p1(s.alpha)],
      ["Explained by the benchmark (R²)", s.r2 == null ? "–" : num(s.r2, 0) + "%"], ["Information ratio", n2(s.ir)], ["Sharpe t-statistic", n2(s.sharpe_t)], ["Cost of the swings a year (volatility drag)", s.drag == null ? "–" : num(s.drag, 1) + "%"],
      ["Bad day, 1 in 20 (VaR 95%)", s.var95 == null ? "–" : "−" + num(s.var95, 2) + "%"], ["Average of the worst 5% of days", s.es95 == null ? "–" : "−" + num(s.es95, 2) + "%"]].map(([k, v]) => `<span>${k}</span><span>${v}</span>`).join("")}</div></div>
    ${r.pairs ? `<div class="card"><h3>Pairs traded <span class="muted">· picked on the first ${r.params.form} bars only, traded on the bars after</span></h3><div class="tablewrap"><table class="grid"><thead><tr><th class="l">Pair</th><th>Correlation</th><th>Hedge ratio</th><th>Stationarity</th><th>Half-life (bars)</th></tr></thead><tbody>
      ${r.pairs.map(q => `<tr><td class="l"><span class="tk">${esc(q.y)} vs ${esc(q.x)}</span></td><td>${num(q.corr, 2)}</td><td>${num(q.beta, 2)}</td><td>${num(q.df, 2)}</td><td>${num(q.half_life, 1)}</td></tr>`).join("")}</tbody></table></div></div>` : ""}
    <p class="hint" style="max-width:none">Yesterday's weights earn today's return, so the test never sees the future. It still flatters: today's symbol list (no delisted names), closing prices with no spread or market impact, and a history of about two years unless that market has a longer cache.</p>${CREDIT}`;
  const series = [{name: r.name, pts: r.curve.eq.map((y, i) => [i, y])}];
  if (r.curve.bench) series.push({name: r.bench, pts: r.curve.bench.map((y, i) => [i, y]), color: "var(--muted)"});
  plot($("#bbCurve"), {h: 300, x: {cat: r.curve.d}, y: {fmt: v => num(v, 2) + "×"}, series});
}

// ---------------------------------------------------------------- DoomBT (scanner/doombt.py): optimise, then test the result against shuffled histories
const DOOM_INTRO = `<div class="card"><h3>DoomBT <span class="muted">· is the optimised rule finding a real pattern, or fitting noise?</span></h3>
  <ul class="checks"><li><span class="unk">1</span><b>In-sample excellence.</b> Sweep the settings over the first part of the history and keep the best. This always finds something, so it proves nothing yet.</li>
  <li><span class="unk">2</span><b>In-sample permutation test.</b> Shuffle that history so no real pattern is left, and sweep again, many times. If the sweep does as well on noise, the result is fitted noise.</li>
  <li><span class="unk">3</span><b>Walk-forward test.</b> Re-pick the settings on past bars only, trade the next unseen stretch, roll on. This is the first honest result.</li>
  <li><span class="unk">4</span><b>Walk-forward permutation test.</b> Shuffle only the unseen stretch and walk forward again, many times: could that honest result be luck?</li></ul>
  <p class="hint" style="max-width:none">Pick a rule, the markets, and one or two settings to sweep above, then press Run DoomBT. Two years of cached prices is thin for this: download 10 years on the Backtest tab first.</p></div>`;
let DOOM = null;                                     // timer of the progress poll
function doomSweep(k) { const rg = INFO.doombt.ranges[k.id]; return rg ? ((CFG.sweep ||= {})[k.id] ||= rg.map(([p, lo, hi]) => ({p, lo, hi, steps: 4}))) : null; }
function doomCfg(k) {
  const sw = doomSweep(k), d = CFG.dbt || {};
  if (!sw) return `<p class="hint neg" style="max-width:none">DoomBT needs a rule with settings to optimise. Pairs trading and the basket have none it can sweep: pick another rule.</p>`;
  const keys = Object.keys(k.params).filter(x => x !== "target_vol"), row = i => { const s = sw[i] || {};
    return `<label>${i ? "Also sweep" : "Sweep"}<select data-sw="${i}" data-f="p">${i ? '<option value="">(nothing)</option>' : ""}${keys.map(x => `<option value="${x}"${x === s.p ? " selected" : ""}>${esc(INFO.labels[x] || x)}</option>`).join("")}</select></label>
      <label>From<input type="number" step="any" min="0" data-sw="${i}" data-f="lo" value="${esc(s.lo ?? "")}" style="width:90px"></label><label>To<input type="number" step="any" min="0" data-sw="${i}" data-f="hi" value="${esc(s.hi ?? "")}" style="width:90px"></label>
      <label title="How many values between From and To, 2 to 20">Values<input type="number" min="2" max="20" data-sw="${i}" data-f="steps" value="${esc(s.steps ?? 4)}" style="width:70px"></label>`; };
  return `<div style="margin:10px 0 4px"><b>DoomBT</b> <span class="muted">· the swept settings replace their single values above</span></div><div class="form">${row(0)}</div><div class="form">${row(1)}</div>
    <div class="form"><label title="The first part of the history, used for steps 1 and 2. The rest is walked forward in steps 3 and 4.">In-sample share (%)<input type="number" min="30" max="90" data-d="train" value="${esc(d.train ?? 80)}" style="width:90px"></label>
      <label title="Walk-forward: how often the settings are picked again, in bars">Re-pick every (bars)<input type="number" min="5" max="252" data-d="step" value="${esc(d.step ?? 21)}" style="width:90px"></label>
      <label title="Shuffled histories per test, 20 to ${INFO.doombt.max_perms}. 200 is enough to reach a 1% p-value; 1000 gives a finer one and takes five times as long.">Shuffles per test<input type="number" min="20" max="${INFO.doombt.max_perms}" data-d="perms" value="${esc(d.perms ?? 200)}" style="width:90px"></label></div>`;
}
function doomBind(k) {
  $$("#botCfg [data-d]").forEach(i => i.onchange = () => { (CFG.dbt ||= {})[i.dataset.d] = i.value; save(); });
  $$("#botCfg [data-sw]").forEach(i => i.onchange = () => {
    const sw = doomSweep(k), n = +i.dataset.sw, f = i.dataset.f;
    if (f === "p" && !i.value) sw.length = 1;
    else if (f === "p") { const rg = INFO.doombt.ranges[k.id].find(r => r[0] === i.value), v = +k.params[i.value] || 10; sw[n] = {p: i.value, lo: rg ? rg[1] : v / 2, hi: rg ? rg[2] : v * 2, steps: 4}; }
    else if (sw[n]) sw[n][f] = i.value;
    save(); if (f === "p") drawCfg(); });
}
async function runDoom() {
  const k = kind(), d = CFG.dbt || {};
  $("#botMsg").textContent = "";
  const s = await api("/api/bot/doombt", Object.assign(body(), {sweep: doomSweep(k) || [], train: d.train ?? 80, step: d.step ?? 21, perms: d.perms ?? 200})).catch(e => ({error: String(e)}));
  if (s.error && !s.running) { $("#botMsg").innerHTML = `<span class="neg">${esc(s.error)}</span>`; return; }
  pollDoom();
}
async function pollDoom() {
  clearTimeout(DOOM);
  const s = await api("/api/bot/doombt").catch(() => null);
  if (!s || TAB !== "bdoombt") return;
  if ($("#botRun")) $("#botRun").disabled = s.running || !INFO.doombt.ranges[kind().id];
  if (s.running) {
    $("#bxOut").innerHTML = `<div class="card"><h3>Running DoomBT <span class="muted">· step ${esc(s.step || "…")}</span></h3><div class="bar"><span style="width:${s.total ? 100 * s.done / s.total : 0}%"></span></div>
      <p class="hint" style="max-width:none;margin-top:8px">${s.done.toLocaleString()} of ${s.total.toLocaleString()} backtests · ${s.elapsed}s so far${s.done > 50 ? ` · about ${Math.ceil(s.elapsed * (s.total - s.done) / s.done / 60)} min left` : ""}. You can leave this tab; it keeps going. <button class="btn sm ghost" id="bxStop">Stop</button></p></div>`;
    $("#bxStop").onclick = () => api("/api/bot/doombt", {stop: true});
    DOOM = setTimeout(pollDoom, 1500); return;
  }
  if (s.result) drawDoom(s.result); else $("#bxOut").innerHTML = (s.error ? `<div class="card neg">${esc(s.error)}</div>` : "") + DOOM_INTRO;
}
const growth = v => `${v >= 0 ? "+" : "−"}${num(Math.abs(Math.exp(v) - 1) * 100, Math.abs(v) < 0.1 ? 1 : 0)}%`;      // cumulative log return, shown as a plain percent
function doomCanvas(el, H) {
  const cv = document.createElement("canvas"), W = Math.max(320, el.clientWidth || 900), k = window.devicePixelRatio || 1, css = getComputedStyle(document.documentElement);
  cv.width = W * k; cv.height = H * k; cv.style.cssText = `width:100%;height:${H}px;display:block`; el.replaceChildren(cv);
  const g = cv.getContext("2d"); g.scale(k, k); g.font = "11px system-ui, sans-serif";
  return {g, W, H, c: n => css.getPropertyValue(n).trim()};
}
function fan(el, o) {                                // grey: many faint curves; lines: [{pts, color, w}] drawn on top; d: dates
  const {g, W, H, c} = doomCanvas(el, o.h || 300), L = 52, R = 10, T = 10, B = 22;
  const all = o.grey.concat(o.lines.map(l => l.pts)).flat(), lo = Math.min(0, ...all), hi = Math.max(0, ...all), span = (hi - lo) || 1;
  const X = (i, n) => L + (W - L - R) * i / Math.max(1, n - 1), Y = v => T + (H - T - B) * (1 - (v - lo) / span);
  g.fillStyle = c("--muted"); g.strokeStyle = c("--line"); g.lineWidth = 1; g.textAlign = "right"; g.textBaseline = "middle";
  for (let i = 0; i <= 4; i++) { const v = lo + span * i / 4; g.beginPath(); g.moveTo(L, Y(v)); g.lineTo(W - R, Y(v)); g.stroke(); g.fillText(growth(v), L - 6, Y(v)); }
  g.strokeStyle = c("--line-2"); g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke();
  g.textBaseline = "alphabetic"; [[0, "left"], [o.d.length >> 1, "center"], [o.d.length - 1, "right"]].forEach(([i, a]) => { g.textAlign = a; g.fillText(o.d[i] || "", X(i, o.d.length), H - 6); });
  const draw = (pts, color, w, alpha) => { g.globalAlpha = alpha; g.strokeStyle = color; g.lineWidth = w; g.beginPath(); pts.forEach((v, i) => i ? g.lineTo(X(i, pts.length), Y(v)) : g.moveTo(X(i, pts.length), Y(v))); g.stroke(); };
  o.grey.forEach(p => draw(p, c("--muted"), 1, 0.28));
  o.lines.forEach(l => draw(l.pts, l.color, l.w || 2, 1)); g.globalAlpha = 1;
}
function hist(el, vals, real) {                      // where the real result sits among the shuffled ones
  const {g, W, H, c} = doomCanvas(el, 120), L = 10, R = 10, T = 16, B = 20, lo = Math.min(real, ...vals), hi = Math.max(real, ...vals), span = (hi - lo) || 1, n = 30, bins = Array(n).fill(0);
  vals.forEach(v => bins[Math.min(n - 1, Math.floor((v - lo) / span * n))]++);
  const top = Math.max(1, ...bins), bw = (W - L - R) / n, X = v => L + (W - L - R) * (v - lo) / span;
  g.fillStyle = c("--muted"); g.globalAlpha = 0.55; bins.forEach((b, i) => g.fillRect(L + i * bw + 1, H - B - (H - T - B) * b / top, bw - 2, (H - T - B) * b / top)); g.globalAlpha = 1;
  g.strokeStyle = g.fillStyle = c("--bad-mark"); g.lineWidth = 2; g.beginPath(); g.moveTo(X(real), T - 4); g.lineTo(X(real), H - B); g.stroke();
  g.textAlign = X(real) > W / 2 ? "right" : "left"; g.fillText(`real: ${num(real, 2)}`, X(real) + (X(real) > W / 2 ? -5 : 5), T - 4);
  g.fillStyle = c("--muted"); g.textAlign = "left"; g.fillText(num(lo, 2), L, H - 5); g.textAlign = "right"; g.fillText(num(hi, 2), W - R, H - 5); g.textAlign = "center"; g.fillText("profit factor of each shuffled run", W / 2, H - 5);
}
function heat(r) {                                   // profit factor of every combination in the sweep: a plateau is good news, a lone spike is not
  const [a, b] = r.names, uniq = k => [...new Set(r.sweep.map(s => s[k]))].sort((x, y) => x - y), as = uniq(a), bs = b ? uniq(b) : [null], best = r.insample.params;
  const cell = (x, y) => { const s = r.sweep.find(s => s[a] === x && (!b || s[b] === y)); if (!s) return "<td></td>";
    const on = s[a] === best[a] && (!b || s[b] === best[b]), t = Math.min(0.75, Math.abs(s.pf - 1) * 2.5);
    return `<td style="text-align:center;background:rgba(${s.pf >= 1 ? "12,163,12" : "208,59,59"},${t.toFixed(2)});${on ? "outline:2px solid var(--ink);outline-offset:-2px;font-weight:700" : ""}" title="${esc(INFO.labels[a] || a)} ${x}${b ? `, ${esc(INFO.labels[b] || b)} ${y}` : ""}">${num(s.pf, 2)}</td>`; };
  return `<div class="tablewrap" style="max-height:none;margin-top:8px"><table class="grid"><thead><tr><th class="l">${esc(INFO.labels[a] || a)}${b ? ` ↓ · ${esc(INFO.labels[b] || b)} →` : ""}</th>${b ? bs.map(y => `<th style="text-align:center">${y}</th>`).join("") : '<th style="text-align:center">Profit factor</th>'}</tr></thead>
    <tbody>${as.map(x => `<tr><td class="l">${x}</td>${bs.map(y => cell(x, y)).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function drawDoom(r, out = $("#bxOut")) {                 // also draws an agent's run in the Agent tab
  const i = r.insample, w = r.walk, lab = p => Object.entries(p).map(([k, v]) => `${esc(INFO.labels[k] || k)} ${v}`).join(", "), pv = p => num(p * 100, 1) + "%", red = "#d03b3b";
  const sec = (n, title, sub) => `<h4 style="margin:18px 0 6px">${n} · ${title} <span class="muted">· ${sub}</span></h4>`;
  out.innerHTML = `<div class="card"><h3>${esc(r.name)} <span class="muted">· in-sample ${esc(r.from)} to ${esc(r.split)}, walk-forward to ${esc(r.to)} · ${r.symbols} symbol${r.symbols === 1 ? "" : "s"} with a full history · ${r.perms} shuffles per test · ${r.seconds}s</span></h3>${demoNote(r.demo)}
    <h4 style="margin:4px 0 6px">${r.qualifies ? '<span class="tag g">Passes all four steps</span>' : `<span class="tag r">Does not pass</span> <span class="muted">${r.checks.filter(c => !c.pass).length} of ${r.checks.length} checks failed</span>`}</h4>
    <ul class="checks" style="margin:0 0 12px">${r.checks.map(c => `<li><span class="${c.pass ? "ok" : "no"}">${c.pass ? "✓" : "✗"}</span>${esc(c.name)} <span class="muted">· ${esc(c.detail)}</span></li>`).join("")}</ul>
    <div class="mstats">${stat("Best in-sample settings", Object.values(i.params).join(" / "), `${Object.keys(i.params).map(k => esc(INFO.labels[k] || k)).join(" / ")} · profit factor ${num(i.pf, 2)}`)}${stat("In-sample p-value", pv(i.p), "1% or less passes", i.p <= 0.01 ? "--good" : "--bad")}${stat("Walk-forward profit factor", num(w.pf, 2), `${w.total >= 0 ? "+" : ""}${num(w.total, 1)}% on unseen bars`, w.pf > 1 ? "--good" : "--bad")}${stat("Walk-forward p-value", pv(w.p), "5% or less passes", w.p <= 0.05 ? "--good" : "--bad")}</div>
    ${sec(1, "In-sample excellence", "red: the best settings · grey: every other combination in the sweep")}<div id="bx1"></div>${heat(r)}
    <p class="hint" style="max-width:none">Profit factor is what the up bars made divided by what the down bars lost, after costs: 1.00 is nothing. The outlined cell is the best. Neighbours that are also above 1 are a plateau, which is good news; one good cell alone is a spike.</p>
    ${sec(2, "In-sample permutation test", "red: the real best · grey: the best the same sweep found on each shuffled history")}<div id="bx2"></div><div id="bx2h"></div>
    <p class="hint" style="max-width:none">The sweep did at least as well on ${i.perm_pf.filter(x => x >= i.pf).length} of ${r.perms} shuffled histories, so p = ${pv(i.p)}. A red line inside the grey cloud means the optimiser finds this much in noise.${r.perms > i.perm_curves.length ? ` ${i.perm_curves.length} of the ${r.perms} shuffled curves are drawn.` : ""}</p>
    ${sec(3, "Walk-forward test", `red: settings re-picked every ${r.step} bars on past bars only · thin line: the best in-sample settings kept fixed`)}<div id="bx3"></div>
    <div class="kv" style="margin-top:8px">${[["Walk-forward: profit factor / return / Sharpe", `${num(w.pf, 2)} / ${num(w.total, 1)}% / ${w.sharpe == null ? "–" : num(w.sharpe, 2)}`], ["Fixed in-sample settings on the same bars", `${num(w.fixed.pf, 2)} / ${num(w.fixed.total, 1)}% / ${w.fixed.sharpe == null ? "–" : num(w.fixed.sharpe, 2)}`],
      [`Settings picked most often (${w.repicks} picks)`, w.used.map(u => { const {share, ...p} = u; return `${lab(p)}: ${share}%`; }).join(" · ")]].map(([k, v]) => `<span>${k}</span><span>${v}</span>`).join("")}</div>
    ${sec(4, "Walk-forward permutation test", "red: the real walk-forward · grey: the same walk-forward on shuffled unseen bars")}<div id="bx4"></div><div id="bx4h"></div>
    <p class="hint" style="max-width:none">Walking forward did at least as well on ${w.perm_pf.filter(x => x >= w.pf).length} of ${r.perms} shuffled histories, so p = ${pv(w.p)}.</p>
    <ul class="checks" style="margin:10px 0"><li><span class="unk">◆</span>This is DoomBT run number ${r.runs} of this rule on this computer. The walk-forward bars are only unseen once: if you change the rule because of what you saw here and run again, steps 3 and 4 become a second round of fitting, and the best of several runs is flattered.</li>
      <li><span class="unk">◆</span>A shuffle keeps each symbol's overall rise or fall, so a rule that is simply long a rising market also makes money on the shuffles. Passing means the rule's timing added something on top of that.</li></ul>
    <p class="hint" style="max-width:none">What this still flatters: today's symbol list with a full history only (no delisted names), closing prices with no spread, and the trade from one set of settings to the next at each re-pick is not charged. The pass marks are 1% in-sample and 5% walk-forward. Method after the Monte Carlo permutation tests published by <a href="https://github.com/neurotrader888/mcpt" target="_blank" rel="noopener">neurotrader888</a> (MIT licence); none of that code is used here.</p></div>${CREDIT}`;
  fan(out.querySelector("#bx1"), {d: i.d, grey: i.others, lines: [{pts: i.curve, color: red}]});
  fan(out.querySelector("#bx2"), {d: i.d, grey: i.perm_curves, lines: [{pts: i.curve, color: red}]}); hist(out.querySelector("#bx2h"), i.perm_pf, i.pf);
  fan(out.querySelector("#bx3"), {d: w.d, grey: [], lines: [{pts: w.fixed.curve, color: getComputedStyle(document.documentElement).getPropertyValue("--ink").trim(), w: 1.5}, {pts: w.curve, color: red}], h: 260});
  fan(out.querySelector("#bx4"), {d: w.d, grey: w.perm_curves, lines: [{pts: w.curve, color: red}]}); hist(out.querySelector("#bx4h"), w.perm_pf, w.pf);
}

async function show(tab) {
  TAB = tab;
  if (!INFO) INFO = await api("/api/bot/info");
  if (INFO.handoff) {                                // a Value tab portfolio was sent here: backtest it as a basket
    Object.assign(CFG, {kind: "basket", markets: [INFO.handoff.market], basket: INFO.handoff.symbols}); save(); INFO.handoff = null;
    window.showTab("bbacktest"); return run();
  }
  const own = {bnautilus: drawNautilus, bagent: drawAgent}[tab];
  $("#botCfg").hidden = !!own;
  if (own) return own();
  $("#tab-" + tab).prepend($("#botCfg"));          // one settings card, moved to whichever Bot tab is open
  drawCfg();
  if (tab === "bdoombt") pollDoom();
}
window.BOT = {show};
})();
