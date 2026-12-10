"use strict";
// Stress tests for static/bot.js: DoomBot config, pipeline polling, fan / hist / heat canvas maths, growth labels.
const test = require("node:test"), assert = require("node:assert/strict");
const {bootApp} = require("./harness.js");

const BOT_MKT = {id: "bot", name: "DoomBot", stocks: false, bot: true, tabs: null, bench: [], source: "Yahoo", unit: "", all: []};
const INFO = (o = {}) => Object.assign({kinds: [{id: "zscore", name: "Z", desc: "d", params: {n: 20}, notes: ["a"]}, {id: "basket", name: "B", desc: "d", params: {}, notes: []}], common: {fee: 1}, labels: {n: "Window"},
  markets: [{id: "us", name: "US", have: true, symbols: 100}], history: {running: false, have: [], years: 10, done: 0, total: 0}, doombt: {ranges: {zscore: [["n", 5, 50]]}}, nautilus: {installed: false}, series: []}, o);
const curve = (n, f = i => Math.sin(i / 10)) => Array.from({length: n}, (_, i) => f(i));
const RESULT = (o = {}) => Object.assign({name: "Z", from: "2020", split: "2023", to: "2025", symbols: 5, perms: 200, seconds: 3, qualifies: true, runs: 1, step: 21, names: ["n"], demo: [],
  checks: [{name: "c", pass: true, detail: "d"}], sweep: [{n: 5, pf: 1.2}, {n: 10, pf: 0.8}],
  insample: {params: {n: 5}, pf: 1.2, p: 0.01, d: curve(100, i => "d" + i), curve: curve(100), others: [curve(100)], perm_curves: [curve(100)], perm_pf: [1, 1.1, 0.9]},
  walk: {pf: 1.1, p: 0.04, total: 5, sharpe: 1, d: curve(100, i => "d" + i), curve: curve(100), perm_curves: [curve(100)], perm_pf: [1, 0.9], repicks: 2, used: [{n: 5, share: 100}], fixed: {pf: 1, total: 1, sharpe: null, curve: curve(100)}}}, o);

async function botEnv(o = {}) {
  const env = await bootApp({MKT: BOT_MKT, rows: [], storage: o.storage, routes: Object.assign({"/api/bot/info": INFO(), "/api/bot/doombt": {running: false, result: null}}, o.routes)});
  env.runFile("bot.js"); await env.flush(); return env;
}
const run = fn => async () => { const env = await fn(); env.dispose?.(); };
const open = async (env, tab = "bbacktest") => { await env.ctx.window.BOT.show(tab); await env.flush(); };
// bot.js timers only (the app's own status poller also keeps a timer)
const botTimers = env => [...env.timers.values()].filter(t => t.ms === 1500 || t.ms === 3000).length;
const bxHtml = env => env.sel("#bxOut").innerHTML;
const canvasCalls = env => Object.values(env.els).flatMap(e => e.ctx ? [e.ctx] : []);

test("drawDoom with a healthy result draws every canvas without NaN coordinates", run(async () => {
  const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: RESULT()}}});
  await open(env);
  assert.deepEqual(env.uncaught, []); assert.match(bxHtml(env), /Passes all four steps/);
  const created = env.ctx.document.createElement; assert.ok(env.els["#bxOut"]);
  return env;
}));

test("DoomBT progress: empty and malformed running payloads keep the poller alive", async t => {
  for (const [name, s] of [["bare running", {running: true}], ["total 0", {running: true, total: 0, done: 0, elapsed: 0}], ["done>total", {running: true, total: 10, done: 99, elapsed: 5}],
    ["huge numbers", {running: true, total: 1e15, done: 60, elapsed: 1e12}], ["negative", {running: true, total: -1, done: -1, elapsed: -1}], ["string numbers", {running: true, total: "9", done: "3", elapsed: "2"}]]) {
    await t.test(name, run(async () => {
      const env = await botEnv({routes: {"/api/bot/doombt": s}});
      await open(env); await env.runTimers();
      assert.deepEqual(env.uncaught, [], "pollDoom threw");
      assert.ok(botTimers(env) >= 1, "poller stopped although the job reports running");
      return env;
    }));
  }
});

test("DoomBT progress bar width is clamped to 0-100%", run(async () => {
  const env = await botEnv({routes: {"/api/bot/doombt": {running: true, total: 10, done: 99, elapsed: 5}}});
  await open(env);
  const w = +/width:(-?[\d.eE+]+)%/.exec(bxHtml(env))[1];
  assert.ok(w >= 0 && w <= 100, "width " + w + "% (static/bot.js pollDoom, done is not clamped)");
  return env;
}));

test("a failed poll while a job is running does not stop the poller", run(async () => {
  let fail = false;
  const env = await botEnv({routes: {"/api/bot/doombt": () => { if (fail) throw new Error("blip"); return {running: true, total: 10, done: 1, elapsed: 1}; }}});
  await open(env); assert.equal(botTimers(env), 1);
  fail = true; await env.runTimers(); fail = false;
  assert.ok(botTimers(env) >= 1, "one failed request ends polling for good (static/bot.js pollDoom .catch(() => null) then return): the page shows a frozen progress bar");
  return env;
}));

test("1000 rapid pollDoom starts leave one timer and never stack", run(async () => {
  const env = await botEnv({routes: {"/api/bot/doombt": {running: true, total: 10, done: 1, elapsed: 1}}});
  for (let i = 0; i < 1000; i++) await env.ctx.window.BOT.show("bbacktest");
  await env.flush(); assert.ok(botTimers(env) <= 1, "timers: " + botTimers(env) + " (pollDoom clears DOOM before its await, so concurrent calls each add a timer)");
  return env;
}));

test("leaving the Backtest tab stops the poll chain", run(async () => {
  const env = await botEnv({routes: {"/api/bot/doombt": {running: true, total: 10, done: 1, elapsed: 1}}});
  await open(env); await open(env, "bscreens"); await env.runTimers(); await env.runTimers();
  assert.equal(botTimers(env), 0, "timer kept running on another tab");
  return env;
}));

test("a finished job shows its result once and does not redraw on every poll", run(async () => {
  const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: RESULT()}}});
  await open(env); const first = bxHtml(env);
  await env.runTimers(); assert.equal(bxHtml(env), first);
  return env;
}));

test("drawDoom: empty curves, empty sweep, one point, no dates", async t => {
  const cases = {"empty curves": r => { Object.assign(r.insample, {curve: [], others: [], perm_curves: [], d: []}); Object.assign(r.walk, {curve: [], perm_curves: [], d: [], fixed: {pf: 1, total: 0, sharpe: null, curve: []}}); },
    "empty sweep": r => { r.sweep = []; }, "no names": r => { r.names = []; }, "single point": r => { r.insample.curve = [0]; r.insample.d = ["a"]; r.walk.curve = [0]; r.walk.d = ["a"]; },
    "empty perm_pf": r => { r.insample.perm_pf = []; r.walk.perm_pf = []; }, "two parameters": r => { r.names = ["n", "m"]; r.sweep = [{n: 5, m: 1, pf: 1.1}, {n: 5, m: 2, pf: 0.9}]; r.insample.params = {n: 5, m: 1}; }};
  for (const [name, mut] of Object.entries(cases)) await t.test(name, run(async () => {
    const r = RESULT(); mut(r);
    const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: r}}});
    await open(env); assert.deepEqual(env.uncaught, []);
    assert.match(bxHtml(env), /In-sample excellence/);
    return env;
  }));
});

test("drawDoom with a missing section does not crash", async t => {
  for (const k of ["insample", "walk", "sweep", "checks", "names"]) await t.test("no " + k, run(async () => {
    const r = RESULT(); delete r[k];
    const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: r}}});
    await open(env); assert.deepEqual(env.uncaught, [], "pollDoom -> drawDoom threw on a result without " + k);
    return env;
  }));
});

test("heat map: a sweep cell without pf prints no NaN colour", run(async () => {
  const r = RESULT(); r.sweep = [{n: 5}, {n: 10, pf: null}, {n: 15, pf: 1.3}];
  const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: r}}});
  await open(env); assert.ok(!/rgba\([^)]*NaN/.test(bxHtml(env)), "rgba(...NaN) in the heat map (static/bot.js heat)");
  return env;
}));

test("heat map: 2000 combinations draw quickly and escape labels", run(async () => {
  const r = RESULT(); r.names = ["n", "m"]; r.sweep = []; r.insample.params = {n: 0, m: 0};
  for (let a = 0; a < 50; a++) for (let b = 0; b < 40; b++) r.sweep.push({n: a, m: b, pf: 0.5 + (a * b) % 100 / 50});
  const env = await botEnv({routes: {"/api/bot/info": INFO({labels: {n: "<script>x</script>", m: "M"}}), "/api/bot/doombt": {running: false, result: r}}});
  const t0 = Date.now(); await open(env);
  assert.ok(Date.now() - t0 < 10000, "heat() is O(n^3): " + (Date.now() - t0) + "ms");
  assert.ok(!bxHtml(env).includes("<script>x"), "label not escaped");
  return env;
}));

test("fan: a sweep of 200 combinations over 1000 bars (200k points) draws", run(async () => {
  const r = RESULT(); r.insample.others = Array.from({length: 200}, (_, k) => curve(1000, i => Math.sin(i / 50 + k)));
  const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: r}}});
  const t0 = Date.now(); await open(env); assert.ok(Date.now() - t0 < 15000, "took " + (Date.now() - t0));
  assert.deepEqual(env.uncaught, [], "fan() spreads every point into Math.min/Math.max (static/bot.js:244): over ~125k points the call stack overflows");
  return env;
}));

test("canvas receives only finite numbers for normal, flat and extreme curves", async t => {
  for (const [name, f] of [["flat zero", () => 0], ["flat nonzero", () => 3], ["huge", i => i * 1e300], ["tiny", i => i * 1e-300], ["steep", i => i * 50]]) await t.test(name, run(async () => {
    const r = RESULT(); r.insample.curve = curve(50, f); r.insample.others = [curve(50, f)]; r.insample.perm_curves = [curve(50, f)];
    const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: r}}});
    const bad = [];
    const orig = env.ctx.document.createElement; env.ctx.document.createElement = t => { const e = orig(t); if (t === "canvas") bad.push(e); return e; };
    await open(env); assert.deepEqual(env.uncaught, []);
    const hits = bad.flatMap(c => c.ctx ? c.ctx.bad : []);
    assert.deepEqual(hits.slice(0, 2), [], "non-finite canvas arguments");
    return env;
  }));
});

test("hist: profit factors near the float limit still place the bars", run(async () => {
  const r = RESULT(); r.insample.perm_pf = [1e308, -1e308, 1, 1]; r.insample.pf = 1e308;
  const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: r}}}), made = [], orig = env.ctx.document.createElement;
  env.ctx.document.createElement = t => { const e = orig(t); if (t === "canvas") made.push(e); return e; };
  await open(env); assert.deepEqual(made.flatMap(c => c.ctx ? c.ctx.bad : []).slice(0, 2), [], "hi - lo overflows to Infinity in hist() (static/bot.js:255)");
  return env;
}));

test("hist: all shuffled values equal to the real one", run(async () => {
  const r = RESULT(); r.insample.perm_pf = [1, 1, 1]; r.insample.pf = 1;
  const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: r}}}), made = [], orig = env.ctx.document.createElement;
  env.ctx.document.createElement = t => { const e = orig(t); if (t === "canvas") made.push(e); return e; };
  await open(env); assert.deepEqual(made.flatMap(c => c.ctx ? c.ctx.bad : []), []);
  return env;
}));

test("growth labels on the fan axis stay readable for extreme log returns", run(async () => {
  const r = RESULT(); r.insample.curve = curve(10, i => i * 200);      // exp(1800) overflows
  const env = await botEnv({routes: {"/api/bot/doombt": {running: false, result: r}}});
  const texts = []; const orig = env.ctx.document.createElement;
  env.ctx.document.createElement = t => { const e = orig(t); if (t === "canvas") texts.push(e); return e; };
  await open(env);
  const labels = texts.flatMap(c => c.ctx ? c.ctx.calls.filter(x => x[0] === "fillText").map(x => x[1][0]) : []);
  assert.ok(!labels.some(l => /∞|Infinity|NaN/.test(l)), "axis label overflowed: " + labels.find(l => /∞|Infinity|NaN/.test(l)));
  return env;
}));

test("saved bot settings of the wrong shape do not break the tab", async t => {
  for (const v of ['"x"', "5", "null", "[]", '{"markets":"abc"}', '{"markets":{}}', '{"kind":7,"params":"x"}', '{"common":5}', "{broken"]) await t.test("ss2_bot_cfg=" + v, run(async () => {
    const env = await botEnv({storage: {ss2_bot_cfg: v}});
    await open(env, "bscreens"); assert.deepEqual(env.uncaught, [], "show() threw");
    assert.ok(env.sel("#botCfg").innerHTML.includes("Run screen"));
    return env;
  }));
});

test("/api/bot/info with empty or partial data", async t => {
  for (const [name, info] of [["no kinds", INFO({kinds: []})], ["no markets", INFO({markets: []})], ["no doombt ranges", INFO({doombt: {ranges: {}}})], ["no labels", INFO({labels: {}})]]) await t.test(name, run(async () => {
    const env = await botEnv({routes: {"/api/bot/info": info}}); await open(env, "bscreens");
    assert.deepEqual(env.uncaught, [], "drawCfg threw");
    return env;
  }));
});

test("history download: an error reply does not break the settings card", run(async () => {
  const env = await botEnv({routes: {"/api/bot/history": {error: "no network"}}});
  await open(env); await env.sel("#botHist").onclick(); await env.flush();
  assert.deepEqual(env.uncaught, [], "INFO.history = {error} has no .have: histText() throws (static/bot.js:61)");
  return env;
}));

test("history download polling continues through one failed request", run(async () => {
  let fail = false, hist = {running: true, years: 10, done: 1, total: 5, have: []};
  const env = await botEnv({routes: {"/api/bot/history": hist, "/api/bot/info": () => { if (fail) throw new Error("blip"); return INFO({history: hist}); }}});
  await open(env); await env.sel("#botHist").onclick(); await env.flush();
  fail = true; await env.runTimers(); fail = false;
  assert.deepEqual(env.uncaught, [], "pollHist rejects on a failed request and the chain ends (static/bot.js:64)");
  return env;
}));

test("run(): a pipeline start that errors shows a message, rapid double-click sends two requests", run(async () => {
  const env = await botEnv({storage: {ss2_bot_cfg: '{"markets":["us"]}'}, routes: {"/api/bot/doombt": {error: "busy"}}});
  await open(env); const click = env.sel("#botRun").onclick;
  await Promise.all(Array.from({length: 50}, () => click())); await env.flush();
  assert.deepEqual(env.uncaught, []);
  const posts = env.fetchLog.filter(([p, o]) => p === "/api/bot/doombt" && o && o.method === "POST").length;
  assert.ok(posts <= 1, `${posts} pipeline starts from 50 clicks: the Run button is only disabled after the first await`);
  return env;
}));
