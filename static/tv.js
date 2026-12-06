/* Television tab: Television's own interface inside DoomDerp, with a chat box underneath that asks DoomDerp's AI assistant and
   puts each answer on Television as a document (scanner/television.py). Television is a separate program by Telepath. */
(() => {
"use strict";
const {$, api, esc, toast, MKT} = window.APP;
if (!(MKT.tabs || []).includes("tv")) return;
let LINK = null; const HIST = [];

async function show() {
  const t = await api("/api/television").catch(() => ({}));
  const off = $("#tvOff"), frame = $("#tvFrame");
  off.hidden = !!t.healthy; $("#tvWrap").hidden = !t.healthy;
  if (!t.healthy) {
    off.innerHTML = `<h3>Television <span class="muted">· a display your AI agent can put documents, tables and pages on</span></h3>` + (t.installed
      ? `<p>Television is installed in this folder but not running.</p><button class="btn primary" id="tvStart">Start Television</button> <span class="muted" id="tvStartMsg"></span>`
      : `<p>Television is not installed. It needs <a href="https://nodejs.org" target="_blank" rel="noopener">Node.js</a> 22.12 or newer; then <code>python3 run.py</code> installs it into this folder (nothing system-wide).</p>`)
      + `<p class="hint" style="max-width:none"><a href="https://github.com/telepath-computer/television" target="_blank" rel="noopener">Television</a> is open source (MIT) by Telepath. DoomDerp shows its interface here, starts and stops its server from Settings → Television, and keeps its data in <code>data/television/</code>.</p>`;
    if ($("#tvStart")) $("#tvStart").onclick = async e => { e.target.disabled = true; $("#tvStartMsg").textContent = "Starting… (up to 15 seconds)";
      const r = await api("/api/television", {what: "start"}).catch(x => ({error: String(x)}));
      if (r.error) { $("#tvStartMsg").innerHTML = `<span class="neg">${esc(r.error)}</span>`; e.target.disabled = false; } else show(); };
    return;
  }
  if (t.link && t.link !== LINK) { LINK = t.link; frame.src = t.link; $("#tvOpen").href = t.link; }       // the link carries the token; it never leaves this computer
}
function say(who, text, cls = "") { const log = $("#tvLog"); log.hidden = false; log.insertAdjacentHTML("beforeend", `<div class="${cls}" style="margin:6px 0;white-space:pre-wrap"><b>${who}:</b> ${esc(text)}</div>`); log.scrollTop = log.scrollHeight; }
async function ask() {
  const q = $("#tvQ").value.trim(); if (!q) return;
  $("#tvQ").value = ""; $("#tvAsk").disabled = true; say("You", q);
  const r = await api("/api/notes/ask", {q, history: HIST.slice(-8), notes: $("#tvNotes").checked, scanner: $("#tvScan").checked, web: $("#tvWeb").checked}).catch(e => ({error: String(e)}));
  $("#tvAsk").disabled = false;
  if (r.error) return say("Assistant", r.error, "neg");
  HIST.push({role: "user", text: q}, {role: "assistant", text: r.answer});
  say("Assistant", r.answer);
  if ($("#tvPut").checked) { const p = await api("/api/television", {what: "note", title: q.slice(0, 70), text: `# ${q}\n\n${r.answer}`}).catch(e => ({error: String(e)})); if (p.error) toast(p.error, 6000); }
}
$("#tvAsk").onclick = ask;
$("#tvQ").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } };
window.TVTAB = {show};
})();
