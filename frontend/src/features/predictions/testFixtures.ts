import type { ForecastRow, StockContextResponse } from '../../api/client';
export const forecast: ForecastRow = {
  id:'a'.repeat(32),symbol:'NSE:INFY',kind:'cash',as_of:'2026-11-12',issued_at:'2026-11-13T02:00:00Z',
  model_id:'m1',probability:.625,cost_bps:20,source_hash:'test',calendar_id:'c1',calendar_verified:false,
  horizon_sessions:1,horizon:'next reference exchange session open-to-close',target_session:null,entry_session:null,status:'research_only',return_basis:'notional',evidence:[],
  risk_plan:{kind:'cash',as_of:'2026-11-12',horizon_sessions:1,entry:100,entry_is_reference:true,stop_loss:94,
    targets:[106,112,118],targets_are_scenarios:true,atr:4,atr_multiplier:1.5,method:'Test mean true range',
    risk_per_unit:6,estimated_cost_per_unit:.2,support:98,resistance:102,volume_ratio:1,gap_return:0,
    previous_return:.02,trend_20:'Above average',candles:['Close near session high'],warnings:['Test scenario only.']},
};
export const context: StockContextResponse = {
  symbol:'NSE:INFY',company:'Infosys Limited',requested_as_of:'2026-11-12',price_as_of:'2026-11-12',
  technical:{status:'available',reason:null,source:'Recorded test bars',as_of:'2026-11-12',price:100,
    previous_return:.02,volume_ratio:1.5,candles:['Close near session high'],support:98,resistance:102,atr:4,trend_20:'Above average'},
  fundamentals:{status:'available',source:'Statement fixture',fetched_at:'2026-11-13T00:00:00Z',publication_time_verified:false,
    facts:[{key:'TotalRevenue',label:'Annual revenue',value:20_000_000_000,currency:'USD',period_end:'2026-03-31',unit:'currency'}],
    ratios:[{key:'profit_margin',label:'Net profit margin',value:.1,note:'Test aligned year.'}],
    valuation:{pe:null,market_cap:null,reason:'Currency and share basis not verified.'},note:'Test context only.'},
  news:{status:'available',source:'News fixture',fetched_at:'2026-11-13T00:00:00Z',cause_verified:false,
    items:[{title:'Company reports quarterly earnings',url:'https://news.google.com/a',publisher:'Test publisher',published_at:'2026-11-12T08:00:00Z',category:'Earnings'}]},
  warnings:['Context is not a verified cause of a share-price move.'],
};
