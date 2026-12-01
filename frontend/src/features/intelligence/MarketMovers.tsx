import { useEffect, useState } from 'react';
import { fetchMarketSummary, fetchMovers, type MoversResponse, type SummaryResponse } from '../../api/client';
import { ist, Provenance, signedPercent } from './intelligence';
import './intelligence.css';

const STATES = {live:'Market Open',pre_market:'Pre-Market',closed:'Market Closed',unavailable:'Market Unavailable'};
export function MarketMovers({active,demo=false,onAnalyze}: {active:boolean;demo?:boolean;onAnalyze:(symbol:string)=>Promise<void>}) {
  const [side,setSide]=useState<'gainers'|'losers'>('gainers');
  const [rows,setRows]=useState<MoversResponse>();
  const [summary,setSummary]=useState<SummaryResponse>();
  const [rowError,setRowError]=useState('');
  const [summaryError,setSummaryError]=useState('');
  const [selectionError,setSelectionError]=useState('');
  const [opening,setOpening]=useState(false);
  const [loading,setLoading]=useState(true);
  const [retry,setRetry]=useState(0);
  const [visible,setVisible]=useState(document.visibilityState !== 'hidden');
  useEffect(()=>{const change=()=>setVisible(document.visibilityState !== 'hidden');document.addEventListener('visibilitychange',change);return()=>document.removeEventListener('visibilitychange',change);},[]);
  useEffect(()=>{
    if(!active || demo || !visible)return;
    const controller=new AbortController();let obsolete=false,pending=false,failed=false,live=false;
    let timer:number|undefined;
    setRows(undefined);setSummary(undefined);setRowError('');setSummaryError('');setSelectionError('');
    const read=async()=>{
      if(pending || obsolete)return;
      pending=true;setLoading(true);
      let rowLive=false,summaryLive=false;
      // Independent requests: a failed summary must not conceal usable movers.
      await Promise.all([
        fetchMovers(side,controller.signal).then(value=>{if(!obsolete){setRows(value);setRowError(value.error?.message ?? '');rowLive=value.market_state==='live';if(value.error)failed=true;}})
          .catch((error:unknown)=>{if(!obsolete){failed=true;setRowError(error instanceof Error?error.message:'Movers unavailable.');}}),
        fetchMarketSummary(controller.signal).then(value=>{if(!obsolete){setSummary(value);summaryLive=value.market_state==='live';}})
          .catch((error:unknown)=>{if(!obsolete){failed=true;setSummaryError(error instanceof Error?error.message:'Summary unavailable.');}}),
      ]);
      live=rowLive || summaryLive;pending=false;if(!obsolete){setLoading(false);if(live && !failed)timer=window.setTimeout(()=>void read(),60000);}
    };
    void read();
    return()=>{obsolete=true;controller.abort();window.clearTimeout(timer);};
  },[active,demo,visible,side,retry]);
  if(demo)return <section className="intelligence-page"><h1>Market Movers</h1><p>Market intelligence is not connected in offline demo. No provider requests or synthetic live fallback.</p></section>;
  const context=rows ?? summary;
  return <section className="intelligence-page" aria-label="Market Movers">
    <header className="intelligence-heading"><div><span className="eyebrow">Discover / descriptive intelligence</span><h1>Market Movers</h1><p>Observed movement. A starting point for research, not a signal.</p></div><button className="secondary-button" disabled={loading} onClick={()=>setRetry(v=>v+1)}>Refresh movers</button></header>
    <section className="market-summary" aria-label="Market summary">
      <div><span>NIFTY 50</span><strong>{summary?.nifty_level == null ? 'NIFTY unavailable' : summary.nifty_level.toLocaleString('en-IN',{maximumFractionDigits:2})}</strong><span>{signedPercent(summary?.nifty_change_pct ?? null)}</span></div>
      <div><span>Session</span><strong>{STATES[context?.market_state ?? 'unavailable']}</strong><span>{context?.calendar_uncertain?'Calendar not certified':'NSE cash market'}</span></div>
      <div><span>Market regime / heuristic</span><strong>{summary?.market_regime.state ?? 'Unavailable'}</strong><span>{summary ? `${summary.advances} advances / ${summary.declines} declines / ${summary.unchanged} unchanged` : 'Breadth unavailable'}</span></div>
    </section>
    {summaryError && <p role="alert">{summaryError}</p>}
    {summary?.market_regime.warning && <p className="intelligence-warning">{summary.market_regime.warning}</p>}
    {summary && <><Provenance data={summary}/>{summary.notes.map(note=><p className="intelligence-note" key={note}>{note}</p>)}</>}
    {context?.market_state==='closed' && <div className="intelligence-banner"><strong>Market Closed. Showing last available data.</strong><span>As of {ist(context.data_as_of)}</span></div>}
    <div className="intelligence-tabs" role="tablist" aria-label="Mover direction">{(['gainers','losers'] as const).map((value,i)=><button key={value} id={`movers-${value}-tab`} role="tab" aria-selected={side===value} aria-controls="movers-results" tabIndex={side===value?0:-1} onClick={()=>setSide(value)} onKeyDown={event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const next=event.key==='Home'?'gainers':event.key==='End'?'losers':i===0?'losers':'gainers';setSide(next);document.getElementById(`movers-${next}-tab`)?.focus();}}>{value==='gainers'?'Gainers':'Losers'}</button>)}</div>
    <section id="movers-results" role="tabpanel" aria-labelledby={`movers-${side}-tab`} aria-busy={loading}>
      {loading && <p role="status">Loading movers…</p>}
      {rowError && <p role="alert">{rowError} <button className="text-button" disabled={loading} onClick={()=>setRetry(v=>v+1)}>Retry movers</button></p>}
      {selectionError && <p role="alert">{selectionError}</p>}
      {rows && <><Provenance data={rows}/><p className="intelligence-note">Universe: {rows.universe} · LTP is a reported snapshot, not a live quote.</p>{!rows.items.length ? <p>No movers available.</p> : <div className="table-scroll"><table className="movers-table" aria-label={`${side} snapshots`}><thead><tr><th scope="col">Symbol / analyze</th><th scope="col">LTP (INR)</th><th scope="col">Change %</th><th scope="col">Volume (shares)</th><th scope="col">Data timestamp</th></tr></thead><tbody>{rows.items.map(row=><tr key={row.symbol}><th scope="row"><button className="text-button" aria-label={`Analyze ${row.symbol}`} disabled={opening} onClick={()=>{setOpening(true);setSelectionError('');onAnalyze(row.symbol).catch((error:unknown)=>{setSelectionError(error instanceof Error?error.message:'Instrument unavailable in the current cash catalog.');}).finally(()=>setOpening(false));}}>{row.symbol} <span aria-hidden="true">→</span></button></th><td>{row.ltp.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}</td><td><span className={row.change_pct>=0?'move-rise':'move-fall'}>{signedPercent(row.change_pct)}</span></td><td>{row.volume.toLocaleString('en-IN')}</td><td>{ist(row.data_as_of)}</td></tr>)}</tbody></table></div>}</>}
    </section>
  </section>;
}
