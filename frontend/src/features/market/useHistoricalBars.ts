import { useEffect, useState } from 'react';
import { fetchHistoricalBars, type HistoricalBarsResponse } from '../../api/client';
import type { InstrumentId } from '../../domain/market';

type State = { key: string; status: 'ready' | 'error'; response?: HistoricalBarsResponse };

export function useHistoricalBars(symbol: InstrumentId, asOf: string, enabled: boolean, revision: number) {
  const key = `${symbol}|${asOf}|${enabled}|${revision}`;
  const [state, setState] = useState<State>();
  useEffect(() => {
    if (!enabled || !asOf) return;
    const controller = new AbortController();
    fetchHistoricalBars(symbol, asOf, controller.signal)
      .then(response => {
        if (!controller.signal.aborted) setState({ key, status: 'ready', response });
      })
      .catch(() => {
        if (!controller.signal.aborted) setState({ key, status: 'error' });
      });
    return () => controller.abort();
  }, [key, symbol, asOf, enabled]);
  return state?.key === key ? state : { status: 'loading' as const, response: undefined };
}
