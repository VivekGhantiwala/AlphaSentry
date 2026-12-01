import {CandlestickSeries,ColorType,createChart,HistogramSeries,LineSeries,type Time,type UTCTimestamp} from 'lightweight-charts';
import type {Bar} from '../../domain/market';
import {labelChartImage} from './chartImage';
const date=new Intl.DateTimeFormat('en-IN',{day:'2-digit',month:'short',year:'numeric',timeZone:'Asia/Kolkata'});
const clock=new Intl.DateTimeFormat('en-IN',{hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:'Asia/Kolkata'});
export const stamp=(t:number,minutes:boolean)=>date.format(t*1000)+(minutes?' '+clock.format(t*1000):'');
const ts=(t:number)=>t as UTCTimestamp;
const same=(a:Bar,b:Bar)=>a.time===b.time && a.open===b.open && a.high===b.high && a.low===b.low && a.close===b.close && a.volume===b.volume;
export function cashPlot(el:HTMLElement,symbol:string,minutes:boolean,inspect:(t:number)=>void,windowChanged:(v:string)=>void){
  const token=(k:string)=>getComputedStyle(el).getPropertyValue('--'+k).trim()||'#808080';
  const chart=createChart(el,{width:el.clientWidth,height:el.clientHeight,layout:{background:{type:ColorType.Solid,color:token('surface')},textColor:token('muted')},grid:{vertLines:{visible:false},horzLines:{color:token('grid')}},timeScale:{timeVisible:minutes,secondsVisible:false,shiftVisibleRangeOnNewBar:true,tickMarkFormatter:(t:Time)=>typeof t==='number'?(minutes?clock:date).format(t*1000):null},localization:{timeFormatter:(t:Time)=>typeof t==='number'?stamp(t,minutes):String(t)}});
  const candles=chart.addSeries(CandlestickSeries,{title:'INR',priceLineVisible:false});
  const close=chart.addSeries(LineSeries,{title:'Close / INR',priceLineVisible:false,lineWidth:2});
  const volume=chart.addSeries(HistogramSeries,{title:'Shares',priceFormat:{type:'volume'},priceLineVisible:false},1);
  chart.panes()[0].setStretchFactor(4);
  const appearance=()=>{chart.applyOptions({layout:{background:{type:ColorType.Solid,color:token('surface')},textColor:token('muted')},grid:{horzLines:{color:token('grid')}}});candles.applyOptions({upColor:token('surface'),borderUpColor:token('rise'),wickUpColor:token('rise'),downColor:token('fall'),borderDownColor:token('fall'),wickDownColor:token('fall')});close.applyOptions({color:token('ink')});volume.applyOptions({color:token('muted')});};
  appearance();const theme=new MutationObserver(appearance);theme.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
  let pinned=false;
  const hold=(value:boolean)=>{pinned=value;chart.timeScale().applyOptions({shiftVisibleRangeOnNewBar:!value});};
  chart.subscribeCrosshairMove(e=>{if(e.sourceEvent && typeof e.time==='number'){hold(e.time!==last.at(-1)?.time);inspect(e.time);}});
  chart.timeScale().subscribeVisibleTimeRangeChange(r=>{if(r && typeof r.from==='number' && typeof r.to==='number')windowChanged(`${stamp(r.from,minutes)} – ${stamp(r.to,minutes)} IST`);});
  let last:Bar[]=[];
  function update(next:Bar[],line:boolean){
    candles.applyOptions({visible:!line});close.applyOptions({visible:line});if(last===next)return;
    const tail=last.length>0 && next.length>=last.length && last[last.length-1].time===next[last.length-1].time && last.slice(0,-1).every((b,i)=>same(b,next[i]));
    const rows:{time:UTCTimestamp;bar?:Bar}[]=[];
    for(let i=tail?last.length-1:0;i<next.length;i++){
      const b=next[i];if(minutes && i && (!tail || i>=last.length))for(let t=next[i-1].time+60;t<b.time;t+=60)rows.push({time:ts(t)});
      rows.push({time:ts(b.time),bar:b});
    }
    const prices=rows.map(({time,bar})=>bar?{...bar,time}:{time});const closes=rows.map(({time,bar})=>bar?{time,value:bar.close}:{time});const volumes=rows.map(({time,bar})=>bar?{time,value:bar.volume}:{time});
    const held=tail && pinned?chart.timeScale().getVisibleLogicalRange():null;
    if(tail){prices.forEach(v=>candles.update(v));closes.forEach(v=>close.update(v));volumes.forEach(v=>volume.update(v));}
    else{const range=last.length?chart.timeScale().getVisibleRange():null;candles.setData(prices);close.setData(closes);volume.setData(volumes);if(range && next.length)chart.timeScale().setVisibleRange(range);else if(next.length)chart.timeScale().setVisibleLogicalRange({from:Math.max(0,rows.length-60)-.5,to:rows.length+1});}
    if(held)chart.timeScale().setVisibleLogicalRange(held);
    last=next;labelChartImage(el,`${symbol} price and volume, ${stamp(next[0]?.time??0,minutes)} to ${stamp(next.at(-1)?.time??0,minutes)} IST`);
  }
  return {update,hold,latest:()=>{hold(false);chart.timeScale().scrollToRealTime();},resize:()=>chart.resize(el.clientWidth,el.clientHeight),range:(n:number)=>{if(n && last.length>1)chart.timeScale().setVisibleRange({from:ts(last[Math.max(0,last.length-n)].time),to:ts(last[last.length-1].time)});else chart.timeScale().fitContent();},dispose:()=>{theme.disconnect();chart.remove();}};
}
