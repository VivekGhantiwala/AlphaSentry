import { useEffect,useState } from 'react';
import { fetchStockContext,type StockContextResponse } from '../../api/client';
const pct=(value:number|null|undefined)=>value==null || !Number.isFinite(value)?'Unavailable':`${(value*100).toFixed(1)}%`;
const amount=(value:number|null|undefined)=>value==null || !Number.isFinite(value)?'Unavailable':`₹${value.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}`;

export function StockContextPanel({symbol,asOf,active=true}:{symbol:string;asOf:string;active?:boolean}) {
  const [revision,setRevision]=useState(0);
  const [state,setState]=useState<{key:string;data?:StockContextResponse;error?:string}>();
  const key=`${symbol}|${asOf}|${revision}|${active}`;
  const view=state?.key===key?state:undefined;
  useEffect(()=>{
    setState({key});if(!active)return;
    const controller=new AbortController();
    fetchStockContext(symbol,asOf,controller.signal).then(data=>{
      if(data.symbol!==symbol || data.requested_as_of!==asOf)throw new Error('Response identity or cutoff does not match this stock.');
      if(!controller.signal.aborted)setState({key,data});
    }).catch(error=>{if(!controller.signal.aborted)setState({key,error:error instanceof Error?error.message:'Stock context unavailable.'});});
    return()=>controller.abort();
  },[symbol,asOf,active,key]);
  if(!active)return null;
  const data=view?.data;
  return <section className="stock-context-panel" aria-label="Stock fundamentals and news">
    <header className="stock-check-heading"><div><h2>{data?.company ?? 'Stock check'}</h2><p>{symbol} · price study through {asOf}</p></div>
      <button className="secondary-button" disabled={!data && !view?.error} onClick={()=>setRevision(value=>value+1)}>Reload stock check</button></header>
    {view?.error ? <div className="prediction-error" role="alert">Stock context unavailable: {view.error}. No prior facts are shown as fresh.</div>
      : !data ? <p className="prediction-status" role="status">Checking closed prices, company statements and dated headlines. Source requests run sequentially.</p> : <>
    <section className="stock-check-section"><h3>What the last closed session showed</h3>
      <p>Actual price cutoff: {data.price_as_of ?? 'Unavailable'} · {data.technical.source ?? 'No price source'}.</p>
      {data.technical.status==='available' ? <>
        <dl className="context-measures"><div><dt>Last closed price</dt><dd>{amount(data.technical.price)}</dd></div>
          <div><dt>Change vs prior close</dt><dd>{pct(data.technical.previous_return)}</dd></div>
          <div><dt>Volume vs prior average</dt><dd>{data.technical.volume_ratio==null?'Unavailable':`${data.technical.volume_ratio.toFixed(2)}×`}</dd></div>
          <div><dt>20-session trend</dt><dd>{data.technical.trend_20 ?? 'Unavailable'}</dd></div></dl>
        <p>Observed candle conditions: {data.technical.candles?.length?data.technical.candles.join(', '):'No named condition or insufficient history'}. These describe the bar, not the next move.</p>
        {data.technical.benchmark?.status==='available' && <p>Nifty change: {pct(data.technical.benchmark.index_return)}. Relative stock return: {data.technical.benchmark.relative_return==null?'Unavailable':`${(data.technical.benchmark.relative_return*100).toFixed(1)} percentage points`} over matched dates {data.technical.benchmark.period_start} to {data.technical.benchmark.period_end}.</p>}
      </> : <p>{data.technical.reason ?? 'Verified closed-price context is unavailable.'}</p>}
    </section>
    <section className="stock-check-section"><h3>Company health: latest observed statements</h3>
      <p>Publication availability is not verified. These figures are not historical model inputs or evidence of what caused an earlier move.</p>
      {data.fundamentals.status==='available' ? <>
        <div className="table-scroll"><table aria-label="Observed company fundamentals"><thead><tr><th>Measure</th><th>Reported value</th><th>Financial period ended</th></tr></thead>
          <tbody>{data.fundamentals.facts?.map(fact=><tr key={fact.key}><td>{fact.label}</td><td>{fact.value.toLocaleString('en-US',{notation:'compact',maximumFractionDigits:2})} {fact.currency}{fact.unit==='per_share'?' / provider share':''}</td><td>{fact.period_end}</td></tr>)}</tbody></table></div>
        <dl className="fundamental-ratios">{data.fundamentals.ratios?.map(ratio=><div key={ratio.key}><dt>{ratio.label}</dt><dd>{ratio.value==null?'Unavailable':ratio.key==='debt_equity' || ratio.key==='cash_conversion'?`${ratio.value.toFixed(2)}×`:pct(ratio.value)}</dd><small>{ratio.note}</small></div>)}</dl>
      </> : <p>{data.fundamentals.reason ?? 'No verified statement data connected.'}</p>}
      <dl className="valuation-gate"><div><dt>P/E</dt><dd>Not verified</dd></div><div><dt>Market cap</dt><dd>Not verified</dd></div></dl>
      <p>{data.fundamentals.valuation.reason} We do not divide an INR share price by USD/overseas-share EPS.</p>
      <small className="source-stamp">{data.fundamentals.source} · retrieved {data.fundamentals.fetched_at ?? 'not available'}</small>
    </section>
    <section className="stock-check-section"><h3>News around the move</h3>
      <p>Possible context, not a proven cause. Only qualifying headlines before the price cutoff are shown; no article text is copied.</p>
      {data.news.status==='available' ? <ul className="news-headlines">{data.news.items?.map(item=><li key={item.url}>
        <span className="event-kind">{item.category}</span><a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a>
        <small>{item.publisher} · {new Date(item.published_at).toLocaleString('en-IN')} (feed time)</small>
      </li>)}</ul> : <p>{data.news.reason ?? 'Dated headlines are unavailable.'}</p>}
      <small className="source-stamp">{data.news.source} · retrieved {data.news.fetched_at ?? 'not available'}</small>
    </section>
    <details className="stock-check-section"><summary>Other price drivers still worth checking</summary>
      <ul><li>Earnings dates and guidance, corporate filings, dividends, buybacks and splits.</li>
        <li>Sector peers, interest rates, rupee/FX moves and commodity costs where relevant.</li>
        <li>Liquidity, spread, overnight gaps and changes in broad-market risk.</li></ul>
      <ul>{data.warnings.map((warning,index)=><li key={index}>{warning}</li>)}</ul>
      <a href={`https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol=${encodeURIComponent(symbol.split(':')[1] ?? '')}`} target="_blank" rel="noopener noreferrer">Check official company announcements</a>
    </details>
    </>}
  </section>;
}
