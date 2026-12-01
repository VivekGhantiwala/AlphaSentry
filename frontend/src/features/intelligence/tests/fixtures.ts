import type { components } from '../../../api/schema';
import type { Instrument } from '../../../domain/market';

// Independently generated synthetic fixtures. Never a production data fallback.
export const disclaimer = 'Technical projections based on historical price patterns. Not investment\nadvice, not a validated model. Past patterns do not guarantee future results.\nNot affiliated with any broker or exchange.' as const;
export const instrument: Instrument = { id: 'NSE:ALPHA', symbol: 'ALPHA', exchange: 'NSE', name: 'ALPHA SYNTHETIC FIXTURE', kind: 'cash' };
export const stamp = '2026-11-24T15:30:00+05:30';
export const movers: components['schemas']['MoversResponse'] = {
  items: [{symbol:'NSE:ALPHA',ltp:100,change_pct:2.5,volume:10000,data_as_of:stamp}], universe:'nifty 500',
  data_as_of:stamp,data_sources:['SYNTHETIC FIXTURE'],stale:false,market_state:'closed',market_closed:true,
  calendar_uncertain:false,last_completed_session_close:stamp,retrieved_at:stamp,diagnostics:{invalid_rows:0,aggregate_rows:0},error:null,
};
export const summary: components['schemas']['SummaryResponse'] = {
  universe:'nifty 500',advances:200,declines:250,unchanged:50,members:500,nifty_level:null,nifty_change_pct:null,
  market_regime:{state:'unavailable',as_of:null,warning:null},notes:['SYNTHETIC FIXTURE'],data_as_of:stamp,
  data_sources:['SYNTHETIC FIXTURE'],stale:false,market_state:'closed',market_closed:true,calendar_uncertain:false,last_completed_session_close:stamp,
};
export const analysis: components['schemas']['AnalysisResponse'] = {
  symbol:instrument.id,name:instrument.name,data_as_of:stamp,data_sources:['SYNTHETIC FIXTURE'],stale:false,
  technical_score:{title:'Technical Score',value:72,label:'Moderate',token:'blue',heuristic:true,components:{trend:25,momentum:20,trend_strength:10,volume:10,volatility:7},missing_inputs:[]},
  is_investable:true,caution:null,rejection_reasons:[],targets:[{level:'T1',price:115,pct_from_price:15,confluence:'strong',methods:['pivot','fibonacci','swing'],uses_unconfirmed_swing:true}],
  stop_loss:{price:95,pct_below:5,method:'swing',atr_multiple:2.5},risk_reward:[{target:'T1',ratio:3,rating:'excellent'}],
  bars:Array.from({length:40},(_,i)=>({time:1790294400+i*86400,open:80+i/2,high:83+i/2,low:79+i/2,close:80.5+i/2,volume:1000+i*100})),
  indicators:{ema_20:[{time:1790294400,value:null},{time:1790380800,value:88}],sma_50:[{time:1790294400,value:null}],rsi_14:[{time:1790294400,value:62}],macd:[{time:1790294400,value:2}],macd_signal:[{time:1790294400,value:1}],macd_histogram:[{time:1790294400,value:1}],obv:[{time:1790294400,value:1000}],bb_upper:Array.from({length:40},(_,i)=>({time:1790294400+i*86400,value:i<10?null:83+i/2})),bb_middle:Array.from({length:40},(_,i)=>({time:1790294400+i*86400,value:i<10?null:80+i/2})),bb_lower:Array.from({length:40},(_,i)=>({time:1790294400+i*86400,value:i<10?null:77+i/2}))},
  indicator_notes:{sma_200:{value:null,reason:'insufficient_data'}},patterns:[],regime:{state:'neutral',as_of:'2026-11-24',warning:null},price:100,change_pct:2.5,analysis_session:'2026-11-24',
  change_note:{reason:'observed_sessions',calendar_verified:false,comparison:null,missing_date:null,reference_date:null},
  projection_notes:{weekly_pivots:{selection:'prior observed week',calendar_verified:false,observed_start:null,observed_end:null,observed_sessions:5},swings:'Unconfirmed swings possible'},
  price_adjustment:'auto_adjust=True (synthetic fixture)',calendar_uncertain:true,notes:['SYNTHETIC FIXTURE ONLY'],disclaimer,
};
export const why: components['schemas']['ExplanationResponse'] = {
  symbol:instrument.id,data_as_of:stamp,data_sources:['SYNTHETIC FIXTURE'],stale:true,session_date:'2026-11-24',move_pct:2.5,
  primary_cause:'No published catalyst identified before this move',cause_type:'unexplained',source_type:'none',supporting_factors:['Prior volume elevated'],sources:[],sector_mapping:null,
  betas:{market:null,sector:null},market_contribution:null,sector_contribution:null,residual:null,z_score:null,residual_significant:null,model:'unavailable',n_observations:0,notes:['No news data available. All sources unreachable.'],disclaimer,
};
export const rejected = {...analysis,is_investable:false,targets:null,stop_loss:null,risk_reward:null,technical_score:{...analysis.technical_score,label:'Avoid' as const,token:'fall' as const,value:22},rejection_reasons:['Close 85 is below 90% of SMA200 100.','RSI 22 is below 25.']};
export const cautious = {...analysis,caution:'Technical profile is marginal. Targets are low-conviction.',technical_score:{...analysis.technical_score,label:'Cautious' as const,token:'amber' as const,value:48}};
