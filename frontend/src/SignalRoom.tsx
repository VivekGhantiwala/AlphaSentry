import {MinuteMonitor} from './features/charts/MinuteMonitor';
import {CashPriceChart} from './features/charts/CashPriceChart';
import {Fragment,type Dispatch} from 'react';
import type { Instrument, InstrumentId, Timeframe } from './domain/market';
import { ChartWorkspace } from './features/charts/ChartWorkspace';
import { ReplayControls, type useChartReplay } from './features/charts/ChartReplay';
import { eligibleCash } from './features/intelligence/intelligence';
import { QuoteHeader } from './features/market/QuoteHeader';
import type { useHistoricalBars } from './features/market/useHistoricalBars';
import { OptionsLab } from './features/options/OptionsLab';
import { timeframeAvailability, type WorkspaceAction, type WorkspaceState } from './state/workspace';
import { underlyingId } from './state/workspaceInstruments';

const TIMEFRAMES: Timeframe[] = ['5m', '15m', '1h', '1D'];

interface SignalRoomProps {
  masterCash?:boolean;
  minuteEligible?:boolean;
  workspace: WorkspaceState;
  dispatch: Dispatch<WorkspaceAction>;
  demo: boolean;
  selectedInstrument: Instrument;
  history: ReturnType<typeof useHistoricalBars>;
  replay: ReturnType<typeof useChartReplay>;
  totalBars: number;
  discoveryOpen: boolean;
  watched: boolean;
  toggleDiscovery: () => void;
  toggleWatch: () => void;
  refresh: () => void;
  openAnalysis: (symbol: string) => Promise<void>;
  openUnderlying: (underlying: InstrumentId) => void;
  routeStrike: (underlying: InstrumentId, strike: number) => void;
}

export function SignalRoom({masterCash, minuteEligible, workspace, dispatch, demo, selectedInstrument, history, replay, totalBars,
  discoveryOpen, watched, toggleDiscovery, toggleWatch, refresh, openAnalysis, openUnderlying, routeStrike}: SignalRoomProps) {
  const Tools=masterCash?'details':Fragment;
  const bars = replay.bars;
  const chartStatus = !workspace.analysisAsOf ? 'unavailable' : history.status === 'loading' ? 'loading' : history.response?.status === 'available' ? 'ready' : 'unavailable';
  const unavailableReason = !workspace.analysisAsOf ? 'Choose an analysis date to load chart data.' : history.status === 'error'
    ? (demo ? 'Offline demo API unavailable. Restart the host-only demo and retry.' : 'Historical API unavailable. Check the connection and refresh data.') : history.response?.unavailable_reason ?? (demo ? 'Generated demo bars are unavailable for this identity and cutoff.' : 'Historical bars are not configured.');
  const availability = demo ? { '5m': false, '15m': false, '1h': false, '1D': true } : timeframeAvailability(workspace.dataMode);
  const lastClose = bars.at(-1)?.close;
  const routedUnderlying = underlyingId(selectedInstrument);

  const toggleStrike = () => {
    dispatch({
      type: 'setSelectedStrike',
      strike: workspace.selectedStrike === undefined && lastClose !== undefined
        ? Math.round(lastClose / 10) * 10
        : undefined,
    });
  };
  return (
    <section className="signal-room" id="chart-panel">
      <div className="workspace-heading">
        <div><h2>Signal Room<span className="room-mark" aria-hidden="true"> / </span></h2><p>{demo ? 'Independently generated fixture. Real analytical code.' : 'Your next question starts with a chart.'}</p></div>
        <button id="find-instruments" className="secondary-button discovery-toggle" aria-expanded={discoveryOpen} aria-controls="discovery-panel" onClick={toggleDiscovery}>Find instruments</button>
      </div>
      <QuoteHeader instrument={selectedInstrument} workspace={workspace} bars={bars}
        watched={watched}
        onToggleWatch={toggleWatch}
        underlying={routedUnderlying} onOpenUnderlying={openUnderlying}/>

      <div className="chart-toolbar" aria-label="Chart controls">
        {!demo && eligibleCash(selectedInstrument,masterCash) && <button className="secondary-button" data-symbol={selectedInstrument.id} onClick={() => void openAnalysis(selectedInstrument.id)}>Technical analysis</button>}
        <span className="real-data-control">{demo ? 'Generated daily bars' : 'Daily history'}</span>
        <div className="control-group timeframe-group" aria-label="Timeframe">
          {TIMEFRAMES.map((timeframe) => (
            <button
              aria-pressed={workspace.timeframe === timeframe}
              disabled={!availability[timeframe]}
              key={timeframe}
              onClick={() => dispatch({ type: 'setTimeframe', timeframe })}
              type="button"
            >{timeframe}</button>
          ))}
        </div>
        <div className="control-group" aria-label="Indicators">
          <button
            aria-pressed={workspace.indicators.ema20}
            onClick={() => dispatch({ type: 'toggleIndicator', indicator: 'ema20' })}
            type="button"
          >EMA 20</button>
          <button
            aria-pressed={workspace.indicators.vwap}
            onClick={() => dispatch({ type: 'toggleIndicator', indicator: 'vwap' })}
            type="button"
          >VWAP</button>
        </div>
        <div className="toolbar-spacer" />
        <button
          aria-label={workspace.selectedStrike === undefined ? 'Show strike' : 'Clear strike'}
          className="secondary-button"
          disabled={lastClose === undefined}
          onClick={toggleStrike}
          type="button"
        >{workspace.selectedStrike === undefined ? 'Show strike' : 'Clear strike'}</button>
      </div>

      {minuteEligible && <MinuteMonitor key={`${selectedInstrument.id}|${workspace.analysisAsOf}`} symbol={selectedInstrument.id} session={workspace.analysisAsOf}/>}
      {masterCash && bars.length>0 && <CashPriceChart key={selectedInstrument.id} bars={bars} symbol={selectedInstrument.id} basis="Completed"/>}
      <Tools>{masterCash && <summary>Drawing tools and daily replay</summary>}
      <ChartWorkspace
        bars={bars}
        drawings={workspace.drawings}
        indicators={workspace.indicators}
        instrument={workspace.chartInstrument}
        sessionKey={`${workspace.chartInstrument}|${workspace.timeframe}`}
        onVisibleRangeChange={(range) => {
          if (!replay.active) dispatch({ type: 'setVisibleRange', range });
        }}
        selectedStrike={workspace.selectedStrike}
        onAddDrawing={drawing => dispatch({ type: 'addDrawing', drawing })}
        onUpdateDrawing={(index, drawing) => dispatch({ type: 'updateDrawing', index, drawing })}
        onRemoveDrawing={index => dispatch({ type: 'removeDrawing', index })}
        onClearDrawings={() => dispatch({ type: 'clearDrawings' })}
        status={chartStatus}
        theme={workspace.theme}
        unavailableReason={unavailableReason}
        visibleRange={replay.active ? undefined : workspace.visibleRange}
      />
      <ReplayControls replay={replay} total={totalBars}/>
      </Tools>
      <div className="data-source-strip">
        <div><span className="source-indicator" aria-hidden="true"/><strong>{history.response?.source ?? (demo ? 'Generated demo source unavailable' : 'Historical source not connected')}</strong>
          <span data-testid="bar-count">{bars.length} bars</span></div>
        <button className="text-button" onClick={refresh}>Refresh data</button>
      </div>
      <details className="data-details"><summary>Data sources & limitations</summary>
        {history.response?.retrieved_at && <p>Provider response retrieved {new Date(history.response.retrieved_at).toLocaleString('en-IN')}. Displayed last-session date is shown above; this is not a live feed.</p>}
        <p>{demo ? 'Independently generated fixture. No vendor prices, live feed, network context, or market-skill claim.' : 'Real historical bars come from the labelled provider or a permitted local export. Daily research uses completed sessions only. No generated prices are substituted.'}</p>
        {history.response?.price_adjustment && workspace.dataMode === 'historical' && <p>Adjustment: {history.response.price_adjustment}. Licence notes: {history.response.licence_notes}</p>}
        <p>Catalog metadata does not grant price-data rights. Research requires a separately validated experiment. Options are hypothetical Python model values. No orders are placed.</p>
        <p>For a permitted local export, configure ALPHASENTRY_BARS_PATH and ALPHASENTRY_MANIFEST_PATH on the API server. Setup: docs/local-market-data.md.</p>
      </details>
      <div id="options-panel">
      <h2 className="derivatives-title">Derivatives</h2>
      <p className="limitation-copy">{demo ? 'Generated option contracts drive deterministic Python model values. They are not listed quotes or market evidence.' : 'Select a real option or futures contract in Discover to inspect its own history. Predictions use actual contract prices, not an underlying-price substitute.'}</p>
      <details className="scenario-calculator"><summary>Hypothetical option calculator</summary>
      <p className="limitation-copy">Separate scenario model, not a live or historical option quote. Opening this calculator does not create a prediction.</p>
      {lastClose !== undefined && lastClose > 0 && (selectedInstrument.kind === 'cash' || selectedInstrument.kind === 'index' || workspace.chartInstrument === routedUnderlying) ? <OptionsLab
        key={selectedInstrument.id}
        instrument={selectedInstrument}
        initialSpot={lastClose!}
        enabled
        valuationAsOf={workspace.valuationAsOf}
        dataMode={workspace.dataMode}
        onRouteStrike={routeStrike}
      /> : <p className="options-state">{demo ? 'Load generated underlying bars before calculating hypothetical option values.' : 'Load real underlying history before calculating hypothetical option values.'}</p>}
      </details>
      </div>
    </section>
  );
}
