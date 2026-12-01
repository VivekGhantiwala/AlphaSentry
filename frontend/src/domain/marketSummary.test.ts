import { describe, expect, it } from 'vitest';
import { summarizeBars } from './marketSummary';
const bars = [
  { time: 1, open: 100, high: 110, low: 90, close: 100, volume: 100 },
  { time: 2, open: 100, high: 125, low: 98, close: 120, volume: 250 },
];
describe('chart-derived measurements', () => {
  it('returns no quote or invented change for missing or single-bar data', () => {
    expect(summarizeBars([])).toBeNull();
    expect(summarizeBars(bars.slice(0, 1))?.changePercent).toBeNull();
    expect(summarizeBars(bars.slice(0, 1))?.relativeVolume).toBeNull();
  });
  it('uses the exact visible bars and prior-only volume baseline', () => {
    expect(summarizeBars(bars)).toMatchObject({ last: bars[1], change: 20,
      changePercent: 20, high: 125, low: 90, relativeVolume: 2.5 });
    expect(summarizeBars(bars.slice(0, 1))?.last.close).toBe(100);
  });
  it('does not divide by a zero volume baseline or flat range', () => {
    const flat = bars.map(bar => ({ ...bar, open: 1, close: 1, low: 1, high: 1, volume: 0 }));
    expect(summarizeBars(flat)?.relativeVolume).toBeNull();
    expect(summarizeBars(flat)?.rangePosition).toBe(50);
  });
});
