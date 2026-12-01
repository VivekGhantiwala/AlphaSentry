/* Deterministic demonstrations, never market observations or execution prices. */
(function (root) {
  'use strict';
  const hash = text => [...text].reduce((n, c) => (Math.imul(n, 31) + c.charCodeAt(0)) >>> 0, 7);
  function random(seed) { return () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; }; }
  function normal(x) {
    const t = 1 / (1 + 0.2316419 * Math.abs(x));
    const d = 0.3989422804014327 * Math.exp(-x * x / 2);
    const p = 1 - d * t * (0.319381530 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
    return x >= 0 ? p : 1 - p;
  }
  function option(spot, strike, years, volatility, type, rate = 0.06) {
    if (![spot, strike, years, volatility, rate].every(Number.isFinite) || spot <= 0 || strike <= 0 || volatility <= 0 || years < 0 || !['CE', 'PE'].includes(type)) return null;
    if (years === 0) return { price: Math.max(0, type === 'CE' ? spot - strike : strike - spot), delta: type === 'CE' ? (spot > strike ? 1 : 0) : (spot < strike ? -1 : 0), gamma: 0, theta: 0, vega: 0 };
    const sqrt = Math.sqrt(years), d1 = (Math.log(spot / strike) + (rate + volatility * volatility / 2) * years) / (volatility * sqrt), d2 = d1 - volatility * sqrt;
    const discount = Math.exp(-rate * years), density = Math.exp(-d1 * d1 / 2) / Math.sqrt(2 * Math.PI), call = type === 'CE';
    const price = call ? spot * normal(d1) - strike * discount * normal(d2) : strike * discount * normal(-d2) - spot * normal(-d1);
    const theta = -spot * density * volatility / (2 * sqrt) + (call ? -rate * strike * discount * normal(d2) : rate * strike * discount * normal(-d2));
    return { price: Math.max(0, price), delta: call ? normal(d1) : normal(d1) - 1, gamma: density / (spot * volatility * sqrt), theta: theta / 365, vega: spot * density * sqrt / 100 };
  }
  function payoff(legs, spot) {
    return legs.reduce((sum, l) => sum + l.side * l.lot * l.qty * (Math.max(0, l.type === 'CE' ? spot - l.strike : l.strike - spot) - l.premium), 0);
  }
  function strategy(legs) {
    if (!legs.length) return { loss: 0, profit: 0, debit: 0, breaks: [] };
    if (legs.some(l => ![l.side, l.lot, l.qty, l.strike, l.premium].every(Number.isFinite) || ![-1, 1].includes(l.side) || !Number.isInteger(l.qty) || l.qty < 1 || !Number.isInteger(l.lot) || l.lot < 1 || l.strike <= 0 || l.premium < 0 || !['CE', 'PE'].includes(l.type))) return null;
    const points = [...new Set([0, ...legs.map(l => l.strike)])].sort((a, b) => a - b);
    const values = points.map(s => payoff(legs, s));
    const tail = legs.filter(l => l.type === 'CE').reduce((sum, l) => sum + l.side * l.lot * l.qty, 0);
    const breaks = [];
    for (let i = 0; i < points.length - 1; i++) {
      if (Math.abs(values[i]) < 1e-8) breaks.push(points[i]);
      if (values[i] * values[i + 1] < 0) breaks.push(points[i] - values[i] * (points[i + 1] - points[i]) / (values[i + 1] - values[i]));
    }
    const last = points.at(-1), end = values.at(-1);
    if (Math.abs(end) < 1e-8) breaks.push(last);
    else if (tail && last - end / tail > last) breaks.push(last - end / tail);
    return { loss: tail < 0 ? Infinity : Math.max(0, -Math.min(...values)), profit: tail > 0 ? Infinity : Math.max(0, ...values), debit: legs.reduce((s, l) => s + l.side * l.lot * l.qty * l.premium, 0), breaks: [...new Set(breaks)] };
  }
  function candles(symbol, spot, minutes = 5, count = 150, anchor = '2026-10-30') {
    const rand = random(hash(symbol)), values = []; let close = spot;
    for (let i = 0; i < count; i++) { close *= 1 + (rand() - 0.515) * 0.0027; values.push(close); }
    const factor = spot / values.at(-1); const dates = [];
    let day = new Date(anchor + 'T00:00:00Z');
    while (dates.length < count) {
      if (![0, 6].includes(day.getUTCDay())) {
        const start = day.getTime() / 1000 + 3 * 3600 + 45 * 60;
        const perDay = minutes === 1440 ? 1 : Math.floor(375 / minutes);
        for (let i = perDay - 1; i >= 0 && dates.length < count; i--) dates.push(start + (minutes === 1440 ? 0 : i * minutes * 60));
      }
      day.setUTCDate(day.getUTCDate() - 1);
    }
    dates.reverse();
    return values.map((v, i) => {
      const c = v * factor, open = i ? values[i - 1] * factor : c * 0.999;
      return { time: dates[i], open, high: Math.max(open, c) * (1 + rand() * 0.0009), low: Math.min(open, c) * (1 - rand() * 0.0009), close: c, volume: Math.round(35000 + rand() * 270000) };
    });
  }
  function indicators(bars) {
    let ema = bars[0]?.close || 0, weighted = 0, volume = 0, session = '';
    return bars.map(b => {
      const next = new Date((b.time + 19800) * 1000).toISOString().slice(0, 10);
      if (next !== session) { weighted = 0; volume = 0; session = next; }
      ema += (b.close - ema) * 2 / 21;
      weighted += (b.high + b.low + b.close) / 3 * b.volume; volume += b.volume;
      return { time: b.time, ema, vwap: weighted / volume };
    });
  }
  const api = { hash, random, normal, option, payoff, strategy, candles, indicators };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MarketModel = api;
})(globalThis);
