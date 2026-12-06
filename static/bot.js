/* Bot market (scanner/bots.py): Screens, Backtest and Paper deploy for rule-based bots on daily bars.
   The rules and statistics follow the Quant Math reference by Khairallah AL-Awady at OpenVibes (openvibes.si/quant-math). */
(() => {
"use strict";
const {$, $$, api, esc, num, pct, plot, stat, toast, MKT} = window.APP;
if (!MKT.bot) return;
const KEY = "ss2_bot_cfg";
let INFO = null, TAB = "bscreens", TIMER = null;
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
    <div class="form" style="margin-top:8px">${TAB === "bdeploy" ? `<label>Name<input type="text" id="botName" maxlength="60" placeholder="${esc(k.name)}" style="width:220px"></label><label>Pretend money ($)<input type="number" id="botEq" value="100000" min="100" step="1000" style="width:130px"></label>` : ""}
      <button class="btn primary" id="botRun">${{bscreens: "Run screen", bbacktest: "Run backtest", bdeploy: "Deploy paper bot"}[TAB]}</button> <span class="muted" id="botMsg"></span></div>
    ${TAB === "bbacktest" ? `<p class="hint" style="max-width:none;margin-top:8px"><button class="btn sm" id="botHist"${INFO.history.running ? " disabled" : ""}>Download 10 years of history</button> <span id="botHistMsg">${histText()}</span></p>` : ""}
    <p class="hint" style="max-width:none">Notes behind this rule: ${k.notes.map(esc).join(" · ")}. Bots use each ticked market's most-traded symbols from its cached prices; to refresh them, open that market and press Update prices.</p>`;
  $("#botKind").onchange = e => { CFG.kind = e.target.value; save(); drawCfg(); };
  $("#botAll").onchange = e => { CFG.markets = e.target.checked ? have.map(m => m.id) : []; save(); drawCfg(); };
  $$("#botCfg [data-m]").forEach(c => c.onchange = () => { CFG.markets = $$("#botCfg [data-m]:checked").map(x => x.dataset.m); save(); drawCfg(); });
  $$("#botCfg [data-p]").forEach(i => i.onchange = () => {
    if (i.dataset.c) (CFG.common ||= {})[i.dataset.p] = i.value; else ((CFG.params ||= {})[k.id] ||= {})[i.dataset.p] = i.value; save(); });
  $("#botRun").onclick = run;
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
  $("#botMsg").textContent = "Working…"; $("#botRun").disabled = true;
  const path = {bscreens: "screen", bbacktest: "backtest", bdeploy: "deploy"}[TAB];
  const extra = TAB === "bdeploy" ? {name: $("#botName").value.trim(), equity: $("#botEq").value} : {};
  const r = await api("/api/bot/" + path, Object.assign(body(), extra)).catch(e => ({error: String(e)}));
  $("#botRun").disabled = false; $("#botMsg").textContent = "";
  if (r.error) { $("#botMsg").innerHTML = `<span class="neg">${esc(r.error)}</span>`; return; }
  ({bscreens: drawScreen, bbacktest: drawBacktest, bdeploy: drawPaper})[TAB](r);
  if (TAB === "bdeploy") toast("Paper bot deployed");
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

// ---------------------------------------------------------------- NautilusTrader and Hummingbot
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
    <p class="hint" style="max-width:none">NautilusTrader is open source under the LGPL-3.0 licence, by Nautech Systems: <a href="https://nautilustrader.io" target="_blank" rel="noopener">nautilustrader.io</a>. DoomDerp only calls it; none of its code is included here.</p></div><div id="bnRes"></div>`;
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
function drawHumming() {
  const h = INFO.hummingbot, crypto = INFO.markets.find(m => m.id === "crypto" && m.have);
  const tag = (ok, yes, no) => `<span class="tag ${ok ? "g" : "r"}">${ok ? yes : no}</span>`;
  $("#bhOut").innerHTML = `<div class="card"><h3>Hummingbot <span class="muted">· open-source bots that quote both sides of a market on crypto exchanges</span> ${tag(h.docker, "Docker found", "Docker not found")} ${tag(h.hbot, "hbot found", "hbot not installed")}</h3>
    <p style="max-width:none">Hummingbot is its own program and runs in Docker, so <code>python3 run.py</code> cannot install it for you the way it installs a Python package. Install <a href="https://www.docker.com/products/docker-desktop/" target="_blank" rel="noopener">Docker Desktop</a>, then in a terminal, outside this folder:</p>
    <pre>git clone https://github.com/hummingbot/hummingbot.git
cd hummingbot
make setup
make deploy
make link-cli
hbot --version</pre>
    <p style="max-width:none">A first bot on pretend money (Binance paper trading, no keys):</p>
    <pre>hbot create simple_pmm --name conf_btc.yml --set exchange=binance_paper_trade --set trading_pair=BTC-USDT
hbot start
hbot status
hbot logs -f
hbot stop</pre>
    <p class="hint" style="max-width:none">These commands are from Hummingbot's installation guide and can change: check <a href="https://hummingbot.org/installation/" target="_blank" rel="noopener">hummingbot.org/installation</a>. Hummingbot is open source under the Apache 2.0 licence, by the Hummingbot Foundation. DoomDerp does not start, stop or talk to it.</p></div>
    <div class="card"><h3>Quote calculator <span class="muted">· where a market maker would place its bid and ask (Avellaneda–Stoikov)</span></h3>
      <div class="form">${mktSel("bhMkt", crypto ? "crypto" : "")}<label>Symbol<input type="text" id="bhSym" list="bhList" style="width:140px;text-transform:uppercase"><datalist id="bhList"></datalist></label>
        <label title="Units you are holding: positive is long, negative is short">Inventory (lots)<input type="number" id="bhInv" value="0" step="1" style="width:100px"></label>
        <label title="Higher: quotes move further away from your inventory, and the spread widens">Risk aversion γ<input type="number" id="bhGam" value="0.1" step="0.01" min="0.001" style="width:100px"></label>
        <label title="How fast fills thin out as a quote moves away from the mid price. Higher: a tighter spread">Order-book k<input type="number" id="bhK" value="20" step="1" min="0.1" style="width:100px"></label>
        <label>Hours left<input type="number" id="bhHrs" value="1" step="0.5" min="0" max="240" style="width:100px"></label><button class="btn primary" id="bhRun">Quote</button> <span class="muted" id="bhMsg"></span></div>
      <div id="bhRes"></div>
      <p class="hint" style="max-width:none">Notes: 14.1 Reservation price, 14.2 Optimal spread. Prices are worked in percent of the mid price, volatility is the last 60 daily bars, and one lot shifts the quotes by γ × σ² × time. This is a calculator on cached daily prices to learn what the parameters do; Hummingbot's own market-making strategies read the live order book.</p></div>${CREDIT}`;
  $("#bhMkt").onchange = () => fillSymbols("#bhMkt", "#bhSym", "#bhList"); fillSymbols("#bhMkt", "#bhSym", "#bhList");
  $("#bhRun").onclick = async () => {
    const r = await api("/api/bot/quotes", {market: $("#bhMkt").value, symbol: $("#bhSym").value.trim().toUpperCase(), inventory: $("#bhInv").value, gamma: $("#bhGam").value, k: $("#bhK").value, hours: $("#bhHrs").value}).catch(e => ({error: String(e)}));
    $("#bhMsg").innerHTML = r.error ? `<span class="neg">${esc(r.error)}</span>` : "";
    if (r.error) return;
    $("#bhRes").innerHTML = `${demoNote(r.demo)}<div class="mstats" style="margin-top:10px">${stat("Bid", px(r.bid), "buy here", "--good")}${stat("Reservation price", px(r.reservation), `${r.skew_pct > 0 ? "+" : ""}${num(r.skew_pct, 3)}% from the mid`)}${stat("Ask", px(r.ask), "sell here", "--bad")}${stat("Spread", num(r.spread_pct, 3) + "%", `mid ${px(r.mid)} on ${esc(r.asof)}`)}${stat("Daily volatility", num(r.sigma, 2) + "%", "last 60 bars")}</div>`;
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

// ---------------------------------------------------------------- Paper deploy
async function loadPaper() { const r = await api("/api/bot/paper").catch(() => null); if (r) drawPaper(r); }
function drawPaper(r) {
  const out = $("#bdOut");
  out.innerHTML = (r.bots || []).map(b => b.error ? `<div class="card"><h3>${esc(b.name)} <span class="muted">· ${esc(b.kind_name)}</span></h3><p class="neg">${esc(b.error)}</p><button class="btn sm ghost" data-rm="${esc(b.id)}">Remove</button></div>` :
    `<div class="card"><h3>${esc(b.name)} <span class="muted">· ${esc(b.kind_name)} · ${b.markets.map(esc).join(", ")} · since ${esc(b.start)}</span> ${b.halted ? '<span class="tag r">Halted</span>' : '<span class="tag g">Running</span>'}</h3>${demoNote(b.demo)}
      <div class="mstats">${stat("Equity", usd(b.equity), `started with ${usd(b.equity0)}`)}${stat("Profit / loss", `${b.pl >= 0 ? "+" : ""}${usd(b.pl)}`, pct(b.ret, 2), b.pl >= 0 ? "--good" : "--bad")}${stat("Fall from its high", num(b.dd, 1) + "%", b.limit ? `kill switch at ${num(b.limit, 1)}%` : "no kill-switch level")}${stat("Invested", num(b.gross, 0) + "%", `${b.net > 0 ? "+" : ""}${num(b.net, 0)}% net${b.risk ? ` · ${num(b.risk.vol, 0)}% yearly vol · 1-day 95% loss ≈ ${usd(b.risk.var95)}` : ""}`)}</div>
      <h4 style="margin:12px 0 4px">What it is doing right now <span class="muted">· prices as of ${esc(b.asof)}</span></h4>
      <ul class="checks">${b.doing.map(d => `<li><span class="unk">◆</span>${esc(d)}</li>`).join("")}</ul>
      ${b.curve.eq.length > 1 ? `<div data-curve="${esc(b.id)}" style="margin-top:8px"></div>` : ""}
      ${b.positions.length ? `<h4 style="margin:12px 0 4px">Positions</h4><div class="tablewrap" style="max-height:320px"><table class="grid"><thead><tr><th class="l">Position</th><th class="l">Market</th><th class="l">Side</th><th class="l">Since</th><th>Weight</th><th>Value</th><th>Units</th><th>Price</th><th>${esc(b.positions[0].ind_name)}</th></tr></thead><tbody>
        ${b.positions.map(x => `<tr><td class="l"><span class="tk">${esc(x.label)}</span></td><td class="l muted">${esc(x.market)}</td><td class="l">${sigTag(x.signal)}</td><td class="l">${esc(x.since || "")}</td><td>${pct(x.weight, 1)}${x.weight_x ? ` / ${pct(x.weight_x, 1)}` : ""}</td><td>${usd(x.value)}</td><td>${x.units == null ? "–" : num(x.units, Math.abs(x.units) >= 100 ? 0 : 4)}</td><td>${px(x.price)}</td><td>${x.ind == null ? "–" : num(x.ind, 2)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${b.trades.length ? `<h4 style="margin:12px 0 4px">Trades <span class="muted">· newest first, at that day's close</span></h4><div class="tablewrap" style="max-height:220px"><table class="grid"><thead><tr><th class="l">Date</th><th class="l">Symbol</th><th class="l">Action</th><th>Price</th></tr></thead><tbody>
        ${b.trades.map(t => `<tr><td class="l">${esc(t.date)}</td><td class="l"><span class="tk">${esc(t.sym)}</span></td><td class="l">${esc(t.action)}</td><td>${px(t.price)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      <div style="margin-top:10px"><button class="btn sm ghost" data-rm="${esc(b.id)}">Remove this bot</button></div></div>`).join("")
    || `<div class="card muted">No paper bots yet. Pick a rule and markets above and press Deploy paper bot.</div>`;
  out.insertAdjacentHTML("beforeend", `<p class="hint" style="max-width:none">A paper bot starts on the latest cached bar and is replayed from there every time this tab loads, so it moves forward only when you update prices in its markets (Markets menu, Update prices). It stops itself if its fall from a high passes ${INFO.kill}× the worst fall of its own backtest.</p>${CREDIT}`);
  (r.bots || []).forEach(b => { const el = out.querySelector(`[data-curve="${b.id}"]`); if (el) plot(el, {h: 180, x: {cat: b.curve.d}, y: {fmt: v => "$" + num(v, 0)}, series: [{name: "Equity", pts: b.curve.eq.map((y, i) => [i, y])}]}); });
  $$("[data-rm]", out).forEach(x => x.onclick = async () => drawPaper(await api("/api/bot/deploy", {remove: x.dataset.rm})));
}

async function show(tab) {
  TAB = tab;
  if (!INFO) INFO = await api("/api/bot/info");
  if (INFO.handoff) {                                // a Value tab portfolio was sent here: backtest it as a basket
    Object.assign(CFG, {kind: "basket", markets: [INFO.handoff.market], basket: INFO.handoff.symbols}); save(); INFO.handoff = null;
    window.showTab("bbacktest"); return run();
  }
  const own = {bnautilus: drawNautilus, bhumming: drawHumming}[tab];
  $("#botCfg").hidden = !!own;
  clearInterval(TIMER);
  if (own) return own();
  $("#tab-" + tab).prepend($("#botCfg"));          // one settings card, moved to whichever Bot tab is open
  drawCfg();
  clearInterval(TIMER);
  if (tab === "bdeploy") { loadPaper(); TIMER = setInterval(() => $("#tab-bdeploy").classList.contains("active") && loadPaper(), 60000); }
}
window.BOT = {show};
})();
