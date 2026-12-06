/* OpenBB tab (scanner/obbx.py): browse and run every command of the OpenBB packages installed on this computer.
   A short list of starting points on top, the full list below it; any result is a table, a chart and a CSV file. */
(() => {
"use strict";
const {$, $$, api, esc, num, plot, toast, MKT} = window.APP;
window.SURFACE = surface;                             // the Volatility tab (vol.js) draws with it too
if (!(MKT.tabs || []).includes("obb")) return;
let CAT = null, CUR = null, RES = null, TIMER = null;
const out = () => $("#obbOut");

async function show() {
  if (CAT && !CAT.loading) return;
  clearTimeout(TIMER);
  CAT = await api("/api/obb/catalog").catch(e => ({error: String(e)}));
  if (CAT.off) return void (out().innerHTML = `<div class="card"><h3>OpenBB data</h3><p>This tab runs on OpenBB, which is switched off. Choose <b>OpenBB</b> under Settings → Data source and press Save; <code>python3 run.py</code> has already installed it.</p>
    <p class="hint" style="max-width:none">With it on, this tab reaches about twenty public sources without any key: the SEC, Cboe, the CFTC, the US Treasury, the Federal Reserve banks, the ECB, the IMF, the OECD, FINRA, Deribit, TMX, Fama-French, USDA, JODI and more.</p></div>`);
  if (CAT.error) return void (out().innerHTML = `<div class="card"><h3>OpenBB data</h3><p class="neg">${esc(CAT.error)}</p></div>`);
  if (CAT.loading) { out().innerHTML = `<div class="card"><h3>OpenBB data</h3><p class="muted">Reading the list of commands from OpenBB… (about half a minute, once per start)</p></div>`;
    return void (TIMER = setTimeout(() => $("#tab-obb").classList.contains("active") && show(), 3000)); }
  draw();
}
function draw() {
  const open = CAT.groups.filter(g => !g.locked), locked = CAT.groups.filter(g => g.locked);
  out().innerHTML = `<div class="card"><h3>OpenBB data <span class="muted">· ${CAT.total.toLocaleString()} commands from ${CAT.groups.length} sources, run on this computer</span></h3>
    <div style="margin:4px 0 10px"><b>Start here</b> ${CAT.featured.map((f, i) => `<button class="btn sm" data-f="${i}" style="margin:3px 4px 3px 0">${esc(f.title)}</button>`).join("")}</div>
    <div class="form"><label>Source<select id="obbGroup">${open.map(g => `<option value="${esc(g.id)}">${esc(g.id)} (${g.commands.length})</option>`).join("")}${locked.map(g => `<option value="${esc(g.id)}">${esc(g.id)} (needs a free key)</option>`).join("")}</select></label>
      <label>Filter<input type="text" id="obbFilter" placeholder="e.g. yield, short, cot" autocomplete="off" style="width:170px"></label>
      <label style="flex:1">Command<select id="obbCmd" style="width:100%"></select></label></div>
    <div id="obbForm"></div>
    <p class="hint" style="max-width:none"><a href="https://github.com/openbq-org/OpenBB" target="_blank" rel="noopener">OpenBB</a> is a separate open-source project; this tab only lists and calls what your installed copy offers, so it changes as OpenBB does. Every source has its own terms of use and its own request limits, and your computer is the one asking. Sources marked "needs a free key" (BLS, EIA, FRED, Congress) work once their key is in OpenBB's <code>~/.openbb_platform/user_settings.json</code>; the FRED key can also be typed in Settings.</p></div><div id="obbRes"></div>`;
  $$("[data-f]", out()).forEach(b => b.onclick = () => { const f = CAT.featured[+b.dataset.f]; pick(f.path, f.params, true); });
  $("#obbGroup").onchange = () => { $("#obbFilter").value = ""; fill(); }; $("#obbFilter").oninput = fill;
  $("#obbCmd").onchange = e => pick(e.target.value);
  fill();
}
function fill(keep) {
  const g = CAT.groups.find(x => x.id === $("#obbGroup").value), q = $("#obbFilter").value.trim().toLowerCase();
  const list = q ? CAT.groups.flatMap(x => x.commands).filter(c => c.toLowerCase().includes(q)).slice(0, 300) : g.commands;
  $("#obbCmd").innerHTML = list.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join("") || "<option value=''>nothing matches</option>";
  if (keep !== true && list.length) pick(list[0]);
}
async function pick(path, preset, go) {
  if (!path) return;
  const d = await api("/api/obb/describe?path=" + encodeURIComponent(path)).catch(e => ({error: String(e)}));
  if (d.error) return toast(d.error, 5000);
  CUR = d;
  const g = CAT.groups.find(x => x.id === path.split(".")[0]);
  if (preset || !$("#obbFilter").value) { $("#obbGroup").value = g.id; $("#obbFilter").value = ""; fill(true); }      // a filtered list stays as it is
  $("#obbCmd").value = path;
  const val = p => (preset && p.name in preset) ? preset[p.name] : "";
  $("#obbForm").innerHTML = `<p style="margin:10px 0 6px;max-width:none"><b>${esc(path)}</b> <span class="muted">· ${esc(d.summary)}</span>${g.locked ? ` <span class="tag r">needs ${esc(g.locked)}</span>` : ""}</p>
    <div class="form">${d.params.map(p => `<label title="${esc(p.help)}">${esc(p.name)}${p.required ? " *" : ""}${p.choices.length
      ? `<select data-a="${esc(p.name)}"><option value="">${p.default == null ? "default" : esc(p.default)}</option>${p.choices.map(c => `<option${String(val(p)) === c ? " selected" : ""}>${esc(c)}</option>`).join("")}</select>`
      : `<input type="text" data-a="${esc(p.name)}" value="${esc(val(p))}" placeholder="${p.default == null ? "" : esc(p.default)}" autocomplete="off" style="width:${/date|symbol|limit|code|id$/.test(p.name) ? 120 : 150}px">`}</label>`).join("")}
      <button class="btn primary" id="obbRun">Run</button> <span class="muted" id="obbMsg"></span></div>
    ${d.params.length ? `<p class="hint" style="max-width:none">Hover a field for what it means; leave a field empty for OpenBB's default. Dates are YYYY-MM-DD.</p>` : ""}`;
  $("#obbRun").onclick = run;
  if (go) run();
}
async function run() {
  const params = {}; $$("#obbForm [data-a]").forEach(i => { if (i.value !== "") params[i.dataset.a] = i.value; });
  const miss = CUR.params.find(p => p.required && !(p.name in params));
  if (miss) return toast(`Fill in "${miss.name}" first`);
  $("#obbMsg").textContent = "Asking the source…"; $("#obbRun").disabled = true;
  const r = await api("/api/obb/run", {path: CUR.path, params}).catch(e => ({error: String(e)}));
  $("#obbRun").disabled = false; $("#obbMsg").textContent = "";
  if (r.error) return void ($("#obbRes").innerHTML = `<div class="card"><h3>${esc(CUR.path)}</h3><p class="neg" style="white-space:pre-wrap;max-width:none">${esc(r.error)}</p></div>`);
  RES = r; result();
}
const isDate = v => typeof v === "string" && /^\d{4}-\d\d-\d\d/.test(v);
function result() {
  const r = RES, cols = r.columns, col = i => r.rows.map(x => x[i]);
  if (!cols.length) return void ($("#obbRes").innerHTML = `<div class="card"><h3>${esc(r.path)} <span class="muted">· ${r.seconds}s · not a table</span></h3><pre style="max-height:520px;overflow:auto;white-space:pre-wrap">${esc(r.text || "Nothing came back.")}</pre></div>`);
  const nums = cols.map((c, i) => i).filter(i => { const v = col(i).filter(x => x != null); return v.length && v.every(x => typeof x === "number"); });
  const xs = cols.map((c, i) => i).filter(i => !nums.includes(i) && col(i).some(x => x != null));
  const x0 = xs.find(i => col(i).every(v => v == null || isDate(v))) ?? xs[0] ?? -1;
  const fmt = v => v == null ? "" : typeof v === "number" ? (Number.isInteger(v) && Math.abs(v) < 1e15 ? v.toLocaleString() : num(v, Math.abs(v) >= 100 ? 2 : 4)) : esc(v);
  $("#obbRes").innerHTML = `<div class="card"><h3>${esc(r.path)} <span class="muted">· ${r.total.toLocaleString()} rows · ${r.seconds}s${Object.keys(r.args).length ? " · " + esc(Object.entries(r.args).map(([k, v]) => k + "=" + v).join(", ")) : ""}</span>
      <button class="btn sm" id="obbCsv" style="float:right">Download CSV</button></h3>
    ${nums.length && r.rows.length > 1 ? `<div class="form"><label>Chart<select id="obbY">${nums.map(i => `<option value="${i}">${esc(cols[i])}</option>`).join("")}</select></label>
      <label>against<select id="obbX"><option value="-1">row number</option>${xs.map(i => `<option value="${i}"${i === x0 ? " selected" : ""}>${esc(cols[i])}</option>`).join("")}</select></label></div><div id="obbChart" style="margin:8px 0 12px"></div>` : ""}
    <div class="tablewrap" style="max-height:560px"><table class="grid"><thead><tr>${cols.map((c, i) => `<th${nums.includes(i) ? "" : ' class="l"'}>${esc(c)}</th>`).join("")}</tr></thead><tbody>
    ${r.rows.slice(0, 400).map(x => `<tr>${x.map((v, i) => `<td${nums.includes(i) ? "" : ' class="l" style="white-space:normal;max-width:420px"'}>${fmt(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
    ${r.rows.length > 400 || r.total > r.rows.length ? `<p class="hint" style="max-width:none">Showing the first 400 of ${r.total.toLocaleString()} rows; the CSV has ${r.rows.length.toLocaleString()}.</p>` : ""}</div>`;
  $("#obbCsv").onclick = () => {
    const q = v => v == null ? "" : /[",\n]/.test(String(v)) ? '"' + String(v).replace(/"/g, '""') + '"' : String(v);
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([[cols, ...r.rows].map(x => x.map(q).join(",")).join("\n")], {type: "text/csv"}));
    a.download = r.path.replace(/\./g, "_") + ".csv"; a.click(); URL.revokeObjectURL(a.href);
  };
  const at = n => cols.indexOf(n), si = at("strike"), di = at("dte"), vi = at("implied_volatility");
  if (si >= 0 && di >= 0 && vi >= 0) {                 // an option surface: draw it in 3D above the flat chart
    $("#obbRes .card h3").insertAdjacentHTML("afterend", `<canvas id="obbSurf" style="width:100%;height:440px;cursor:grab;touch-action:none"></canvas><p class="hint" style="max-width:none">Implied volatility by strike (left to right) and days to expiry (front to back); the colour runs from green (low) to red (high). Drag to turn it. Use the moneyness and dte fields above to trim the edges.</p>`);
    surface($("#obbSurf"), r.rows.map(x => [x[si], x[di], x[vi]]).filter(p => p.every(v => typeof v === "number") && p[2] > 0));
  }
  if (!$("#obbChart")) return;
  const chart = () => {
    const yi = +$("#obbY").value, xi = +$("#obbX").value;
    let pts = r.rows.map((x, i) => [xi < 0 ? String(i + 1) : x[xi], x[yi]]).filter(p => p[1] != null);
    if (xi >= 0 && pts.every(p => isDate(p[0]))) pts.sort((a, b) => a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0);      // sources answer newest first as often as oldest first
    pts = pts.slice(-1500);
    plot($("#obbChart"), {h: 280, x: {cat: pts.map(p => String(p[0] ?? ""))}, y: {fmt: v => num(v, 2)}, series: [{name: cols[yi], pts: pts.map((p, i) => [i, p[1]])}]});
  };
  $("#obbY").onchange = $("#obbX").onchange = chart; chart();
}
/* A shaded surface on a plain canvas: pts = [[strike, days, vol], ...]. Each expiry's smile is put on one strike grid, and the
   patches between neighbouring expiries are painted back to front, coloured by volatility. Drag to turn. */
function surface(cv, pts) {
  const pc = (a, q) => a.slice().sort((x, y) => x - y)[Math.floor((a.length - 1) * q)];
  const R = [0, 1, 2].map(k => { const a = pts.map(p => p[k]), lo = pc(a, 0.03); return [lo, Math.max(pc(a, 0.97), lo + 1e-9)]; });
  const by = new Map(); pts.forEach(p => (by.get(p[1]) || by.set(p[1], []).get(p[1])).push(p));
  const N = 28, xs = Array.from({length: N}, (_, i) => R[0][0] + (R[0][1] - R[0][0]) * i / (N - 1));
  const rows = [...by.entries()].sort((a, b) => a[0] - b[0]).map(([d, l]) => { l.sort((a, b) => a[0] - b[0]);
    return {d, z: xs.map(x => { const k = l.findIndex(p => p[0] >= x); if (k < 0 || (k === 0 && l[0][0] > x)) return null;      // outside this expiry's strikes
      const a = l[Math.max(0, k - 1)], b = l[k], v = b[0] === a[0] ? b[2] : a[2] + (b[2] - a[2]) * (x - a[0]) / (b[0] - a[0]);
      return Math.max(R[2][0], Math.min(R[2][1], v)); })}; }).filter(r => r.z.filter(v => v != null).length > 2);
  const maxD = Math.max(...rows.map(r => r.d), 1), nz = v => (v - R[2][0]) / (R[2][1] - R[2][0]) - 0.5;
  const gy = r => Math.sqrt(r.d / maxD) - 0.5;         // square root: near expiries are where the detail is
  let ang = -0.55, drag = null;
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  function draw() {
    const w = cv.clientWidth, h = cv.clientHeight, s = devicePixelRatio || 1; cv.width = w * s; cv.height = h * s;
    const g = cv.getContext("2d"); g.scale(s, s); g.clearRect(0, 0, w, h); g.font = "11px sans-serif";
    const c = Math.cos(ang), n = Math.sin(ang), sc = Math.min(w * 0.72, h * 1.7);
    const P = (x, y, z) => [w / 2 + (x * c - y * n) * sc, h * 0.55 + (x * n + y * c) * sc * 0.36 - z * h * 0.5, x * n + y * c];
    g.strokeStyle = css("--line") || "#333"; g.beginPath(); [[-.5, -.5], [.5, -.5], [.5, .5], [-.5, .5]].forEach(([x, y], i) => { const p = P(x, y, -0.5); i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]); }); g.closePath(); g.stroke();
    const quads = [];
    for (let i = 0; i + 1 < rows.length; i++) for (let j = 0; j + 1 < N; j++) {
      const z = [rows[i].z[j], rows[i].z[j + 1], rows[i + 1].z[j + 1], rows[i + 1].z[j]]; if (z.some(v => v == null)) continue;
      const x0 = j / (N - 1) - 0.5, x1 = (j + 1) / (N - 1) - 0.5, y0 = gy(rows[i]), y1 = gy(rows[i + 1]);
      const q = [P(x0, y0, nz(z[0])), P(x1, y0, nz(z[1])), P(x1, y1, nz(z[2])), P(x0, y1, nz(z[3]))];
      quads.push({q, depth: (q[0][2] + q[2][2]) / 2, t: (z[0] + z[1] + z[2] + z[3]) / 4});
    }
    quads.sort((a, b) => a.depth - b.depth).forEach(({q, t}) => { const u = Math.max(0, Math.min(1, nz(t) + 0.5));
      g.fillStyle = `hsl(${140 - 140 * u} 65% ${28 + 22 * u}%)`; g.strokeStyle = "rgba(0,0,0,.35)"; g.lineWidth = 0.6;
      g.beginPath(); q.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.fill(); g.stroke(); });
    g.fillStyle = css("--muted") || "#888";
    const lab = (t, x, y, z, dx = 6) => { const p = P(x, y, z); g.fillText(t, p[0] + dx, p[1] + 4); };
    const front = Math.cos(ang) > 0 ? -0.5 : 0.5;
    lab("strike " + num(R[0][0], 0), -.5, front, -.5); lab("strike " + num(R[0][1], 0), .5, front, -.5); lab(num(maxD, 0) + " days", -.5, .5, -.5); lab((rows[0] ? rows[0].d : 0) + " days", -.5, -.5, -.5, -52);
    g.fillText(`vol: green ${num(R[2][0], 1)} → red ${num(R[2][1], 1)}`, 10, 16);
  }
  cv.onpointerdown = e => { drag = [e.clientX, ang]; cv.setPointerCapture(e.pointerId); };
  cv.onpointermove = e => { if (drag) { ang = drag[1] + (e.clientX - drag[0]) / 200; draw(); } };
  cv.onpointerup = () => { drag = null; };
  draw();
}
window.OBBTAB = {show};
})();
