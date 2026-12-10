/* DoomBot: Backtest (agents' hypotheses, then the pipeline DoomBT -> report -> NautilusTrader) and Screens, for rule-based bots on daily bars.
   The rules and statistics follow the Quant Math reference by Khairallah AL-Awady at OpenVibes (openvibes.si/quant-math). */
(() => {
"use strict";
const {$, $$, api, esc, num, pct, plot, stat, toast, MKT} = window.APP;
if (!MKT.bot) return;
const KEY = "ss2_bot_cfg";
let INFO = null, TAB = "bscreens";
const CFG = (() => { try { const v = JSON.parse(localStorage.getItem(KEY)); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch { return {}; } })();      // {kind, markets: [], params: {kind: {}}, common: {}}
if (!Array.isArray(CFG.markets)) CFG.markets = null;
if (!CFG.params || typeof CFG.params !== "object" || Array.isArray(CFG.params)) CFG.params = {};
if (!CFG.common || typeof CFG.common !== "object" || Array.isArray(CFG.common)) CFG.common = {};
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(CFG)); } catch {} };
const usd = v => v == null ? "–" : (v < 0 ? "−$" : "$") + num(Math.abs(v), 0);
const px = x => x == null ? "–" : num(x, Math.abs(x) >= 10 ? 2 : Math.abs(x) >= 0.01 ? 4 : 8);
const sigTag = s => `<span class="tag ${/^Long/.test(s) ? "g" : /^Short/.test(s) ? "r" : /^Watch/.test(s) ? "w" : ""}">${esc(s)}</span>`;
const CREDIT = `<p class="hint" style="max-width:none">The rules and statistics on this page follow the <a href="https://openvibes.si/quant-math" target="_blank" rel="noopener">Quant Math reference</a> by Khairallah AL-Awady at OpenVibes; each one is a note in this market's Notes tab. Daily bars, pretend money, no orders are placed. Not investment advice.</p>`;

function kind() { return INFO.kinds.find(k => k.id === CFG.kind) || INFO.kinds.find(k => k.id === "zscore") || INFO.kinds[0]; }
function body() {                                     // what every request sends
  const k = kind();
  return {kind: k.id, markets: CFG.markets, params: Object.assign({}, CFG.common, (CFG.params || {})[k.id], k.id === "basket" ? {basket: CFG.basket || []} : {}, k.id === "outside" ? {series: CFG.series || (INFO.series[0] || {}).name} : {})};
}
function drawCfg() {
  INFO.kinds = Array.isArray(INFO.kinds) && INFO.kinds.length ? INFO.kinds : [{id:"zscore",name:"Unavailable",desc:"Bot information is unavailable",params:{},notes:[]}];
  INFO.markets = Array.isArray(INFO.markets) ? INFO.markets : []; INFO.common ||= {}; INFO.labels ||= {}; INFO.series = Array.isArray(INFO.series) ? INFO.series : [];
  INFO.history = Object.assign({running:false,have:[],years:10,done:0,total:0}, INFO.history || {}); INFO.history.have = Array.isArray(INFO.history.have) ? INFO.history.have : [];
  if (!INFO.doombt || typeof INFO.doombt !== "object") INFO.doombt = {ranges:{}}; INFO.doombt.ranges ||= {}; INFO.nautilus ||= {installed:false};
  const k = kind(), vals = Object.assign({}, INFO.common, k.params, CFG.common, (CFG.params || {})[k.id]);
  const have = INFO.markets.filter(m => m.have);
  if (!Array.isArray(CFG.markets)) CFG.markets = have.map(m => m.id);
  const all = have.length && have.every(m => CFG.markets.includes(m.id));
  const inp = (key, common) => `<label>${esc(INFO.labels[key] || key)}<input type="number" step="any" min="0" data-p="${key}" data-c="${common ? 1 : ""}" value="${esc(vals[key])}" style="width:110px"></label>`;
  $("#botCfg").innerHTML = `<h3>Bot <span class="muted">· ${esc(k.desc)}</span></h3>
    <div class="form"><label>Rule<select id="botKind">${INFO.kinds.map(x => `<option value="${x.id}"${x.id === k.id ? " selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
      ${k.id === "basket" ? `<label>Symbols (as the market writes them)<input type="text" id="botBasket" value="${esc((CFG.basket || []).join(", "))}" placeholder="SHEL.L, BP.L, HSBA.L" style="width:420px;text-transform:uppercase"></label>` : ""}${k.id === "outside" ? `<label>Series (from the Flows tab)<select id="botSeries">${INFO.series.map(x => `<option value="${esc(x.name)}"${x.name === CFG.series ? " selected" : ""}>${esc(x.title)} (${x.points.toLocaleString()} days)</option>`).join("")}</select></label>` : ""}${Object.keys(k.params).map(key => inp(key)).join("")}${Object.keys(INFO.common).map(key => inp(key, true)).join("")}</div>
    <div style="margin:10px 0 4px"><b>Markets</b>
      <label class="chk" style="margin-left:10px"><input type="checkbox" id="botAll"${all ? " checked" : ""}> All markets</label>
      ${INFO.markets.map(m => `<label class="chk" style="margin-left:10px" title="${m.have ? m.symbols.toLocaleString() + " symbols cached" : "No prices yet: open this market in the Markets menu once"}"><input type="checkbox" data-m="${m.id}"${CFG.markets.includes(m.id) && m.have ? " checked" : ""}${m.have ? "" : " disabled"}> ${esc(m.name)}${m.have ? (m.demo ? ' <span class="muted">(demo data)</span>' : "") : ' <span class="muted">(not loaded)</span>'}</label>`).join("")}</div>
    ${TAB === "bbacktest" ? doomCfg(k) : ""}
    <div class="form" style="margin-top:8px">
      <button class="btn primary" id="botRun">${{bscreens: "Run screen", bbacktest: "Run pipeline"}[TAB]}</button> <span class="muted" id="botMsg"></span></div>
    ${TAB === "bbacktest" ? `<p class="hint" style="max-width:none;margin-top:8px"><button class="btn sm" id="botHist"${INFO.history.running ? " disabled" : ""}>Download 10 years of history</button> <span id="botHistMsg">${histText()}</span> <button class="btn sm" id="botCmp" style="margin-left:10px">Compare the rules</button></p><div id="botCmpOut"></div>` : ""}
    <p class="hint" style="max-width:none">Notes behind this rule: ${k.notes.map(esc).join(" · ")}. Bots use each ticked market's most-traded symbols as they stood at each date (re-picked every month from its cached prices, so today's winners are not handed to the past); to refresh them, open that market and press Update prices.</p>`;
  $("#botKind").onchange = e => { CFG.kind = e.target.value; save(); drawCfg(); };
  $("#botAll").onchange = e => { CFG.markets = e.target.checked ? have.map(m => m.id) : []; save(); drawCfg(); };
  $$("#botCfg [data-m]").forEach(c => c.onchange = () => { CFG.markets = $$("#botCfg [data-m]:checked").map(x => x.dataset.m); save(); drawCfg(); });
  $$("#botCfg [data-p]").forEach(i => i.onchange = () => {
    if (i.dataset.c) (CFG.common ||= {})[i.dataset.p] = i.value; else ((CFG.params ||= {})[k.id] ||= {})[i.dataset.p] = i.value; save(); });
  $("#botRun").onclick = run;
  if (TAB === "bbacktest") doomBind(k);
  if ($("#botSeries")) $("#botSeries").onchange = e => { CFG.series = e.target.value; save(); };
  if ($("#botBasket")) $("#botBasket").onchange = e => { CFG.basket = e.target.value.toUpperCase().split(/[\s,;]+/).filter(Boolean); save(); };
  if ($("#botCmp")) $("#botCmp").onclick = async () => {
    $("#botCmpOut").innerHTML = '<p class="muted">Running every rule on the same bars…</p>';
    const r = await api("/api/bot/compare", body()).catch(e => ({error: String(e)}));
    if (r.error) return void ($("#botCmpOut").innerHTML = `<p class="neg">${esc(r.error)}</p>`);
    const tone = v => v == null ? "" : `background:rgba(${v > 0 ? "220,80,80" : "80,160,220"},${Math.min(0.6, Math.abs(v) * 0.6)})`;
    $("#botCmpOut").innerHTML = `<table class="grid" style="margin:6px 0;width:auto"><tr><th>Rule <span class="muted">(usual settings, ${esc(r.from)} to ${esc(r.to)})</span></th><th>Sharpe</th>${r.names.map((n, i) => `<th title="${esc(n)}">${i + 1}</th>`).join("")}</tr>
      ${r.names.map((n, i) => `<tr><td>${i + 1}. ${esc(n)}</td><td>${r.sharpe[i] == null ? "–" : num(r.sharpe[i], 2)}</td>${r.corr[i].map(v => `<td style="${tone(v)}">${v == null ? "–" : num(v, 2)}</td>`).join("")}</tr>`).join("")}</table>
      <p class="hint" style="max-width:none">The numbers on the right say how alike two rules' daily results are: 1 is identical, 0 unrelated, below 0 they offset each other. All of them at equal risk: Sharpe <b>${r.mix_sharpe == null ? "–" : num(r.mix_sharpe, 2)}</b> against ${r.best_sharpe == null ? "–" : num(r.best_sharpe, 2)} for the best single rule. To test or trade a mix, pick the rule "Several rules combined" and give shares to the ones that move apart. This looks back over the whole history, so treat it as a description, not a promise.</p>`;
  };
  if ($("#botHist")) $("#botHist").onclick = async () => {
    const r = await api("/api/bot/history", Object.assign(body(), {years: 10})).catch(e => ({error: String(e)}));
    INFO.history = r; drawCfg(); if (r.running) pollHist();
  };
}
const histText = () => { const h = INFO.history;
  return h.running ? `<b>Downloading ${h.years} years: ${h.done}/${h.total}…</b>` : h.error ? `<span class="neg">${esc(h.error)}</span>`
    : h.have.length ? `Long history on disk for: ${h.have.map(esc).join(", ")}. Backtests use it.` : "The scan caches hold about two years, which is too short for most of the tests below to clear. This fetches more for the ticked markets' bot symbols (1 request each, in the background; real data only)."; };
let HIST = null, RUNNING = false, DOOM_BUSY = false;
let PIPELINE_BUSY = false;
async function pollHist() {
  try { const next = await api("/api/bot/info"); if (next && typeof next === "object") INFO = next; } catch {}
  if (TAB === "bbacktest") drawCfg();
  if (INFO.history?.running && TAB === "bbacktest") { clearTimeout(HIST); HIST = setTimeout(pollHist, 3000); }
}
async function run() {
  if (RUNNING) return;
  RUNNING = true;
  try {
  if (!CFG.markets.length) return toast("Tick at least one market");
  if (TAB === "bbacktest") return runPipeline();
  $("#botMsg").textContent = "Working…"; $("#botRun").disabled = true;
  const r = await api("/api/bot/screen", body()).catch(e => ({error: String(e)}));
  $("#botRun").disabled = false; $("#botMsg").textContent = "";
  if (r.error) { $("#botMsg").innerHTML = `<span class="neg">${esc(r.error)}</span>`; return; }
  drawScreen(r);
  } finally { RUNNING = false; if ($("#botRun")) $("#botRun").disabled = false; }
}
const demoNote = d => d && d.length ? `<p class="hint neg" style="max-width:none"><b>Demo prices</b> for: ${d.map(esc).join(", ")}. Those markets have not been loaded for real yet, so these results are on made-up prices.</p>` : "";

// ---------------------------------------------------------------- Screens
function drawScreen(r) {
  const pair = r.kind === "pairs";
  $("#bsOut").innerHTML = `<div class="card"><h3>${esc(r.name)} <span class="muted">· as of ${esc(r.asof)} · ${r.symbols} symbols · would be ${num(r.gross, 0)}% invested, ${r.net > 0 ? "+" : ""}${num(r.net, 0)}% net</span> <button class="btn sm" id="bsBack" style="float:right" title="Run this rule, with these settings and markets, through the whole pipeline">Backtest this →</button></h3>${demoNote(r.demo)}
    <div class="tablewrap" style="max-height:640px"><table class="grid"><thead><tr><th class="l">${pair ? "Pair" : "Symbol"}</th><th class="l">Market</th><th class="l">Today</th><th>${esc(r.rows[0]?.ind_name || "Signal")}</th>
      ${pair ? "<th>Correlation</th><th>Hedge ratio</th><th title='Dickey-Fuller statistic: below -2.86 passes'>Stationarity</th><th>Half-life (bars)</th>" : "<th>Price</th><th>Yearly vol</th>"}<th>Target weight</th><th class="l">Why</th></tr></thead><tbody>
      ${r.rows.map(x => `<tr><td class="l"><span class="tk">${esc(x.label)}</span> <span class="nm">${esc(pair ? "" : x.name)}</span></td><td class="l muted">${esc(x.market)}</td><td class="l">${sigTag(x.signal)}</td><td>${x.ind == null ? "–" : num(x.ind, 2)}</td>
        ${pair ? `<td>${num(x.corr, 2)}</td><td>${num(x.beta, 2)}</td><td>${num(x.df, 2)}</td><td>${num(x.half_life, 1)}</td>` : `<td>${px(x.price)}</td><td>${x.vol == null ? "–" : x.vol + "%"}</td>`}
        <td>${x.weight ? pct(x.weight, 1) : "–"}${pair && x.weight_x ? ` / ${pct(x.weight_x, 1)}` : ""}</td><td class="l muted" style="white-space:normal">${esc(x.why)}</td></tr>`).join("") || `<tr><td class="l muted" colspan="9">${pair ? "No pair passes the correlation, stationarity and half-life tests right now." : "Nothing to show."}</td></tr>`}</tbody></table></div></div>${CREDIT}`;
  $("#bsBack").onclick = () => { window.showTab("bbacktest"); run(); };          // same settings card, so the backtest runs on what was screened
}

// ---------------------------------------------------------------- Agents (scanner/lab.py): AI agents' hypotheses, each put through DoomBT as it arrives
let LABT = null, LABSEEN = "";
async function drawAgent() {
  clearTimeout(LABT);
  const s = await api("/api/bot/lab").catch(() => null);
  if (TAB !== "bbacktest") return;
  LABT = setTimeout(drawAgent, s && (s.running || s.queued) ? 3000 : 8000);          // live: new ideas and verdicts show up without a reload
  if (!s || JSON.stringify(s) === LABSEEN) return;
  LABSEEN = JSON.stringify(s);
  const n2 = v => v == null ? "–" : num(v, 2), pv = v => v == null ? "–" : num(v * 100, 1) + "%", passed = s.runs.filter(r => r.status === "passed"), won = s.runs.filter(r => r.final && r.final.pass);
  const agents = [...new Set(s.runs.map(r => r.agent).filter(Boolean))];
  const state = r => r.final ? (r.final.pass ? '<span class="tag g">Passed the final test</span>' : '<span class="tag r">Failed the final test</span>')
    : r.status === "passed" ? '<span class="tag b">Passed DoomBT</span>' : `<span class="tag r">Failed step ${r.stage}</span>`;
  $("#baOut").innerHTML = `<div class="card"><h3>Agents <span class="muted">· AI agents propose strategies, DoomBot tests each one as it arrives</span></h3>
    <div class="mstats">${stat("Hypotheses tested", s.tested, s.running ? `running now: ${esc(s.running)}${s.queued ? `, ${s.queued} waiting` : ""}` : s.queued ? `${s.queued} waiting` : agents.length ? `from ${agents.length} agent${agents.length === 1 ? "" : "s"}` : "none waiting")}${stat("Passed DoomBT", passed.length, "all four steps")}${stat("Passed the final test", won.length, "on bars nothing had seen")}${stat("Final tests left", `${s.slots} of ${s.of}`, `per ${s.days} days`)}</div>
    <p class="hint" style="max-width:none;margin-top:10px"><b>To connect agents:</b> give Claude Cowork, Claude Code or any agent that can write files access to the folder <code>${esc(s.folder)}</code> inside DoomTerminal (that folder only: an agent needs nothing else here), and tell it: <code>Read AGENT.md, then research trading strategies with DoomBot.</code> Several can work at once: each signs its recipes, reads what the others found, and builds on it. They write recipe files into <code>inbox/</code> and read verdicts from <code>outbox/</code>; none of them runs code here or needs a key.</p>
    <p class="hint" style="max-width:none">Every recipe goes through DoomBT on the history <b>without its newest ${num(s.hold * 100, 0)}% of bars</b>. Those are locked until a recipe that passed is sent for its one final test, and only ${s.of} final tests run per ${s.days} days, so agents that keep trying cannot fit the test data. Click a hypothesis to run the whole pipeline on it below.</p>
    <div class="tablewrap" style="max-height:360px"><table class="grid"><thead><tr><th class="l">Id</th><th class="l">Agent</th><th class="l">Idea</th><th class="l">Rule</th><th class="l">Markets</th><th class="l">Result</th><th title="Profit factor of the best settings in-sample">In-sample</th><th title="In-sample permutation test: 1% or less passes">p</th><th title="Profit factor walking forward">Walk-fwd</th><th title="Walk-forward permutation test: 5% or less passes">p</th><th class="l">Final test</th></tr></thead><tbody>
    ${s.runs.map(r => `<tr data-run="${esc(r.id)}" style="cursor:pointer" title="Run the whole pipeline on this hypothesis"><td class="l"><span class="tk">${esc(r.id)}</span>${r.demo && r.demo.length ? ' <span class="tag r">demo</span>' : ""}</td><td class="l muted">${esc(r.agent || "–")}</td>
      <td class="l muted" style="white-space:normal;min-width:220px">${esc(r.idea)}${r.builds_on && r.builds_on.length ? ` <span class="tag">builds on ${r.builds_on.map(esc).join(", ")}</span>` : ""}</td><td class="l">${esc((INFO.kinds.find(k => k.id === r.kind) || {}).name || r.kind)}</td><td class="l muted">${r.markets.map(esc).join(", ")}</td><td class="l">${state(r)}</td>
      <td>${n2(r.pf_in)}</td><td>${pv(r.p_in)}</td><td>${n2(r.pf_wf)}</td><td>${pv(r.p_wf)}</td><td class="l">${r.final ? `profit factor ${n2(r.final.pf)}, p ${pv(r.final.p)} <span class="muted">(needs ${pv(r.final.mark)})</span>` : r.status === "passed" ? `<button class="btn sm" data-final="${esc(r.id)}"${s.slots ? "" : " disabled"} title="Uses one of the ${s.of} final tests: walks forward into the locked bars, once">Run final test</button>` : ""}</td></tr>`).join("")
      || '<tr><td class="l muted" colspan="11">Nothing tested yet. Connect an agent as described above, or run the pipeline yourself below.</td></tr>'}</tbody></table></div></div>`;
  $$("#baOut [data-run]").forEach(tr => tr.onclick = async e => {
    if (e.target.closest("button")) return;
    const rec = s.runs.find(r => r.id === tr.dataset.run), full = await api("/api/bot/lab?id=" + encodeURIComponent(rec.id)).catch(() => null);
    if (!full || full.error || TAB !== "bbacktest") return toast("That run's details are not on disk any more.");
    Object.assign(CFG, {kind: rec.kind, markets: rec.markets}); ((CFG.params ||= {})[rec.kind] = Object.assign({}, rec.params, rec.best)); save(); drawCfg();          // the settings card now shows this hypothesis
    drawDoom(full); stage($("#bxOut"), 1, "DoomBT", `is it real? · hypothesis ${esc(rec.id)}, on the history without its locked bars`);
    $("#bxOut").scrollIntoView({behavior: "smooth", block: "start"});
    stages23(body(), rec.status === "passed");
  });
  $$("#baOut [data-final]").forEach(b => b.onclick = async () => { b.disabled = true; const r = await api("/api/bot/lab", {final: b.dataset.final}).catch(e => ({error: String(e)})); toast(r.error || "Final test queued"); drawAgent(); });
}

// ---------------------------------------------------------------- The pipeline: DoomBT -> backtest report -> NautilusTrader
let CHAIN = null;                                    // the request of a pipeline started on this page: stages 2 and 3 follow its DoomBT
const stage = (el, n, title, sub) => el.insertAdjacentHTML("afterbegin", `<h3 style="margin:20px 2px 8px">Stage ${n} · ${title} <span class="muted">· ${sub}</span></h3>`);
async function runPipeline() {
  if (PIPELINE_BUSY) return;
  PIPELINE_BUSY = true;
  if ($("#botRun")) $("#botRun").disabled = true;
  const k = kind(), b = body(), d = CFG.dbt || {};
  $("#botMsg").textContent = ""; ["#bbOut", "#bnOut"].forEach(q => $(q).innerHTML = "");
  if (!INFO.doombt.ranges[k.id]) { $("#bxOut").innerHTML = ""; try { return await stages23(b); } finally { PIPELINE_BUSY = false; } }          // nothing to sweep: straight to the report
  const s = await api("/api/bot/doombt", Object.assign({}, b, {sweep: doomSweep(k), train: d.train ?? 80, step: d.step ?? 21, perms: d.perms ?? 200})).catch(e => ({error: String(e)}));
  if (s.error && !s.running) { $("#botMsg").innerHTML = `<span class="neg">${esc(s.error)}</span>`; PIPELINE_BUSY = false; if ($("#botRun")) $("#botRun").disabled = false; return; }
  CHAIN = b; pollDoom();
  PIPELINE_BUSY = false;
}
async function stages23(b, real) {                   // the report, then NautilusTrader, on one set of settings; real: did stage 1 pass (undefined: it was skipped)
  const warn = real ? "" : ` <span class="tag r">${real === false ? "Stage 1 did not pass: these numbers may be luck" : "Not tested by DoomBT: nothing says these numbers are more than luck"}</span>`;
  $("#botRun").disabled = true; $("#bnOut").innerHTML = "";
  $("#bbOut").innerHTML = `<div class="card muted">Stage 2: writing the backtest report…</div>`;
  const r = await api("/api/bot/backtest", b).catch(e => ({error: String(e)}));
  if (TAB !== "bbacktest") return;
  if (r.error) $("#bbOut").innerHTML = `<div class="card"><span class="neg">${esc(r.error)}</span></div>`;
  else { drawBacktest(r); stage($("#bbOut"), 2, "Backtest report", "what holding it would have been like, on the whole history" + warn); }
  if (!r.error && !INFO.nautilus.installed) { $("#bnOut").innerHTML = `<div class="card"><p style="max-width:none">NautilusTrader is not installed in this app's environment, so stage 3 was skipped. <code>python3 run.py</code> installs it when it starts (it needs Python 3.12 or newer and is a large download). By hand: <code>.venv/bin/pip install nautilus_trader</code>, then start the app again.</p></div>`; stage($("#bnOut"), 3, "NautilusTrader", "does it survive real orders?"); }
  else if (!r.error) {
    $("#bnOut").innerHTML = `<div class="card muted">Stage 3: NautilusTrader is trading it order by order… (up to a minute or two on a long history)</div>`;
    const n = await api("/api/bot/replay", b).catch(e => ({error: String(e)}));
    if (TAB !== "bbacktest") return;
    if (n.error) $("#bnOut").innerHTML = `<div class="card"><span class="neg">${esc(n.error)}</span></div>`; else drawReplay(n);
    stage($("#bnOut"), 3, "NautilusTrader", "does it survive real orders?");
  }
  $("#botRun").disabled = false;
}
function drawReplay(n) {
  const gap = n.ret - n.own;
  $("#bnOut").innerHTML = `<div class="card"><h3>${esc(n.name)} <span class="muted">· ${esc(n.from)} to ${esc(n.to)} · ${n.symbols} symbol${n.symbols === 1 ? "" : "s"} · ${n.bars} daily bars · ${esc(n.engine)}</span></h3>${demoNote(n.demo)}
    <div class="mstats">${stat("Ending money", usd(n.end), `started with ${usd(n.start)}`)}${stat("Return, order by order", pct(n.ret, 1), "NautilusTrader", n.ret >= 0 ? "--good" : "--bad")}${stat("Return, this app's engine", pct(n.own, 1), "same rule, same bars")}${stat("Difference", pct(gap, 1), Math.abs(gap) < 0.25 * Math.max(5, Math.abs(n.own)) ? "small: the result holds up" : gap < 0 ? "real orders cost it this much" : "real orders happened to help")}${stat("Orders filled", n.orders.toLocaleString(), "")}</div>
    <ul class="checks" style="margin:10px 0"><li><span class="unk">◆</span>Both engines aim at the same positions. NautilusTrader fills each order at the next bar's open (not at the close that produced the signal), trades whole lots, charges the cost on every fill, and re-trades a position only when it is more than ${num(n.band * 100, 0)}% off its target.</li>
      <li><span class="unk">◆</span>A rule whose return collapses here depended on trading at prices it could not have had. A small difference means the simple backtest was honest about it.</li></ul>
    <h4 style="margin:12px 0 4px">Last fills <span class="muted">· newest first · lots are sized so each price sits between 100 and 1,000</span></h4><div class="tablewrap" style="max-height:260px"><table class="grid"><thead><tr><th class="l">Date</th><th class="l">Symbol</th><th class="l">Side</th><th>Lots</th><th>Price per lot</th></tr></thead><tbody>
      ${n.fills.map(f => `<tr><td class="l">${esc(f.time)}</td><td class="l"><span class="tk">${esc(f.sym)}</span></td><td class="l">${sigTag(/BUY/i.test(f.side) ? "Long" : "Short").replace(/Long|Short/, esc(f.side))}</td><td>${num(f.qty, 0)}</td><td>${num(f.price, 2)}</td></tr>`).join("")}</tbody></table></div>
    <p class="hint" style="max-width:none">NautilusTrader is open source under the LGPL-3.0 licence, by Nautech Systems: <a href="https://nautilustrader.io" target="_blank" rel="noopener">nautilustrader.io</a>. DoomTerminal only calls it; none of its code is included here. Every symbol is simulated as a simple US-dollar instrument, which is close enough to compare returns and not a model of a real exchange.</p></div>`;
}

// ---------------------------------------------------------------- Backtest report (stage 2)
function drawBacktest(r) {
  const s = r.stats, p1 = v => v == null ? "–" : pct(v, 1), n2 = v => v == null ? "–" : num(v, 2);
  const verdict = [];
  if (s.t != null) verdict.push(Math.abs(s.t) < 2 ? `The average daily result is not distinguishable from zero (t = ${n2(s.t)}; below 2 is noise).` : `The average daily result is ${Math.abs(s.t) >= 3 ? "clearly" : "weakly"} different from zero (t = ${n2(s.t)}; 2 is weak evidence, 3 is what you want after trying several ideas).`);
  if (s.sharpe != null && s.sharpe_lo != null) verdict.push(`Sharpe ${n2(s.sharpe)}, but with ${num(s.years, 1)} years of data the honest range is about ${n2(s.sharpe_lo)} to ${n2(s.sharpe_hi)}.`);
  if (s.psr != null) verdict.push(`Chance the true Sharpe is above zero: ${num(s.psr, 0)}% (ask for 95% before trusting it).`);
  verdict.push(`This is backtest number ${s.trials} of this rule on this computer. With ${s.trials} ${s.trials === 1 ? "try" : "tries"}, the chance that at least one worthless variant looks significant is ${s.fake}%.`);
  if (s.cost_drag != null) verdict.push(`It trades ${num(s.turnover, 1)}× its capital a year, which costs about ${num(s.cost_drag, 2)}% a year at ${num(r.params.cost_bps, 1)} bps a trade (already taken off the results).`);
  if (r.pit) verdict.push("The universe is re-picked every month from what was most traded then, so the rule never sees today's winners early. One gap remains: a company that vanished before your price cache began is not in it at all.");
  if (s.kelly != null) verdict.push(s.kelly > 0 ? `Kelly ceiling: growth peaks at ${num(s.kelly, 1)}× leverage; half of that or less is the usual practice, and the estimate is shaky.` : "Kelly says do not bet on this: its average return is not positive.");
  $("#bbOut").innerHTML = `<div class="card"><h3>${esc(r.name)} <span class="muted">· ${esc(r.from)} to ${esc(r.to)} · ${r.pit ? `the ${r.params.n} most traded per market as of each month (${r.pool} symbols passed through)` : `${r.symbols} symbols`} · after costs</span></h3>${demoNote(r.demo)}
    <h4 style="margin:4px 0 6px">${r.qualifies ? '<span class="tag g">Health check: all clear</span>' : `<span class="tag r">Health check: ${r.checks.filter(c => !c.pass).length} of ${r.checks.length} flags</span> <span class="muted">stage 1 decides whether it is real; these describe what it is like</span>`}</h4>
    <ul class="checks" style="margin:0 0 12px">${r.checks.map(c => `<li title="Note: ${esc(c.note)}"><span class="${c.pass ? "ok" : "no"}">${c.pass ? "✓" : "✗"}</span>${esc(c.name)} <span class="muted">· ${esc(c.detail)}</span></li>`).join("")}</ul>
    <div class="mstats">${stat("Return a year", p1(s.cagr), s.bench_cagr == null ? "" : `${esc(r.bench)}: ${num(s.bench_cagr, 1)}%`)}${stat("Sharpe", n2(s.sharpe), s.bench_sharpe == null ? "" : `benchmark ${n2(s.bench_sharpe)}`)}${stat("Worst fall", s.maxdd == null ? "–" : pct(-s.maxdd, 1), s.bench_maxdd == null ? "" : `benchmark −${num(s.bench_maxdd, 1)}%`)}${stat("t-statistic", n2(s.t), "2 = weak, 3 = solid")}</div>
    <div id="bbCurve" style="margin-top:12px"></div>
    <ul class="checks" style="margin:10px 0">${verdict.map(v => `<li><span class="unk">◆</span>${esc(v)}</li>`).join("")}</ul>
    <div class="kv">${[["Total return", p1(s.total)], ["Volatility a year", s.vol == null ? "–" : num(s.vol, 1) + "%"], ["Sortino", n2(s.sortino)], ["Calmar (return ÷ worst fall)", n2(s.calmar)], ["Beta to the benchmark", n2(s.beta)], ["Alpha a year", p1(s.alpha)],
      ["Explained by the benchmark (R²)", s.r2 == null ? "–" : num(s.r2, 0) + "%"], ["Information ratio", n2(s.ir)], ["Sharpe t-statistic", n2(s.sharpe_t)], ["Cost of the swings a year (volatility drag)", s.drag == null ? "–" : num(s.drag, 1) + "%"],
      ["Bad day, 1 in 20 (VaR 95%)", s.var95 == null ? "–" : "−" + num(s.var95, 2) + "%"], ["Average of the worst 5% of days", s.es95 == null ? "–" : "−" + num(s.es95, 2) + "%"]].map(([k, v]) => `<span>${k}</span><span>${v}</span>`).join("")}</div></div>
    ${r.pairs ? `<div class="card"><h3>Pairs traded <span class="muted">· picked on the first ${r.params.form} bars only, traded on the bars after</span></h3><div class="tablewrap"><table class="grid"><thead><tr><th class="l">Pair</th><th>Correlation</th><th>Hedge ratio</th><th>Stationarity</th><th>Half-life (bars)</th></tr></thead><tbody>
      ${r.pairs.map(q => `<tr><td class="l"><span class="tk">${esc(q.y)} vs ${esc(q.x)}</span></td><td>${num(q.corr, 2)}</td><td>${num(q.beta, 2)}</td><td>${num(q.df, 2)}</td><td>${num(q.half_life, 1)}</td></tr>`).join("")}</tbody></table></div></div>` : ""}
    <p class="hint" style="max-width:none">Yesterday's weights earn today's return, so the test never sees the future. It still flatters: companies that vanished before your price cache began are missing, closing prices with no spread or market impact, and a history of about two years unless that market has a longer cache.</p>${CREDIT}`;
  const series = [{name: r.name, pts: r.curve.eq.map((y, i) => [i, y])}];
  if (r.curve.bench) series.push({name: r.bench, pts: r.curve.bench.map((y, i) => [i, y]), color: "var(--muted)"});
  plot($("#bbCurve"), {h: 300, x: {cat: r.curve.d}, y: {fmt: v => num(v, 2) + "×"}, series});
}

// ---------------------------------------------------------------- DoomBT (scanner/doombt.py): optimise, then test the result against shuffled histories
const DOOM_INTRO = `<div class="card"><h3>The pipeline <span class="muted">· three engines, one verdict</span></h3>
  <ul class="checks"><li><span class="unk">1</span><b>DoomBT: is it real?</b> Sweeps the settings on the early history, repeats the sweep on shuffled histories to see whether noise does as well, then walks forward on bars the sweep never saw and repeats that on shuffled bars.</li>
  <li><span class="unk">2</span><b>Backtest report: what would holding it be like?</b> The best settings on the whole history: return, falls, risk, costs, and how much is just the market.</li>
  <li><span class="unk">3</span><b>NautilusTrader: does it survive real orders?</b> The same positions traded order by order: filled at the next open, in whole lots, with a fee on every fill.</li></ul>
  <p class="hint" style="max-width:none">Pick a rule, the markets and the settings to sweep above, then press Run pipeline. Two years of cached prices is thin for stage 1: download 10 years first.</p></div>`;
let DOOM = null;                                     // timer of the progress poll
function doomSweep(k) { const rg = INFO.doombt.ranges[k.id]; return rg ? ((CFG.sweep ||= {})[k.id] ||= rg.map(([p, lo, hi]) => ({p, lo, hi, steps: 4}))) : null; }
function doomCfg(k) {
  const sw = doomSweep(k), d = CFG.dbt || {};
  if (!sw) return `<p class="hint" style="max-width:none">This rule has no settings DoomBT can sweep, so the pipeline skips stage 1 and runs the report and NautilusTrader on the settings above.</p>`;
  const keys = Object.keys(k.params).filter(x => x !== "target_vol"), row = i => { const s = sw[i] || {};
    return `<label>${i ? "Also sweep" : "Sweep"}<select data-sw="${i}" data-f="p">${i ? '<option value="">(nothing)</option>' : ""}${keys.map(x => `<option value="${x}"${x === s.p ? " selected" : ""}>${esc(INFO.labels[x] || x)}</option>`).join("")}</select></label>
      <label>From<input type="number" step="any" min="0" data-sw="${i}" data-f="lo" value="${esc(s.lo ?? "")}" style="width:90px"></label><label>To<input type="number" step="any" min="0" data-sw="${i}" data-f="hi" value="${esc(s.hi ?? "")}" style="width:90px"></label>
      <label title="How many values between From and To, 2 to 20">Values<input type="number" min="2" max="20" data-sw="${i}" data-f="steps" value="${esc(s.steps ?? 4)}" style="width:70px"></label>`; };
  return `<div style="margin:10px 0 4px"><b>Stage 1 · DoomBT</b> <span class="muted">· it sweeps these settings; the best ones go on to the report and NautilusTrader</span></div><div class="form">${row(0)}</div><div class="form">${row(1)}</div>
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
async function pollDoom() {
  if (DOOM_BUSY) return;
  DOOM_BUSY = true;
  clearTimeout(DOOM);
  let s;
  try { s = await api("/api/bot/doombt"); } catch { if (TAB === "bbacktest") DOOM = setTimeout(pollDoom, 1500); return; }
  finally { DOOM_BUSY = false; }
  if (!s || typeof s !== "object" || TAB !== "bbacktest") return;
  if ($("#botRun")) $("#botRun").disabled = s.running;
  if (s.running) {
    const done = Number.isFinite(+s.done) ? Math.max(0, +s.done) : 0, total = Number.isFinite(+s.total) ? Math.max(0, +s.total) : 0, elapsed = Number.isFinite(+s.elapsed) ? Math.max(0, +s.elapsed) : 0;
    const width = total ? Math.max(0, Math.min(100, 100 * done / total)) : 0;
    $("#bxOut").innerHTML = `<div class="card"><h3>Stage 1 · DoomBT is running <span class="muted">· step ${esc(s.step || "…")}</span></h3><div class="bar"><span style="width:${width}%"></span></div>
      <p class="hint" style="max-width:none;margin-top:8px">${done.toLocaleString()} of ${total.toLocaleString()} backtests · ${num(elapsed, 0)}s so far${done > 50 && total > done ? ` · about ${Math.ceil(elapsed * (total - done) / done / 60)} min left` : ""}. You can leave this tab; it keeps going. <button class="btn sm ghost" id="bxStop">Stop</button></p></div>`;
    $("#bxStop").onclick = () => api("/api/bot/doombt", {stop: true});
    DOOM = setTimeout(pollDoom, 1500); return;
  }
  if (!s.result) { CHAIN = null; if (s.error || !$("#bxOut").innerHTML) $("#bxOut").innerHTML = (s.error ? `<div class="card"><span class="neg">${esc(s.error)}</span></div>` : "") + DOOM_INTRO; return; }
  if (!CHAIN && $("#bxOut #bx1")) return;                                   // already showing a result, and nothing new was started here
  drawDoom(s.result); stage($("#bxOut"), 1, "DoomBT", "is it real?");
  if (CHAIN) { const b = CHAIN; CHAIN = null; stages23(Object.assign({}, b, {params: Object.assign({}, b.params, s.result.insample.params)}), s.result.checks.slice(1).every(c => c.pass)); }          // on with the best settings
}
const growth = v => { const n = Math.expm1(Math.min(700, Math.abs(+v) || 0)) * 100; return `${v >= 0 ? "+" : "−"}${Number.isFinite(n) ? num(n, Math.abs(v) < 0.1 ? 1 : 0) : "large"}%`; };      // cumulative log return, shown as a plain percent
function doomCanvas(el, H) {
  const cv = document.createElement("canvas"), W = Math.max(320, el.clientWidth || 900), k = window.devicePixelRatio || 1, css = getComputedStyle(document.documentElement);
  cv.width = W * k; cv.height = H * k; cv.style.cssText = `width:100%;height:${H}px;display:block`; el.replaceChildren(cv);
  const g = cv.getContext("2d"); g.scale(k, k); g.font = "11px system-ui, sans-serif";
  return {g, W, H, c: n => css.getPropertyValue(n).trim()};
}
function fan(el, o) {                                // grey: many faint curves; lines: [{pts, color, w}] drawn on top; d: dates
  const {g, W, H, c} = doomCanvas(el, o.h || 300), L = 52, R = 10, T = 10, B = 22;
  let lo = 0, hi = 0; for (const p of [...o.grey, ...o.lines.map(l => l.pts)]) for (const v of p) if (Number.isFinite(+v)) { lo = Math.min(lo, +v); hi = Math.max(hi, +v); }
  const span = (hi - lo) || 1;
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
  const {g, W, H, c} = doomCanvas(el, 120), L = 10, R = 10, T = 16, B = 20, data = [real, ...vals].map(Number).filter(Number.isFinite), base = data.length ? Math.max(...data.map(Math.abs)) : 1, normalized = data.map(v => v / (base || 1)), loN = Math.min(...normalized), hiN = Math.max(...normalized), spanN = (hiN - loN) || 1, n = 30, bins = Array(n).fill(0), lo = loN * base, hi = hiN * base;
  vals.forEach(v => { const z = ((+v / (base || 1)) - loN) / spanN; if (Number.isFinite(z)) bins[Math.max(0, Math.min(n - 1, Math.floor(z * n)))]++; });
  const top = Math.max(1, ...bins), bw = (W - L - R) / n, X = v => L + (W - L - R) * ((+v / (base || 1)) - loN) / spanN;
  g.fillStyle = c("--muted"); g.globalAlpha = 0.55; bins.forEach((b, i) => g.fillRect(L + i * bw + 1, H - B - (H - T - B) * b / top, bw - 2, (H - T - B) * b / top)); g.globalAlpha = 1;
  g.strokeStyle = g.fillStyle = c("--bad-mark"); g.lineWidth = 2; g.beginPath(); g.moveTo(X(real), T - 4); g.lineTo(X(real), H - B); g.stroke();
  g.textAlign = X(real) > W / 2 ? "right" : "left"; g.fillText(`real: ${num(real, 2)}`, X(real) + (X(real) > W / 2 ? -5 : 5), T - 4);
  g.fillStyle = c("--muted"); g.textAlign = "left"; g.fillText(num(lo, 2), L, H - 5); g.textAlign = "right"; g.fillText(num(hi, 2), W - R, H - 5); g.textAlign = "center"; g.fillText("profit factor of each shuffled run", W / 2, H - 5);
}
function heat(r) {                                   // profit factor of every combination in the sweep: a plateau is good news, a lone spike is not
  const [a, b] = r.names || [], sweep = Array.isArray(r.sweep) ? r.sweep : [], uniq = k => k ? [...new Set(sweep.map(s => s[k]))].sort((x, y) => x - y) : [], as = uniq(a), bs = b ? uniq(b) : [null], best = r.insample?.params || {};
  const cell = (x, y) => { const s = r.sweep.find(s => s[a] === x && (!b || s[b] === y)); if (!s) return "<td></td>";
    const pf = Number.isFinite(+s.pf) ? +s.pf : 0, on = s[a] === best[a] && (!b || s[b] === best[b]), t = Math.min(0.75, Math.abs(pf - 1) * 2.5);
    return `<td style="text-align:center;background:rgba(${pf >= 1 ? "12,163,12" : "208,59,59"},${t.toFixed(2)});${on ? "outline:2px solid var(--ink);outline-offset:-2px;font-weight:700" : ""}" title="${esc(INFO.labels[a] || a)} ${x}${b ? `, ${esc(INFO.labels[b] || b)} ${y}` : ""}">${num(s.pf, 2)}</td>`; };
  return `<div class="tablewrap" style="max-height:none;margin-top:8px"><table class="grid"><thead><tr><th class="l">${esc(INFO.labels[a] || a)}${b ? ` ↓ · ${esc(INFO.labels[b] || b)} →` : ""}</th>${b ? bs.map(y => `<th style="text-align:center">${y}</th>`).join("") : '<th style="text-align:center">Profit factor</th>'}</tr></thead>
    <tbody>${as.map(x => `<tr><td class="l">${x}</td>${bs.map(y => cell(x, y)).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function drawDoom(r, out = $("#bxOut")) {
  const i = Object.assign({params:{},pf:null,p:1,d:[],curve:[],others:[],perm_curves:[],perm_pf:[]}, r.insample || {}), w = Object.assign({pf:null,p:1,total:0,sharpe:null,d:[],curve:[],perm_curves:[],perm_pf:[],repicks:0,used:[],fixed:{pf:null,total:0,sharpe:null,curve:[]}}, r.walk || {});
  r = Object.assign({name:"DoomBT result",from:"–",split:"–",to:"–",symbols:0,perms:0,seconds:0,qualifies:false,runs:0,step:0,checks:[]}, r, {insample:i,walk:w}); r.checks = Array.isArray(r.checks) ? r.checks : []; r.names = Array.isArray(r.names) ? r.names : []; r.sweep = Array.isArray(r.sweep) ? r.sweep : [];
  i.params ||= {}; i.d = Array.isArray(i.d) ? i.d : []; i.curve = Array.isArray(i.curve) ? i.curve : []; i.others = Array.isArray(i.others) ? i.others : []; i.perm_curves = Array.isArray(i.perm_curves) ? i.perm_curves : []; i.perm_pf = Array.isArray(i.perm_pf) ? i.perm_pf : [];
  w.d = Array.isArray(w.d) ? w.d : []; w.curve = Array.isArray(w.curve) ? w.curve : []; w.perm_curves = Array.isArray(w.perm_curves) ? w.perm_curves : []; w.perm_pf = Array.isArray(w.perm_pf) ? w.perm_pf : []; w.used = Array.isArray(w.used) ? w.used : []; w.fixed = Object.assign({pf:null,total:0,sharpe:null,curve:[]}, w.fixed || {});
  const lab = p => Object.entries(p || {}).map(([k, v]) => `${esc(INFO.labels[k] || k)} ${v}`).join(", "), pv = p => num(p * 100, 1) + "%", red = "#d03b3b";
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
    <p class="hint" style="max-width:none">What this still flatters: only symbols with a full history are used (those that vanished before your price cache began are missing), closing prices with no spread, and the trade from one set of settings to the next at each re-pick is not charged. The pass marks are 1% in-sample and 5% walk-forward. Method after the Monte Carlo permutation tests published by <a href="https://github.com/neurotrader888/mcpt" target="_blank" rel="noopener">neurotrader888</a> (MIT licence); none of that code is used here.</p></div>`;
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
  if (tab === "blive") return window.LIVE.show();          // its own page (static/live.js)
  if (tab === "bflows") return window.FLOWS.show();        // its own page (static/flows.js)
  if (tab === "bbacktest") $("#baOut").after($("#botCfg")); else $("#tab-" + tab).prepend($("#botCfg"));          // one settings card, moved to whichever tab is open
  drawCfg();
  if (tab === "bbacktest") { LABSEEN = ""; drawAgent(); pollDoom(); }
}
window.BOT = {show};
})();
