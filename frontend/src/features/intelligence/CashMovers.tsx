import {CloseCapture,JournalRow} from './CashReviewActions';
import {useEffect,useState} from 'react';
import {fetchCloseRanking,type CloseRanking} from '../../api/client';
import {signedPercent} from './intelligence';

export function CashMovers({active,onAnalyze}:{active:boolean;onAnalyze:(symbol:string, cutoff:string)=>Promise<void>}) {
  const [review,setReview]=useState('');
  const [data,setData]=useState<CloseRanking>();const [error,setError]=useState('');
  const [side,setSide]=useState<'gainers'|'losers'>('gainers');const [revision,refresh]=useState(0);
  useEffect(()=>{
    if(!active)return;const ctrl=new AbortController();setData(undefined);setError('');
    fetchCloseRanking(ctrl.signal).then(x=>{if(!ctrl.signal.aborted)setData(x);}).catch((e:unknown)=>{if(!ctrl.signal.aborted)setError(e instanceof Error?e.message:'Dated snapshot unavailable.');});
    return()=>ctrl.abort();
  },[active,revision]);
  return <section className="intelligence-page"><header className="intelligence-heading"><div><h1>Market Movers</h1><p>Nifty 500 · completed-session closes, not live quotes</p></div><button onClick={()=>refresh(i=>i+1)}>Read local snapshot</button></header>
    {active && <CloseCapture reload={()=>refresh(i=>i+1)}/>}
    {error && <p role="alert">{error} No market-wide candle download was started.</p>}
    {!error && !data && <p role="status">Reading snapshot…</p>}
    {data && <><h2>{data.archived?'Archived: ':''}{data.previous_session} → {data.session}</h2><p>Ranked among {data.covered} of {data.members} members covered. {data.members-data.covered} excluded or missing.</p><p>{data.advances} advances · {data.declines} declines · {data.unchanged} unchanged</p><p>{data.source} · Membership: {data.membership_source} · Basis: {data.basis}</p>
    <div className="intelligence-actions">{(['gainers','losers'] as const).map(s=><button key={s} aria-pressed={side===s} onClick={()=>setSide(s)}>{s==='gainers'?'Gainers':'Losers'}</button>)}</div>
    {data[side].length ? <div className="table-scroll"><table aria-label={`${side} by completed-session close`}><thead><tr><th>Stock</th><th>Previous close / INR</th><th>Close / INR</th><th>Change</th><th>Journal</th></tr></thead><tbody>{data[side].map(r=><tr key={r.symbol}><td><button onClick={()=>void onAnalyze(r.symbol,data.session)}>{r.symbol}</button></td><td>{r.previous_close}</td><td>{r.close}</td><td>{signedPercent(r.change_pct)}</td><td><button onClick={()=>setReview(r.symbol)}>Review {r.symbol}</button></td></tr>)}</tbody></table></div> : <p>No {side} among covered members.</p>}{active && review && <JournalRow key={review+data.snapshot_id} snapshotId={data.snapshot_id} symbol={review} session={data.session}/>}</>}
  </section>;
}
