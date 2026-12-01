import { describe, expect, it } from 'vitest';

import {
  createWorkspaceState,
  isInstrumentId,
  timeframeAvailability,
  workspaceReducer,
} from './workspace';

const NSE_ALPHA = 'NSE:ALPHA' as const;
const NSE_BETA = 'NSE:BETA' as const;
const NFO_ALPHA_CALL = 'NFO:ALPHA26DEC100CE' as const;

describe('workspaceReducer', () => {
  it('accepts only exchange-qualified instrument identity', () => {
    expect(isInstrumentId(NSE_ALPHA)).toBe(true);
    expect(isInstrumentId('NSE:NIFTY 50')).toBe(true);
    expect(isInstrumentId('NSE: NIFTY')).toBe(false);
    expect(isInstrumentId('NSE:NIFTY' + String.fromCharCode(10))).toBe(false);
    expect(isInstrumentId('NFO:ALPHA26DEC100CE')).toBe(true);
    expect(isInstrumentId('ALPHA')).toBe(false);
    expect(isInstrumentId('NYSE:ALPHA')).toBe(false);
  });

  it('starts the dedicated demo in synthetic mode', () => {
    expect(createWorkspaceState(NSE_ALPHA, '2026-09-30', 'synthetic').dataMode).toBe('synthetic');
  });

  it('disables intraday timeframes for historical daily data', () => {
    expect(timeframeAvailability('historical')).toEqual({
      '5m': false,
      '15m': false,
      '1h': false,
      '1D': true,
    });
    expect(timeframeAvailability('synthetic')['5m']).toBe(true);
  });

  it('keeps analysis and option valuation dates separate and resets stale chart range', () => {
    const initial = workspaceReducer(
      createWorkspaceState(NSE_ALPHA, '2026-10-30'),
      { type: 'setVisibleRange', range: { from: 100, to: 200 } },
    );
    const analysisChanged = workspaceReducer(initial, {
      type: 'setAnalysisAsOf',
      asOf: '2026-10-29',
    });
    const valuationChanged = workspaceReducer(analysisChanged, {
      type: 'setValuationAsOf',
      asOf: '2026-11-02',
    });

    expect(valuationChanged.analysisAsOf).toBe('2026-10-29');
    expect(valuationChanged.valuationAsOf).toBe('2026-11-02');
    expect(valuationChanged.visibleRange).toBeUndefined();
  });

  it('restores visible range, drawings, and indicators per instrument and timeframe', () => {
    let state = createWorkspaceState(NSE_ALPHA, '2026-10-30');
    state = workspaceReducer(state, {
      type: 'setVisibleRange',
      range: { from: 100, to: 200 },
    });
    state = workspaceReducer(state, {
      type: 'addDrawing',
      drawing: { kind: 'level', price: 123.45 },
    });
    state = workspaceReducer(state, { type: 'toggleIndicator', indicator: 'ema20' });
    state = workspaceReducer(state, { type: 'selectInstrument', instrument: NSE_BETA });
    state = workspaceReducer(state, { type: 'setTimeframe', timeframe: '1h' });
    state = workspaceReducer(state, { type: 'setTimeframe', timeframe: '1D' });
    state = workspaceReducer(state, { type: 'selectInstrument', instrument: NSE_ALPHA });

    expect(state.visibleRange).toEqual({ from: 100, to: 200 });
    expect(state.drawings).toEqual([{ id: 1, kind: 'level', price: 123.45 }]);
    expect(state.indicators.ema20).toBe(true);
  });

  it('edits, removes and clears only the active session drawings without changing trends', () => {
    let state = createWorkspaceState(NSE_ALPHA, '2026-10-30');
    state = workspaceReducer(state, { type: 'addDrawing', drawing: { kind: 'level', price: 100 } });
    state = workspaceReducer(state, { type: 'addDrawing', drawing: { kind: 'trend', points: [{ time: 1, price: 90 }, { time: 2, price: 110 }] } });
    state = workspaceReducer(state, { type: 'updateDrawing', index: 0, drawing: { kind: 'level', price: 105 } });
    expect(state.drawings[0]).toEqual({ id: 1, kind: 'level', price: 105 });
    state = workspaceReducer(state, { type: 'selectInstrument', instrument: NSE_BETA });
    state = workspaceReducer(state, { type: 'addDrawing', drawing: { kind: 'level', price: 200 } });
    state = workspaceReducer(state, { type: 'clearDrawings' });
    expect(state.drawings).toEqual([]);
    state = workspaceReducer(state, { type: 'selectInstrument', instrument: NSE_ALPHA });
    expect(state.drawings).toHaveLength(2);
    state = workspaceReducer(state, { type: 'removeDrawing', index: 0 });
    expect(state.drawings).toEqual([{ id: 2, kind: 'trend', points: [{ time: 1, price: 90 }, { time: 2, price: 110 }] }]);
    expect(workspaceReducer(state, { type: 'removeDrawing', index: -1 })).toBe(state);
    expect(workspaceReducer(state, { type: 'updateDrawing', index: 3, drawing: { kind: 'level', price: 2 } })).toBe(state);
  });

  it.each([0, -1, NaN, Infinity])('rejects invalid level price %s at the reducer boundary', price => {
    const state = createWorkspaceState(NSE_ALPHA, '2026-10-30');
    expect(workspaceReducer(state, { type: 'addDrawing', drawing: { kind: 'level', price } })).toBe(state);
    const added = workspaceReducer(state, { type: 'addDrawing', drawing: { kind: 'level', price: 100 } });
    expect(workspaceReducer(added, { type: 'updateDrawing', index: 0, drawing: { kind: 'level', price } })).toBe(added);
  });

  it('assigns stable drawing identities once and preserves them through edits and session restoration', () => {
    let state = createWorkspaceState(NSE_ALPHA, '2026-10-30');
    state = workspaceReducer(state, { type: 'addDrawing', drawing: { kind: 'level', price: 100 } });
    expect(state.drawings[0].id).toBe(1);
    const replacement = { kind: 'level' as const, price: 200, id: 999 };
    state = workspaceReducer(state, { type: 'updateDrawing', index: 0, drawing: replacement });
    expect(state.drawings[0]).toEqual({ id: 1, kind: 'level', price: 200 });
    state = workspaceReducer(state, { type: 'selectInstrument', instrument: NSE_BETA });
    state = workspaceReducer(state, { type: 'addDrawing', drawing: { kind: 'level', price: 200 } });
    expect(state.drawings[0].id).toBe(2);
    state = workspaceReducer(state, { type: 'selectInstrument', instrument: NSE_ALPHA });
    expect(state.drawings[0]).toEqual({ id: 1, kind: 'level', price: 200 });
    state = workspaceReducer(state, { type: 'clearDrawings' });
    state = workspaceReducer(state, { type: 'addDrawing', drawing: { kind: 'level', price: 200 } });
    expect(state.drawings[0].id).toBe(3);
  });

  it('ignores duplicate viewport notifications', () => {
    const initial = createWorkspaceState(NSE_ALPHA, '2026-10-30');
    const ranged = workspaceReducer(initial, {
      type: 'setVisibleRange',
      range: { from: 100, to: 200 },
    });
    expect(workspaceReducer(ranged, {
      type: 'setVisibleRange',
      range: { from: 100, to: 200 },
    })).toBe(ranged);
  });

  it('routes derivative research to its underlying only through an explicit action', () => {
    let state = createWorkspaceState(NFO_ALPHA_CALL, '2026-10-30');

    expect(state.selectedInstrument).toBe(NFO_ALPHA_CALL);
    expect(state.chartInstrument).toBe(NFO_ALPHA_CALL);
    expect(state.researchTarget).toBe(NFO_ALPHA_CALL);
    expect(state.researchContext).toBe('instrument');

    state = workspaceReducer(state, {
      type: 'openUnderlying',
      underlying: NSE_ALPHA,
    });

    expect(state.selectedInstrument).toBe(NFO_ALPHA_CALL);
    expect(state.chartInstrument).toBe(NSE_ALPHA);
    expect(state.researchTarget).toBe(NSE_ALPHA);
    expect(state.researchContext).toBe('underlying');
  });

  it('links a selected strike to the explicit underlying chart session', () => {
    let state = createWorkspaceState(NFO_ALPHA_CALL, '2026-10-30');
    state = workspaceReducer(state, {
      type: 'routeStrikeToUnderlying',
      underlying: NSE_ALPHA,
      strike: 100,
    });

    expect(state.selectedInstrument).toBe(NFO_ALPHA_CALL);
    expect(state.chartInstrument).toBe(NSE_ALPHA);
    expect(state.selectedStrike).toBe(100);
  });
});
