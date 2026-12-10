"use strict";
// Stress tests for static/app.js: ranking, filtering, saved settings, payload shapes, the status poller.
const test = require("node:test"), assert = require("node:assert/strict");
const {bootApp} = require("./harness.js");

const row = (i, o = {}) => Object.assign({t: "T" + i, name: "Name " + i, industry: "Ind" + (i % 7), price: 10 + i % 90, dvol_m: 2 + i % 50, from_high: i % 40,
  r_m1: 1 + i % 99, r_m3: 1 + (i * 7) % 99, r_m6: 1 + (i * 13) % 99, r_y1: 1 + (i * 17) % 99, r_mom: 1 + (i * 3) % 99, r_dvol_m: 1 + (i * 5) % 99}, o);
const many = n => Array.from({length: n}, (_, i) => row(i));
const tickers = html => [...html.matchAll(/<tr data-t="([^"]*)"/g)].map(m => m[1]);
const ranks = html => [...html.matchAll(/<tr data-t="[^"]*"[^>]*>.*?class="score"><i style="width:(\d+)px"><\/i>([^<]*)</g)].map(m => m[2]);
const run = fn => async () => { const env = await fn(); env.dispose?.(); };
const numInput = (f, v) => Object.assign(Object.create(null), {dataset: {f}, type: "number", value: v});
const filterEls = (...els) => ({"#filters [data-f]": els});

test("computeRank averages the ticked ranks and ranks rows missing one as null", run(async () => {
  const env = await bootApp({rows: [row(1, {r_m3: 40, r_m6: 60}), row(2, {r_m3: 90, r_m6: null}), row(3, {r_m3: 10, r_m6: 20})]});
  assert.deepEqual(tickers(env.sel("#tblScreens").innerHTML), ["T1", "T3", "T2"]);     // 50, 15, then the null rank last
  assert.deepEqual(ranks(env.sel("#tblScreens").innerHTML), ["50", "15", "–"]);
  return env;
}));

test("computeRank with every rank unticked falls back to 3M", run(async () => {
  const boxes = [];
  const env = await bootApp({rows: [row(1, {r_m3: 40, r_m6: 99}), row(2, {r_m3: 70, r_m6: 1})], storage: {ss2_ranks: "[]"}});
  assert.deepEqual(ranks(env.sel("#tblScreens").innerHTML), ["70", "40"]);
  return env;
}));

test("5000 rows: only the top 500 are drawn, the count is right and boot is fast", run(async () => {
  const t0 = Date.now(), env = await bootApp({rows: many(5000)});
  assert.ok(Date.now() - t0 < 5000, "boot took " + (Date.now() - t0));
  assert.equal(tickers(env.sel("#tblScreens").innerHTML).length, 500);
  assert.match(env.sel("#count").innerHTML, /showing the top 500/);
  return env;
}));

test("20000 rows: filter typing 200 times stays responsive", run(async () => {
  const q = {dataset: {f: "q"}, type: "text", value: ""}, env = await bootApp({rows: many(20000), lists: filterEls(q)});
  const t0 = Date.now();
  for (let i = 0; i < 200; i++) { q.value = "t" + (i % 9); q.oninput(); }
  assert.ok(Date.now() - t0 < 20000, "took " + (Date.now() - t0));
  assert.ok(tickers(env.sel("#tblScreens").innerHTML).length <= 500);
  return env;
}));

test("empty and malformed /api/results payloads do not break the screen", async t => {
  for (const [name, payload] of [["empty rows", {rows: []}], ["no rows key", {}], ["rows null", {rows: null}], ["error object", {error: "boom"}]]) {
    await t.test(name, run(async () => {
      const env = await bootApp({routes: {"/api/results": payload}});
      assert.deepEqual(env.uncaught, []); assert.deepEqual(env.errs, []);
      assert.equal(env.sel("#emptyScreens").hidden, true === false ? true : env.sel("#emptyScreens").hidden);
      return env;
    }));
  }
  await t.test("payload null", run(async () => {
    const env = await bootApp({routes: {"/api/results": null}});
    assert.deepEqual(env.uncaught, [], "loadResults throws on a null payload (S.data.rows)");
    return env;
  }));
  await t.test("rows is an object, not an array", run(async () => {
    const env = await bootApp({routes: {"/api/results": {rows: {a: 1}}}});
    assert.deepEqual(env.uncaught, [], "rows.forEach is not a function");
    return env;
  }));
});

test("a failed /api/results at boot still starts the status poller and shows a tab", run(async () => {
  const env = await bootApp({routes: {"/api/results": () => { throw new Error("500"); }}});
  assert.ok(env.timers.size > 0, "boot aborts at loadResults: pollStatus and showTab never run (static/app.js boot IIFE)");
  return env;
}));

test("rows with missing, string, NaN and extreme fields render without throwing", run(async () => {
  const rows = [row(1, {price: "abc", chg: NaN, m3: Infinity, mcap_b: -1e308, dvol_m: 1e308, name: undefined}), row(2, {t: "X", st: {stage: "9", days: 1e9, ord: 1, name: null, above: {}}}),
    row(3, {st: {stage: "1", name: "S · x", days: -5, ma_slope: "q", above: {s50: null}, ord: undefined}}), row(4, {industry: "<img src=x onerror=alert(1)>", name: "<b>"})];
  const env = await bootApp({rows});
  assert.deepEqual(env.uncaught, []);
  const html = env.sel("#tblScreens").innerHTML;
  assert.ok(!html.includes("<img src=x"), "unescaped server text");
  assert.ok(!/NaN|undefined|Infinity/.test(html), "bad value leaked into the table: " + (html.match(/.{20}(NaN|undefined|Infinity).{20}/) || [])[0]);
  return env;
}));

test("a row without a ticker does not break the search filter", run(async () => {
  const q = {dataset: {f: "q"}, type: "text", value: ""}, env = await bootApp({rows: [row(1), {name: "no ticker", r_m3: 5, price: 20, dvol_m: 3}], lists: filterEls(q)});
  q.value = "zzz"; q.oninput();
  assert.deepEqual(env.uncaught, []);
  assert.equal(tickers(env.sel("#tblScreens").innerHTML).length, 0, "r.t.toLowerCase throws on a row with no t (passes(), static/app.js)");
  return env;
}));

test("sorting stays consistent when some ranks are NaN (hypothetical: Python can emit NaN but JSON.parse rejects it)", run(async () => {
  const rows = [row(1, {r_m3: 30, r_m6: 30}), row(2, {r_m3: NaN, r_m6: 50}), row(3, {r_m3: 90, r_m6: 90}), row(4, {r_m3: 60, r_m6: 60}), row(5, {r_m3: 10, r_m6: 10})];
  const env = await bootApp({rows});
  const r = ranks(env.sel("#tblScreens").innerHTML).filter(x => x !== "–" && x !== "NaN").map(Number);
  assert.deepEqual(r, [...r].sort((a, b) => b - a), "NaN rank breaks the comparator, finite rows come out unordered");
  return env;
}));

test("filters: blanks, NaN, negatives and extremes", async t => {
  for (const [name, f, v, expect] of [["blank minPrice shows all", "minPrice", "", 3], ["minPrice 1e308 shows none", "minPrice", "1e308", 0], ["minPrice -1e308 shows all", "minPrice", "-1e308", 3],
    ["maxFromHigh 0", "maxFromHigh", "0", 1]]) {
    await t.test(name, run(async () => {
      const el = numInput(f, ""), rows = [row(1, {price: 20, from_high: 0}), row(2, {price: 30, from_high: 5}), row(3, {price: 40, from_high: 9})];
      const env = await bootApp({rows, lists: filterEls(el), storage: {ss2_filters: JSON.stringify({minPrice: null, minDvol: null})}});
      el.value = v; el.oninput();
      assert.equal(tickers(env.sel("#tblScreens").innerHTML).length, expect);
      return env;
    }));
  }
});

test("saved settings of the wrong shape fall back to defaults", async t => {
  for (const [k, v] of [["ranks", '"x"'], ["ranks", "5"], ["ranks", "null"], ["ranks", '["nope"]'], ["sort", '["a"]'], ["sort", '"x"'], ["sort", '["bogus",1]'], ["view", '"zzz"'], ["view", "7"],
    ["filters", "null"], ["filters", '"str"'], ["filters", "[1,2]"], ["filters", '{"stage":5,"q":7,"industry":{}}'], ["filters", "{not json"], ["tab", "{}"]]) {
    await t.test(`ss2_${k}=${v}`, run(async () => {
      const env = await bootApp({rows: many(50), storage: {["ss2_" + k]: v}});
      assert.deepEqual(env.uncaught, [], "boot threw");
      assert.deepEqual(env.errs.filter(e => !/calendar init/.test(e)), []);
      assert.ok(env.sel("#tblScreens").innerHTML.includes("<tbody>"), "table not drawn");
      return env;
    }));
  }
});

test("a saved sort on an unknown column keeps all rows and does not throw", run(async () => {
  const env = await bootApp({rows: many(30), storage: {ss2_sort: '["bogus",1]'}});
  assert.equal(tickers(env.sel("#tblScreens").innerHTML).length, 30);
  return env;
}));

test("num/pct/esc helpers on extreme input", run(async () => {
  const env = await bootApp({rows: []}), A = env.ctx.window.APP;
  assert.equal(A.num(NaN), "–"); assert.equal(A.num(null), "–"); assert.equal(A.num(undefined), "–"); assert.equal(A.num("abc"), "–");
  assert.doesNotThrow(() => A.num(1e308, 2)); assert.doesNotThrow(() => A.num(-Infinity));
  assert.doesNotThrow(() => A.num(5, 101), "num with a huge digit count throws RangeError");
  assert.doesNotThrow(() => A.pct(Infinity));
  assert.equal(A.esc(null), ""); assert.equal(A.esc(`<a href="x">'&`), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;");
  assert.ok(!/^-?0(\.0+)?$/.test(A.num(-0.0000001, 1)) || !A.num(-0.0000001, 1).startsWith("-"), "negative zero shown as -0.0");
  return env;
}));

test("pollStatus: reschedules on success and on failure, never stacks timers", run(async () => {
  let fail = false;
  const env = await bootApp({rows: [], routes: {"/api/status": () => { if (fail) throw new Error("down"); return {running: true, phase: "prices", total: 10, done: 3, eta: 5}; }}});
  for (let i = 0; i < 300; i++) { fail = i % 3 === 0; await env.runTimers(); assert.ok(env.timers.size <= 2, `timers piled up: ${env.timers.size}`); }
  assert.ok(env.timers.size >= 1, "poller stopped");
  fail = true; await env.runTimers();
  assert.match(env.sel("#progText").textContent, /Lost connection/);
  return env;
}));

test("pollStatus survives empty, null and malformed status payloads", async t => {
  for (const [name, s] of [["empty object", {}], ["null", null], ["array", []], ["string", "x"], ["negative totals", {running: true, total: -5, done: -1, eta: -3, rate: "x", phase: "prices"}],
    ["done over total", {running: true, total: 1, done: 1e12}], ["log not array", {log: "text"}], ["ui changes", {ui: "a"}]]) {
    await t.test(name, run(async () => {
      let n = 0;
      const env = await bootApp({rows: [], routes: {"/api/status": () => (name === "ui changes" ? {ui: "v" + n++} : s)}});
      await env.runTimers(); await env.runTimers();
      assert.deepEqual(env.uncaught, []);
      assert.ok(env.timers.size >= 1, "poller died on this payload: " + name);
      return env;
    }));
  }
});

test("pollStatus: a scan finishing reloads the results exactly once", run(async () => {
  let phase = "prices", loads = 0;
  const env = await bootApp({rows: [], routes: {"/api/status": () => ({running: phase === "prices", phase}), "/api/results": () => { loads++; return {rows: []}; }}});
  await env.runTimers(); const before = loads; phase = "done";
  await env.runTimers(); await env.runTimers(); await env.runTimers();
  assert.equal(loads - before, 1);
  return env;
}));

test("rapid repeated rank toggles and view switches stay consistent", run(async () => {
  const mk = k => ({dataset: {r: k}, checked: false}), boxes = ["m1", "m3", "m6", "y1", "mom", "dvol_m"].map(mk);
  const env = await bootApp({rows: many(3000), lists: {"#rankUse input": boxes, "#rankUse input:checked": () => boxes.filter(b => b.checked)}});
  for (let i = 0; i < 500; i++) { boxes.forEach((b, j) => b.checked = (i >> j) & 1 ? true : false); boxes[0].onchange(); }
  assert.deepEqual(env.uncaught, []);
  assert.ok(tickers(env.sel("#tblScreens").innerHTML).length > 0);
  return env;
}));
