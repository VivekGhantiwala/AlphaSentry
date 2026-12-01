import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {CashStudy} from '../CashStudy';
import {InstrumentSearch} from '../../instruments/InstrumentSearch';
import {PredictionWorkspace} from '../../predictions/PredictionWorkspace';
import {analysis,disclaimer,instrument} from './fixtures';
vi.mock('../AnalysisChart',()=>({AnalysisChart:({basis}:{basis:string})=><p>{basis} daily history</p>}));
afterEach(()=>vi.unstubAllGlobals());

it('opens a mover on its ranked session, not the current chart cutoff',async()=>{
  const {CashMovers}=await import('../CashMovers');const open=vi.fn(async()=>{});
  vi.stubGlobal('fetch',vi.fn(async()=>Response.json({session:'2026-11-27',previous_session:'2026-11-26',members:500,covered:1,advances:1,declines:0,unchanged:0,gainers:[{symbol:instrument.id,previous_close:100,close:105,change_pct:5}],losers:[]})));
  render(<CashMovers active onAnalyze={open}/>);
  fireEvent.click(await screen.findByRole('button',{name:instrument.id}));
  expect(open).toHaveBeenCalledWith(instrument.id,'2026-11-27');
});

it('shows provider OHLC on Sunday without an adjusted score or invented catalyst', async()=>{
  const asOf='2026-11-29', reply={symbol:instrument.id,as_of:asOf,last_session:'2026-11-27',source:'Synthetic transport',price_adjustment:'Provider OHLC; split/bonus basis unverified',basis:'provider_reported',bars:analysis.bars.slice(-5),indicators:{},indicator_notes:{sma_200:{reason:'insufficient_data'}},notes:[],adjusted_analysis:null,why:{intraday_pct:1,move_pct:null,note:'Reference unavailable',catalysts:'News and filings not checked; no cause established.'},disclaimer};
  vi.stubGlobal('fetch',vi.fn(async()=>Response.json(reply)));
  render(<CashStudy active instrument={instrument} asOf={asOf} theme="dark" message="" onOpenChart={()=>{}}/>);
  expect(await screen.findByText('2026-11-27')).toBeVisible();expect(screen.getByText('Provider-reported daily history')).toBeVisible();
  expect(screen.getByText(/News and filings not checked/)).toBeVisible();expect(screen.queryByRole('heading',{name:/Technical Score/})).toBeNull();
});

it('loads another catalog page only when requested and keeps both results',async()=>{
  const fetcher=vi.fn(async(url:RequestInfo|URL)=>Response.json(String(url).includes('cursor=1')?{items:[{...instrument,id:'NSE:SECOND',symbol:'SECOND'}],next_cursor:null}:{items:[instrument],next_cursor:'1'}));vi.stubGlobal('fetch',fetcher);
  render(<InstrumentSearch onSelect={()=>{}}/>);fireEvent.click(await screen.findByRole('button',{name:'Load more instruments'}));
  expect(await screen.findByRole('button',{name:/NSE:SECOND/})).toBeVisible();expect(screen.getByRole('button',{name:/NSE:ALPHA/})).toBeVisible();expect(fetcher).toHaveBeenCalledTimes(2);
});

it('reads only saved records on entry; explicit research identifies a single stock and horizon',async()=>{
  const posts:unknown[]=[];const empty={predictions:[],models:[],outcomes:[],metadata:{},running:false};
  vi.stubGlobal('fetch',vi.fn(async(url:RequestInfo|URL,init?:RequestInit)=>{if(init?.method==='POST')posts.push(JSON.parse(String(init.body)));return Response.json(empty);}));
  render(<PredictionWorkspace active selectedCash analysisAsOf="2026-11-27" selectedInstrument={instrument} onOpenInstrument={async()=>{}}/>);
  await screen.findByText('No research run yet');expect(posts).toEqual([]);expect(screen.queryByText(/Daily learning:/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Run research for NSE:ALPHA'}));await waitFor(()=>expect(posts).toEqual([{kind:'cash',symbols:['NSE:ALPHA'],horizon_sessions:1,as_of:'2026-11-27'}]));
});


it('forbids starting an undated study or racing the saved-record load',async()=>{
  let finish!:()=>void;const empty={predictions:[],models:[],outcomes:[],metadata:{},running:false};
  const fetcher=vi.fn(()=>new Promise<Response>(resolve=>{finish=()=>resolve(Response.json(empty));}));vi.stubGlobal('fetch',fetcher);
  const props={active:true,selectedCash:true,selectedInstrument:instrument,onOpenInstrument:async()=>{}};
  const {rerender}=render(<PredictionWorkspace {...props} analysisAsOf="2026-11-27"/>);
  const button=screen.getByRole('button',{name:'Run research for NSE:ALPHA'});expect(button).toBeDisabled();
  finish();await screen.findByText('No research run yet');expect(button).toBeEnabled();
  rerender(<PredictionWorkspace {...props} analysisAsOf=""/>);expect(button).toBeDisabled();fireEvent.click(button);expect(fetcher).toHaveBeenCalledTimes(1);
});

it('uses cash and NSE filters when a late profile response hides other choices',async()=>{
  const search=vi.fn(async()=>[instrument]);const {rerender}=render(<InstrumentSearch onSelect={()=>{}} search={search}/>);
  await screen.findByRole('button',{name:/NSE:ALPHA/});fireEvent.change(screen.getByLabelText('Instrument type'),{target:{value:'option'}});
  await waitFor(()=>expect(search).toHaveBeenLastCalledWith('',expect.any(AbortSignal),{kind:'option',exchange:''}));
  rerender(<InstrumentSearch cashOnly onSelect={()=>{}} search={search}/>);
  await waitFor(()=>expect(search).toHaveBeenLastCalledWith('',expect.any(AbortSignal),{kind:'cash',exchange:'NSE'}));
});


it('follows visible minutes only after opt-in, stops on failure and ignores a late reply',async()=>{
  const {MinuteMonitor}=await import('../../charts/MinuteMonitor');
  const {act}=await import('@testing-library/react');const day='2026-11-27';let finish!:(value:Response)=>void;
  const pending=new Promise<Response>(r=>{finish=r;});const fetcher=vi.fn().mockResolvedValueOnce(Response.json({symbol:instrument.id,session:day,bars:[{...analysis.bars[0],forming:true}],source:'Synthetic minute source',retrieved_at:day+'T10:00:00+05:30'})).mockResolvedValueOnce(Response.json({detail:'Fixture cooldown'},{status:503})).mockReturnValueOnce(pending);
  vi.stubGlobal('fetch',fetcher);vi.useFakeTimers();
  try{const view=render(<MinuteMonitor key="first" symbol={instrument.id} session={day}/>);
    expect(fetcher).not.toHaveBeenCalled();await act(async()=>{fireEvent.click(screen.getByRole('button',{name:/Follow today/}));});
    expect(screen.getByText(/Possibly forming/)).toBeVisible();await act(async()=>{await vi.advanceTimersByTimeAsync(60000);});
    expect(screen.getByText('Fixture cooldown')).toBeVisible();await act(async()=>{await vi.advanceTimersByTimeAsync(120000);});expect(fetcher).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByRole('button',{name:/Follow today/}));view.rerender(<MinuteMonitor key="second" symbol="NSE:OTHER" session={day}/>);
    await act(async()=>{finish(Response.json({symbol:instrument.id,session:day,bars:analysis.bars,source:'Late reply'}));});expect(screen.queryByText(/Late reply/)).toBeNull();expect(fetcher).toHaveBeenCalledTimes(3);
  }finally{vi.useRealTimers();}
});


it('does not substitute the latest candle for an inspected minute removed by a correction',async()=>{
 const {CashPriceChart}=await import('../../charts/CashPriceChart');const start=Date.parse('2026-11-27T10:00:00+05:30')/1000;
 const bars=[0,1,2].map((i)=>({...analysis.bars[i],time:start+i*60}));const props={symbol:instrument.id,intraday:true,basis:'Fixture'};
 const view=render(<CashPriceChart {...props} bars={bars}/>);fireEvent.keyDown(screen.getByRole('group',{name:'Inspect candle'}),{key:'ArrowLeft'});
 expect(screen.getByLabelText('Inspected close')).toHaveTextContent('81');view.rerender(<CashPriceChart {...props} bars={[bars[0],bars[2]]}/>);
 expect(screen.getByText(/No observation.*10:01/)).toBeVisible();expect(screen.queryByLabelText('Inspected close')).toBeNull();
});
