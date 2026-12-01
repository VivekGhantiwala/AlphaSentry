import { useEffect, useRef, useState } from 'react';
import { fetchPredictions, refreshPredictions, configurePredictionSchedule, type PredictionKind, type PredictionSnapshot, type PredictionHorizon } from '../../api/client';
import type { Instrument } from '../../domain/market';
import { ForecastRiskPlan } from './ForecastRiskPlan';
import { StockContextPanel } from './StockContextPanel';

type AssetState = { status?: string; as_of?: string; model_id?: string; errors?: string[];
  forecast_ids?: string[]; covered_count?: number; requested_count?: number; calendar_verified?: boolean;
  gainers?: { symbol: string; change_percent: number }[] };
const ASSETS = [['cash','Stocks'],['future','Futures'],['option','Options']] as const;
const TABS = ['Forecasts','Previous session','Stock check','History','Learning'] as const;
const HORIZONS = [[1,'Next session'],[5,'1 week'],[21,'1 month']] as const;
const LABELS: Record<string,string> = {return_1:'Last-session price change',return_5:'5-session price change',return_20:'20-session price change',volatility_20:'Annualized recent volatility',volume_ratio_20:'Volume vs prior average',atr_14_ratio:'Typical range / price',gap_from_previous_close:'Opening gap',close_location:'Close within daily range',body_fraction:'Signed candle body / range',breakout_20:'Close vs prior 20-session high'};
const evidenceValue=(feature:string,value:number)=>feature==='volume_ratio_20'?`${value.toFixed(2)}×`:percent(value);
const bias=(probability:number)=>probability>=.6?'Stronger long support':probability>=.45?'Mixed long support':'Weak long support';
const percent = (value: number | null | undefined) => value == null ? 'Unavailable' : `${(value*100).toFixed(1)}%`;
const metric = (value: unknown) => typeof value === 'number' && Number.isFinite(value) ? value.toFixed(3) : 'Unavailable';

export function PredictionWorkspace({ selectedInstrument, onOpenInstrument, onAnalyze, selectedCash=false, active = true, analysisAsOf, demo = false }: {
  selectedCash?:boolean; active?: boolean; analysisAsOf?: string; demo?: boolean; onAnalyze?: (symbol: string, cutoff?:string) => Promise<void>; selectedInstrument: Instrument; onOpenInstrument: (symbol: string, cutoff?:string) => Promise<void>;
}) {
  const requestedSymbol=selectedCash?selectedInstrument.id:undefined;
  const [state,setState] = useState<PredictionSnapshot>();
  const [kind,setKind] = useState<PredictionKind>('cash');
  const [horizon,setHorizon] = useState<PredictionHorizon>(1);
  const [beginner,setBeginner] = useState(true);
  const [study,setStudy] = useState<{symbol:string;asOf:string}>();
  useEffect(()=>setStudy(undefined),[selectedInstrument.id]);
  const [tab,setTab] = useState<typeof TABS[number]>('Forecasts');
  const [loading,setLoading] = useState(true);
  const [working,setWorking] = useState(false);
  const [error,setError] = useState('');
  const request = useRef<AbortController | null>(null);
  useEffect(()=>{
    setState(undefined);setLoading(true);setError('');
    if (!active) return;
    const controller=new AbortController();
    fetchPredictions(controller.signal,requestedSymbol).then(value=>{if(!controller.signal.aborted)setState(value);})
      .catch(()=>{if(!controller.signal.aborted){setState(undefined);setError('Prediction API unavailable. Start the local research API and retry.');}})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[active,requestedSymbol]);
  useEffect(()=>()=>request.current?.abort(),[]);
  useEffect(()=>{
    if(!active || !state?.running)return;
    const controller=new AbortController();let pending=false;
    const timer=window.setInterval(async()=>{
      if(pending)return;pending=true;
      try{const value=await fetchPredictions(controller.signal,requestedSymbol);if(!controller.signal.aborted)setState(value);}
      catch{window.clearInterval(timer);if(!controller.signal.aborted){setState(undefined);setError('Status connection lost. Reload records to check whether the research job finished.');}}
      finally{pending=false;}
    },5000);
    return ()=>{controller.abort();window.clearInterval(timer);};
  },[active,state?.running,requestedSymbol]);
  const meta = (state?.metadata[horizon===1?kind:`${kind}:${horizon}`] ?? {}) as AssetState;
  const model = state?.models.find(item=>item.model_id===meta.model_id);
  const history = state?.predictions.filter(row=>row.kind===kind && (row.horizon_sessions ?? 1)===horizon) ?? [];
  const forecasts = meta.status==='ready' ? history.filter(row=>row.model_id===meta.model_id && row.as_of===meta.as_of && (!meta.forecast_ids || meta.forecast_ids.includes(row.id)))
    .sort((a,b)=>b.probability-a.probability) : [];
  const comparisons = history.map(row=>({row,outcome:state?.outcomes.find(item=>item.prediction_id===row.id)}));
  const observed = comparisons.filter(item=>item.outcome?.net_return != null);
  const falsePositives = observed.filter(item=>item.row.probability >= .5 && item.outcome!.net_return! <= 0).length;
  const missedWinners = observed.filter(item=>item.row.probability < .5 && item.outcome!.net_return! > 0).length;
  const refresh = async (selected=false) => {
    if(loading || working || state?.running || (selectedCash && !analysisAsOf))return;
    const controller=new AbortController();request.current=controller;setWorking(true);setError('');
    try { setState(await refreshPredictions(kind,selectedCash || selected || kind!=='cash' ? [selectedInstrument.id] : undefined,controller.signal,horizon,selectedCash?analysisAsOf:undefined)); }
    catch(e) { if(!controller.signal.aborted){setError(e instanceof Error ? e.message : 'Research refresh failed.');try{setState(await fetchPredictions(controller.signal,requestedSymbol));}catch{ /* The prior snapshot keeps its original date. */ }} }
    finally {if(!controller.signal.aborted)setWorking(false);}
  };
  const investigate = (symbol:string,asOf:string) => {setStudy({symbol,asOf});setTab('Stock check');};
  const selectedStudy=study ?? {symbol:selectedInstrument.id,asOf:meta.as_of ?? analysisAsOf ?? new Date().toISOString().slice(0,10)};
  const open = (symbol:string, cutoff?:string) => {setError('');(selectedCash && cutoff ? onOpenInstrument(symbol,cutoff) : onOpenInstrument(symbol)).catch(()=>setError('This saved identity is not in the current catalog. Its forecast record is retained.'));};
  return <section className="prediction-workspace" aria-label="Prediction workspace">
    <header className="prediction-heading"><div><h1>Prediction</h1><p>Choose a horizon. Plan the risk. Check the evidence.</p></div>
      <div className="prediction-top-status"><span className="research-label">{demo ? 'Synthetic pipeline demo · no market-skill claim' : 'Experimental research · no orders'}</span>
      <div className="explanation-switch" aria-label="Explanation depth"><button aria-pressed={beginner} onClick={()=>setBeginner(true)}>Beginner</button><button aria-pressed={!beginner} onClick={()=>setBeginner(false)}>Professional</button></div></div></header>
    <div className="horizon-switch" aria-label="Forecast horizon">{HORIZONS.map(([value,label])=><button key={value} aria-pressed={horizon===value} disabled={working || state?.running} onClick={()=>{setHorizon(value);setStudy(undefined);setTab('Forecasts');}}><strong>{label}</strong><small>{value} trading {value===1?'session':'sessions'}</small></button>)}</div>
    <div className="prediction-controls">
      <div className="asset-switch" aria-label="Prediction asset class">{ASSETS.filter(([value])=>!selectedCash || value==='cash').map(([value,label])=><button key={value} aria-pressed={kind===value} onClick={()=>{setKind(value);setStudy(undefined);}}>{label}</button>)}</div>
      <div className="prediction-actions"><button className="primary-action" disabled={demo || loading || working || state?.running || (selectedCash && !analysisAsOf) || (kind!=='cash' && selectedInstrument.kind!==kind)} onClick={()=>refresh(selectedCash)}>{demo ? 'Offline demo snapshot' : working?'Updating real research…':selectedCash?`Run research for ${selectedInstrument.id}`:'Refresh research'}</button>
      {!selectedCash && kind==='cash' && selectedInstrument.kind==='cash' && <button className="secondary-button" disabled={demo || loading || working || state?.running} onClick={()=>refresh(true)}>{demo ? `Generated ${selectedInstrument.symbol}` : `Analyze ${selectedInstrument.symbol}`}</button>}</div>
    </div>
    {!demo && !selectedCash && <details className="daily-learning-settings"><summary>Daily learning: {state?.schedule?.enabled?'on':'off'}</summary><label className="daily-learning"><input type="checkbox" checked={state?.schedule?.enabled ?? false} disabled={loading || working || state?.running}
      onChange={event=>{setError('');configurePredictionSchedule(event.target.checked).then(setState).catch(()=>{setState(undefined);setError('Schedule change was not confirmed. Reload records before trying again.');});}}/>
      Daily learning while the local API runs <small>Once per day, configured horizons run sequentially; starts disabled.</small></label></details>}
    {selectedCash && !analysisAsOf && <p role="status">Choose an analysis cutoff in Signal Room before running research.</p>}
    <p className="prediction-scope">{selectedCash ? `Manual study of ${selectedInstrument.id} only. Requires a verified calendar, compatible price basis and at least 180 usable session dates after warmup. Not a market ranking.` : demo ? (kind==='cash' ? 'Three generated stocks exercise the research pipeline. Synthetic results are software evidence only.' : 'Generated contract metadata supports option math only; no derivative prediction is fabricated.') : kind==='cash' ? 'Curated stock research, not the whole market. Default refresh uses five stocks; selected-stock studies stay separate.' : 'Actual contract history required. Select a matching contract and connect permitted history; no model-price substitute.'}</p>
    <nav className="prediction-tabs" aria-label="Prediction sections">{TABS.map(value=><button key={value} aria-pressed={tab===value} onClick={()=>setTab(value)}>{value}</button>)}</nav>
    {error && <div className="prediction-error" role="alert">{error}<button className="text-button" onClick={()=>{setState(undefined);setError('');setLoading(true);fetchPredictions(undefined,requestedSymbol).then(setState).catch(()=>setError('Prediction API is still unavailable.')).finally(()=>setLoading(false));}}>Reload records</button></div>}
    {(working || state?.running) && <p className="prediction-status" role="status">Fetching sequentially, settling past outcomes, then evaluating a new candidate. Existing forecasts remain immutable.</p>}
    {loading ? <p className="prediction-status">Loading saved research…</p> : <>
    {tab==='Forecasts' && <>
      <div className="forecast-context"><span>Data cutoff <strong>{meta.as_of ?? 'Not available'}</strong></span><span>Coverage <strong>{meta.covered_count ?? 0} / {meta.requested_count ?? 0}</strong></span><span>Calendar <strong>{meta.calendar_verified ? 'Verified input' : 'Not certified'}</strong></span></div>
      {!forecasts.length ? <div className="prediction-empty"><h2>{meta.status==='error' || meta.status==='unavailable' ? 'Research data gate' : 'No research run yet'}</h2><p>{meta.errors?.join(' ') || (demo ? 'Generated demo has no result for this asset and horizon. Nothing is fabricated.' : 'Refresh research to fetch real completed history and train a chronological baseline. No synthetic forecast will appear here.')}</p></div> : <>
      <details className="prediction-definitions"><summary>How to read probability, timing and risk</summary><p className="prediction-note">Probability means positive return from the next reference open to session {horizon} close, after assumed costs—not expected profit. Week/month mean 5/21 trading sessions, not exact calendar deadlines. Issue timing may be late; calendar and forward performance remain unverified.</p></details>
      <div className="forecast-list">{forecasts.map(row=><article className="forecast-row" key={row.id}>
        <div className="forecast-identity"><button onClick={()=>open(row.symbol,row.as_of)}>{row.symbol}</button><small>Issued {new Date(row.issued_at).toLocaleString('en-IN')}</small><span className="case-bias" data-strength={row.probability>=.6?'strong':row.probability>=.45?'mixed':'weak'}><i aria-hidden="true"/>{bias(row.probability)} · watchlist only</span></div>
        <div className="forecast-probability"><strong>{percent(row.probability)}</strong><span>Chance of positive after-cost return</span></div>
        <ForecastRiskPlan forecast={row}/>
        <div className="forecast-evidence">{row.evidence?.map(item=><span key={item.feature}><b>{beginner?(LABELS[item.feature] ?? item.feature.replaceAll('_',' ')):item.feature}</b><strong>{beginner?evidenceValue(item.feature,item.value):metric(item.value)}</strong>{!beginner && <small>Raw model term {metric(item.contribution)} before calibration</small>}</span>)}</div>
        <div className="forecast-card-actions"><button className="secondary-button" disabled={kind!=='cash'} onClick={()=>investigate(row.symbol,row.as_of)}>Inspect stock</button><button className="text-button" onClick={()=>open(row.symbol,row.as_of)}>Open chart</button>{!demo && onAnalyze && row.kind==='cash' && (selectedCash?/^NSE:[A-Z0-9&._-]{1,64}$/:/^NSE:[A-Z0-9&-]{1,20}$/).test(row.symbol) && <button className="secondary-button" aria-label={`Technical analysis ${row.symbol}`} onClick={()=>{void onAnalyze(row.symbol,selectedCash?row.as_of:undefined).catch(()=>setError('Technical analysis unavailable.'));}}>Technical analysis</button>}<span>Model inputs: closed prices and volume. Fundamentals/news are separate context.</span></div>
        {row.source_profile==='upstox-research' && <p className="prediction-note">Selected-stock study · {row.basis} · verified input basis: {row.basis_id}. Issue time is not backdated.</p>}
        <footer>Entry: {row.entry_session ?? row.resolved_entry_session ?? 'next reference open, not yet bound'} · Exit: {row.target_session ?? row.resolved_target_session ?? `session ${horizon} close, not yet bound`} · {row.cost_bps} bps round-trip cost assumption · {row.return_basis} basis · research only</footer>
      </article>)}</div></>}
    </>}
    {tab==='Previous session' && <section className="prediction-section"><h2>Previous-session gainers & controls</h2><p>Ranked within the covered universe at {meta.as_of ?? 'the last data cutoff'}. This is observed movement, not proof of a successful prediction.</p>
      {meta.gainers?.length ? <div className="table-scroll"><table aria-label="Covered-universe previous-session movers"><thead><tr><th>Instrument</th><th>Close-to-close change</th><th>Investigate</th></tr></thead><tbody>{meta.gainers.map(row=><tr key={row.symbol}><td><button className="text-button" onClick={()=>open(row.symbol,meta.as_of)}>{row.symbol}</button></td><td>{row.change_percent>=0?'+':''}{row.change_percent.toFixed(2)}%</td><td>{row.change_percent>0?'Gainer':'Control'} <button className="text-button" onClick={()=>investigate(row.symbol,meta.as_of ?? selectedStudy.asOf)}>Check move and news</button></td></tr>)}</tbody></table></div> : <p>No verified covered-universe observations yet.</p>}
    </section>}
    {tab==='Stock check' && (selectedCash ? <p>External fundamentals and news are not connected in this profile. <button onClick={()=>onAnalyze?.(selectedStudy.symbol,selectedStudy.asOf)}>Open completed-session study</button></p> : kind==='cash' ? <StockContextPanel symbol={selectedStudy.symbol} asOf={selectedStudy.asOf} active={active}/> : <p className="prediction-note">Company fundamentals refer to a stock, not a derivative quote. Open the underlying explicitly; no silent substitution.</p>)}
    {tab==='History' && <section className="prediction-section"><h2>Forecasts do not change after the move</h2><p>Original issue times and model versions are retained. Late-issued forecasts and unverified calendars do not count as forward validation.</p>
      {!history.length && <p>No saved forecasts yet. Future outcomes are never invented.</p>}
      {history.map(row=>{const outcome=state?.outcomes.find(item=>item.prediction_id===row.id);return <article className="history-row" key={row.id}><div><strong>{row.symbol}</strong><small>{row.as_of} → {row.target_session ?? row.resolved_target_session ?? 'target pending'} · model {row.model_id.slice(0,8)}</small></div><span>{percent(row.probability)}</span><div><strong>{!outcome?(!row.calendar_id?'Legacy target unbound':'Pending outcome'):outcome.net_return==null?outcome.status:`${(outcome.net_return*100).toFixed(2)}% net`}</strong><small>{outcome?.timing ?? 'Waiting for a completed target session'}</small></div><span>{outcome?.mistake == null?'—':outcome.mistake?'Miss':'Match'}</span></article>;})}
    </section>}
    {tab==='Learning' && <section className="prediction-section"><h2>Evidence before promotion</h2><p>Refresh settles actual outcomes and retrains a candidate. No automatic promotion from one winning day, no profit guarantee.</p>
      <div className="forecast-context"><span>Observed comparisons <strong>{observed.length}</strong></span><span>False positives <strong>{falsePositives}</strong></span><span>Missed winners <strong>{missedWinners}</strong></span><span>Forward comparisons <strong>{observed.filter(item=>item.outcome?.forward).length}</strong></span></div>
      <p className="prediction-note">Error categories count forecast versions at a 50% diagnostic threshold, not independent opportunities or a trading rule. Late-issued and uncertified-calendar comparisons are not forward performance evidence.</p>
      {model ? <>
        <dl className="learning-metrics"><div><dt>Out-of-sample Brier</dt><dd>{metric(model.metrics.brier_score)}</dd></div><div><dt>No-skill Brier</dt><dd>{metric(model.metrics.prevalence_brier)}</dd></div><div><dt>Precision at k</dt><dd>{metric(model.metrics.precision_at_k)}</dd></div><div><dt>Prior-return baseline</dt><dd>{metric(model.metrics.prior_return_precision_at_k)}</dd></div><div><dt>Mean paper net return</dt><dd>{typeof model.metrics.mean_net_return==='number'?percent(model.metrics.mean_net_return):'Unavailable'}</dd></div><div><dt>Reference max drawdown</dt><dd>{typeof model.metrics.maximum_drawdown==='number'?percent(model.metrics.maximum_drawdown):'Unavailable'}</dd></div><div><dt>Observed test rows</dt><dd>{String(model.metrics.sample_count ?? 'Unavailable')}</dd></div></dl>
        <p className="split-timeline">Train ends <strong>{model.train_end}</strong> · calibration starts <strong>{model.validation_start}</strong> · test starts <strong>{model.test_start}</strong>. Purged boundaries; no shuffled rows.</p>
        <p>{String(model.metrics.risk_basis ?? 'Account risk is not validated.')}</p>
        <p>Calendar: {model.calendar_source}</p><p>Promotion: <strong>{model.promotion.replaceAll('_',' ')}</strong>. Research candidates are not validated trading signals.</p>
        <ul>{model.limitations.map(value=><li key={value}>{value}</li>)}</ul>
      </> : <p>No evaluated model yet. A missing model never becomes a made-up probability.</p>}
      <h3>Model journal</h3>{state?.models.filter(item=>item.kind===kind && (item.horizon_sessions ?? 1)===horizon).map(item=><div className="model-journal" key={item.model_id}><strong>{item.model_id.slice(0,12)}</strong><span>{item.as_of}</span><span>{item.promotion.replaceAll('_',' ')}</span></div>)}
      {!demo && !selectedCash && <p className="prediction-note">For a scheduled local refresh: <code>python -m alphasentry.prediction_service</code>. API must have permitted data access. The job never places orders.</p>}
    </section>}
    </>}
  </section>;
}
