import type { components } from './schema';
import type { Instrument, InstrumentId } from '../domain/market';
import { isInstrumentId } from '../state/workspace';

type InstrumentPage = components['schemas']['InstrumentPage'];
export type ResearchResponse = components['schemas']['ResearchResponse'];
export type ExperimentResponse = components['schemas']['ExperimentResponse'];

const instrumentKinds = new Set(['cash', 'index', 'option', 'future']);

function parseInstrument(value: Record<string, unknown>): Instrument | null {
  const id = value.id;
  const exchange = value.exchange;
  const symbol = value.symbol;
  const name = value.name;
  const kind = value.kind;
  if (
    typeof id !== 'string' ||
    !isInstrumentId(id) ||
    !['NSE', 'BSE', 'NFO', 'BFO'].includes(String(exchange)) ||
    typeof symbol !== 'string' ||
    typeof name !== 'string' ||
    typeof kind !== 'string' ||
    !instrumentKinds.has(kind)
  ) {
    return null;
  }
  return {
    id,
    exchange: exchange as Instrument['exchange'],
    symbol,
    name,
    kind: kind as Instrument['kind'],
    underlying: typeof value.underlying === 'string' ? value.underlying : null,
    expiry: typeof value.expiry === 'string' ? value.expiry : null,
    strike: typeof value.strike === 'number' ? value.strike : null,
    lot_size: typeof value.lot_size === 'number' ? value.lot_size : null,
    option_type: typeof value.option_type === 'string' ? value.option_type : null,
  };
}

let apiPrefix: string | null = typeof location !== 'undefined' && location.pathname.endsWith('/demo.html') ? null : '';
export async function connectSyntheticApi(): Promise<void> {
  apiPrefix=null;
  const response=await fetch('/__demo_api/identity',{cache:'no-store',redirect:'error'});
  if (!response.ok) throw new Error('Demo identity unavailable');
  const marker=await response.json();
  if(marker?.profile!=='synthetic-demo' || typeof marker.run_id!=='string' || !/^[0-9a-f]{32}$/.test(marker.run_id))throw new Error('Wrong demo identity');
  apiPrefix=`/__demo_api/${marker.run_id}`;
}
function apiRequest(path:string, init?:RequestInit) {
  if(apiPrefix===null)throw new Error('Synthetic demo backend not connected');
  return fetch(apiPrefix+path,init);
}

async function responseJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `API request failed with HTTP ${response.status}`;
    try { const body = await response.json(); if (typeof body.detail === 'string') message = body.detail; else if (typeof body.error?.message === 'string') message = body.error.message; } catch { /* HTTP status remains the fallback error. */ }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

type SearchFilters = {kind?: string; exchange?: string; exact?: boolean};

export async function searchInstrumentPage(
  query: string,
  signal?: AbortSignal,
  filters?: SearchFilters, cursor?: string,
) {
  const params = new URLSearchParams({ query, limit: '30' });
  if(cursor) params.set('cursor',cursor);
  if(filters?.exact) params.set('exact','true');
  if (filters?.kind) params.set('kind', filters.kind);
  if (filters?.exchange) params.set('exchange', filters.exchange);
  const page = await responseJson<InstrumentPage>(
    await apiRequest(`/api/instruments?${params}`, { signal }),
  );
  const items = page.items
    .map(parseInstrument)
    .filter((instrument): instrument is Instrument => instrument !== null);
  return {items, nextCursor:page.next_cursor ?? null};
}

export async function searchInstruments(query:string, signal?:AbortSignal, filters?:SearchFilters) {
  return (await searchInstrumentPage(query,signal,filters)).items;
}

export async function lookupInstrument(id:string, signal:AbortSignal, filters?:SearchFilters): Promise<Instrument | null | undefined> {
  try {
    const items=await searchInstruments(id,signal,filters);
    return signal.aborted ? undefined : items.find(item=>item.id===id) ?? null;
  } catch(error) { if(!signal.aborted)throw error; }
}

export type DailyStudy = components['schemas']['DailyStudy'];
export type CloseRanking = components['schemas']['CloseRanking'];
export async function fetchCashStudy(symbol:string, asOf:string, signal?:AbortSignal, extended=false):Promise<DailyStudy> {
  return responseJson(await apiRequest(`/api/cash/study/${encodeURIComponent(symbol)}?${new URLSearchParams({as_of:asOf,...(extended?{depth:"extended"}:{})})}`,{signal}));
}
export async function fetchCloseRanking(signal?:AbortSignal):Promise<CloseRanking> {
  return responseJson(await apiRequest('/api/cash/movers',{signal}));
}

export async function fetchResearch(
  symbol: InstrumentId,
  asOf: string,
  signal?: AbortSignal,
): Promise<ResearchResponse> {
  const params = new URLSearchParams({ as_of: asOf });
  return responseJson<ResearchResponse>(
    await apiRequest(`/api/research/${encodeURIComponent(symbol)}?${params}`, { signal }),
  );
}

export async function fetchExperiment(
  experimentId: string,
  signal?: AbortSignal,
): Promise<ExperimentResponse> {
  return responseJson<ExperimentResponse>(
    await apiRequest(`/api/experiments/${encodeURIComponent(experimentId)}`, { signal }),
  );
}

export type OptionChainResponse = components['schemas']['OptionChainResponse'];
export type OptionPayoffResponse = components['schemas']['OptionPayoffResponse'];
export type OptionLeg = components['schemas']['OptionLegRequest'];

export async function fetchOptionChain(
  request: components['schemas']['OptionChainRequest'], signal?: AbortSignal,
): Promise<OptionChainResponse> {
  return responseJson(await apiRequest('/api/options/chain', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request), signal,
  }));
}

export async function fetchOptionPayoff(
  request: components['schemas']['OptionPayoffRequest'], signal?: AbortSignal,
): Promise<OptionPayoffResponse> {
  return responseJson(await apiRequest('/api/options/payoff', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request), signal,
  }));
}

export type MarketStatusResponse = components['schemas']['MarketStatusResponse'];
export type HistoricalBarsResponse = components['schemas']['HistoricalBarsResponse'];

export async function fetchMarketStatus(signal?: AbortSignal): Promise<MarketStatusResponse> {
  return responseJson(await apiRequest('/api/market/status', { signal }));
}

export async function fetchHistoricalBars(symbol: InstrumentId, asOf: string, signal?: AbortSignal): Promise<HistoricalBarsResponse> {
  const params = new URLSearchParams({ as_of: asOf, limit: '180' });
  return responseJson(await apiRequest(`/api/bars/${encodeURIComponent(symbol)}?${params}`, { signal }));
}

export type MoversResponse = components['schemas']['MoversResponse'];
export type SummaryResponse = components['schemas']['SummaryResponse'];
export type AnalysisResponse = components['schemas']['AnalysisResponse'];
export type ExplanationResponse = components['schemas']['ExplanationResponse'];

export async function fetchMovers(side: 'gainers' | 'losers', signal?: AbortSignal): Promise<MoversResponse> {
  return responseJson(await apiRequest(`/api/market/${side}?limit=20`, { signal }));
}
export async function fetchMarketSummary(signal?: AbortSignal): Promise<SummaryResponse> {
  return responseJson(await apiRequest('/api/market/summary', { signal }));
}
export async function fetchAnalysis(symbol: string, signal?: AbortSignal): Promise<AnalysisResponse> {
  return responseJson(await apiRequest(`/api/analysis/${encodeURIComponent(symbol)}`, { signal }));
}
export async function fetchExplanation(symbol: string, signal?: AbortSignal): Promise<ExplanationResponse> {
  return responseJson(await apiRequest(`/api/analysis/${encodeURIComponent(symbol)}/why`, { signal }));
}

export type PredictionSnapshot = components['schemas']['PredictionSnapshot'];
export type ForecastRow = components['schemas']['ForecastRow'];
export type PredictionKind = 'cash' | 'future' | 'option';
export type PredictionHorizon = 1 | 5 | 21;
export type StockContextResponse = components['schemas']['StockContextResponse'];
export type RiskSizeResponse = components['schemas']['RiskSizeResponse'];
export async function fetchPredictions(signal?: AbortSignal, symbol?: string): Promise<PredictionSnapshot> {
  return responseJson(await apiRequest(symbol?`/api/predictions?${new URLSearchParams({symbol})}`:'/api/predictions', { signal }));
}
export async function refreshPredictions(kind: PredictionKind, symbols?: string[], signal?: AbortSignal, horizon: PredictionHorizon = 1, asOf?:string): Promise<PredictionSnapshot> {
  return responseJson(await apiRequest('/api/predictions/refresh', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind, symbols, horizon_sessions: horizon, ...(asOf?{as_of:asOf}:{}) }), signal,
  }));
}
export async function configurePredictionSchedule(enabled: boolean): Promise<PredictionSnapshot> {
  return responseJson(await apiRequest('/api/predictions/schedule', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled }),
  }));
}

export async function fetchStockContext(symbol: string, asOf: string, signal?: AbortSignal): Promise<StockContextResponse> {
  const params = new URLSearchParams({ as_of: asOf });
  return responseJson(await apiRequest(`/api/stocks/${encodeURIComponent(symbol)}/context?${params}`, { signal }));
}
export async function estimateForecastSize(forecastId: string, capital: number, riskPercent: number, signal?: AbortSignal, symbol?:string): Promise<RiskSizeResponse> {
  return responseJson(await apiRequest(symbol?`/api/predictions/size?${new URLSearchParams({symbol})}`:'/api/predictions/size', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ forecast_id: forecastId, capital, risk_percent: riskPercent }), signal }));
}

export type MinuteSnapshot=components['schemas']['MinuteSnapshot'];
export async function readMinutes(symbol:string,session:string,signal:AbortSignal):Promise<MinuteSnapshot>{
  return responseJson(await apiRequest(`/api/cash/minutes/${encodeURIComponent(symbol)}?${new URLSearchParams({session})}`,{signal,cache:'no-store'}));
}

export type CapturePreview=components['schemas']['CapturePreview'];
export type JournalReview=components['schemas']['JournalReview'];
export async function previewCapture(asOf:string,signal:AbortSignal):Promise<CapturePreview>{return responseJson(await apiRequest(`/api/cash/close-capture?${new URLSearchParams({as_of:asOf})}`,{signal}));}
export async function captureCloses(asOf:string,previewId:string,signal:AbortSignal):Promise<components['schemas']['CaptureResult']>{return responseJson(await apiRequest('/api/cash/close-capture',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({as_of:asOf,preview_id:previewId}),signal}));}
export async function readJournal(symbol:string,session:string,snapshotId:string,signal:AbortSignal):Promise<JournalReview>{return responseJson(await apiRequest(`/api/cash/review/${encodeURIComponent(symbol)}?${new URLSearchParams({session,snapshot_id:snapshotId})}`,{signal}));}
