import type { Instrument, InstrumentId } from '../domain/market';

export const INITIAL_INSTRUMENT: Instrument = {
  id: 'NSE:INFY',
  exchange: 'NSE',
  symbol: 'INFY',
  name: 'Infosys Limited',
  kind: 'cash',
};
export const DEMO_INSTRUMENT: Instrument = {
  id: 'NSE:ALPHA',
  exchange: 'NSE',
  symbol: 'ALPHA',
  name: 'Alpha Demo Industries',
  kind: 'cash',
};

export function underlyingId(instrument: Instrument): InstrumentId | undefined {
  if (!instrument.underlying) return undefined;
  const exchange = instrument.exchange === 'BFO' ? 'BSE' : 'NSE';
  return `${exchange}:${instrument.underlying}`;
}
