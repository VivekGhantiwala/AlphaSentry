import { describe, expect, it } from 'vitest';

import { syntheticBars } from './synthetic';

describe('syntheticBars', () => {
  it('returns no bars for empty or invalid cutoff dates', () => {
    expect(syntheticBars('NSE:ALPHA', '15m', 3, '')).toEqual([]);
    expect(syntheticBars('NSE:ALPHA', '15m', 3, '2026-02-30')).toEqual([]);
  });
  it('is deterministic, instrument-specific, and internally valid', () => {
    const first = syntheticBars('NSE:ALPHA', '1D', 40);
    const repeated = syntheticBars('NSE:ALPHA', '1D', 40);
    const other = syntheticBars('NSE:BETA', '1D', 40);

    expect(repeated).toEqual(first);
    expect(other).not.toEqual(first);
    expect(first).toHaveLength(40);
    for (const bar of first) {
      expect(bar.low).toBeLessThanOrEqual(Math.min(bar.open, bar.close));
      expect(bar.high).toBeGreaterThanOrEqual(Math.max(bar.open, bar.close));
      expect(bar.volume).toBeGreaterThan(0);
    }
  });

  it('anchors the final bar to the requested analysis date', () => {
    const daily = syntheticBars('NSE:ALPHA', '1D', 3, '2026-09-30');
    const intraday = syntheticBars('NSE:ALPHA', '15m', 3, '2026-09-30');

    expect(new Date(daily.at(-1)!.time * 1_000).toISOString()).toBe(
      '2026-09-30T10:00:00.000Z',
    );
    expect(new Date(intraday.at(-1)!.time * 1_000).toISOString()).toBe(
      '2026-09-30T10:00:00.000Z',
    );
  });
});
