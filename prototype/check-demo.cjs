const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, 'evidence-dossier.html'), 'utf8');
const model = html.match(/<script id="demo-model">([\s\S]*?)<\/script>/)[1];
const scope = vm.createContext({});
vm.runInContext(model + '\nthis.model = { CASES, barsFor, sizePlan, analogsFor };', scope);
const { CASES, barsFor, sizePlan, analogsFor } = scope.model;
for (const c of CASES) {
  const bars = barsFor(c);
  assert.equal(bars.length, 19);
  assert.equal(bars[0].time, '09:15');
  assert.equal(bars.at(-1).time, '10:45');
  assert.equal(bars.at(-1).close, c.price);
  let weighted = 0, volume = 0;
  for (const b of bars) {
    assert.ok(b.low <= Math.min(b.open, b.close));
    assert.ok(b.high >= Math.max(b.open, b.close));
    weighted += (b.high + b.low + b.close) / 3 * b.volume;
    volume += b.volume;
    assert.ok(Math.abs(b.vwap - weighted / volume) < 1e-9);
  }
  assert.equal(c.counts.reduce((a, b) => a + b), 24);
  assert.equal(analogsFor(c).length, 24);
  for (const budget of [1, 20, 999, 1000, 1000000]) {
    const result = sizePlan(c, budget);
    if (c.state === 'avoid') assert.equal(result, null);
    else { assert.ok(result.loss <= budget); assert.ok(Number.isInteger(result.shares)); }
  }
  for (const budget of [NaN, Infinity, -1, 0, 2.5, 1000001]) assert.equal(sizePlan(c, budget), null);
}
assert.equal(sizePlan(CASES[0], 1000).shares, 50);
assert.equal(sizePlan(CASES[0], 1000).capital, 88000);
for (const [, source] of html.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g)) new vm.Script(source);
console.log('PASS: four synthetic cases, OHLC/VWAP consistency, replay counts, sizing boundaries, and script syntax.');
