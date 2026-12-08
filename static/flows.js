/* DoomBot > Flows (scanner/series.py, scanner/globe.py): outside series logged once a day, and God's Eye View as the globe.
   A series here can be tested as a signal on the Backtest tab with the rule "Follow an outside series". */
(() => {
"use strict";
const {$, $$, api, esc, num, toast, MKT} = window.APP;
if (!MKT.bot) return;
let T = null, GLOBE = "", FILTER = "", READY = false, LAYERS = {}, SHOWN = "";
const EYE = {treasuries: [35, -50], gold: [35, 40], futures: [35, -70], chokepoints: [20, 55]};        // where the camera sits for each layer
// Where the globe looks for a series, by a word in its name: [lat, lon, altitude in metres, layers to show].
const PLACES = {hormuz: [26.6, 56.3, 9e5, ["ais-live-vessels"]], suez: [30.5, 32.4, 7e5, ["ais-live-vessels"]], mandeb: [12.6, 43.3, 9e5, ["ais-live-vessels"]], malacca: [2.6, 101.3, 1.6e6, ["ais-live-vessels"]],
  panama: [9.1, -79.7, 5e5, ["ais-live-vessels"]], bosporus: [41.1, 29.05, 3e5, ["ais-live-vessels"]], gibraltar: [35.95, -5.6, 6e5, ["ais-live-vessels"]], good_hope: [-34.4, 18.5, 2e6, ["ais-live-vessels"]],
  taiwan: [24.5, 119.5, 1.5e6, ["ais-live-vessels"]], dover: [51.0, 1.5, 5e5, ["ais-live-vessels"]], flights: [30, 10, 1.6e7, ["flights"]], quakes: [10, 150, 1.6e7, ["earthquakes"]]};
const place = name => { const k = Object.keys(PLACES).find(k => name.includes(k)); return k ? PLACES[k] : null; };
const look = (p, marks) => { const f = $("#bfFrame"); if (!f) return toast(marks ? "Start the globe to see this drawn on it; the figures are listed below" : "Start the globe first", 4000);
  if (!READY) toast("The globe is still loading: try again in a moment", 3000);
  f.contentWindow.postMessage({type: "gev:view", id: String(Date.now()), view: {camera: {lat: p[0], lon: p[1], altitude_m: p[2]}, layers: p[3], annotations: marks || []}}, new URL(f.src).origin); f.scrollIntoView({behavior: "smooth", block: "center"}); };
function layer(id) {
  const l = LAYERS[id]; if (!l) return;
  SHOWN = id;
  $("#bfLegend").innerHTML = `<h4 style="margin:10px 0 4px">${esc(l.title)} <span class="muted">· latest figures to ${esc(l.asof)}</span></h4><p class="hint" style="max-width:none;margin:0 0 6px">${esc(l.note)}</p>
    <ul class="checks" style="margin:0;columns:2">${l.rows.map(([t, up]) => `<li><span class="${up ? "ok" : "no"}">${up ? "▲" : "▼"}</span>${esc(t)}</li>`).join("")}</ul>`;
  $$("#bfLayerBtns [data-layer]").forEach(b => b.classList.toggle("primary", b.dataset.layer === id));
  const e = EYE[id] || [30, 0];
  look([e[0], e[1], 1.7e7, []], l.annotations);
}
window.addEventListener("message", e => { const f = $("#bfFrame"); if (!f || e.source !== f.contentWindow) return;       // only our own frame
  if (e.data && e.data.type === "gev:ready") READY = true;
  if (e.data && e.data.type === "gev:view-applied" && !e.data.ok) toast("The globe moved there, but a layer did not switch on. Ships need a free AISStream key, added in God's Eye View itself (open it full size).", 8000); });
const spark = v => { if (!v || v.length < 2) return ""; const lo = Math.min(...v), hi = Math.max(...v), w = 120, h = 26;
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline fill="none" stroke="currentColor" stroke-width="1.2" points="${v.map((x, i) => `${(i / (v.length - 1) * w).toFixed(1)},${(h - 2 - (hi > lo ? (x - lo) / (hi - lo) : 0.5) * (h - 4)).toFixed(1)}`).join(" ")}"/></svg>`; };
const act = async (body, ok) => { const r = await api("/api/flows", body).catch(e => ({error: String(e)})); toast(r.error || ok, r.error ? 9000 : 2600); draw(); return r; };

function drawGlobe(g) {
  const key = JSON.stringify([g.cloned, g.installed, g.node_ok, g.running, g.starting]);
  if (key === GLOBE) return;                         // leave a running frame alone: redrawing it would reload the globe
  GLOBE = key; READY = false;
  $("#bfGlobe").innerHTML = `<h3>Globe <span class="muted">· God's Eye View by Bilawal Sidhu (open source, MIT), running from its own folder</span></h3>` +
    (g.running ? `<div style="margin-bottom:8px"><button class="btn ghost" id="bfStop">Stop the globe</button> <span class="muted">Look at:</span>
        ${[["hormuz", "Hormuz"], ["suez", "Suez"], ["mandeb", "Bab el-Mandeb"], ["malacca", "Malacca"], ["panama", "Panama"], ["taiwan", "Taiwan Strait"], ["flights", "Flights"], ["quakes", "Earthquakes"]].map(([k, n]) => `<button class="btn sm" data-look="${k}">${n}</button>`).join(" ")}
        <a class="muted" href="http://127.0.0.1:8767/" target="_blank" rel="noopener" style="margin-left:8px">open it full size ↗</a></div>
      <iframe id="bfFrame" title="God's Eye View" src="${esc(g.url)}" style="width:100%;height:560px;border:1px solid var(--line);border-radius:10px;background:#000" allow="fullscreen"></iframe>`
    : g.starting ? `<p class="muted">Starting… the first start takes up to a minute.</p>`
    : `<p style="margin:6px 0"><button class="btn primary" id="bfStart"${g.cloned && g.installed && g.node_ok ? "" : " disabled"}>Start the globe</button></p>
      <ul class="checks" style="margin:8px 0"><li><span class="${g.node_ok ? "ok" : "no"}">${g.node_ok ? "✓" : "✗"}</span>Node.js 24.14 or newer <span class="muted">· this computer: ${esc(g.node || "none found")}</span></li>
        <li><span class="${g.cloned ? "ok" : "no"}">${g.cloned ? "✓" : "✗"}</span>In the DoomTerminal folder: <code>git clone https://github.com/bilawalsidhu/gods-eye-view</code></li>
        <li><span class="${g.installed ? "ok" : "no"}">${g.installed ? "✓" : "✗"}</span>Then: <code>cd gods-eye-view &amp;&amp; npm ci</code> <span class="muted">· a few minutes, about 1 GB; needs no account or key</span></li></ul>
      <p class="hint" style="max-width:none">It shows live aircraft, ships, satellites and earthquakes on a 3D globe. Nothing of it ships with DoomTerminal: it stays in its own folder (git-ignored), runs only while you start it here, and reads its feeds under their own terms. The series below work without it.</p>`);
  if ($("#bfStart")) $("#bfStart").onclick = () => act({what: "globe_start"}, "Starting the globe");
  if ($("#bfStop")) $("#bfStop").onclick = () => act({what: "globe_stop"}, "Globe stopped");
  $$("#bfGlobe [data-look]").forEach(b => b.onclick = () => look(PLACES[b.dataset.look]));
}

function drawSeries(v) {
  const rows = v.series.filter(s => !FILTER || (s.name + " " + s.title + " " + s.source).toLowerCase().includes(FILTER));
  $("#bfRows").innerHTML = rows.map(s => `<tr><td class="l"><b>${esc(s.title)}</b><br><span class="muted">${esc(s.name)}</span></td><td class="l">${esc(s.source)}</td>
      <td>${num(s.last, Math.abs(s.last) < 10 ? 3 : 0)}</td><td class="${s.vs30 == null ? "" : s.vs30 > 0 ? "pos" : "neg"}">${s.vs30 == null ? "–" : (s.vs30 > 0 ? "+" : "") + num(s.vs30, 1) + "%"}</td>
      <td class="l">${esc(s.from)} to ${esc(s.to)}<br><span class="muted">${s.points.toLocaleString()} readings</span></td><td>${spark(s.spark)}</td>
      <td>${place(s.name) ? `<button class="btn sm" data-see="${esc(s.name)}">On the globe</button>` : ""}</td></tr>`).join("") || `<tr><td colspan="7" class="muted">${v.series.length ? "Nothing matches." : "No series yet."}</td></tr>`;
  $$("#bfRows [data-see]").forEach(b => b.onclick = () => look(place(b.dataset.see)));
  $("#bfState").innerHTML = (v.demo ? "Demo mode: the feeds are not asked. " : v.running ? "Reading the feeds now… " : v.day ? `Last logged ${esc(v.day)}. ` : "Not logged yet. ") +
    v.feeds.map(f => `<span class="tag ${f.busy ? "" : f.error ? "r" : f.day ? "g" : ""}" title="${esc(f.busy ? f.error + ". It is asked again every half hour until it answers." : f.error || (f.day ? f.series + " series on " + f.day : "not read yet"))}">${esc(f.name)}${f.busy ? ": waiting its turn" : f.error ? ": failed" : ""}</span>`).join(" ");
  $("#bfErr").innerHTML = v.feeds.filter(f => f.error && !f.busy).map(f => `${esc(f.name)}: ${esc(f.error)}`).join("<br>");
  if (document.activeElement !== $("#bfLog")) $("#bfLog").checked = v.logging;
  LAYERS = v.layers || {};
  $("#bfLayerBtns").innerHTML = Object.entries(LAYERS).map(([id, l]) => `<button class="btn sm${id === SHOWN ? " primary" : ""}" data-layer="${esc(id)}">${esc(l.title.split(":")[0])}</button>`).join(" ") || '<span class="muted">Nothing to draw yet: press "Read the feeds now" below.</span>';
  $$("#bfLayerBtns [data-layer]").forEach(b => b.onclick = () => layer(b.dataset.layer));
  const odd = v.series.filter(s => s.z != null && Math.abs(s.z) >= 2).sort((a, b) => Math.abs(b.z) - Math.abs(a.z)).slice(0, 10);
  $("#bfOdd").innerHTML = odd.map(s => `<li><span class="${s.z > 0 ? "ok" : "no"}">${s.z > 0 ? "▲" : "▼"}</span><b>${esc(s.title)}</b>: ${num(s.last, Math.abs(s.last) < 10 ? 2 : 0)} on ${esc(s.to)}, ${num(Math.abs(s.z), 1)} deviations ${s.z > 0 ? "above" : "below"} its last 90 readings</li>`).join("") || '<li><span class="unk">◆</span>Nothing is more than 2 deviations from its own recent past.</li>';
  $("#bfNews").innerHTML = Object.entries(v.news).map(([n, q]) => `<span class="tag" style="margin:0 6px 6px 0">${esc(n)}: ${esc(q)} <a href="#" data-head="${esc(n)}" title="Show the newest articles for this search">headlines</a> <a href="#" data-del="${esc(n)}" title="Remove this search (its series stays)">×</a></span>`).join("") || '<span class="muted">No searches.</span>';
  $$("#bfNews [data-head]").forEach(a => a.onclick = async e => { e.preventDefault(); $("#bfHead").innerHTML = '<p class="muted">Asking GDELT…</p>';
    const r = await api("/api/flows?headlines=" + encodeURIComponent(a.dataset.head)).catch(x => ({error: String(x)}));
    $("#bfHead").innerHTML = r.error ? `<p class="neg">${esc(r.error)}</p>` : `<h4 style="margin:8px 0 4px">${esc(r.name)} <span class="muted">· newest first, English-language press, last 3 days</span></h4><ul class="checks" style="margin:0">${r.articles.map(x =>
      `<li><span class="unk">◆</span><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a> <span class="muted">· ${esc(x.domain)}${x.country ? ", " + esc(x.country) : ""} · ${esc(x.seen.slice(0, 4) + "-" + x.seen.slice(4, 6) + "-" + x.seen.slice(6))}</span></li>`).join("") || '<li class="muted">No articles in the last 3 days.</li>'}</ul>`; });
  $$("#bfNews [data-del]").forEach(a => a.onclick = e => { e.preventDefault(); act({what: "news_del", name: a.dataset.del}, "Search removed"); });
}

async function draw() {
  clearTimeout(T);
  if (!$("#tab-bflows").classList.contains("active")) return;
  const v = await api("/api/flows").catch(() => null);
  if (v && !v.error) { drawGlobe(v.globe); drawSeries(v); }
  T = setTimeout(draw, v && (v.running || v.globe.starting) ? 3000 : 20000);
}

function show() {
  if (!$("#bfGlobe")) {
    $("#bfOut").innerHTML = `<div class="card" id="bfGlobe"></div>
      <div class="card"><h3>Money on the globe <span class="muted">· press one to draw it; the figures are listed here either way</span></h3>
        <div id="bfLayerBtns" style="display:flex;gap:8px;flex-wrap:wrap"></div><div id="bfLegend"></div></div>
      <div class="card"><h3>What stands out <span class="muted">· series furthest from their own last 90 readings</span></h3><ul class="checks" id="bfOdd" style="margin:6px 0"></ul></div>
      <div class="card"><h3>Outside series <span class="muted">· one number a day from the world beyond prices, kept in data/bot/lab/series/</span></h3>
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><label class="chk"><input type="checkbox" id="bfLog"> Log once a day</label> <button class="btn sm" id="bfNow">Read the feeds now</button>
          <input type="text" id="bfFilter" placeholder="Filter: ships, tankers, flights, news…" style="width:260px"></div>
        <p class="muted" id="bfState" style="margin:8px 0 4px"></p><p class="neg" id="bfErr" style="margin:0 0 6px;font-size:12px"></p>
        <div class="tablewrap" style="max-height:520px"><table class="grid"><thead><tr><th class="l">Series</th><th class="l">Source</th><th>Latest</th><th>vs 30-day average</th><th class="l">Covers</th><th>Last 120 days</th><th></th></tr></thead><tbody id="bfRows"></tbody></table></div>
        <p class="hint" style="max-width:none;margin-top:8px"><b>To test one as a signal:</b> Backtest tab, rule "Follow an outside series". DoomBT then says whether its link to prices is more than chance; most are not, and the more series you try the likelier a lucky one. Ship counts go back to 2019, futures positions to 2016 and gold reserves to 2015; Treasury holdings come 13 months at a time; aircraft and news build up from the day logging starts. A rule only sees a number once it had been published. To add your own, put a file <code>name.csv</code> with lines <code>YYYY-MM-DD,number</code> in the folder above; an AI agent can do the same.</p></div>
      <div class="card"><h3>News searches <span class="muted">· GDELT: the share of the world's online news that matches, day by day</span></h3>
        <div id="bfNews" style="margin:6px 0"></div><div id="bfHead"></div>
        <div style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap"><label>Name<input type="text" id="bfNewsName" placeholder="red_sea" style="width:120px"></label><label>Words to look for<input type="text" id="bfNewsQuery" placeholder='"red sea" (attack OR missile)' style="width:340px"></label>
          <button class="btn" id="bfNewsAdd">Add search</button></div>
        <p class="hint" style="max-width:none">Each search becomes the series <code>news_name</code> at the next reading. GDELT's own search words work: quotes for a phrase, OR in brackets, <code>sourcecountry:india</code> for one country's press. Up to 12 searches.</p></div>`;
    $("#bfLog").onchange = e => act({what: "logging", on: e.target.checked}, e.target.checked ? "Daily logging on" : "Daily logging off");
    $("#bfNow").onclick = () => act({what: "refresh"}, "Reading the feeds: this takes a minute or two");
    $("#bfFilter").oninput = e => { FILTER = e.target.value.trim().toLowerCase(); draw(); };
    $("#bfNewsAdd").onclick = async () => { const r = await act({what: "news_add", name: $("#bfNewsName").value, query: $("#bfNewsQuery").value}, "Search added: it is read at the next logging");
      if (!r.error) { $("#bfNewsName").value = ""; $("#bfNewsQuery").value = ""; } };
  }
  draw();
}
window.FLOWS = {show};
})();
