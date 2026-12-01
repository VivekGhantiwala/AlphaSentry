import {useEffect, useState} from 'react';
import {fetchCashStudy, type DailyStudy} from '../../api/client';
import type {Instrument, Theme} from '../../domain/market';
import {CashPriceChart} from '../charts/CashPriceChart';
import {AnalysisChart} from './AnalysisChart';
import {DISCLAIMER, signedPercent} from './intelligence';

export function CashStudy({active, instrument, asOf, theme, message, onOpenChart}: {
  active:boolean; instrument?:Instrument; asOf:string; theme:Theme; message:string; onOpenChart:()=>void;
}) {
  const [study,setStudy]=useState<DailyStudy>();
  const [error,setError]=useState('');
  const [revision,refresh]=useState(0);
  const [deep,setDeep]=useState('');const [advanced,setAdvanced]=useState(false);
  const context=`${instrument?.id}|${asOf}`;const extended=deep===context;
  const symbol=instrument?.id;
  useEffect(()=>{
    setError('');
    if (!active || !symbol || !asOf) return;
    const controller=new AbortController();
    fetchCashStudy(symbol,asOf,controller.signal,extended).then(value=>{
      if(value.symbol!==symbol || value.as_of!==asOf || value.disclaimer!==DISCLAIMER) throw new Error('Study identity or disclosure mismatch.');
      if(!controller.signal.aborted)setStudy(value);
    }).catch((e:unknown)=>{if(!controller.signal.aborted)setError(e instanceof Error?e.message:'History unavailable.');});
    return ()=>controller.abort();
  },[active,symbol,asOf,revision,extended]);
  const data=active && study?.symbol===symbol && study?.as_of===asOf?study:undefined;
  const last=data?.bars.at(-1), full=data?.adjusted_analysis;
  const coverage=Object.entries(data?.coverage ?? {}), missing=coverage.filter(([,v])=>v.state!=='ready');
  return <section className="intelligence-page stock-analysis" aria-label="Cash daily study">
    <header className="intelligence-heading"><div><span className="eyebrow">Stock Analysis / completed daily sessions</span><h1>{instrument?.name ?? 'Stock Analysis'}</h1><p>{symbol ?? (message || 'Select an NSE cash instrument in Discover.')}</p></div>
      <div className="intelligence-actions"><button disabled={!symbol} onClick={onOpenChart}>Open chart</button><button disabled={!symbol || !asOf} onClick={()=>refresh(v=>v+1)}>Refresh analysis</button></div></header>
    <p className="analysis-disclaimer">{DISCLAIMER}</p>
    {error && <p role="alert">{error}</p>}
    {symbol && !asOf && <p role="status">Choose an analysis cutoff.</p>}
    {symbol && asOf && !data && !error && <p role="status">Loading completed sessions…</p>}
    {data && last && <>
      <div className="analysis-snapshot"><div><span>Last available close / INR</span><strong>{last.close.toLocaleString('en-IN')}</strong><span>{data.price_adjustment}</span></div><div><span>Completed session</span><strong>{data.last_session}</strong><span>Requested cutoff {data.as_of} · {data.bars.length} observed bars</span></div></div>
      <p>Open {last.open} · High {last.high} · Low {last.low} · Session range {(last.high-last.low).toFixed(2)} INR · Volume {last.volume.toLocaleString('en-IN')} shares</p>
      <p className="intelligence-note">{data.source} · Retrieved {data.retrieved_at ?? 'not supplied'}</p>
      {data.notes.map(note=><p className="intelligence-note" key={note}>{note}</p>)}
      <CashPriceChart key={context} bars={data.bars} symbol={data.symbol} basis={data.basis==='adjusted_bundle'?'Adjusted':'Provider-reported'}/>
      <section className="cash-coverage"><h2>Indicator coverage</h2><p>{data.bars.length} observed sessions · {data.first_session} to {data.last_session}. Zooming does not change warm-up.</p>
        <details><summary>{coverage.length-missing.length} of {coverage.length} latest indicators ready · window details</summary>{missing.map(([k,v])=><p key={k}><b>{k.replaceAll('_',' ').toUpperCase()}</b> · {v.state==='warming_up'?`${v.observed} / ${v.minimum} sessions; ${v.minimum-v.observed} more needed.`:'Minimum window met; latest value is undefined. Check inputs.'}</p>)}</details>
        <div className="intelligence-actions"><button disabled={extended} onClick={()=>setDeep(context)}>{extended?'Extended history requested':'Request deeper history'}</button><button aria-expanded={advanced} onClick={()=>setAdvanced(!advanced)}>{advanced?'Hide':'Show'} technical panes</button></div></section>
      {advanced && <AnalysisChart grouped data={data} active={active} theme={theme} basis={data.basis==='adjusted_bundle'?'Adjusted':'Provider-reported'}/>}
      {data.why.opening_gap_pct!=null && <p>Opening gap: {signedPercent(data.why.opening_gap_pct)}.</p>}
      {full ? <section><h2>Technical Score: {full.technical_score.value}/100 (heuristic)</h2><p>{full.technical_score.label} · {full.caution}</p>{full.rejection_reasons.map(note=><p key={note}>{note}</p>)}{full.targets?.map(t=><p key={t.level}>{t.level}: ₹{t.price} · {t.confluence} agreement</p>)}{full.stop_loss && <p>Projected stop: ₹{full.stop_loss.price}</p>}{full.risk_reward?.map(rr=><p key={rr.target}>{rr.target} reward/risk: {rr.ratio.toFixed(2)}</p>)}</section>
        : <p className="intelligence-note">Adjusted Technical Score and projections require a verified adjusted bundle. The indicators above describe provider-reported prices.</p>}
      <section className="move-explanation"><h2>Why this move?</h2><p>Open to close: {signedPercent(data.why.intraday_pct)}. Previous reference close: {signedPercent(data.why.move_pct ?? null)}{data.why.previous_session && ` (from ${data.why.previous_session})`}.</p>
        <p>{data.why.note}</p>{data.why.market_contribution!=null && <p>Market: {data.why.market_contribution.toFixed(2)}pp · Sector: {data.why.sector_contribution?.toFixed(2) ?? 'unavailable'} · Residual: {data.why.residual?.toFixed(2)}pp · {data.why.n_observations} prior observations</p>}<p>{data.why.catalysts}</p></section>
    </>}
  </section>;
}
