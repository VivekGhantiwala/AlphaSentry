import type { Bar, Instrument, InstrumentId } from '../../domain/market';
import { formatPrice, summarizeBars } from '../../domain/marketSummary';
import type { WorkspaceState } from '../../state/workspace';

export function QuoteHeader({ instrument, workspace, bars, watched, onToggleWatch, underlying, onOpenUnderlying }: {
  instrument: Instrument; workspace: WorkspaceState; bars: Bar[]; watched: boolean;
  onToggleWatch: () => void; underlying?: InstrumentId; onOpenUnderlying: (id: InstrumentId) => void;
}) {
  const summary = summarizeBars(bars);
  const last = summary?.last;
  const change = summary?.changePercent;
  return <>
    <header className="instrument-bar">
      <div className="selected-identity">
        <div className="identity-heading"><h1>{instrument.symbol}</h1>
          <button className="watch-button" aria-label={watched ? 'Remove from watchlist' : 'Add to watchlist'} aria-pressed={watched} onClick={onToggleWatch}>
            <svg viewBox="0 0 24 24" fill={watched ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9Z"/></svg>
          </button>
        </div>
        <small>{instrument.name}</small><span className="identity-code">{workspace.selectedInstrument} <span>· {instrument.kind}</span></span>
      </div>
      <div className="quote-block">
        <span>{workspace.dataMode === 'synthetic' ? 'Simulated' : 'Historical'} close · INR</span>
        <strong data-testid="selected-quote">{formatPrice(last?.close)}</strong>
        <span className={change == null ? '' : change >= 0 ? 'positive' : 'negative'}>
          {change == null ? 'No prior-bar comparison' : `${change >= 0 ? '+' : ''}${formatPrice(summary?.change)} (${change >= 0 ? '+' : ''}${change.toFixed(2)}%)`}
          {change != null && <small>vs prior bar</small>}
        </span>
      </div>
    </header>
    <div className="instrument-context">
      <span>Chart cutoff <strong data-testid="chart-cutoff">{workspace.analysisAsOf || 'Not selected'}</strong></span>
      {workspace.chartInstrument !== workspace.selectedInstrument && <span className="route-disclosure">Chart routed explicitly <strong>{workspace.chartInstrument}</strong></span>}
      {underlying && workspace.chartInstrument === workspace.selectedInstrument && <button className="text-button" onClick={() => onOpenUnderlying(underlying)}>Open underlying</button>}
      <span>Last bar <strong data-testid="last-bar-date">{last ? new Date(last.time * 1000).toISOString().slice(0, 10) : '—'}</strong></span>
    </div>
    <dl className="ohlc-strip" aria-label="Last chart bar">
      <div><dt>Open</dt><dd>{formatPrice(last?.open)}</dd></div>
      <div><dt>High</dt><dd>{formatPrice(last?.high)}</dd></div>
      <div><dt>Low</dt><dd>{formatPrice(last?.low)}</dd></div>
      <div><dt>Volume</dt><dd>{last?.volume.toLocaleString('en-IN') ?? '—'}</dd></div>
    </dl>
  </>;
}
