import type { Dispatch } from 'react';
import type { MarketStatusResponse } from './api/client';
import type { Instrument } from './domain/market';
import { InstrumentSearch } from './features/instruments/InstrumentSearch';
import type { WorkspaceAction, WorkspaceState } from './state/workspace';

export type View = 'chart' | 'prediction' | 'movers' | 'analysis';

export function WorkspaceHeader({demo, workspace, view, navigate, dispatch}: {
  demo: boolean; workspace: WorkspaceState; view: View; navigate: (view: View) => void; dispatch: Dispatch<WorkspaceAction>;
}) {
  return <>
    <a className="skip-link" href="#chart-panel">Skip to chart</a>
    <header className="topbar">
      <a className="wordmark" href="#workspace" aria-label="AlphaSentry home">
        <span className="wordmark-mark">AS</span>
        <span>ALPHASENTRY</span>
      </a>
      <nav className="route-line" aria-label="Workspace sections">
        <a className={view === 'chart' ? "route-active" : undefined} href="#chart-panel" onClick={() => navigate('chart')}>Signal Room</a>
        <button className={view === 'prediction' ? "route-active" : undefined} onClick={() => navigate('prediction')}>Prediction</button>
        <button className={view === 'movers' ? 'route-active' : undefined} onClick={() => navigate('movers')}>Market Movers</button>
        <button className={view === 'analysis' ? 'route-active' : undefined} onClick={() => navigate('analysis')}>Stock Analysis</button>
        <a href="#options-panel" onClick={() => navigate('chart')}>Derivatives</a>
        <a href="#research-panel" onClick={() => navigate('chart')}>Research</a>
      </nav>
      <div className="top-actions">
        <span className={`mode-badge ${workspace.dataMode}`}>
          {demo ? 'DEMO DATA · SYNTHETIC' : 'REAL HISTORY'}
        </span>
        <button
          aria-label={workspace.theme === 'dark' ? 'Light theme' : 'Dark theme'}
          className="icon-button"
          onClick={() => dispatch({
            type: 'setTheme',
            theme: workspace.theme === 'dark' ? 'light' : 'dark',
          })}
          type="button"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
            {workspace.theme === 'dark' ? <><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></> : <path d="M20 14A8 8 0 0 1 10 4a8 8 0 1 0 10 10Z"/>}
          </svg>
        </button>
      </div>
    </header>
  </>;
}

export function DiscoveryPanel({discoveryOpen, watchlist, selectedInstrument, selectInstrument, statusError, marketStatus}: {
  discoveryOpen: boolean; watchlist: Instrument[]; selectedInstrument: Instrument;
  selectInstrument: (instrument: Instrument) => void; statusError: boolean; marketStatus?: MarketStatusResponse;
}) {
  return (
    <aside className="universe-panel" data-open={discoveryOpen} id="discovery-panel">
      <section className="watchlist" aria-label="Watchlist">
        <header><h2>Watchlist</h2><span>{watchlist.length} saved · this session</span></header>
        {watchlist.length ? watchlist.map(instrument => <button key={instrument.id} aria-label={`Watch ${instrument.id}`} aria-pressed={instrument.id === selectedInstrument.id} onClick={() => selectInstrument(instrument)}>
          <span>{instrument.symbol}</span><small>{instrument.exchange}</small>
        </button>) : <p>Use the star beside an instrument to save it here.</p>}
      </section>
      <InstrumentSearch cashOnly={marketStatus?.source_profile==='upstox-research'} onSelect={selectInstrument} selectedId={selectedInstrument.id}/>
      <footer className="catalog-note">
        <span data-testid="catalog-count">{statusError ? 'Catalog status unavailable' : marketStatus ? `${marketStatus.catalog_count.toLocaleString('en-IN')} instruments` : 'Loading catalog…'}</span>
        <small>Metadata snapshot {marketStatus?.catalog_as_of?.slice(0, 10) ?? 'unavailable'}. Not live quotes.</small>
      </footer>
    </aside>
  );
}
