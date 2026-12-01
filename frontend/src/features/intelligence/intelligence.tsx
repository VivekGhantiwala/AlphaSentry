import type { Instrument } from '../../domain/market';
import type { AnalysisResponse } from '../../api/client';

export const DISCLAIMER: AnalysisResponse['disclaimer'] = 'Technical projections based on historical price patterns. Not investment\nadvice, not a validated model. Past patterns do not guarantee future results.\nNot affiliated with any broker or exchange.';
export const eligibleCash = (instrument?: Instrument, master=false) => instrument?.kind === 'cash' && instrument.exchange === 'NSE' && (master?/^NSE:[A-Z0-9&._-]{1,64}$/:/^NSE:[A-Z0-9&-]{1,20}$/).test(instrument.id);
export const signedPercent = (value: number | null) => value === null ? 'Unavailable' : `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
export function ist(value: string | null | undefined) {
  if (!value || !Number.isFinite(Date.parse(value))) return 'Unavailable';
  return `${new Intl.DateTimeFormat('en-IN', {timeZone:'Asia/Kolkata',day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(value))} IST`;
}
export function Provenance({data}: {data:{data_as_of:string|null;data_sources:string[];stale:boolean}}) {
  return <div className="intelligence-provenance"><span>Data as of {ist(data.data_as_of)}</span><span>Sources: {data.data_sources.join(', ') || 'Unavailable'}</span>{data.stale && <strong className="intelligence-warning">Data may be stale</strong>}</div>;
}
