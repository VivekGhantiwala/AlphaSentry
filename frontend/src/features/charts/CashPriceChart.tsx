import {useEffect,useRef,useState} from 'react';
import type {Bar} from '../../domain/market';
import {cashPlot,stamp} from './cashPlot';
const fmt=new Intl.NumberFormat('en-IN',{maximumFractionDigits:2});
export function CashPriceChart({bars,symbol,intraday=false,basis}:{bars:Bar[];symbol:string;intraday?:boolean;basis:string}){
  const host=useRef<HTMLDivElement>(null),api=useRef<ReturnType<typeof cashPlot>|null>(null);
  const [line,setLine]=useState(false),[expanded,expand]=useState(false),[selected,select]=useState<number>(),[table,showTable]=useState(false);
  const [windowText,setWindow]=useState('');
  const hasGap=intraday && bars.some((b,i)=>i>0 && b.time-bars[i-1].time>60), useLine=line && !hasGap;
  const latest=useRef({bars,useLine});latest.current={bars,useLine};
  const idx=bars.findIndex(b=>b.time===selected),inspect=selected===undefined?bars.at(-1):bars[idx];
  useEffect(()=>{const el=host.current!;const resize=()=>{if(!el.clientWidth || !el.clientHeight)return;if(!api.current){api.current=cashPlot(el,symbol,intraday,select,setWindow);api.current.update(latest.current.bars,latest.current.useLine);}else api.current.resize();};const ro=new ResizeObserver(resize);ro.observe(el);resize();return()=>{ro.disconnect();api.current?.dispose();api.current=null;};},[symbol,intraday]);
  useEffect(()=>{api.current?.update(bars,useLine);},[bars,useLine]);
  useEffect(()=>{if(!expanded)return;const esc=(e:KeyboardEvent)=>{if(e.key==='Escape')expand(false);};document.addEventListener('keydown',esc);return()=>document.removeEventListener('keydown',esc);},[expanded]);
  return <section className={'cash-desk'+(expanded?' cash-desk-expanded':'')} aria-label="Cash price chart">
    <header><div><small>{basis} {intraday?'intraday snapshots':'daily history'}</small><h2>{symbol} <span>Price &amp; volume</span></h2></div><button className="secondary-button" onClick={()=>expand(!expanded)}>{expanded?'Restore chart':'Expand chart'}</button></header>
    <div className="cash-desk-tools"><span>Candle interval <b>{intraday?'1 minute':'1 day'}</b></span><div role="group" aria-label="Visible range"><span>Visible range</span>{(intraday?[15,60]:[20,60]).map(n=><button key={n} onClick={()=>api.current?.range(n)}>{n} {intraday?'bars':'sessions'}</button>)}<button onClick={()=>api.current?.range(0)}>All</button></div>{intraday && <button onClick={()=>{select(undefined);api.current?.latest();}}>Latest minute</button>}<div role="group" aria-label="Price style"><button aria-pressed={!useLine} onClick={()=>setLine(false)}>Candles</button><button disabled={hasGap} title={hasGap?'Line withheld across missing minutes':undefined} aria-pressed={useLine} onClick={()=>setLine(true)}>Close line</button></div></div>
    {selected!==undefined && !inspect && <p className="cash-inspector" role="status">No observation at {stamp(selected,intraday)} IST.</p>}
    {inspect && <div className="cash-inspector" role="group" tabIndex={0} aria-label="Inspect candle" onKeyDown={e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();api.current?.hold(true);select(bars[Math.max(0,Math.min(bars.length-1,(idx<0?bars.length-1:idx)+(e.key==='ArrowLeft'?-1:1)))].time);}}}><strong>{stamp(inspect.time,intraday)} IST</strong>{(['open','high','low','close','volume'] as const).map(k=><span key={k}>{k} <b aria-label={'Inspected '+k}>{fmt.format(inspect[k])}</b></span>)}</div>}
    <div className="cash-plot" ref={host}/><footer><b aria-label="Visible window">{windowText}</b> · Price in ₹ · Volume in shares · Hollow rise, filled fall. Drag to pan, pinch to zoom. Use the crosshair, touch, or ← → in the readout.</footer>
    <button className="text-button" aria-expanded={table} onClick={()=>showTable(!table)}>{table?'Hide':'Show'} candle table</button>{table && <div className="table-scroll" tabIndex={0}><table aria-label="Newest candles first"><thead><tr>{['Time / IST','Open / ₹','High / ₹','Low / ₹','Close / ₹','Volume / shares'].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{[...bars].reverse().map(b=><tr key={b.time}><th scope="row">{stamp(b.time,intraday)}</th>{[b.open,b.high,b.low,b.close,b.volume].map((n,i)=><td key={i}>{fmt.format(n)}</td>)}</tr>)}</tbody></table></div>}
  </section>;
}
