import { act, renderHook } from '@testing-library/react';
import { expect, it } from 'vitest';
import type { Bar } from '../../domain/market';
import { useChartReplay } from './ChartReplay';

it('cancels playback across sessions instead of resurrecting it during historical loading', () => {
  const bars: Bar[] = Array.from({ length: 180 }, (_, i) => ({ time: i + 1, open: 100, high: 110, low: 90, close: 100, volume: 1 }));
  const { result, rerender } = renderHook(({ bars, key }) => useChartReplay(bars, key), { initialProps: { bars, key: 'INFY' } });
  act(() => result.current.start());
  act(() => result.current.toggle());
  expect(result.current.playing).toBe(true);
  rerender({ bars: [], key: 'TCS' });
  rerender({ bars: [], key: 'INFY' });
  expect(result.current.active).toBe(false);
  rerender({ bars, key: 'INFY' });
  expect(result.current.bars).toHaveLength(180);
  expect(result.current.playing).toBe(false);
});
