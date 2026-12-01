const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const M=require('./model.js');
for(const s of [50,100,25000])for(const k of [s*.8,s,s*1.2]){
 const c=M.option(s,k,.25,.22,'CE'),p=M.option(s,k,.25,.22,'PE');
 assert.ok(Math.abs(c.price-p.price-(s-k*Math.exp(-.06*.25)))<.001);
 assert.ok(c.delta>=0&&c.delta<=1&&p.delta<=0&&p.delta>=-1);
 assert.ok(c.gamma>=0&&c.vega>=0&&p.gamma>=0&&p.vega>=0);
}
assert.equal(M.option(100,110,0,.2,'PE').price,10);
assert.equal(M.option(-1,100,1,.2,'CE'),null);
const legs=[{type:'CE',strike:100,premium:10,lot:25,qty:1,side:1},{type:'CE',strike:110,premium:4,lot:25,qty:1,side:-1}];
assert.equal(M.strategy(legs).loss,150);assert.equal(M.strategy(legs).profit,100);assert.equal(M.strategy(legs).breaks[0],106);
assert.equal(M.strategy([{...legs[0],side:-1}]).loss,Infinity);
assert.equal(M.strategy([{...legs[0],type:'PE',side:-1}]).loss,2250);
assert.equal(M.strategy([{...legs[0],qty:-1}]),null);
for(const period of [5,15,60,1440]){
 const bars=M.candles('NIFTY',25000,period);assert.equal(bars.length,150);assert.ok(Math.abs(bars.at(-1).close-25000)<1e-8);
 for(let i=0;i<bars.length;i++){const b=bars[i];assert.ok(b.high>=Math.max(b.open,b.close)&&b.low<=Math.min(b.open,b.close));if(i)assert.ok(b.time>bars[i-1].time);}
 const indicators=M.indicators(bars);assert.ok(indicators.every(i=>Number.isFinite(i.ema)&&Number.isFinite(i.vwap)));
}
const catalog=JSON.parse(fs.readFileSync(path.join(__dirname,'catalog.json'),'utf8'));
assert.equal(catalog.cash.length,23245);assert.equal(catalog.derivatives.filter(c=>c[6]==='CE'||c[6]==='PE').length,39530);
assert.ok(catalog.derivatives.every(c=>c[5]>0&&/^\d{4}-\d{2}-\d{2}$/.test(c[3])));
new vm.Script(fs.readFileSync(path.join(__dirname,'app.js'),'utf8'));
console.log('PASS: option parity and Greeks, expiry payoff bounds and breakeven, invalid inputs, candle/indicator integrity, complete snapshot counts, and app syntax.');
