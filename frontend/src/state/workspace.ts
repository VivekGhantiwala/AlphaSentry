import type {
  DataMode,
  Drawing,
  StoredDrawing,
  IndicatorState,
  InstrumentId,
  Theme,
  Timeframe,
  TimeRange,
} from '../domain/market';

export interface ChartSessionState {
  instrument: InstrumentId;
  timeframe: Timeframe;
  visibleRange?: TimeRange;
  indicators: IndicatorState;
  drawings: StoredDrawing[];
  selectedStrike?: number;
}

export interface WorkspaceState {
  selectedInstrument: InstrumentId;
  chartInstrument: InstrumentId;
  researchTarget: InstrumentId;
  researchContext: 'instrument' | 'underlying';
  analysisAsOf: string;
  valuationAsOf: string;
  dataMode: DataMode;
  timeframe: Timeframe;
  visibleRange?: TimeRange;
  indicators: IndicatorState;
  drawings: StoredDrawing[];
  selectedStrike?: number;
  theme: Theme;
  nextDrawingId: number;
  sessions: Record<string, ChartSessionState>;
}

export type WorkspaceAction =
  | { type: 'selectInstrument'; instrument: InstrumentId }
  | { type: 'openUnderlying'; underlying: InstrumentId }
  | { type: 'routeStrikeToUnderlying'; underlying: InstrumentId; strike: number }
  | { type: 'setAnalysisAsOf'; asOf: string }
  | { type: 'setValuationAsOf'; asOf: string }
  | { type: 'setDataMode'; dataMode: DataMode }
  | { type: 'setTimeframe'; timeframe: Timeframe }
  | { type: 'setVisibleRange'; range: TimeRange }
  | { type: 'toggleIndicator'; indicator: keyof IndicatorState }
  | { type: 'addDrawing'; drawing: Drawing }
  | { type: 'updateDrawing'; index: number; drawing: Drawing }
  | { type: 'removeDrawing'; index: number }
  | { type: 'clearDrawings' }
  | { type: 'setSelectedStrike'; strike?: number }
  | { type: 'setTheme'; theme: Theme };

const defaultSession = (
  instrument: InstrumentId,
  timeframe: Timeframe,
): ChartSessionState => ({
  instrument,
  timeframe,
  indicators: { ema20: false, vwap: false },
  drawings: [],
});

const sessionKey = (instrument: InstrumentId, timeframe: Timeframe) =>
  `${instrument}|${timeframe}`;

const activeSession = (state: WorkspaceState): ChartSessionState => ({
  instrument: state.chartInstrument,
  timeframe: state.timeframe,
  visibleRange: state.visibleRange,
  indicators: state.indicators,
  drawings: state.drawings,
  selectedStrike: state.selectedStrike,
});

const saveActive = (state: WorkspaceState) => ({
  ...state.sessions,
  [sessionKey(state.chartInstrument, state.timeframe)]: activeSession(state),
});

const restoreSession = (
  state: WorkspaceState,
  instrument: InstrumentId,
  timeframe: Timeframe,
  sessions: Record<string, ChartSessionState>,
): WorkspaceState => {
  const session = sessions[sessionKey(instrument, timeframe)] ??
    defaultSession(instrument, timeframe);
  return {
    ...state,
    chartInstrument: instrument,
    timeframe,
    visibleRange: session.visibleRange,
    indicators: session.indicators,
    drawings: session.drawings,
    selectedStrike: session.selectedStrike,
    sessions,
  };
};

export const timeframeAvailability = (
  dataMode: DataMode,
): Record<Timeframe, boolean> => ({
  '5m': dataMode !== 'historical',
  '15m': dataMode !== 'historical',
  '1h': dataMode !== 'historical',
  '1D': true,
});

export const isInstrumentId = (value: string): value is InstrumentId =>
  value === value.trim() && /^(NSE|BSE|NFO|BFO):[^:\s]+(?: +[^:\s]+)*$/.test(value);

export function createWorkspaceState(
  instrument: InstrumentId,
  asOf: string,
  dataMode: DataMode = 'historical',
): WorkspaceState {
  const session = defaultSession(instrument, '1D');
  return {
    selectedInstrument: instrument,
    chartInstrument: instrument,
    researchTarget: instrument,
    researchContext: 'instrument',
    analysisAsOf: asOf,
    valuationAsOf: asOf,
    dataMode,
    timeframe: '1D',
    indicators: session.indicators,
    drawings: session.drawings,
    theme: 'dark',
    nextDrawingId: 1,
    sessions: {},
  };
}

export function workspaceReducer(
  state: WorkspaceState,
  action: WorkspaceAction,
): WorkspaceState {
  switch (action.type) {
    case 'selectInstrument': {
      const sessions = saveActive(state);
      return restoreSession(
        {
          ...state,
          selectedInstrument: action.instrument,
          researchTarget: action.instrument,
          researchContext: 'instrument',
        },
        action.instrument,
        state.timeframe,
        sessions,
      );
    }
    case 'openUnderlying': {
      const sessions = saveActive(state);
      return restoreSession(
        {
          ...state,
          researchTarget: action.underlying,
          researchContext: 'underlying',
        },
        action.underlying,
        state.timeframe,
        sessions,
      );
    }
    case 'routeStrikeToUnderlying': {
      const routed = workspaceReducer(state, {
        type: 'openUnderlying',
        underlying: action.underlying,
      });
      return { ...routed, selectedStrike: action.strike };
    }
    case 'setAnalysisAsOf':
      return {
        ...state,
        analysisAsOf: action.asOf,
        visibleRange: undefined,
        sessions: Object.fromEntries(
          Object.entries(state.sessions).map(([key, session]) => [
            key,
            { ...session, visibleRange: undefined },
          ]),
        ),
      };
    case 'setValuationAsOf':
      return { ...state, valuationAsOf: action.asOf };
    case 'setDataMode':
      return { ...state, dataMode: action.dataMode };
    case 'setTimeframe': {
      const sessions = saveActive(state);
      return restoreSession(
        state,
        state.chartInstrument,
        action.timeframe,
        sessions,
      );
    }
    case 'setVisibleRange':
      if (
        state.visibleRange?.from === action.range.from &&
        state.visibleRange.to === action.range.to
      ) {
        return state;
      }
      return { ...state, visibleRange: action.range };
    case 'toggleIndicator':
      return {
        ...state,
        indicators: {
          ...state.indicators,
          [action.indicator]: !state.indicators[action.indicator],
        },
      };
    case 'addDrawing':
      if (action.drawing.kind === 'level' && (!Number.isFinite(action.drawing.price) || action.drawing.price <= 0)) return state;
      return { ...state, nextDrawingId: state.nextDrawingId + 1, drawings: [...state.drawings, { ...action.drawing, id: state.nextDrawingId }] };
    case 'updateDrawing':
      if (!Number.isInteger(action.index) || action.index < 0 || action.index >= state.drawings.length) return state;
      if (action.drawing.kind === 'level' && (!Number.isFinite(action.drawing.price) || action.drawing.price <= 0)) return state;
      return { ...state, drawings: state.drawings.map((drawing, index) => index === action.index ? { ...action.drawing, id: drawing.id } : drawing) };
    case 'removeDrawing':
      if (!Number.isInteger(action.index) || action.index < 0 || action.index >= state.drawings.length) return state;
      return { ...state, drawings: state.drawings.filter((_, index) => index !== action.index) };
    case 'clearDrawings':
      return { ...state, drawings: [] };
    case 'setSelectedStrike':
      return { ...state, selectedStrike: action.strike };
    case 'setTheme':
      return { ...state, theme: action.theme };
  }
}
