import {useEffect,useState} from 'react';
import {readMinutes,type MinuteSnapshot} from '../../api/client';
import {CashPriceChart} from './CashPriceChart';
import {stamp} from './cashPlot';
export function MinuteMonitor({symbol,session}:{symbol:string;session:string}){
  const [follow,setFollow]=useState(false),[data,setData]=useState<MinuteSnapshot>(),[note,setNote]=useState('Not following. Daily history remains completed-session data.');
  useEffect(()=>{if(!follow)return;const ctrl=new AbortController();let timer:ReturnType<typeof setTimeout>;
    const halt=(reason:string)=>{ctrl.abort();clearTimeout(timer);setNote(reason);setFollow(false);};
    const hidden=()=>{if(document.hidden)halt('Paused while page was hidden. Start Follow to resume.');};
    async function tick(){if(document.hidden){hidden();return;}try{const r=await readMinutes(symbol,session,ctrl.signal);if(ctrl.signal.aborted)return;
      if(r.symbol!==symbol||r.session!==session||!r.bars.length)throw new Error('Minute observation does not match this selection.');
      setData(r);if(r.stale){halt('Last reported minute is stale. Follow stopped.');return;}
      setNote('Following · one snapshot per minute, not tick streaming.');timer=setTimeout(tick,60000);
    }catch(e){if(!ctrl.signal.aborted)halt(e instanceof Error?e.message:'Minute read unavailable.');}}
    document.addEventListener('visibilitychange',hidden);void tick();return()=>{ctrl.abort();clearTimeout(timer);document.removeEventListener('visibilitychange',hidden);};
  },[follow,symbol,session]);
  const last=data?.bars.at(-1);return <section className="cash-feed" aria-label="Today minute monitor"><button className="secondary-button" aria-pressed={follow} onClick={()=>{if(follow){setFollow(false);setNote('Paused by you.');}else{setNote('Checking NSE exchange status…');setFollow(true);}}}>{follow?'Stop following':'Follow today · 1 minute'}</button><p role="status">{note}</p>{data && last && <><p>{data.source} · {last.forming?'Possibly forming':'Elapsed minute'} {stamp(last.time,true)} IST · Retrieved {stamp(Date.parse(data.retrieved_at)/1000,true)} IST.</p><CashPriceChart intraday basis="Provider-reported" bars={data.bars} symbol={symbol}/></>}</section>;
}
