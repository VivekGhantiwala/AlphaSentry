import type { Bar } from './market';

export function summarizeBars(bars: Bar[]) {
  const last = bars.at(-1);
  if (!last) return null;
  const previous = bars.at(-2);
  const change = previous ? last.close - previous.close : null;
  const high = Math.max(...bars.map(bar => bar.high));
  const low = Math.min(...bars.map(bar => bar.low));
  const prior = bars.slice(-21, -1);
  const averageVolume = prior.length ? prior.reduce((sum, bar) => sum + bar.volume, 0) / prior.length : 0;
  return {
    last, change,
    changePercent: change !== null && previous && previous.close > 0 ? change / previous.close * 100 : null,
    high, low,
    rangePosition: high === low ? 50 : (last.close - low) / (high - low) * 100,
    relativeVolume: averageVolume > 0 ? last.volume / averageVolume : null,
  };
}

export const formatPrice = (value: number | undefined | null) => value == null ? '—'
  : value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
