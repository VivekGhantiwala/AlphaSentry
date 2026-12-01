import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useHistoricalBars } from './useHistoricalBars';
afterEach(() => vi.unstubAllGlobals());
it('hides stale data across instrument changes, even if old request resolves late', async () => {
  const pending: ((response: Response) => void)[] = [];
  vi.stubGlobal('fetch', () => new Promise(resolve => pending.push(resolve)));
  const { result, rerender } = renderHook(({ symbol }) => useHistoricalBars(symbol, '2026-10-30', true, 0),
    { initialProps: { symbol: 'NSE:ALPHA' as 'NSE:ALPHA' | 'NSE:BETA' } });
  rerender({ symbol: 'NSE:BETA' });
  await act(async () => pending[1](new Response(JSON.stringify({ status: 'available', symbol: 'NSE:BETA', bars: [{ time: 2, close: 20 }] }))));
  await waitFor(() => expect(result.current.response?.symbol).toBe('NSE:BETA'));
  await act(async () => pending[0](new Response(JSON.stringify({ status: 'available', symbol: 'NSE:ALPHA', bars: [{ time: 1, close: 10 }] }))));
  expect(result.current.response?.symbol).toBe('NSE:BETA');
});
it('reports connection errors without a fixture fallback', async () => {
  vi.stubGlobal('fetch', () => Promise.reject(new Error('offline')));
  const { result } = renderHook(() => useHistoricalBars('NSE:INFY', '2026-10-30', true, 0));
  await waitFor(() => expect(result.current.status).toBe('error'));
  expect(result.current.response).toBeUndefined();
});
