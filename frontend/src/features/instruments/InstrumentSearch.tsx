import { useEffect, useRef, useState } from 'react';
import { searchInstruments, searchInstrumentPage } from '../../api/client';
import type { Instrument } from '../../domain/market';

interface InstrumentSearchProps {
  onSelect: (instrument: Instrument) => void;
  selectedId?: string;
  search?: typeof searchInstruments;
  cashOnly?: boolean;
}

export function InstrumentSearch({ onSelect, selectedId, cashOnly = false, search = searchInstruments }: InstrumentSearchProps) {
  const [query, setQuery] = useState('');
  const [chosenKind, setKind] = useState('');
  const [chosenExchange, setExchange] = useState('');
  const kind=cashOnly?'cash':chosenKind;
  const exchange=cashOnly?'NSE':chosenExchange;
  const [retry, setRetry] = useState(0);
  const [items, setItems] = useState<Instrument[]>([]);
  const current=useRef<AbortController|null>(null);
  const [cursor,setCursor]=useState<string|null>(null);
  const [paging,setPaging]=useState(false);
  const [pageError,setPageError]=useState(false);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');

  useEffect(() => {
    const controller = new AbortController();
    current.current=controller;setCursor(null);setPaging(false);setPageError(false);
    setStatus('loading');
    const run = () => {
      const request = search===searchInstruments ? searchInstrumentPage(query,controller.signal,{kind,exchange}) :
        (kind || exchange ? search(query, controller.signal, { kind, exchange }) : search(query, controller.signal)).then(items=>({items,nextCursor:null}));
      request.then(results => {
        if (!controller.signal.aborted) { setItems(results.items);setCursor(results.nextCursor);setStatus('ready'); }
      }).catch(() => {
        if (!controller.signal.aborted) { setItems([]); setStatus('error'); }
      });
    };
    const timer = query ? window.setTimeout(run, 180) : undefined;
    if (!query) run();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [query, kind, exchange, retry, search]);

  return <section className="instrument-search" aria-label="Instrument universe">
    <div className="discovery-heading"><h2>Discover</h2><span>Instrument universe</span></div>
    <label className="search-field" htmlFor="instrument-query">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>
      <span className="sr-only">Search instruments</span>
      <input autoComplete="off" id="instrument-query" onChange={event => setQuery(event.target.value)} placeholder="Symbol or company" type="search" value={query}/>
      <kbd>/</kbd>
    </label>
    {cashOnly ? <p className="intelligence-note">NSE cash instruments · history availability checked on selection</p> : <div className="discovery-filters">
      <select aria-label="Instrument type" value={kind} onChange={event => setKind(event.target.value)}>
        <option value="">All types</option><option value="cash">Equities</option><option value="index">Indices</option><option value="option">Options</option><option value="future">Futures</option>
      </select>
      <select aria-label="Exchange" value={exchange} onChange={event => setExchange(event.target.value)}>
        <option value="">All exchanges</option>{['NSE', 'BSE', 'NFO', 'BFO'].map(value => <option key={value}>{value}</option>)}
      </select>
    </div>}
    <div className="results-caption"><span>{query ? 'Search results' : 'Browse catalog'}</span><span>{status === 'ready' ? `${items.length} shown` : '…'}</span></div>
    <div className="instrument-results" aria-live="polite" aria-busy={status === 'loading'}>
      {status === 'loading' && <p className="search-state">Searching universe…</p>}
      {status === 'error' && <div className="search-state error" role="alert">Instrument API unavailable. Chart session remains local.<button className="text-button" onClick={() => setRetry(value => value + 1)}>Retry search</button></div>}
      {status === 'ready' && !items.length && <p className="search-state">No instruments match this search.</p>}
      {status === 'ready' && items.map(instrument => <button className="instrument-result" key={instrument.id} onClick={() => onSelect(instrument)} type="button" aria-pressed={instrument.id === selectedId} aria-label={`${instrument.id} ${instrument.name}`}>
        <span className="instrument-avatar" aria-hidden="true">{instrument.symbol.slice(0, 2)}</span>
        <span className="instrument-name"><strong>{instrument.symbol}</strong><small>{instrument.name}</small></span>
        <span className="instrument-meta">{instrument.exchange}<small>{instrument.kind}</small></span>
      </button>)}
      {cursor && status==='ready' && <button type="button" className="text-button" disabled={paging} onClick={async()=>{
        const signal=current.current?.signal;if(!signal || signal.aborted || paging)return;
        setPaging(true);setPageError(false);
        try{const next=await searchInstrumentPage(query,signal,{kind,exchange},cursor);if(!signal.aborted){setItems(previous=>[...previous,...next.items]);setCursor(next.nextCursor);}}
        catch{if(!signal.aborted)setPageError(true);}finally{if(!signal.aborted)setPaging(false);}
      }}>{paging?'Loading more…':'Load more instruments'}</button>}
      {pageError && <p role="alert">Next catalog page unavailable. Existing results are unchanged.</p>}
    </div>
  </section>;
}
