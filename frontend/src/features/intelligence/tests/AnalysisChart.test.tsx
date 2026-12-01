import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { AnalysisChart } from '../AnalysisChart';
import { analysis } from './fixtures';
const native=vi.hoisted(()=>{
  const series: {pane:number;removed?:boolean;options:Record<string,unknown>;setData:ReturnType<typeof vi.fn>;applyOptions:ReturnType<typeof vi.fn>;createPriceLine:ReturnType<typeof vi.fn>}[]=[];
  const scale={getVisibleRange:vi.fn(()=>({from:1790294400,to:1793664000})),setVisibleRange:vi.fn(),fitContent:vi.fn()};
  const api={addSeries:vi.fn((_kind:unknown,options:Record<string,unknown>,pane=0)=>{const s={pane,options,setData:vi.fn(),applyOptions:vi.fn((patch:Record<string,unknown>)=>Object.assign(options,patch)),createPriceLine:vi.fn(()=>({applyOptions:vi.fn()}))};series.push(s);return s;}),removeSeries:vi.fn((s:typeof series[number])=>{s.removed=true;}),panes:vi.fn(()=>Array.from({length:5},()=>({setStretchFactor:vi.fn(),getHTMLElement:vi.fn(()=>null)}))),timeScale:()=>scale,applyOptions:vi.fn(),resize:vi.fn(),remove:vi.fn(),subscribeCrosshairMove:vi.fn(),unsubscribeCrosshairMove:vi.fn()};
  return {series,scale,api,createChart:vi.fn(()=>api)};
});
vi.mock('lightweight-charts',()=>({createChart:native.createChart,ColorType:{Solid:'solid'},CandlestickSeries:'candles',LineSeries:'line',HistogramSeries:'histogram',LineStyle:{Solid:0,Dotted:1,Dashed:2,LargeDashed:3,SparseDotted:4}}));
beforeEach(()=>{native.series.length=0;vi.clearAllMocks();});
it('mounts one native chart with independent RSI MACD volume and OBV panes',()=>{render(<AnalysisChart data={analysis} active theme="dark"/>);expect(native.createChart).toHaveBeenCalledTimes(1);const paneFor=(title:string)=>native.series.find(s=>s.options.title===title)?.pane;expect(paneFor('RSI 14 / index')).toBe(1);expect(paneFor('MACD / INR')).toBe(2);expect(paneFor('Volume / shares')).toBe(3);expect(paneFor('OBV / signed shares')).toBe(4);});
it('keeps RSI reference thresholds inside its index scale',()=>{render(<AnalysisChart data={analysis} active theme="dark"/>);const rsi=native.series.find(s=>s.options.title==='RSI 14 / index');expect(typeof rsi?.options.autoscaleInfoProvider).toBe('function');expect((rsi!.options.autoscaleInfoProvider as ()=>unknown)()).toEqual({priceRange:{minValue:0,maxValue:100}});});
it('passes only server values and omits leading null observations',()=>{render(<AnalysisChart data={analysis} active theme="dark"/>);const ema=native.series.find(s=>s.options.title==='EMA 20');expect(ema?.setData).toHaveBeenCalledWith([{time:1790380800,value:88}]);expect(native.series[0].setData).toHaveBeenCalledWith(analysis.bars.map(({volume:_,...bar})=>bar));});
it('does not recreate or jump range on theme toggle and same-symbol refresh',()=>{const {rerender,unmount}=render(<AnalysisChart data={analysis} active theme="dark"/>);native.scale.fitContent.mockClear();native.scale.setVisibleRange.mockClear();fireEvent.click(screen.getByRole('button',{name:'SMA 50 overlay'}));rerender(<AnalysisChart data={{...analysis,price:101}} active theme="light"/>);expect(native.createChart).toHaveBeenCalledTimes(1);expect(native.scale.fitContent).not.toHaveBeenCalled();expect(native.scale.setVisibleRange).not.toHaveBeenCalled();unmount();expect(native.api.unsubscribeCrosshairMove).toHaveBeenCalled();expect(native.api.remove).toHaveBeenCalledTimes(1);});
it('provides daily data table and textual legend without hover dependency',()=>{render(<AnalysisChart data={analysis} active theme="dark"/>);fireEvent.click(screen.getByText('Daily data table'));expect(screen.getByRole('table',{name:'Adjusted daily data and server indicators'})).toBeVisible();expect(screen.getByText(/RSI.*30.*70/)).toBeVisible();expect(screen.getByText(/OBV.*signed shares/)).toBeVisible();});
it('retains native instance while no data and clears old series',()=>{const {rerender}=render(<AnalysisChart data={analysis} active theme="dark"/>);rerender(<AnalysisChart data={undefined} active={false} theme="dark"/>);expect(native.createChart).toHaveBeenCalledTimes(1);expect(native.series[0].setData).toHaveBeenLastCalledWith([]);});

const points=(values:(number|null)[])=>values.map((value,i)=>({time:analysis.bars[i].time,value}));
const gapped={...analysis,indicators:Object.fromEntries(Object.keys(analysis.indicators).map(key=>[key,points([10,11,null,20,null,30,31])]))};
const liveLines=(title:string)=>native.series.filter(s=>!s.removed && s.options.title===title);
it('disconnects every internal-null line run in its original pane and marks isolated observations',()=>{
  render(<AnalysisChart data={gapped} active theme="dark"/>);
  for(const [title,pane] of [['EMA 20',0],['SMA 50',0],['Bollinger upper',0],['Bollinger middle',0],['Bollinger lower',0],['RSI 14 / index',1],['MACD / INR',2],['MACD signal / INR',2],['OBV / signed shares',4]] as const){
    const runs=liveLines(title);expect(runs).toHaveLength(3);
    expect(runs.map(s=>s.setData.mock.lastCall?.[0])).toEqual([points([10,11]),[{time:analysis.bars[3].time,value:20}],[{time:analysis.bars[5].time,value:30},{time:analysis.bars[6].time,value:31}]]);
    expect(runs.every(s=>s.pane===pane && s.options.lineWidth===2 && s.options.priceLineVisible===false)).toBe(true);
    expect(runs[1].options.pointMarkersVisible).toBe(true);expect(runs[1].options.pointMarkersRadius).toBeGreaterThanOrEqual(4);
    expect(runs.map(s=>s.options.lastValueVisible)).toEqual([false,false,true]);
  }
  expect(native.series.find(s=>s.options.title==='MACD histogram / INR')?.setData).toHaveBeenLastCalledWith(gapped.indicators.macd_histogram.map(p=>p.value===null?{time:p.time}:p));
  expect(screen.getByRole('table').textContent).toContain('Unavailable');
});
it('reuses run series, preserves theme/overlay/readout and clears or removes stale runs through empty and symbol updates',()=>{
  const {rerender,unmount}=render(<AnalysisChart data={gapped} active theme="dark"/>);
  const rsi=liveLines('RSI 14 / index')[0];const original=liveLines('SMA 50');
  fireEvent.click(screen.getByRole('button',{name:'SMA 50 overlay'}));
  rerender(<AnalysisChart data={{...gapped}} active theme="light"/>);
  expect(liveLines('SMA 50')).toEqual(original);expect(original.every(s=>s.options.visible===true && s.applyOptions.mock.calls.some(([o])=>'color' in o))).toBe(true);
  expect(liveLines('EMA 20').every(s=>s.options.visible===false)).toBe(true);
  const crosshair=native.api.subscribeCrosshairMove.mock.calls[0][0];
  act(()=>crosshair({time:analysis.bars[3].time,seriesData:new Map([[liveLines('RSI 14 / index')[1],{time:analysis.bars[3].time,value:20}]])}));
  expect(screen.getByLabelText('Crosshair values')).toHaveTextContent('RSI 14 / index: 20');
  rerender(<AnalysisChart data={{...gapped,symbol:'NSE:BETA',indicators:Object.fromEntries(Object.keys(gapped.indicators).map(key=>[key,points([null,7])]))}} active theme="light"/>);
  for(const title of ['SMA 50','RSI 14 / index','OBV / signed shares'])expect(liveLines(title)).toHaveLength(1);
  expect(liveLines('SMA 50')[0].options.visible).toBe(true);expect(liveLines('SMA 50')[0].setData).toHaveBeenLastCalledWith([{time:analysis.bars[1].time,value:7}]);
  expect(native.api.removeSeries).toHaveBeenCalled();
  rerender(<AnalysisChart data={undefined} active={false} theme="dark"/>);
  for(const s of native.series.filter(s=>!s.removed))expect(s.setData).toHaveBeenLastCalledWith([]);
  expect(screen.getByLabelText('Crosshair values')).not.toHaveTextContent('RSI 14 / index: 20');
  rerender(<AnalysisChart data={{...gapped,indicators:Object.fromEntries(Object.keys(gapped.indicators).map(key=>[key,points([null,null])]))}} active theme="dark"/>);
  expect(liveLines('RSI 14 / index')[0]).toBe(rsi);expect(rsi.createPriceLine).toHaveBeenCalledTimes(2);
  rerender(<AnalysisChart data={gapped} active theme="dark"/>);
  expect(liveLines('SMA 50').every(s=>s.options.visible===true)).toBe(true);
  expect(liveLines('RSI 14 / index')[0]).toBe(rsi);expect(rsi.createPriceLine).toHaveBeenCalledTimes(2);
  expect(native.createChart).toHaveBeenCalledTimes(1);
  unmount();expect(native.api.unsubscribeCrosshairMove).toHaveBeenCalledWith(crosshair);expect(native.api.remove).toHaveBeenCalledTimes(1);
});
it('restores per-symbol ranges after a gap-pool resize and an empty transition',()=>{
  const {rerender}=render(<AnalysisChart data={gapped} active theme="dark"/>);
  rerender(<AnalysisChart data={{...analysis,symbol:'NSE:BETA'}} active theme="dark"/>);
  rerender(<AnalysisChart data={undefined} active={false} theme="dark"/>);
  native.scale.setVisibleRange.mockClear();rerender(<AnalysisChart data={gapped} active theme="dark"/>);
  expect(native.scale.setVisibleRange).toHaveBeenCalledWith({from:1790294400,to:1793664000});
});
