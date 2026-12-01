import { useEffect, useRef, useState } from 'react';
import { CandlestickSeries, ColorType, createChart, HistogramSeries, LineSeries, LineStyle, type IChartApi, type ISeriesApi, type Time, type UTCTimestamp, type IRange } from 'lightweight-charts';
import type { AnalysisResponse } from '../../api/client';

import { labelChartImage, sessionRange } from '../charts/chartImage';

const PANE_NAMES = ['Candles / INR', 'RSI 14 / index', 'MACD / INR', 'Volume / shares', 'OBV / signed shares'];
type ChartData=Pick<AnalysisResponse,'symbol'|'bars'|'indicators'>;
const LINES = [
  ['ema_20','EMA 20',0,LineStyle.Solid],['sma_50','SMA 50',0,LineStyle.Dashed],
  ['bb_upper','Bollinger upper',0,LineStyle.Dotted],['bb_middle','Bollinger middle',0,LineStyle.Dashed],['bb_lower','Bollinger lower',0,LineStyle.Dotted],
  ['rsi_14','RSI 14 / index',1,LineStyle.Solid],['macd','MACD / INR',2,LineStyle.Solid],['macd_signal','MACD signal / INR',2,LineStyle.Dashed],['obv','OBV / signed shares',4,LineStyle.Solid],
] as const;
type Overlay='ema_20'|'sma_50'|'bollinger'|'none';
type Native = {chart:IChartApi;candles:ISeriesApi<'Candlestick'>;volume:ISeriesApi<'Histogram'>;histogram:ISeriesApi<'Histogram'>;lines:Map<string,ISeriesApi<'Line'>[]>;setLines:(data?:ChartData)=>void;appearance:()=>void;resize:()=>void;labelPanes:()=>void};
const number=(value:number|null|undefined)=>value==null?'Unavailable':value.toLocaleString('en-IN',{maximumFractionDigits:2});
const date=(time:number)=>new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',year:'numeric',month:'short',day:'2-digit'}).format(new Date(time*1000));

export function AnalysisChart({data,active,theme,basis='Adjusted',grouped=false}:{data?:ChartData;active:boolean;theme:'dark'|'light';basis?:'Adjusted'|'Provider-reported';grouped?:boolean}) {
  const host=useRef<HTMLDivElement>(null);const native=useRef<Native|null>(null);
  const [overlay,setOverlay]=useState<Overlay>('ema_20');const [readout,setReadout]=useState('Move crosshair to inspect a session, or use the daily table.');
  const ranges=useRef(new Map<string,IRange<Time>>());const lastSymbol=useRef<string | undefined>(undefined);
  const hadData=useRef(false);const selectedOverlay=useRef(overlay);
  const imageIdentity = useRef(data);
  imageIdentity.current = data;
  useEffect(()=>{
    const container=host.current!;
    const token=(name:string)=>getComputedStyle(container).getPropertyValue(`--${name}`).trim() || '#808080';
    const chart=createChart(container,{width:Math.max(container.clientWidth,1),height:850,layout:{background:{type:ColorType.Solid,color:token('surface')},textColor:token('muted'),fontFamily:'Manrope, sans-serif',panes:{separatorColor:token('line'),separatorHoverColor:token('muted')}},grid:{vertLines:{color:token('grid')},horzLines:{color:token('grid')}},leftPriceScale:{visible:false},rightPriceScale:{borderColor:token('line')},timeScale:{borderColor:token('line')},crosshair:{mode:1}});
    const candles=chart.addSeries(CandlestickSeries,{title:`${basis} close / INR`,upColor:token('surface'),downColor:token('fall'),wickUpColor:token('rise'),wickDownColor:token('fall'),borderUpColor:token('rise'),borderDownColor:token('fall')},0);
    const lines=new Map<string,ISeriesApi<'Line'>[]>();
    const names=new Map<ISeriesApi<'Line'|'Candlestick'|'Histogram'>,string>([[candles,'OHLC / INR']]);
    // Monochrome identity with line patterns: brand blue fails the dark categorical gate.
    // One price-overlay family at a time; no new hues or status colors masquerade as identity.
    const addLine=([key,title,pane,lineStyle]:typeof LINES[number])=>{
      const series=chart.addSeries(LineSeries,{title,lineWidth:2,lineStyle,color:token('ink'),priceLineVisible:false,lastValueVisible:true,visible:pane!==0 || key===selectedOverlay.current || (selectedOverlay.current==='bollinger' && key.startsWith('bb_')),...(key==='rsi_14'?{autoscaleInfoProvider:()=>({priceRange:{minValue:0,maxValue:100}})}:{}),...(key==='obv'?{priceFormat:{type:'volume' as const}}:{})},pane);
      names.set(series,title);return series;
    };
    for(const definition of LINES)if(definition[0]!=='obv')lines.set(definition[0],[addLine(definition)]);
    const histogram=chart.addSeries(HistogramSeries,{title:'MACD histogram / INR',color:token('muted'),priceLineVisible:false},2);
    const volume=chart.addSeries(HistogramSeries,{title:'Volume / shares',color:token('muted'),priceFormat:{type:'volume'},priceLineVisible:false},3);
    // Keep one series per indicator even when empty: panes and RSI references must persist.
    lines.set('obv',[addLine(LINES[8])]);
    names.set(volume,'Volume / shares');names.set(histogram,'MACD histogram / INR');
    const thresholds=[30,70].map(price=>lines.get('rsi_14')![0].createPriceLine({price,color:token('muted'),lineWidth:1,lineStyle:LineStyle.Dashed,axisLabelVisible:true,title:`RSI ${price}`}));
    const setLines=(value?:ChartData)=>{
      for(const definition of LINES){
        const runs:{time:UTCTimestamp;value:number}[][]=[];let run:{time:UTCTimestamp;value:number}[]=[];
        // Native whitespace interpolates internally; only separate series truly break the line.
        for(const point of value?.indicators[definition[0]] ?? []){
          if(point.value===null){run=[];continue;}
          if(!run.length)runs.push(run);
          run.push({time:point.time as UTCTimestamp,value:point.value});
        }
        const pool=lines.get(definition[0])!;
        while(pool.length<runs.length)pool.push(addLine(definition));
        while(pool.length>Math.max(1,runs.length)){const removed=pool.pop()!;names.delete(removed);chart.removeSeries(removed);}
        pool.forEach((series,i)=>{
          series.applyOptions({pointMarkersVisible:runs[i]?.length===1,pointMarkersRadius:4,lastValueVisible:i===runs.length-1});
          series.setData(runs[i] ?? []);
        });
      }
    };
    const labelPanes=()=>chart.panes().forEach((pane,i)=>{
      const element=pane.getHTMLElement();
      element?.setAttribute('role','group');
      const name = PANE_NAMES[i];
      element?.setAttribute('aria-label', `${name} pane`);
      const current = imageIdentity.current;
      const interval = sessionRange(current?.bars[0]?.time, current?.bars.at(-1)?.time);
      labelChartImage(element, current ? `${current.symbol} ${name}, loaded sessions ${interval}` : `${name}, no sessions`);
    });
    chart.panes().forEach((pane,i)=>pane.setStretchFactor(i===0?3:1));
    const crosshair:Parameters<IChartApi['subscribeCrosshairMove']>[0]=event=>{
      if(typeof event.time!=='number'){setReadout('Move crosshair to inspect a session, or use the daily table.');return;}
      const values=[date(event.time)];
      for(const [series,title] of names){const point=event.seriesData.get(series);if(!point)continue;if('close' in point)values.push(`O ${number(point.open)} · H ${number(point.high)} · L ${number(point.low)} · C ${number(point.close)}`);else if('value' in point)values.push(`${title}: ${number(point.value)}`);}
      setReadout(values.join(' | '));
    };
    chart.subscribeCrosshairMove(crosshair);
    const appearance=()=>{
      chart.applyOptions({layout:{background:{type:ColorType.Solid,color:token('surface')},textColor:token('muted'),panes:{separatorColor:token('line')}},grid:{vertLines:{color:token('grid')},horzLines:{color:token('grid')}},rightPriceScale:{borderColor:token('line')},timeScale:{borderColor:token('line')}});
      candles.applyOptions({upColor:token('surface'),downColor:token('fall'),wickUpColor:token('rise'),wickDownColor:token('fall'),borderUpColor:token('rise'),borderDownColor:token('fall')});
      for(const pool of lines.values())for(const line of pool)line.applyOptions({color:token('ink')});
      for(const threshold of thresholds)threshold.applyOptions({color:token('muted')});
      histogram.applyOptions({color:token('muted')});volume.applyOptions({color:token('muted')});
    };
    const resize=()=>{if(container.clientWidth>0)chart.resize(container.clientWidth,container.clientHeight || 850);labelPanes();};
    const observer=new ResizeObserver(resize);observer.observe(container);
    // The library can mount pane rows after the first resize, without resizing the host again.
    const paneObserver=new MutationObserver(labelPanes);paneObserver.observe(container,{childList:true,subtree:true});
    const themeObserver=new MutationObserver(appearance);themeObserver.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
    native.current={chart,candles,lines,histogram,volume,setLines,appearance,resize,labelPanes};resize();
    return()=>{paneObserver.disconnect();observer.disconnect();themeObserver.disconnect();chart.unsubscribeCrosshairMove(crosshair);names.clear();lines.clear();native.current=null;chart.remove();};
  },[]);
  useEffect(()=>{native.current?.appearance();native.current?.resize();},[theme,active]);
  useEffect(()=>{
    const controller=native.current;if(!controller)return;
    const {chart,candles,histogram,volume}=controller;
    const range=chart.timeScale().getVisibleRange();
    if(lastSymbol.current && hadData.current && range)ranges.current.set(lastSymbol.current,range);
    candles.setData((data?.bars ?? []).map(({volume:_,...bar})=>({...bar,time:bar.time as UTCTimestamp})));
    volume.setData((data?.bars ?? []).map(bar=>({time:bar.time as UTCTimestamp,value:bar.volume})));
    controller.setLines(data);
    histogram.setData((data?.indicators.macd_histogram ?? []).map(point=>point.value===null?{time:point.time as UTCTimestamp}:{time:point.time as UTCTimestamp,value:point.value}));
    if(data?.bars.length){
      if(lastSymbol.current!==data.symbol || !hadData.current){const saved=ranges.current.get(data.symbol);if(saved)chart.timeScale().setVisibleRange(saved);else chart.timeScale().fitContent();}
      lastSymbol.current=data.symbol;
    }
    controller.labelPanes();
    hadData.current=Boolean(data?.bars.length);setReadout('Move crosshair to inspect a session, or use the daily table.');
  },[data]);
  useEffect(()=>{selectedOverlay.current=overlay;for(const [key,pool] of native.current?.lines ?? [])if(['ema_20','sma_50','bb_upper','bb_middle','bb_lower'].includes(key))for(const series of pool)series.applyOptions({visible:key===overlay || (overlay==='bollinger' && key.startsWith('bb_'))});},[overlay]);
  const [group,chooseGroup]=useState('price');
  const keys=Object.keys(data?.indicators ?? {});
  const groupOf=(k:string)=>/^(sma_|ema_|supertrend|psar)/.test(k)?'trend':/^(rsi_|macd|adx_|.*_di_)/.test(k)?'momentum':/^(atr_|bb_|chandelier)/.test(k)?'volatility':'flow';
  const columns=grouped?keys.filter(k=>groupOf(k)===group):keys;
  const lastValues=keys.map(key=>`${key}: ${number(data?.indicators[key].at(-1)?.value)}`).join(' · ');
  const indicatorLookup=new Map(keys.map(key=>[key,new Map(data?.indicators[key].map(point=>[point.time,point.value]))]));
  return <section className="analysis-chart" aria-label="Server-computed technical charts">
    <div className="analysis-chart-toolbar"><strong>{basis} daily history</strong><div className="intelligence-actions" aria-label="Price overlay (one family at a time)">{([['ema_20','EMA 20 overlay'],['sma_50','SMA 50 overlay'],['bollinger','Bollinger overlay'],['none','No overlay']] as const).map(([value,label])=><button key={value} aria-pressed={overlay===value} onClick={()=>setOverlay(value)}>{label}</button>)}</div></div>
    <div className="analysis-chart-legend" aria-label="Pane names, units and line legend"><span>1 / Candles: hollow rise, filled fall · INR</span><span>Overlay: {overlay==='bollinger'?'·· upper / -- middle / ·· lower Bollinger':overlay==='sma_50'?'-- SMA 50':overlay==='ema_20'?'— EMA 20':'None'}</span><span>2 / RSI 14 · index · references 30 / 70</span><span>3 / MACD — line / -- signal / bars histogram · INR</span><span>4 / Volume bars · shares</span><span>5 / OBV — line · signed shares</span></div>
    <div className="analysis-native-chart" ref={host} aria-label="Five synchronized native chart panes. Daily data table below."/>
    <div className="analysis-chart-readout" aria-label="Crosshair values">{readout}</div>
    <details><summary>Last server indicator values</summary><p>{lastValues || 'Unavailable'}</p></details>
    <details><summary>Daily data table</summary>{grouped && <label>Indicator columns <select value={group} onChange={e=>chooseGroup(e.target.value)}>{['price','trend','momentum','volatility','flow'].map(g=><option key={g} value={g}>{g==='price'?'Price and volume only':g}</option>)}</select></label>}<div className="table-scroll" tabIndex={0} aria-label="Scrollable daily data"><table aria-label={`${basis} daily data and server indicators`}><thead><tr>{['Session (IST)','Open / INR','High / INR','Low / INR','Close / INR','Volume / shares',...columns].map(key=><th key={key} scope="col">{key}</th>)}</tr></thead><tbody>{data?.bars.slice().reverse().map(bar=><tr key={bar.time}><th scope="row">{date(bar.time)}</th>{[bar.open,bar.high,bar.low,bar.close,bar.volume,...columns.map(key=>indicatorLookup.get(key)?.get(bar.time))].map((value,i)=><td key={i}>{number(value)}</td>)}</tr>)}</tbody></table></div></details>
  </section>;
}
