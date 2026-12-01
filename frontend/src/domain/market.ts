export type Exchange = 'NSE' | 'BSE' | 'NFO' | 'BFO';
export type InstrumentId = `${Exchange}:${string}`;
export type Timeframe = '5m' | '15m' | '1h' | '1D';
export type DataMode = 'synthetic' | 'historical' | 'live';
export type Theme = 'dark' | 'light';

export interface Bar {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface TimeRange {
  from: number;
  to: number;
}

export interface IndicatorState {
  ema20: boolean;
  vwap: boolean;
}

export type Drawing =
  | { kind: 'level'; price: number }
  | {
      kind: 'trend';
      points: [
        { time: number; price: number },
        { time: number; price: number },
      ];
    };

export type StoredDrawing = Drawing & { readonly id: number };

export interface Instrument {
  id: InstrumentId;
  exchange: Exchange;
  symbol: string;
  name: string;
  kind: 'cash' | 'index' | 'option' | 'future';
  underlying?: string | null;
  expiry?: string | null;
  strike?: number | null;
  lot_size?: number | null;
  option_type?: string | null;
}
