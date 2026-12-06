// Position designer: daily candles under any trade, with the trade's strikes as dashed lines (GET /api/candles?t=).
(function () {
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const f = (v, d = 1) => v == null || isNaN(v) ? "–" : (+v).toLocaleString(undefined, {minimumFractionDigits: d, maximumFractionDigits: d});
  const CH = {};
  function plain(r, cs, strikes) {                       // candles only (a designer trade that was not opened from this tab), with the trade's strikes
    cs = cs.slice(-66);
    const W = 980, H = 300, L = 8, R = 96, T = 12, B = 24, n0 = cs.length, last = cs[n0 - 1][4], sk = (strikes || []).filter(k => k > last * 0.4 && k < last * 2.2);
    const lo = Math.min(...sk, ...cs.map(c => c[3])), hi = Math.max(...sk, ...cs.map(c => c[2])), pad = (hi - lo) * 0.06;
    const x = i => L + (i + 0.5) * (W - L - R) / n0, y = p => T + (hi + pad - p) / (hi - lo + 2 * pad) * (H - T - B), bw = Math.max(1.5, (W - L - R) / n0 * 0.62), g = [];
    for (let k = 0; k <= 4; k++) { const p = lo + (hi - lo) * k / 4; g.push(`<line x1="${L}" x2="${W - R}" y1="${y(p)}" y2="${y(p)}" stroke="var(--line)"/><text x="${W - R + 6}" y="${y(p) + 4}" class="ax">$${f(p, p >= 100 ? 0 : 2)} <tspan opacity=".7">${p >= last ? "+" : ""}${f((p / last - 1) * 100, 0)}%</tspan></text>`); }
    sk.forEach(k => g.push(`<line x1="${L}" x2="${W - R}" y1="${y(k)}" y2="${y(k)}" stroke="var(--ink-2)" stroke-dasharray="7 4" opacity=".75"/><text x="${L + 4}" y="${y(k) - 4}" class="ax">strike ${f(k, k % 1 ? 2 : 0)}</text>`));
    cs.forEach((c, i) => { const col = c[4] >= c[1] ? "var(--good-mark)" : "var(--bad-mark)";
      g.push(`<line x1="${x(i)}" x2="${x(i)}" y1="${y(c[2])}" y2="${y(c[3])}" stroke="${col}"/><rect x="${x(i) - bw / 2}" y="${y(Math.max(c[1], c[4]))}" width="${bw}" height="${Math.max(1, Math.abs(y(c[1]) - y(c[4])))}" fill="${col}"><title>${c[0]} · open ${c[1]} high ${c[2]} low ${c[3]} close ${c[4]}</title></rect>`); });
    [0, Math.floor(n0 / 2), n0 - 1].forEach(i => g.push(`<text x="${x(i)}" y="${H - 7}" text-anchor="middle" class="ax">${cs[i][0].slice(5)}</text>`));
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block" role="img" aria-label="${esc(r.t)} daily candles"><style>.ax{font-size:11px;fill:var(--ink-2)}</style>${g.join("")}</svg>`;
  }
  async function designerChart(el, t, legsFn) {
    if (!el || !t) return;
    if (!CH[t]) { el.innerHTML = `<div class="card"><p class="muted">Loading the chart…</p></div>`; try { CH[t] = (await (await fetch("/api/candles?t=" + encodeURIComponent(t))).json()).candles || []; } catch (e) { CH[t] = []; } }
    if (!el.isConnected) return;
    if (!CH[t].length) { el.innerHTML = ""; return; }
    const ks = [...new Set((legsFn() || []).filter(l => l.type !== "s" && l.k).map(l => +l.k))];
    el.innerHTML = `<div class="card"><h3>${esc(t)} daily chart <span class="muted">the last three months · dashed lines are this trade's strikes</span></h3>${plain({t}, CH[t], ks)}</div>`;
  }
  window.DESCHART = {designerChart};
})();
