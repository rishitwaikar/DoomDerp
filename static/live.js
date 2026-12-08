/* DoomBot > Live trader (scanner/live.py, scanner/livenode.py): the order sheet, the guard rails, and batches of orders that wait for your approval.
   Paper mode fills here on pretend money; testnet and mainnet go through a NautilusTrader live node to Hyperliquid. Nothing is sent without a press of Approve. */
(() => {
"use strict";
const {$, $$, api, esc, num, pct, stat, toast, MKT} = window.APP;
if (!MKT.bot) return;
let T = null, SEEN = "", INFO = null;
const usd = v => v == null ? "–" : (v < 0 ? "−$" : "$") + num(Math.abs(v), Math.abs(v) < 100 ? 2 : 0), units = v => num(v, Math.abs(v) >= 100 ? 0 : Math.abs(v) >= 1 ? 3 : 6);
const MODE = {paper: "Paper (pretend money, fills here)", testnet: "Hyperliquid test network (mock money)", mainnet: "Hyperliquid, real money"};
const LABEL = {capital: "Money to trade with ($)", trade_pct: "Money per trade (% of the money, 1 to 5)", max_gross: "Most invested (share of the money, 0 to 1)", max_orders_day: "Most orders a day", daily_loss_pct: "Daily loss stop (%)", stale_days: "Oldest prices allowed (days)", band: "Re-trade when this far off target (0 to 1)"};
let ACCT = "";          // the browser wallet's account, once connected (kept for this page only)
const short = a => a ? a.slice(0, 6) + "…" + a.slice(-4) : "";
// The message the wallet shows and signs: Hyperliquid's own "approve an agent" form. chain: the wallet's current network, as hex.
const typed = (m, chain) => ({domain: {name: "HyperliquidSignTransaction", version: "1", chainId: parseInt(chain, 16), verifyingContract: "0x0000000000000000000000000000000000000000"},
  types: {EIP712Domain: [{name: "name", type: "string"}, {name: "version", type: "string"}, {name: "chainId", type: "uint256"}, {name: "verifyingContract", type: "address"}],
    "HyperliquidTransaction:ApproveAgent": [{name: "hyperliquidChain", type: "string"}, {name: "agentAddress", type: "address"}, {name: "agentName", type: "string"}, {name: "nonce", type: "uint64"}]},
  primaryType: "HyperliquidTransaction:ApproveAgent", message: m});
async function connect() {
  if (!window.ethereum) return toast("No wallet extension found in this browser. Open DoomTerminal in the browser where MetaMask or Rabby is installed.", 9000);
  try { ACCT = (await window.ethereum.request({method: "eth_requestAccounts"}))[0] || ""; } catch (e) { toast("The wallet did not connect: " + (e.message || e), 9000); }
  SEEN = ""; draw();
}
async function approve() {
  try {
    const chain = await window.ethereum.request({method: "eth_chainId"});
    const r = await api("/api/live", {what: "wallet_new", owner: ACCT});
    if (r.error) return toast(r.error, 9000);
    const signature = await window.ethereum.request({method: "eth_signTypedData_v4", params: [ACCT, JSON.stringify(typed(r.message, chain))]});
    act({what: "wallet_done", signature, chain}, "Approved: DoomTerminal can now place orders for this account, and cannot withdraw");
  } catch (e) { toast("Not approved: " + (e.message || e), 9000); }
}
const act = async (body, ok) => { const r = await api("/api/live", body).catch(e => ({error: String(e)})); toast(r.error || ok, r.error ? 9000 : 2600); document.activeElement?.blur(); SEEN = ""; draw(); return r; };
async function draw() {
  clearTimeout(T);
  const v = await api("/api/live").catch(() => null);
  if (!$("#tab-blive").classList.contains("active")) return;
  T = setTimeout(draw, 5000);
  if (!v || v.error || JSON.stringify(v) === SEEN || document.activeElement?.closest("#blCfg")) return;          // never redraw under a field being typed in
  SEEN = JSON.stringify(v);
  if (!INFO) INFO = await api("/api/bot/info");
  const c = v.config, s = v.state, sh = v.sheet, live = c.mode !== "paper", todo = sh.rows.filter(r => r.side), open = v.batches.filter(b => ["waiting", "approved", "sent"].includes(b.status));
  const tag = b => `<span class="tag ${{filled: "g", waiting: "b", approved: "b", sent: "b"}[b.status] || "r"}">${esc({waiting: "Waiting for you", approved: "Approved: with the live node", sent: "Sent", filled: "Filled", failed: "Failed", rejected: "Rejected", expired: "Expired"}[b.status] || b.status)}</span>`;
  $("#blOut").innerHTML = `<div class="card"><h3>Live trader <span class="muted">· ${esc(MODE[c.mode])}</span> ${s.halted ? '<span class="tag r">Halted</span>' : ""} ${live ? (v.node && !v.node.error ? '<span class="tag g">Live node running</span>' : '<span class="tag r">Live node not running</span>') : ""}</h3>
    <div class="mstats">${stat("Strategy", esc(sh.name), c.source ? `from the agents' hypothesis ${esc(c.source)}` : "chosen by hand: not proven by a final test")}${stat(live ? "Account balance" : "Paper money", usd(sh.equity), `trading with ${usd(sh.base)}, at most ${num(c.trade_pct, 1)}% (${usd(sh.base * c.trade_pct / 100)}) a trade`)}${stat("Orders today", s.day === new Date().toLocaleDateString("en-CA") ? s.orders_today : 0, `limit ${c.max_orders_day}`)}${stat("Orders to do", todo.length, `prices of ${esc(sh.asof || "–")}`)}</div>
    ${sh.problems.map(p => `<p class="hint neg" style="max-width:none;margin:8px 0 0">${esc(p)}</p>`).join("")}
    <div style="margin-top:12px"><button class="btn primary" id="blPropose"${s.halted || open.length ? " disabled" : ""}>Prepare today's orders for approval</button>
      <button class="btn" id="blHalt">${s.halted ? "Release the halt" : "Halt: no new orders"}</button> <button class="btn ghost" id="blFlat" title="Closes every position. Asks once, then acts.">Flatten everything</button></div>
    <p class="hint" style="max-width:none;margin-top:8px">Nothing is ever sent on its own. The app works out the orders, checks them against the guard rails below, and waits for you to press Approve on each batch. A batch you do not approve within 15 minutes expires.</p></div>
  ${v.batches.length ? `<div class="card"><h3>Batches <span class="muted">· newest first</span></h3>${v.batches.map(b => `<div style="border-top:1px solid var(--line);padding:8px 0"><b>${new Date(b.at * 1000).toLocaleString()}</b> ${tag(b)} <span class="muted">· ${esc(MODE[b.mode] || b.mode)} · ${esc(b.why)} · ${b.orders.length} order${b.orders.length === 1 ? "" : "s"}, ${usd(b.orders.reduce((a, o) => a + o.usd, 0))}</span>
      ${b.status === "waiting" ? ` <button class="btn sm primary" data-ok="${esc(b.id)}">Approve${b.mode === "mainnet" ? " (real money)" : ""}</button> <button class="btn sm" data-no="${esc(b.id)}">Reject</button>` : ""}
      <div class="muted" style="font-size:12px;margin-top:4px">${b.orders.map(o => `${esc(o.side)} ${units(o.units)} ${esc(o.coin || o.sym)} at about ${num(o.price, o.price < 10 ? 4 : 2)} (${usd(o.usd)})${o.result ? ` → ${esc(o.result)}` : ""}`).join(" · ")}</div></div>`).join("")}</div>` : ""}
  <div class="card"><h3>Order sheet <span class="muted">· where the strategy wants each position, where it is, and the order between</span></h3>
    <div class="tablewrap" style="max-height:360px"><table class="grid"><thead><tr><th class="l">Symbol</th><th>Price</th><th>You hold</th><th>Target</th><th class="l">Order</th><th>Size ($)</th><th class="l">Note</th></tr></thead><tbody>
    ${sh.rows.map(r => `<tr><td class="l"><span class="tk">${esc(r.coin && live ? r.coin : r.sym)}</span></td><td>${r.price ? num(r.price, r.price < 10 ? 4 : 2) : "–"}</td><td>${units(r.have)}</td><td>${units(r.want)}</td><td class="l">${r.side ? `<span class="tag ${r.side === "BUY" ? "g" : "r"}">${r.side}</span> ${units(Math.abs(r.units))}` : '<span class="muted">within its band</span>'}</td><td>${r.usd ? usd(r.usd) : "–"}</td><td class="l muted">${esc(r.note)}</td></tr>`).join("") || '<tr><td class="l muted" colspan="7">The strategy holds nothing right now.</td></tr>'}</tbody></table></div></div>
  <div class="card" id="blCfg"><h3>Strategy and guard rails</h3>
    <div class="form"><label>Rule<select id="blKind">${INFO.kinds.map(k => `<option value="${k.id}"${k.id === c.kind ? " selected" : ""}>${esc(k.name)}</option>`).join("")}</select></label><span id="blParams" style="display:contents"></span></div>
    <div style="margin:6px 0 10px"><b>Markets</b> ${INFO.markets.filter(m => m.have).map(m => `<label class="chk" style="margin-left:10px"><input type="checkbox" data-lm="${m.id}"${c.markets.includes(m.id) ? " checked" : ""}> ${esc(m.name)}${m.demo ? ' <span class="muted">(demo data)</span>' : ""}</label>`).join("")}</div>
    <div class="form"><label>Mode<select id="blMode">${Object.entries(MODE).map(([k, n]) => `<option value="${k}"${k === c.mode ? " selected" : ""}${k === "mainnet" && !s.testnet_ok ? " disabled" : ""}>${esc(n)}${k === "mainnet" && !s.testnet_ok ? " (locked until a test-network order fills)" : ""}</option>`).join("")}</select></label>
      ${Object.keys(LABEL).map(k => `<label>${esc(LABEL[k])}<input type="number" step="any" min="${v.limits[k][0]}" max="${v.limits[k][1]}" data-g="${k}" value="${esc(c[k])}" style="width:130px"></label>`).join("")}</div>
    <div style="margin-top:6px"><button class="btn primary" id="blSave">Save strategy and guard rails</button> <span class="muted" id="blDesc"></span></div>
    <p class="hint" style="max-width:none;margin-top:8px">Now trading: <b>${esc(sh.name)}</b> on ${c.markets.map(esc).join(", ")}${Object.keys(c.params).length ? ` (${Object.entries(c.params).filter(([k, x]) => !["n", "cost_bps", "basket"].includes(k) && (!k.startsWith("w_") || x > 0)).map(([k, x]) => `${esc(k)} ${x}`).join(", ")})` : ""}. Hyperliquid trades crypto perpetuals only, so the test network and real-money modes need the Crypto market and skip every symbol without a perpetual. The guard rails are checked when a batch is prepared, again when you approve it, and the live node checks price and size a last time before sending.</p></div>
  <div class="card"><h3>From the agents <span class="muted">· hypotheses that passed their final test can be traded here</span></h3><div id="blAgents" class="muted">Loading…</div></div>
  ${live || true ? `<div class="card"><h3>Hyperliquid <span class="muted">· through a NautilusTrader live node, in a process of its own</span></h3>
    <div><button class="btn" id="blStart"${live ? "" : " disabled"}>Start the live node (${esc(c.mode)})</button> <button class="btn ghost" id="blStop">Stop it</button> <span class="muted">${v.node ? (v.node.error ? `<span class="neg">${esc(v.node.error)}</span>` : `running on ${esc(v.node.mode)}, account ${esc(v.node.account || "")}`) : "not running"}</span></div>
    ${live ? (w => `<p style="margin:10px 0"><b>Browser wallet</b> <span class="muted">· the easy way: no key to copy</span><br>
      ${w && w.approved ? `<span class="pos">Approved.</span> Account ${esc(short(w.owner))} lets the trade-only key ${esc(short(w.agent))} place and cancel orders. It cannot withdraw. <button class="btn ghost" id="blForget">Delete this key</button>`
        : ACCT ? `Connected: ${esc(short(ACCT))}. <button class="btn" id="blApprove">Approve DoomTerminal to trade (no withdrawals)</button>` : `<button class="btn" id="blConnect">Connect wallet</button>`}</p>
      <p class="hint" style="max-width:none">DoomTerminal makes a trade-only key on this computer (kept in data/live/, never shown), and your wallet signs one message telling Hyperliquid to accept it. Read the message in the wallet: it must say ApproveAgent and nothing about sending money. Your wallet's own key never leaves the wallet. The account must already hold money on Hyperliquid${c.mode === "testnet" ? "'s test network" : ""}.</p>`)(v.wallet[c.mode]) : ""}
    <p class="muted" style="margin:10px 0 0">Or by hand, with environment variables:</p>
    <ul class="checks" style="margin:10px 0"><li><span class="unk">1</span>In Hyperliquid, create an <b>API (agent) wallet</b>. It can place orders and cannot withdraw. Never use your main wallet's key here.</li>
      <li><span class="unk">2</span>Quit this app. In the same terminal: <code>export HYPERLIQUID_TESTNET_PK=the agent wallet's key</code> and <code>export HYPERLIQUID_ACCOUNT_ADDRESS=your main address</code>, then <code>python3 run.py</code>. The key stays in that terminal: this app never stores, shows or logs it.</li>
      <li><span class="unk">3</span>Choose the test network mode above, start the live node, prepare a batch and approve it. Check on Hyperliquid's testnet site that the positions match the order sheet.</li>
      <li><span class="unk">4</span>Only after a test-network order has filled does the real-money mode unlock. It needs <code>HYPERLIQUID_PK</code> set the same way. Start with a small amount of money and a small largest-order limit.</li></ul>
    <p class="hint neg" style="max-width:none"><b>Real money can be lost, including all of it.</b> A strategy that passed every test here can still lose. Perpetuals use leverage and can be liquidated. This software comes with no warranty and is not investment advice; orders you approve are yours.</p></div>` : ""}
  <div class="card"><h3>Log <span class="muted">· newest first · data/live/log.jsonl keeps everything</span></h3><div class="muted" style="font-size:12px;max-height:200px;overflow:auto">${v.log.map(l => `${new Date(l.at * 1000).toLocaleString()} · ${esc(l.what)}${l.reasons ? ": " + l.reasons.map(esc).join(" ") : ""}${l.id ? ` (${esc(l.id)})` : ""}`).join("<br>") || "Nothing yet."}</div></div>`;
  $("#blPropose").onclick = () => act({what: "propose"}, "Batch prepared: review it and approve");
  $("#blHalt").onclick = () => act({what: s.halted ? "release" : "halt"}, s.halted ? "Halt released" : "Halted: waiting batches were cancelled");
  $("#blFlat").onclick = e => { if (e.target.dataset.sure) act({what: "flatten"}, "Closing every position"); else { e.target.dataset.sure = 1; e.target.textContent = "Press again to close every position"; setTimeout(() => { SEEN = ""; draw(); }, 6000); } };
  $$("#blOut [data-ok]").forEach(b => b.onclick = () => act({what: "approve", id: b.dataset.ok}, "Approved"));
  $$("#blOut [data-no]").forEach(b => b.onclick = () => act({what: "reject", id: b.dataset.no}, "Rejected"));
  const params = () => {                              // the chosen rule's own settings: the saved ones for the rule being traded, its defaults for any other
    const k = INFO.kinds.find(x => x.id === $("#blKind").value), vals = Object.assign({}, INFO.common, k.params, k.id === c.kind ? c.params : {});
    $("#blParams").innerHTML = (k.id === "basket" ? `<label>Symbols (as the market writes them)<input type="text" id="blBasket" value="${esc((k.id === c.kind && c.params.basket || []).join(", "))}" placeholder="BTCUSDT, ETHUSDT" style="width:320px;text-transform:uppercase"></label>` : "")
      + (k.id === "outside" ? `<label>Series (from the Flows tab)<select id="blSeries">${INFO.series.map(x => `<option value="${esc(x.name)}"${k.id === c.kind && x.name === c.params.series ? " selected" : ""}>${esc(x.title)}</option>`).join("")}</select></label>` : "")
      + Object.keys(k.params).concat(Object.keys(INFO.common)).map(p => `<label>${esc(INFO.labels[p] || p)}<input type="number" step="any" min="0" data-lp="${p}" value="${esc(vals[p])}" style="width:110px"></label>`).join("");
    $("#blDesc").textContent = k.desc; };
  params(); $("#blKind").onchange = params;
  $("#blSave").onclick = () => act({what: "settings", settings: Object.assign({mode: $("#blMode").value, kind: $("#blKind").value, markets: $$("#blCfg [data-lm]:checked").map(x => x.dataset.lm),
    params: Object.assign(Object.fromEntries($$("#blCfg [data-lp]").map(i => [i.dataset.lp, i.value])), $("#blBasket") ? {basket: $("#blBasket").value.toUpperCase().split(/[\s,;]+/).filter(Boolean)} : {}, $("#blSeries") ? {series: $("#blSeries").value} : {})},
    Object.fromEntries($$("#blCfg [data-g]").map(i => [i.dataset.g, i.value])))}, "Saved");
  $("#blStart").onclick = () => act({what: "start"}, "Live node starting: it takes up to a minute to connect");
  if ($("#blConnect")) $("#blConnect").onclick = connect;
  if ($("#blApprove")) $("#blApprove").onclick = approve;
  if ($("#blForget")) $("#blForget").onclick = () => act({what: "wallet_forget"}, "Key deleted here. Remove the agent on Hyperliquid's API page too");
  $("#blStop").onclick = () => act({what: "stop"}, "Live node stopped");
  const lab = await api("/api/bot/lab").catch(() => null), won = lab ? lab.runs.filter(r => r.final && r.final.pass) : [];
  if ($("#blAgents")) { $("#blAgents").innerHTML = won.map(r => `<div style="padding:4px 0"><span class="tk">${esc(r.id)}</span> ${esc(r.idea)} <button class="btn sm" data-use="${esc(r.id)}">Trade this</button></div>`).join("") || "None yet. When an agent's hypothesis passes DoomBT and then its final test on the Backtest tab, it appears here with a Trade this button. Until then, a rule chosen by hand is marked as not proven.";
    $$("#blAgents [data-use]").forEach(b => b.onclick = () => { const r = won.find(x => x.id === b.dataset.use); act({what: "settings", settings: {kind: r.kind, markets: r.markets, params: Object.assign({}, r.params, r.best), source: r.id}}, "Strategy set from " + r.id); }); }
}
window.LIVE = {show: () => { SEEN = ""; draw(); }};
})();
