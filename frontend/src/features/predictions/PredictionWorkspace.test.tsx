import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { PredictionWorkspace } from './PredictionWorkspace';
const empty = { predictions:[], outcomes:[], models:[], metadata:{}, running:false };
afterEach(()=>vi.unstubAllGlobals());
it('shows explicit real-model gates and never invents predictions', async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify(empty))));
  render(<PredictionWorkspace selectedInstrument={{id:'NSE:INFY',exchange:'NSE',symbol:'INFY',name:'Infosys',kind:'cash'}} onOpenInstrument={async()=>{}}/>);
  expect(await screen.findByText(/No research run yet/)).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Options',exact:true}));
  expect(screen.getByText(/Actual contract history required/)).toBeVisible();
  expect(screen.queryByText(/90%/)).not.toBeInTheDocument();
});
it('renders exact saved forecasts and separates them from forward validation', async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({...empty,
    predictions:[{id:'p1',symbol:'NSE:INFY',kind:'cash',as_of:'2026-11-03',issued_at:'2026-11-04T08:00:00Z',model_id:'m1',probability:.625,cost_bps:20,source_hash:'h',calendar_id:'c1',target_session:null,status:'research_only',calendar_verified:false,evidence:[]}],
    metadata:{cash:{status:'ready',as_of:'2026-11-03',model_id:'m1',covered_count:1,requested_count:1,gainers:[],errors:[]}}
  }))));
  render(<PredictionWorkspace selectedInstrument={{id:'NSE:INFY',exchange:'NSE',symbol:'INFY',name:'Infosys',kind:'cash'}} onOpenInstrument={async()=>{}}/>);
  expect(await screen.findByText('62.5%')).toBeVisible();
  expect(screen.getByText(/Experimental research/)).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'History',exact:true}));
  expect(screen.getByText(/Pending outcome/)).toBeVisible();
});

it('clears old forecasts when the Prediction view reopens with an unavailable API', async()=>{
  const saved={...empty,predictions:[{id:'p1',symbol:'NSE:INFY',kind:'cash',as_of:'2026-11-03',issued_at:'2026-11-04T08:00:00Z',model_id:'m1',probability:.625,cost_bps:20,source_hash:'h',calendar_id:'c1',target_session:null,evidence:[]}],
    metadata:{cash:{status:'ready',as_of:'2026-11-03',model_id:'m1',covered_count:1,requested_count:1,gainers:[],errors:[]}}};
  const fetcher=vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(saved))).mockRejectedValue(new Error('offline'));
  vi.stubGlobal('fetch',fetcher);
  const props={selectedInstrument:{id:'NSE:INFY' as const,exchange:'NSE' as const,symbol:'INFY',name:'Infosys',kind:'cash' as const},onOpenInstrument:async()=>{}};
  const {rerender}=render(<PredictionWorkspace {...props} active/>);
  expect(await screen.findByText('62.5%')).toBeVisible();
  rerender(<PredictionWorkspace {...props} active={false}/>);
  rerender(<PredictionWorkspace {...props} active/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('Prediction API unavailable');
  expect(screen.queryByText('62.5%')).not.toBeInTheDocument();
});

it('a failed running-job poll releases controls and permits a manual status reload', async()=>{
  vi.useFakeTimers();
  try {
    const fetcher=vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({...empty,running:true})))
      .mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(new Response(JSON.stringify(empty)));
    vi.stubGlobal('fetch',fetcher);
    render(<PredictionWorkspace selectedInstrument={{id:'NSE:INFY',exchange:'NSE',symbol:'INFY',name:'Infosys',kind:'cash'}} onOpenInstrument={async()=>{}}/>);
    await act(async()=>{await Promise.resolve();});
    expect(screen.getByRole('button',{name:'Refresh research',exact:true})).toBeDisabled();
    await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});
    expect(screen.getByRole('alert')).toHaveTextContent('Status connection lost');
    expect(screen.getByRole('button',{name:'Refresh research',exact:true})).not.toBeDisabled();
    await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Reload records'}));});
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledTimes(3);
  } finally {vi.useRealTimers();}
});

it('starts beginner-first with readable evidence and frozen entry stop targets',async()=>{
  const {forecast}=await import('./testFixtures');
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({...empty,predictions:[{...forecast,evidence:[{feature:'return_20',value:.125,contribution:.1}]}],metadata:{cash:{status:'ready',as_of:forecast.as_of,model_id:'m1',requested_count:1,covered_count:1}}}))));
  render(<PredictionWorkspace selectedInstrument={{id:'NSE:INFY',exchange:'NSE',symbol:'INFY',name:'Infosys',kind:'cash'}} onOpenInstrument={async()=>{}}/>);
  expect(await screen.findByText('62.5%')).toBeVisible();
  expect(screen.getByRole('button',{name:'Beginner',exact:true})).toHaveAttribute('aria-pressed','true');
  expect(screen.getByText('20-session price change')).toBeVisible();
  expect(screen.getByText('12.5%')).toBeVisible();
  expect(screen.getByText('Stop-loss')).toBeVisible();
  expect(screen.getByText('₹118.00')).toBeVisible();
});

it('horizon tabs never show next-session forecasts as week forecasts',async()=>{
  const {forecast}=await import('./testFixtures');
  const week={...forecast,id:'b'.repeat(32),model_id:'m5',horizon_sessions:5,probability:.75,risk_plan:{...forecast.risk_plan!,horizon_sessions:5,stop_loss:92,targets:[108,116,124]}};
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({...empty,predictions:[forecast,week],metadata:{cash:{status:'ready',as_of:forecast.as_of,model_id:'m1'},'cash:5':{status:'ready',as_of:forecast.as_of,model_id:'m5'}}}))));
  render(<PredictionWorkspace selectedInstrument={{id:'NSE:INFY',exchange:'NSE',symbol:'INFY',name:'Infosys',kind:'cash'}} onOpenInstrument={async()=>{}}/>);
  expect(await screen.findByText('62.5%')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:/1 week/}));
  expect(screen.getByText('75.0%')).toBeVisible();
  expect(screen.queryByText('62.5%')).not.toBeInTheDocument();
  expect(screen.getByText('₹92.00')).toBeVisible();
});

it('refresh sends selected horizon instead of silently requesting tomorrow',async()=>{
  const fetcher=vi.fn(async(_input:RequestInfo|URL,_init?:RequestInit)=>new Response(JSON.stringify(empty)));
  vi.stubGlobal('fetch',fetcher);
  render(<PredictionWorkspace selectedInstrument={{id:'NSE:INFY',exchange:'NSE',symbol:'INFY',name:'Infosys',kind:'cash'}} onOpenInstrument={async()=>{}}/>);
  await screen.findByText(/No research run yet/);
  fireEvent.click(screen.getByRole('button',{name:/1 month/}));
  fireEvent.click(screen.getByRole('button',{name:'Refresh research',exact:true}));
  await act(async()=>{await Promise.resolve();});
  const call=fetcher.mock.calls.find(item=>item[0]==='/api/predictions/refresh');
  expect(JSON.parse(call![1]!.body as string).horizon_sessions).toBe(21);
});
