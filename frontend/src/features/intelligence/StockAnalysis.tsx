import { useEffect, useState } from 'react';
import { fetchAnalysis, fetchExplanation, type AnalysisResponse, type ExplanationResponse } from '../../api/client';
import type { Instrument } from '../../domain/market';
import { AnalysisChart } from './AnalysisChart';
import { DISCLAIMER, eligibleCash, ist, Provenance, signedPercent } from './intelligence';
import './intelligence.css';

function safeSource(url: string) {
  if(/[\u0000- \u007f]/.test(url))return undefined;
  try {const parsed=new URL(url);return ['http:','https:'].includes(parsed.protocol) && !parsed.username && !parsed.password ? parsed.href : undefined;}catch{return undefined;}
}
function causeCopy(value: ExplanationResponse) {
  const detail=value.primary_cause.replace(/^(Likely catalyst|Possible catalyst|Contributing factor):\s*/i,'');
  switch(value.cause_type){
    case 'filing':return `Corporate Filing: ${value.sources[0]?.title ?? detail}`;
    case 'event':return `Corporate Event: ${detail}`;
    case 'news':return `News: ${value.sources[0]?.title ?? detail}`;
    case 'technical':return `Technical setup: ${detail}`;
    case 'sector_driven':return 'Move is mostly explained by sector movement';
    case 'market_driven':return 'Move is mostly explained by broad-market movement';
    case 'normal_range':return 'Move is within normal daily variation';
    case 'unexplained':return 'No published catalyst identified before this move';
  }
}
const sourceLabels={none:'No catalyst identified',likely_catalyst:'Likely catalyst',possible_catalyst:'Possible catalyst',contributing_factor:'Contributing factor'};
export function StockAnalysis({instrument,active,theme,onOpenChart,demo=false,selectionMessage}: {
  instrument?:Instrument;active:boolean;theme:'dark'|'light';onOpenChart:()=>void;demo?:boolean;selectionMessage?:string;
}) {
  const symbol=eligibleCash(instrument)?instrument!.id:undefined;
  const [result,setResult]=useState<AnalysisResponse>();
  const [chartOpened,setChartOpened]=useState(false);
  const [explanation,setExplanation]=useState<ExplanationResponse>();
  const [error,setError]=useState('');const [whyError,setWhyError]=useState('');
  const [retry,setRetry]=useState(0);const [whyRetry,setWhyRetry]=useState(0);
  useEffect(()=>{
    setResult(undefined);setError('');
    if(!active || !symbol || demo)return;
    const controller=new AbortController();let obsolete=false;
    fetchAnalysis(symbol,controller.signal).then(value=>{if(value.disclaimer!==DISCLAIMER)throw new Error('Analysis disclaimer mismatch. Data unavailable.');if(!obsolete)setResult(value);})
      .catch((e:unknown)=>{if(!obsolete)setError(e instanceof Error?e.message:'Analysis unavailable.');});
    return()=>{obsolete=true;controller.abort();};
  },[active,symbol,demo,retry]);
  useEffect(()=>{
    setExplanation(undefined);setWhyError('');
    if(!active || !symbol || demo)return;
    const controller=new AbortController();let obsolete=false;
    fetchExplanation(symbol,controller.signal).then(value=>{if(value.disclaimer!==DISCLAIMER)throw new Error('Explanation disclaimer mismatch. Data unavailable.');if(!obsolete)setExplanation(value);})
      .catch((e:unknown)=>{if(!obsolete)setWhyError(e instanceof Error?e.message:'Explanation unavailable.');});
    return()=>{obsolete=true;controller.abort();};
  },[active,symbol,demo,whyRetry]);
  const data=result?.symbol===symbol && active?result:undefined;
  const why=explanation?.symbol===symbol && active?explanation:undefined;
  useEffect(()=>{if(data)setChartOpened(true);},[data]);
  const enabled=Boolean(active && symbol && !demo);
  return <section className="intelligence-page stock-analysis" aria-label="Technical analysis">
    <header className="intelligence-heading"><div><span className="eyebrow">Analyze / historical technical profile</span><h1>{instrument?.name ?? 'Stock Analysis'}</h1><p>{instrument?.id ?? 'Choose an eligible NSE cash instrument.'}</p></div><div className="intelligence-actions"><button className="secondary-button" disabled={!symbol} onClick={onOpenChart}>Open chart</button><button className="secondary-button" disabled={!enabled || (!data && !error)} onClick={()=>setRetry(v=>v+1)}>Refresh analysis</button></div></header>
    <p className="analysis-disclaimer" data-testid="analysis-disclaimer">{DISCLAIMER}</p>
    {demo ? <p>Market intelligence is not connected in offline demo. No providers are enabled.</p> : !symbol ? <p role="status">{selectionMessage ?? 'Analysis unavailable. Select an NSE cash stock from the current catalog.'}</p> : <>
      {error && <p role="alert">{error} <button className="text-button" onClick={()=>setRetry(v=>v+1)}>Retry analysis</button></p>}
      {!data && !error && <p role="status">Loading analysis…</p>}
      {data && <>
        <div className="analysis-snapshot"><div><span>Adjusted historical close / INR</span><strong>{data.price.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}</strong><span><b>{signedPercent(data.change_pct)}</b> · percent points as reported</span></div><div><span>Analysis session</span><strong>{data.analysis_session}</strong><span>Closed daily history, not quote LTP</span></div></div>
        <Provenance data={data}/><p className="intelligence-note">Adjustment: {data.price_adjustment ?? 'Unavailable'} · {data.calendar_uncertain?'Calendar not certified':'Calendar supplied'} · Change basis: {data.change_note.reason}</p>
        <p className="intelligence-note">Unofficial historical sources; availability, adjustments and redistribution rights are not independently certified. No validated trading edge or performance claim.</p>
        {data.regime.warning && <p className="intelligence-banner intelligence-warning">{data.regime.warning}</p>}
        <div className="technical-score" style={{'--score-color':`var(--${data.technical_score.token})`} as React.CSSProperties}><h2>Technical Score: {data.technical_score.value}/100 (heuristic, not a prediction)</h2><span>{data.technical_score.label} · Market regime: {data.regime.state}</span><meter aria-label="Heuristic Technical Score" min={0} max={100} value={data.technical_score.value}/></div>
        {data.caution && <p className="intelligence-banner intelligence-warning">{data.caution}</p>}
      </>}
    </>}
    <div hidden={!data}>
      {(chartOpened || data) && <AnalysisChart data={data} active={active && Boolean(data)} theme={theme}/>}
    </div>
    <div className="analysis-evidence">
      {data && <section className="analysis-projections" aria-label="Technical projections">
          {!data.is_investable ? <div className="analysis-rejection"><h2>Not Recommended</h2><p>AlphaSentry does not provide targets for stocks in confirmed downtrends or with poor technical profiles.</p><ul>{data.rejection_reasons.map(reason=><li key={reason}>{reason}</li>)}</ul></div> : <><h2>Targets</h2><p className="intelligence-note">Historical confluence scenarios, not promised prices or trade instructions.</p>{data.targets?.length ? data.targets.map(target=><article className="target-row" key={target.level}><h3>{target.level} · ₹{target.price.toFixed(2)} <small>{signedPercent(target.pct_from_price)}</small></h3><p>{target.confluence==='strong'?'3 methods agree':target.confluence==='moderate'?'2 methods':'single method'} · {target.methods.join(', ')}</p>{target.uses_unconfirmed_swing && <p className="intelligence-warning">Uses unconfirmed swing</p>}</article>):<p>No eligible target levels available.</p>}{data.stop_loss && <div className="stop-row"><h3>Stop loss · ₹{data.stop_loss.price.toFixed(2)}</h3><p>{data.stop_loss.pct_below.toFixed(2)}% below close · {data.stop_loss.method} method · {data.stop_loss.atr_multiple} × ATR</p></div>}{data.risk_reward?.map(rr=><p key={rr.target}>R:R {rr.target} · {rr.ratio.toFixed(2)} · {rr.rating}</p>)}</>}
          <h3>Indicator availability</h3>{Object.entries(data.indicator_notes).map(([name,note])=><p key={name}>{name}: {note.reason}</p>)}{data.technical_score.missing_inputs.map(name=><p key={name}>Missing score input: {name}</p>)}
          <h3>Patterns</h3>{data.patterns.length ? <ul>{data.patterns.map((pattern,i)=><li key={`${pattern.name}-${i}`}>{pattern.name} · {pattern.direction} · {pattern.bars_ago} bars ago</li>)}</ul> : <p>TA-Lib disabled / no patterns reported. No pattern signal is fabricated.</p>}
          {data.notes.map(note=><p className="intelligence-note" key={note}>{note}</p>)}<p className="intelligence-note">{data.projection_notes.swings} · Weekly pivots: {data.projection_notes.weekly_pivots.selection}</p>
        </section>}
        {enabled && <section className="move-explanation" aria-label="Move explanation"><h2>Why this move?</h2><p className="intelligence-note">Published context and statistical attribution, not a verified cause. A catalyst label is a source type, not confidence.</p>
          {whyError ? <p role="alert">{whyError} <button className="text-button" onClick={()=>setWhyRetry(v=>v+1)}>Retry explanation</button></p> : !why ? <p role="status">Loading explanation…</p> : <><span className="source-type">{sourceLabels[why.source_type]}</span><h3>{causeCopy(why)}</h3>{why.primary_cause!==causeCopy(why) && <p>{why.primary_cause}</p>}<p>Session {why.session_date ?? 'Unavailable'} · Move {signedPercent(why.move_pct)}</p><Provenance data={why}/><ul>{why.supporting_factors.map((factor,i)=><li key={i}>{factor}</li>)}</ul>{why.notes.map((note,i)=><p key={i}>{note}</p>)}{why.sources.map((source,i)=>{const url=safeSource(source.url);return <p key={i}>{url?<a href={url} target="_blank" rel="noopener noreferrer">{source.title}</a>:<span>{source.title} (link unavailable)</span>}<small> · {source.source} · {ist(source.pub_date)}</small></p>;})}<p className="intelligence-note">Model: {why.model} · Prior observations: {why.n_observations} · Sector mapping: {why.sector_mapping?.index ?? 'Unavailable'}</p></>}
        </section>}
    </div>
  </section>;
}
