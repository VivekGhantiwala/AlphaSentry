import { useEffect,useRef,useState } from 'react';
import { estimateForecastSize,type ForecastRow,type RiskSizeResponse } from '../../api/client';
const money=(value:number)=>`₹${value.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}`;

export function ForecastRiskPlan({forecast}:{forecast:ForecastRow}) {
  const [capital,setCapital]=useState('');
  const [risk,setRisk]=useState('1');
  const [result,setResult]=useState<{id:string;data:RiskSizeResponse}>();
  const [working,setWorking]=useState(false);
  const [error,setError]=useState('');
  const request=useRef<AbortController|null>(null);
  useEffect(()=>{setResult(undefined);setError('');return()=>request.current?.abort();},[forecast.id]);
  const plan=forecast.risk_plan;
  if(!plan)return <p className="risk-plan-missing">No frozen risk plan for this record. Refresh research to calculate levels from its own cutoff.</p>;
  const view=result?.id===forecast.id?result.data:undefined;
  return <div className="forecast-risk-plan">
    <div className="plan-caption"><strong>Plan the risk first</strong><span>Reference close on {plan.as_of}, not a live entry</span></div>
    <dl className="risk-levels">
      <div className="entry-level"><dt>Entry reference</dt><dd>{money(plan.entry)}</dd><small>Recheck actual price</small></div>
      <div className="stop-level"><dt>Stop-loss</dt><dd>{money(plan.stop_loss)}</dd><small>Trigger, not guaranteed fill</small></div>
      {plan.targets.map((target,index)=><div key={index}><dt>Target {index+1}</dt><dd>{money(target)}</dd><small>{index+1}R before costs{index===2?' · stretch':''}</small></div>)}
    </dl>
    <p className="risk-scenario-note">Targets are scenarios, not model forecast prices. 1R is entry minus stop per unit before fees—not a guaranteed maximum loss. Stop execution is not backtested by the displayed probability.</p>
    <div className="risk-context-line"><span>Risk per unit <strong>{money(plan.risk_per_unit)}</strong></span><span>Assumed round-trip cost <strong>{money(plan.estimated_cost_per_unit)}</strong></span></div>
    <details className="plan-assumptions"><summary>What could invalidate this plan?</summary>
      <p>{plan.atr_multiplier} × 14-session mean true range. Heuristic levels, not optimized stop placement.</p>
      <p>Prior support {money(plan.support)} · prior resistance {money(plan.resistance)}.</p>
      <ul>{plan.warnings.map((warning,index)=><li key={index}>{warning}</li>)}</ul>
      <p>The model tests open-to-horizon-close returns—not which target or stop was hit first.</p>
    </details>
    {forecast.kind==='cash' && <details className="size-calculator"><summary>Example sizing</summary>
      <p>Use hypothetical capital. Nothing is linked to a broker or stored as an account balance.</p>
      <form onSubmit={async event=>{
        event.preventDefault();if(working)return;
        const controller=new AbortController();request.current=controller;setWorking(true);setError('');setResult(undefined);
        try{const value=await estimateForecastSize(forecast.id,Number(capital),Number(risk),controller.signal,forecast.source_profile==='upstox-research'?forecast.symbol:undefined);if(!controller.signal.aborted)setResult({id:forecast.id,data:value});}
        catch(e){if(!controller.signal.aborted)setError(e instanceof Error?e.message:'Size estimate unavailable.');}
        finally{if(!controller.signal.aborted)setWorking(false);}
      }}>
        <label>Example capital (₹)<input type="number" min="1" max="10000000000" step="1" required placeholder="e.g. 10000" value={capital} onChange={event=>setCapital(event.target.value)}/></label>
        <label>Risk budget (%)<input type="number" min="0.1" max="5" step="0.1" required value={risk} onChange={event=>setRisk(event.target.value)}/></label>
        <button className="secondary-button" disabled={working || !capital}>{working?'Calculating…':'Estimate size'}</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {view && <div className="size-result" role="status"><strong>{view.quantity} {view.quantity===1?'share':'shares'}</strong>
        <span>Modeled loss {money(view.modeled_loss)} / budget {money(view.risk_budget)}</span><p>{view.warning}</p></div>}
    </details>}
  </div>;
}
