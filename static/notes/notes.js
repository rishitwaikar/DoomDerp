/* Notes: the vault/ folder of Markdown notes (Obsidian-compatible) as a 3D graph. Click a note to read it, type to search,
   + to add one, and ask an AI model about your notes with your own API key (Settings > AI assistant). */
"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (x, d = 2) => x == null || isNaN(x) ? "—" : Number(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = x => x == null ? "—" : (x > 0 ? "+" : "") + fmt(x, 1) + "%";
const money = (x, sign) => x == null ? "—" : (sign ? (x < 0 ? "-" : "+") : (x < 0 ? "-" : "")) + "$" + Math.abs(Math.round(x)).toLocaleString("en-US");
const cls = x => x > 0 ? "up" : x < 0 ? "down" : "";
async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ("HTTP " + r.status));
  return j;
}
const mode = "graph";
function activity(text, kind = "") {                 // problems show as a toast
  if (kind !== "err") return;
  const t = $("#toast") || document.body.appendChild(Object.assign(document.createElement("div"), { id: "toast" }));
  t.textContent = text; t.className = "show"; clearTimeout(t._h); t._h = setTimeout(() => { t.className = ""; }, 7000);
}

/* ------------------------------------------------------------------ clock */
function tick() {
  const d = new Date();
  $("#clock").textContent = d.toTimeString().slice(0, 8);
  $("#date").textContent = d.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", year: "numeric" });
}
setInterval(tick, 1000); tick();
/* ------------------------------------------------------------------ the graph */
const THEME = "doomterminal";
const UI = { dim: "#2a2a2a", link: "#6a5a40", linkHi: "#f6b66c", linkLo: "#1a1a1a", tipBg: "rgba(0,0,0,.95)", tipLine: "#f39f4177", tipDim: "#8f8f8f", stars: 0xf39f41 };
const EVIL = document.documentElement.dataset.theme === "evil";      // Settings > Theme
if (EVIL) Object.assign(UI, {dim: "#2b2e45", link: "#8a94c8", linkHi: "#c9ffd6", linkLo: "#1a1c2e", tipBg: "rgba(9,11,24,.94)", tipLine: "#6edc8255", tipDim: "#9aa0b8", stars: 0xe6ecff});
const GROUP_COL = { Playbook: "#f39f41", Daily: "#ffd400", Tickers: "#3fe03f", Industries: "#3a8bff", Journal: "#c58bff", Inbox: "#f2f2f2", AI: "#ff9e7a", vault: "#ffffff", tag: "#8f8f8f", unresolved: "#3a3a3a" };
if (EVIL) Object.assign(GROUP_COL, {Playbook: "#66d98a", Daily: "#ffd45e", Tickers: "#5ab8ff", Industries: "#3fe0e8", Journal: "#c4a8ff", Inbox: "#f4f4ff", tag: "#c0c4d8", unresolved: "#4a4e6a"});
const HELD_COL = "#ffd36e", WATCH_COL = "#7cf0ff";
const nodeCol = n => n.held ? HELD_COL : n.watch ? WATCH_COL : colOf(n.group);
const fresh = n => !n.mtime ? 0.55 : (Date.now() / 1000 - n.mtime) < 2 * 86400 ? 1 : (Date.now() / 1000 - n.mtime) < 30 * 86400 ? 0.75 : 0.5;
const EXTRA = ["#7cf0ff", "#ffd36e", "#9dffb0", "#ff9e7a", "#c2a3ff"];
const colOf = g => GROUP_COL[g] || EXTRA[[...g].reduce((a, c) => a + c.charCodeAt(0), 0) % EXTRA.length];
let GRAPH = null, G = null, HI = new Set(), FOCUS = null, idleUntil = 0, ang = 0;
async function loadGraph() {
  try { GRAPH = await api("/api/notes/graph"); } catch (e) { return activity("Notes: " + e.message, "err"); }
  if (G) { G.graphData(clone(GRAPH)); }
  return GRAPH;
}
const clone = g => ({ nodes: g.nodes.map(n => ({ ...n })), links: g.links.map(l => ({ ...l })) });
let GLOW_TEX = null;
function glowTexture() {
  if (GLOW_TEX) return GLOW_TEX;
  const c = document.createElement("canvas"); c.width = c.height = 64; const g = c.getContext("2d");
  const r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  r.addColorStop(0, "rgba(255,255,255,1)"); r.addColorStop(0.2, "rgba(255,255,255,.6)"); r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r; g.fillRect(0, 0, 64, 64);
  return GLOW_TEX = new THREE.CanvasTexture(c);
}
const nid = x => typeof x === "object" ? x.id : x;
async function openGraph() {
  if (!GRAPH) await loadGraph();
  if (!GRAPH) return;
  const el = $("#graph");
  if (!G) {
    if (typeof ForceGraph3D !== "function") { activity("3D library failed to load", "err"); return; }
    G = ForceGraph3D({ controlType: "orbit" })(el)
      .width(el.clientWidth).height(el.clientHeight)
      .backgroundColor("rgba(0,0,0,0)").showNavInfo(false)
      .nodeId("id").nodeLabel(n => `<div style="font:12px monospace;background:${UI.tipBg};padding:4px 8px;border:1px solid ${UI.tipLine}">${esc(n.label)}<br><span style="color:${UI.tipDim}">${esc(n.group)} · ${n.deg} links</span></div>`)
      .nodeVal(n => (n.held || n.watch ? 4 : 1) + Math.min(n.deg, 30) * 0.35 + (n.group === "tag" ? -0.5 : 0)).nodeRelSize(2.2).nodeResolution(14).nodeOpacity(0.95)
      .nodeColor(n => HI.size && !HI.has(n.id) ? UI.dim : nodeCol(n))
      .linkColor(l => HI.size ? (HI.has(nid(l.source)) && HI.has(nid(l.target)) ? UI.linkHi : UI.linkLo) : UI.link)
      .linkOpacity(0.32).linkWidth(l => HI.size && HI.has(nid(l.source)) && HI.has(nid(l.target)) ? 1.2 : 0)
      .linkDirectionalParticles(l => HI.size && HI.has(nid(l.source)) && HI.has(nid(l.target)) ? 3 : 0).linkDirectionalParticleWidth(1.6)
      .nodeThreeObjectExtend(true)
      .nodeThreeObject(n => {
        if (typeof THREE === "undefined") return null;
        const m = new THREE.SpriteMaterial({ map: glowTexture(), color: nodeCol(n), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: glowOp(n) });
        const s = new THREE.Sprite(m), k = (n.held || n.watch ? 18 : 9) + Math.min(n.deg, 30) * 0.9; s.scale.set(k, k, 1); n.__glow = s; return s;
      })
      .onNodeClick(focusNode).onBackgroundClick(clearFocus)
      .graphData(clone(GRAPH));
    G.d3Force("charge").strength(n => n.deg <= 2 ? -15 : -60);     // notes with one or two links: pushed away less, so they sit in the cluster
    let GN = [];                                   // gravity: notes without links would drift far off; pull every note gently to the centre
    G.d3Force("gravity", Object.assign(a => { for (const n of GN) { const k = (n.deg <= 2 ? 0.3 : 0.09) * a; n.vx -= n.x * k; n.vy -= n.y * k; n.vz -= n.z * k; } }, { initialize: ns => { GN = ns; } }));
    addStars(G.scene());
    if (window.addSky) try { addSky(G.scene(), THEME, UI.stars); } catch (e) { console.error("sky", e); }      // planets, a moon, satellites, shooting stars (sky.js)
    for (const ev of ["pointerdown", "wheel", "touchstart"]) el.addEventListener(ev, () => idleUntil = Date.now() + 9000, { passive: true });
    spin();
    activity(`Notes: ${GRAPH.nodes.length} nodes, ${GRAPH.links.length} links`, "ok");
  }
  G.width(el.clientWidth).height(el.clientHeight).resumeAnimation();
}
function glowOp(n) { return n.group === "unresolved" ? 0.25 : n.group === "tag" ? 0.4 : 0.85 * fresh(n); }
/* notes search, in the box at the bottom: typing highlights matching notes, Tab flies to the best one */
$("#q").addEventListener("input", e => {
  const q = mode === "graph" ? e.target.value.trim().toLowerCase() : "";
  if (!GRAPH || q.startsWith("/")) return;
  if (!q) { HI = new Set(); refreshHighlight(); $("#gCount").textContent = ""; return; }
  const ids = GRAPH.nodes.filter(n => n.label.toLowerCase().includes(q) || (n.excerpt || "").toLowerCase().includes(q)).map(n => n.id);
  HI = new Set(ids); refreshHighlight();
  $("#gCount").textContent = ids.length ? `${ids.length} note${ids.length > 1 ? "s" : ""} · Tab` : "";
});
$("#q").addEventListener("keydown", e => {
  if (e.key !== "Tab" || mode !== "graph" || !G || !e.target.value.trim()) return;
  e.preventDefault();
  const q = e.target.value.trim().toLowerCase();
  const ns = G.graphData().nodes.filter(n => n.label.toLowerCase().includes(q) || (n.excerpt || "").toLowerCase().includes(q));
  const n = ns.find(x => x.label.toLowerCase() === q) || ns.find(x => x.label.toLowerCase().startsWith(q)) || ns[0];
  if (n) focusNode(n);
});
$("#gNew").onclick = () => { $("#nnote").hidden = false; $("#nnTitle").focus(); };
$("#nnCancel").onclick = () => { $("#nnote").hidden = true; };
$("#nnSave").onclick = async () => {
  const title = $("#nnTitle").value.trim();
  if (!title) return $("#nnTitle").focus();
  try {
    const r = await api("/api/notes/new", { title, folder: $("#nnFolder").value, text: $("#nnText").value });
    $("#nnote").hidden = true; $("#nnTitle").value = ""; $("#nnText").value = "";
    activity("New note: " + r.note, "ok");
    await loadGraph(); showCount();
    setTimeout(() => { const n = G && G.graphData().nodes.find(x => x.label === notesSlug(title)); if (n) focusNode(n); }, 1500);
  } catch (e) { activity("New note: " + e.message, "err"); alertBox(e.message); }
};
const notesSlug = s => s.replace(/[^A-Za-z0-9 ._-]+/g, "").replace(/^[ .]+|[ .]+$/g, "").slice(0, 80).replace(/[ .]+$/, "");
function alertBox(msg) { $("#nnErr").textContent = msg; }
function addStars(scene) {
  if (typeof THREE === "undefined") return;
  const n = 2500, pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { const r = 1500 + Math.random() * 2500, a = Math.random() * Math.PI * 2, b = Math.acos(2 * Math.random() - 1);
    pos[i * 3] = r * Math.sin(b) * Math.cos(a); pos[i * 3 + 1] = r * Math.sin(b) * Math.sin(a); pos[i * 3 + 2] = r * Math.cos(b); }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  scene.add(new THREE.Points(g, new THREE.PointsMaterial({ color: UI.stars, size: 2.2, sizeAttenuation: true, transparent: true, opacity: 0.7, depthWrite: false })));
}
function spin() {
  if (G && mode === "graph" && !FOCUS && Date.now() > idleUntil && !document.hidden) {
    ang += 0.0012;
    const d = 230 + Math.sqrt(GRAPH.nodes.length) * 28;
    G.cameraPosition({ x: d * Math.sin(ang), y: d * 0.18, z: d * Math.cos(ang) });
  }
  requestAnimationFrame(spin);
}
function refreshHighlight() {
  if (!G) return;
  G.nodeColor(G.nodeColor()).linkColor(G.linkColor()).linkWidth(G.linkWidth()).linkDirectionalParticles(G.linkDirectionalParticles());
  for (const n of G.graphData().nodes) if (n.__glow) n.__glow.material.opacity = HI.size && !HI.has(n.id) ? 0.12 : glowOp(n);
}
function highlight(ids) {
  HI = new Set(ids);
  if (G) for (const l of G.graphData().links) {
    const a = nid(l.source), b = nid(l.target);
    if (ids.length === 1 && (a === ids[0] || b === ids[0])) { HI.add(a); HI.add(b); }
  }
  refreshHighlight();
}
async function focusNode(n) {
  FOCUS = n; idleUntil = Date.now() + 15000;
  highlight([n.id]);
  const d = 130, r = 1 + d / Math.max(1, Math.hypot(n.x, n.y, n.z));
  G.cameraPosition({ x: n.x * r, y: n.y * r, z: n.z * r }, n, 1400);
  showNote(n.id);
}
function clearFocus() { FOCUS = null; HI = new Set(); refreshHighlight(); $("#notePanel").hidden = true; }
async function showNote(id) {
  const n = GRAPH && GRAPH.nodes[id]; if (!n) return;
  $("#npGroup").textContent = n.group + " · " + n.deg + " links";
  $("#npTitle").textContent = n.label;
  $("#npBody").textContent = n.excerpt; $("#npLinks").innerHTML = "";
  $("#notePanel").hidden = false;
  const open = $("#npOpen");
  if (n.path) {
    open.hidden = false;
    try { const full = await api("/api/notes/note?id=" + id); $("#npBody").innerHTML = noteHtml(full.text);
      $("#npLinks").innerHTML = (full.backlinks || []).length ? `<div class="np-group">Linked notes</div>` + full.backlinks.map(b => `<a href="#" class="bl" data-id="${b.id}" style="border-color:${colOf(b.group)}55">${esc(b.label)}</a>`).join("") : "";
      open.href = "obsidian://open?path=" + encodeURIComponent(full.abs); } catch (e) { /* excerpt is enough */ }
  } else open.hidden = true;
}
function noteHtml(raw) {
  let t = raw.replace(/^---[\s\S]*?---\n/, "").replace(/<!--[\s\S]*?-->/g, "").trim();
  t = t.split("\n").filter(l => !/^\s*\|?\s*:?-{3,}/.test(l))
    .map(l => /^\s*\|/.test(l) ? "- " + l.replace(/^\s*\||\|\s*$/g, "").split("|").map(c => c.trim()).filter(Boolean).join(" · ") : l)
    .map(l => l.replace(/^#{1,6}\s+(.*)/, "**$1**")).join("\n");
  return md(t).replace(/\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]/g, (m, a, b) => `<a href="#" class="wl" data-title="${a.trim()}">${b || a}</a>`);
}
$("#npBody").addEventListener("click", e => {
  const a = e.target.closest(".wl"); if (!a) return; e.preventDefault();
  const n = G && G.graphData().nodes.find(x => x.label.toLowerCase() === a.dataset.title.toLowerCase());
  if (n) focusNode(n);
});
$("#noteClose").onclick = clearFocus;
$("#npLinks").addEventListener("click", e => {
  const a = e.target.closest(".bl"); if (!a) return; e.preventDefault();
  const n = G && G.graphData().nodes.find(x => x.id === +a.dataset.id); if (n) focusNode(n);
});
function md(text) {
  const lines = esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\[(\d{1,2})\]/g, '<span class="src cite" data-n="$1">[$1]</span>')
    .replace(/\[([^\]]+)\]\(((?:https?:\/\/|\/)[^)\s]+)\)/g, '<a class="scan-link" href="$2" target="_blank" rel="noopener">$1</a>').split("\n");
  let out = "", list = false;
  for (const raw of lines) {
    const l = raw.trim(), m = l.match(/^(?:[-*•]|\d+[.)])\s+(.*)/);
    if (/^`/.test(l) === false && raw.startsWith("  ") && m && list) { out += `<li class="sub">${m[1]}</li>`; continue; }
    if (m) { if (!list) { out += "<ul>"; list = true; } out += `<li>${m[1]}</li>`; continue; }
    if (list) { out += "</ul>"; list = false; }
    if (l) out += `<p>${l}</p>`;
  }
  return out + (list ? "</ul>" : "");
}
/* ------------------------------------------------------------------ start */
function showCount() {
  const n = GRAPH ? GRAPH.nodes.filter(x => x.path).length : 0, p = $("#pNotes");
  p.textContent = "NOTES · " + n; p.className = "pill " + (n ? "ok" : "warn"); p.title = (GRAPH && GRAPH.vault) || "";
  if (GRAPH && GRAPH.obsidian) $("#bVault").href = GRAPH.obsidian;
  $("#askBtn").title = GRAPH && GRAPH.ai ? "Ask the AI assistant about your notes" : "Add an API key in Settings > AI assistant first";
}
/* ------------------------------------------------------------------ watchlist: hover the left edge */
const sgn1 = v => v == null ? "–" : (v > 0 ? "+" : "") + Number(v).toFixed(1) + "%";
async function loadWatch() {
  try {
    const d = await api("/api/notes/watchlist"), it = d.items || [];
    $("#wlGroup").textContent = `Watchlist · ${it.length}` + (d.scan ? ` · scan ${String(d.scan).slice(0, 16).replace("T", " ")}` : "");
    $("#wlBody").innerHTML = it.length ? it.map(x => `<div class="wl-row"><a class="tk" href="/?tab=search&t=${encodeURIComponent(x.t)}" title="${esc(x.name || "")}">${esc(x.t)}</a>`
      + (x.in_scan ? `<span class="num">$${Number(x.price).toFixed(2)}</span><span class="num ${x.chg >= 0 ? "up" : "dn"}">${sgn1(x.chg)}</span>` : `<span class="num">not in the last scan</span>`)
      + (x.why ? `<div class="why">${esc(x.why)}</div>` : "")
      + `<div class="meta">${[x.stage, x.from_high != null ? `${Number(x.from_high).toFixed(1)}% off high` : "", x.earn ? `earnings ${x.earn}` : ""].filter(Boolean).map(esc).join(" · ")}</div></div>`).join("")
      : `<p class="dim">Nothing on it. Add a line <code>- [[TICKER]] why</code> to Watchlist.md.</p>`;
  } catch (e) { $("#wlBody").innerHTML = `<p class="dim">${esc(e.message)}</p>`; }
  const w = GRAPH && GRAPH.nodes.find(n => n.label === "Watchlist"); if (GRAPH && GRAPH.obsidian) $("#wlOpen").href = GRAPH.obsidian + (w ? "&file=" + encodeURIComponent(w.path) : "");
}
let wlTimer = null;
const wlOpen = on => { clearTimeout(wlTimer); if (on) { if (!$("#wlPanel").classList.contains("open")) loadWatch(); $("#wlPanel").classList.add("open"); } else wlTimer = setTimeout(() => $("#wlPanel").classList.remove("open"), 350); };
$("#wlEdge").addEventListener("mouseenter", () => wlOpen(true)); $("#wlEdge").addEventListener("click", () => wlOpen(true));
$("#wlPanel").addEventListener("mouseenter", () => wlOpen(true)); $("#wlPanel").addEventListener("mouseleave", () => wlOpen(false)); $("#wlEdge").addEventListener("mouseleave", () => wlOpen(false));
/* ------------------------------------------------------------------ AI assistant: answers from your notes (POST /api/notes/ask) */
const CHAT = [];                       // [{role, text}] of this page visit, sent along so follow-up questions work
function say(cls, html) { const m = document.createElement("div"); m.className = "msg " + cls; m.innerHTML = html; $("#log").appendChild(m); $("#log").scrollTop = 1e9; return m; }
async function askAI() {
  const q = $("#q").value.trim(); if (!q) return $("#q").focus();
  $("#q").value = ""; HI = new Set(); refreshHighlight(); $("#gCount").textContent = "";
  say("user", esc(q));
  const wait = say("ai", '<span class="dim">Thinking…</span>');
  let r; try { r = await api("/api/notes/ask", { q, history: CHAT.slice(-6), notes: $("#askNotes").checked, scanner: $("#askScan").checked, web: $("#askWeb").checked }); } catch (e) { r = { error: e.message }; }
  if (r.error) { wait.className = "msg err"; wait.textContent = r.error; return; }
  CHAT.push({ role: "user", text: q }, { role: "assistant", text: r.answer });
  wait.innerHTML = noteHtml(r.answer) + `<div class="meta">${(r.sources || []).map(s => `<span class="src" data-id="${s.id}">${esc(s.label)}</span>`).join("")}<span>${esc(r.model || "")}</span><button class="btn sm save">Save as a note</button></div>`;
  highlight((r.sources || []).map(s => s.id));
  wait.querySelector(".save").onclick = async ev => {
    try { const n = await api("/api/notes/new", { title: q.slice(0, 70), folder: "AI", text: r.answer }); ev.target.textContent = "Saved: " + n.note; ev.target.disabled = true; await loadGraph(); showCount(); }
    catch (e) { activity("Save: " + e.message, "err"); }
  };
}
$("#log").addEventListener("click", e => {
  const s = e.target.closest(".src[data-id]"), w = e.target.closest(".wl");
  const n = G && (s ? G.graphData().nodes.find(x => x.id === +s.dataset.id) : w ? G.graphData().nodes.find(x => x.label.toLowerCase() === w.dataset.title.toLowerCase()) : null);
  if (s || w) e.preventDefault();
  if (n) focusNode(n);
});
for (const id of ["askNotes", "askScan", "askWeb"]) {            // the three switches are remembered by this browser
  try { const v = localStorage.getItem("dd_" + id); if (v != null) $("#" + id).checked = v === "1"; } catch (e) {}
  $("#" + id).onchange = e => { try { localStorage.setItem("dd_" + id, e.target.checked ? "1" : "0"); } catch (err) {} };
}
$("#askBtn").onclick = askAI;
$("#ask").onsubmit = e => {            // Enter: fly to the best matching note, or ask the AI when nothing matches or the text ends in "?"
  e.preventDefault();
  const q = $("#q").value.trim();
  if (q.endsWith("?") || (q && !HI.size)) return askAI();
  if (HI.size) $("#q").dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", cancelable: true }));
};
window.addEventListener("resize", () => { if (G) G.width($("#graph").clientWidth).height($("#graph").clientHeight); });
document.addEventListener("keydown", e => { if (e.key === "Escape") { $("#nnote").hidden = true; clearFocus(); $("#log").innerHTML = ""; } });
loadGraph().then(() => { showCount(); openGraph(); });
setInterval(async () => { if (!document.hidden) { await loadGraph(); showCount(); } }, 120000);     // notes edited in another editor show up by themselves
$("#q").focus();

