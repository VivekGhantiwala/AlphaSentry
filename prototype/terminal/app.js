'use strict';
const M = MarketModel;
const $ = id => document.getElementById(id);
const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const svgIcon = name => `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`;
const number = (n, digits=2) => Number.isFinite(n) ? n.toLocaleString('en-IN',{minimumFractionDigits:digits,maximumFractionDigits:digits}) : 'Unbounded';
const money = n => Number.isFinite(n) ? '₹'+number(n) : 'Unbounded';
const compact = n => n.toLocaleString('en-IN',{notation:'compact',maximumFractionDigits:1});
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const alias = {'NIFTY 50':'NIFTY','NIFTY BANK':'BANKNIFTY','NIFTY FIN SERVICE':'FINNIFTY','NIFTY MID SELECT':'MIDCPNIFTY'};
const inverseAlias = Object.fromEntries(Object.entries(alias).map(([a,b])=>[b,a]));
const dateLabel = value => new Date(value+'T12:00:00Z').toLocaleDateString('en-IN',{day:'2-digit',month:'short',year:'numeric',timeZone:'UTC'});
let catalog, records=[], byKey=new Map(), derivatives=new Map(), cashBySymbol=new Map(), spots=new Map();
let active, watch=[], expiry='', period=5, iv=.22, side=1, selectedStrike=null, category='cash', guided=false, quad=false, drawing='cross';
let bars=[], chartRefs=[], priceSeries=null, mainChart=null, emaSeries=null, vwapSeries=null, replayTimer=null, toastTimer=null, queryTimer=null;
const strategies=new Map(), drawingStore=new Map();
let currentPayoff=[], payoffIndex=40, pendingTrend=null;
const key = r => `${r.exchange}:${r.symbol}`;
const underlying = r => r.underlying || alias[r.symbol] || r.symbol;
const baseDate = () => (catalog?.meta?.retrievedAt || '2026-10-30').slice(0,10);
const stateKey = () => `${underlying(active)}:${expiry}`;
const currentLegs = () => strategies.get(stateKey()) || [];
const notify = text => { clearTimeout(toastTimer);$('toast').textContent=text;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,4500); };
function record(exchange,symbol,name,kind,contract=null){return {exchange,symbol,name:name||symbol,kind,contract,underlying:contract?.[2]||alias[symbol]||symbol,search:`${exchange} ${symbol} ${name} ${contract?.[3]||''} ${contract?.[4]||''}`.toLowerCase()};}
function underlyingRecord(name){return cashBySymbol.get(name)||records.find(r=>r.kind==='indices'&&underlying(r)===name)||record(name==='SENSEX'?'BSE':'NSE',inverseAlias[name]||name,inverseAlias[name]||name,'indices');}
function optionContracts(name=underlying(active)){return (derivatives.get(name)||[]).filter(r=>r[6]==='CE'||r[6]==='PE');}
function spotFor(name){
 if(spots.has(name))return spots.get(name);
 const contracts=optionContracts(name),nearest=contracts.map(r=>r[3]).sort()[0];
 const strikes=[...new Set(contracts.filter(r=>r[3]===nearest).map(r=>r[4]))].sort((a,b)=>a-b);
 let value=strikes.length?strikes[Math.floor(strikes.length/2)]:(80+M.hash(name)%480000/100);
 value*=.996+(M.hash(name)%900)/100000;
 value=Math.round(value*20)/20;spots.set(name,value);return value;
}
function yearsFor(contract){return Math.max(1/365,(Date.parse(contract[3]+'T10:00:00Z')-Date.parse(baseDate()+'T10:00:00Z'))/(365*86400000));}
function quoteOption(contract){return M.option(spotFor(contract[2]),contract[4],yearsFor(contract),iv,contract[6]);}
function recordPrice(r){const s=spotFor(underlying(r));return r.kind==='options'?quoteOption(r.contract).price:r.kind==='futures'?s*1.003:s;}
function seriesFor(r,minutes=period){
 const source=M.candles(underlying(r),spotFor(underlying(r)),minutes,150,baseDate());
 if(r.kind==='options')return source.map(b=>{const values=['open','high','low','close'].map(k=>M.option(b[k],r.contract[4],yearsFor(r.contract),iv,r.contract[6]).price);return {...b,open:values[0],high:Math.max(...values),low:Math.min(...values),close:values[3]};});
 if(r.kind==='futures')return source.map(b=>({...b,open:b.open*1.003,high:b.high*1.003,low:b.low*1.003,close:b.close*1.003}));
 return source;
}
const changes=new Map();
function changeFor(r){const k=key(r)+(r.kind==='options'?iv:'');if(!changes.has(k)){const b=seriesFor(r,5),prior=b[Math.max(0,b.length-76)].close;changes.set(k,prior?100*(b.at(-1).close-prior)/prior:0);}return changes.get(k);}
function changeText(r){const n=changeFor(r);return `${n>=0?'+':''}${n.toFixed(2)}%`;}
function renderTape(){
 const names=['NIFTY','BANKNIFTY','SENSEX','FINNIFTY'];
 $('index-tape').innerHTML=names.map(name=>{const r=underlyingRecord(name);return `<button class="index-item" data-record="${esc(key(r))}"><span><span class="index-item-name">${esc(r.symbol)}</span><span class="index-item-price">${number(recordPrice(r))}</span></span><span class="index-item-change ${changeFor(r)>=0?'positive':'negative'}">${changeText(r)}</span></button>`;}).join('')+`<div class="tape-context"><strong>INDIAN MARKET WORKSPACE</strong><span>Simulated session · ${esc(dateLabel(baseDate()))}</span></div>`;
 names.forEach(name=>{const r=underlyingRecord(name);if(!byKey.has(key(r)))byKey.set(key(r),r);});
}
function renderWatch(){
 $('watch-count').textContent=watch.length;
 $('watchlist').innerHTML=watch.map(r=>`<button class="watch-row ${key(r)===key(active)?'active':''}" data-record="${esc(key(r))}" aria-label="Open ${esc(r.symbol)}; simulated price ${number(recordPrice(r))}" aria-pressed="${key(r)===key(active)}"><span class="watch-symbol">${esc(r.symbol)}</span><span class="watch-price">${number(recordPrice(r))}</span><span class="watch-name">${esc(r.exchange)} · ${esc(r.name)}</span><span class="watch-change ${changeFor(r)>=0?'positive':'negative'}">${changeText(r)}</span></button>`).join('');
 $('pin-instrument').setAttribute('aria-label',watch.some(r=>key(r)===key(active))?'Remove current instrument from session watchlist':'Add current instrument to session watchlist');
}
function renderQuote(){
 $('workspace-title').textContent=active.symbol;$('instrument-monogram').textContent=underlying(active).slice(0,1);
 $('instrument-description').textContent=`${active.exchange} · ${active.kind==='cash'?'Cash listing':active.kind==='indices'?'Index':active.kind==='options'?'Option-price model':'Futures-price model'} · simulated prices (INR)`;
 $('instrument-price').textContent=money(recordPrice(active));$('instrument-change').textContent=changeText(active)+' vs prior demo close';$('instrument-change').className=changeFor(active)>=0?'positive':'negative';
}
function activate(r){
 if(!r)return;stopReplay();active=r;byKey.set(key(r),r);selectedStrike=r.kind==='options'?r.contract[4]:null;
 const choices=[...new Set(optionContracts().map(c=>c[3]))].sort();
 expiry=r.kind==='options'?r.contract[3]:(choices.includes(expiry)?expiry:choices[0]||'');
 $('all-strikes').checked=false;$('replay-range').value='150';$('replay-count').textContent='150 / 150';
 showView('workspace');renderQuote();renderWatch();renderExpiry();renderChain();ensureStrategy();renderStrategy();renderCharts();
 $('watch-panel').classList.remove('mobile-open');
 if($('universe-dialog').open)$('universe-dialog').close();
}
function renderExpiry(){
 const choices=[...new Set(optionContracts().map(c=>c[3]))].sort();
 $('option-expiry').innerHTML=choices.map(d=>`<option value="${esc(d)}" ${d===expiry?'selected':''}>${esc(dateLabel(d))}</option>`).join('');
 $('option-expiry').disabled=!choices.length;$('chain-underlying').textContent=underlying(active);
 $('chain-empty').hidden=choices.length>0;$('option-table').hidden=!choices.length;
 if(!choices.length)$('chain-empty').textContent=`No listed equity options for ${underlying(active)} were found in this catalog snapshot. This does not imply that every cash instrument has an options market. Explore another underlying using Universe.`;
}
function expiryContracts(){return optionContracts().filter(r=>r[3]===expiry);}
function oiFor(c){return 12000+Math.floor(M.random(M.hash(c[1]))()*2800000);}
function renderChain(){
 document.querySelector('.contract-details').hidden=!expiry;$('strategy-preset').disabled=!expiry;
 if(!expiry){$('chain-body').innerHTML='';$('contract-greeks').textContent='No listed options for this instrument.';$('chain-coverage').textContent='No listed options in snapshot';$('chain-lot').textContent='';$('chain-note').textContent='Select an optionable underlying to inspect listed contracts.';return;}
 const contracts=expiryContracts(),strikes=[...new Set(contracts.map(r=>r[4]))].sort((a,b)=>a-b),spot=spotFor(underlying(active));
 const atm=strikes.reduce((a,b)=>Math.abs(b-spot)<Math.abs(a-spot)?b:a,strikes[0]);
 const index=strikes.indexOf(atm),shown=$('all-strikes').checked?strikes:strikes.slice(Math.max(0,index-5),Math.min(strikes.length,index+6));
 const lookup=new Map(contracts.map(c=>[`${c[4]}:${c[6]}`,c]));
 const cell=(c,type)=>{if(!c)return '<td>—</td><td>—</td><td>—</td><td>—</td>';const q=quoteOption(c),oi=oiFor(c),ref=esc(`${c[0]}:${c[1]}`),premium=`<td><button class="premium" data-leg="${ref}" aria-label="Add ${side===1?'buy':'sell'} ${esc(c[1])} to hypothetical model">${number(q.price)}</button></td>`,chart=`<td><button class="contract-chart" data-contract="${ref}" aria-label="Chart simulated ${esc(c[1])}">${svgIcon('chart')}</button></td>`,delta=`<td>${q.delta.toFixed(2)}</td>`,open=`<td><i class="oi-bar" style="width:${Math.min(90,oi/3000000*90)}%"></i><span class="oi-number">${compact(oi)}</span></td>`;return type==='CE'?open+delta+premium+chart:chart+premium+delta+open;};
 $('chain-body').innerHTML=shown.map(strike=>`<tr class="${strike===atm?'atm':''} ${strike===selectedStrike?'selected-strike':''}">${cell(lookup.get(`${strike}:CE`),'CE')}<td><button class="strike-button" data-strike="${strike}" aria-label="Mark ${strike} strike on underlying chart">${number(strike,0)}${strike===atm?'<span class="sr-only"> at the money</span>':''}</button></td>${cell(lookup.get(`${strike}:PE`),'PE')}</tr>`).join('');
 $('chain-coverage').textContent=`${shown.length} / ${strikes.length} listed strikes · ATM ${number(atm,0)} · IV assumption ${(iv*100).toFixed(0)}%`;
 $('chain-lot').textContent=`LOT ${contracts[0]?.[5]||'—'} · MODEL DATE ${baseDate()}`;
 $('chain-note').textContent=`${contracts.length} listed contracts in this expiry · premiums & OI are simulated`;
}
function makeLeg(c,sign){return {symbol:c[1],type:c[6],strike:c[4],lot:c[5],qty:1,side:sign,premium:quoteOption(c).price};}
function ensureStrategy(){if(!strategies.has(stateKey()))loadPreset('bull',false);}
function loadPreset(type,render=true){
 const contracts=expiryContracts(),calls=contracts.filter(c=>c[6]==='CE').sort((a,b)=>a[4]-b[4]),puts=contracts.filter(c=>c[6]==='PE').sort((a,b)=>a[4]-b[4]),spot=spotFor(underlying(active));
 let legs=[];
 if(type!=='empty'&&calls.length&&puts.length){
  const base=calls.reduce((a,b)=>Math.abs(b[4]-spot)<Math.abs(a[4]-spot)?b:a),i=calls.indexOf(base);
  if(type==='straddle'){const put=puts.find(c=>c[4]===base[4]);if(put)legs=[makeLeg(base,1),makeLeg(put,1)];}
  else if(type==='bear'){const put=puts.reduce((a,b)=>Math.abs(b[4]-spot)<Math.abs(a[4]-spot)?b:a),j=puts.indexOf(put),lower=puts[Math.max(0,j-2)];legs=lower[4]!==put[4]?[makeLeg(put,1),makeLeg(lower,-1)]:[makeLeg(put,1)];}
  else{const upper=calls[Math.min(calls.length-1,i+2)];legs=upper[4]!==base[4]?[makeLeg(base,1),makeLeg(upper,-1)]:[makeLeg(base,1)];}
 }
 strategies.set(stateKey(),legs);$('strategy-preset').value=type;if(render)renderStrategy();
}
function addLeg(c){
 const legs=currentLegs();if(legs.length>=4){notify('Four-leg prototype limit reached. Remove a leg before adding another.');return;}
 strategies.set(stateKey(),[...legs,makeLeg(c,side)]);$('strategy-preset').value='empty';renderStrategy();notify(`${side===1?'Buy':'Sell'} leg added to the model. No order placed.`);
}
function renderStrategy(){
 const legs=currentLegs();$('strategy-reference').textContent=expiry?`${underlying(active)} · ${dateLabel(expiry)} · entry premiums fixed`:'Select an underlying with listed options to build a model.';
 $('strategy-legs').innerHTML=legs.length?legs.map((l,i)=>`<div class="leg"><span class="leg-side ${l.side<0?'sell':''}">${l.side>0?'BUY':'SELL'}</span><div><div class="leg-name">${number(l.strike,0)} ${l.type}</div><div class="leg-meta">${money(l.premium)} · lot ${l.lot}<label> × <input id="leg-qty-${i}" data-qty="${i}" type="number" min="1" max="100" step="1" value="${l.qty}" aria-label="Lots for ${esc(l.symbol)}" aria-describedby="leg-error-${i}"></label></div><span id="leg-error-${i}" class="leg-error negative" hidden>Use 1–100 whole lots.</span></div><button class="leg-remove" data-remove="${i}" aria-label="Remove ${esc(l.symbol)} model leg">${svgIcon('close')}</button></div>`).join(''):'<p class="leg-empty">Choose a premium in the options chain to add your first hypothetical leg.</p>';
 const result=M.strategy(legs);if(!result)return;
 $('max-loss').textContent=money(result.loss);$('max-profit').textContent=money(result.profit);$('net-premium').textContent=money(Math.abs(result.debit));$('premium-label').textContent=result.debit>=0?'Net debit':'Net credit';
 $('breakeven').textContent=result.breaks.length?result.breaks.map(n=>number(n,0)).join(' / '):'—';
 renderPayoff();
}
function payoffGeometry(){
 const spot=spotFor(underlying(active)),legs=currentLegs(),strikes=legs.map(l=>l.strike);
 const bounds=M.strategy(legs),landmarks=[spot,...strikes,...(bounds?.breaks||[])];
 const span=Math.max(Math.max(...landmarks)-Math.min(...landmarks),spot*.008),padding=Math.max(span*.6,spot*.006);
 const lo=Math.max(0,Math.min(...landmarks)-padding),hi=Math.max(...landmarks)+padding;
 const points=[...new Set([...Array.from({length:81},(_,i)=>lo+(hi-lo)*i/80),...landmarks])].sort((a,b)=>a-b);
 const values=points.map(value=>({spot:value,pnl:M.payoff(legs,value)}));
 const min=Math.min(0,...values.map(v=>v.pnl)),max=Math.max(1,...values.map(v=>v.pnl)),pad=Math.max(1,(max-min)*.14);
 const width=$('payoff-chart').clientWidth||258,height=190;
 return {lo,hi,values,width,height,x:s=>44+(s-lo)/(hi-lo)*(width-55),y:p=>height-29-(p-min+pad)/(max-min+2*pad)*(height-45)};
}
function renderPayoff(){
 const g=payoffGeometry();currentPayoff=g.values;
 const spot=spotFor(underlying(active));$('scenario-range').min=(g.lo/spot*100).toFixed(2);$('scenario-range').max=(g.hi/spot*100).toFixed(2);$('scenario-range').step='0.05';
 const bounds=M.strategy(currentLegs()),strikes=[...new Set(currentLegs().map(l=>l.strike))].sort((a,b)=>a-b);
 $('payoff-landmarks').textContent=strikes.length?`Strikes ${strikes.map(n=>number(n,0)).join(' / ')} · breakeven ${(bounds?.breaks||[]).map(n=>number(n,0)).join(' / ')||'none'}`:'Add model legs to inspect expiry outcomes.';
 const coords=g.values.map(p=>`${g.x(p.spot)},${g.y(p.pnl)}`).join(' '),zero=g.y(0),left=g.x(g.lo),right=g.x(g.hi);
 const ticks=[Math.min(...g.values.map(v=>v.pnl)),0,Math.max(...g.values.map(v=>v.pnl))];
 let content='';
 [...new Set(ticks)].forEach(v=>{content+=`<line x1="${left}" y1="${g.y(v)}" x2="${right}" y2="${g.y(v)}" stroke="var(--line)" stroke-dasharray="${v===0?'4 4':'none'}"/><text x="${left-7}" y="${g.y(v)+4}" text-anchor="end">${compact(v)}</text>`;});
 content+=`<polygon points="${left},${zero} ${coords} ${right},${zero}" fill="var(--plot)" opacity=".08"/><polyline points="${coords}" fill="none" stroke="var(--plot)" stroke-width="2" stroke-linejoin="round"/>`;
 [g.lo,(g.lo+g.hi)/2,g.hi].forEach((v,i)=>{content+=`<text x="${g.x(v)}" y="${g.height-7}" text-anchor="${i===0?'start':i===2?'end':'middle'}">${number(v,0)}</text>`;});
 content+='<line id="scenario-line" y1="12" y2="162" stroke="var(--muted)" stroke-dasharray="3 3"/><circle id="scenario-dot" r="4" fill="var(--plot)" stroke="var(--surface)" stroke-width="2"/>';
 $('payoff-chart').setAttribute('viewBox',`0 0 ${g.width} ${g.height}`);$('payoff-chart').innerHTML=content;
 $('payoff-table').innerHTML=`<table class="plain-table"><caption class="sr-only">Hypothetical expiry payoff</caption><thead><tr><th>Underlying ₹</th><th>Net payoff ₹</th></tr></thead><tbody>${g.values.filter((v,i)=>i%8===0||currentLegs().some(l=>l.strike===v.spot)||(M.strategy(currentLegs())?.breaks||[]).includes(v.spot)).map(v=>`<tr><td>${number(v.spot)}</td><td>${number(v.pnl)}</td></tr>`).join('')}</tbody></table>`;
 updateScenario();
}
function updateScenario(){
 const s=spotFor(underlying(active))*Number($('scenario-range').value)/100,p=M.payoff(currentLegs(),s),g=payoffGeometry();
 $('scenario-price').textContent=money(s);$('scenario-pnl').textContent=(p>0?'+':'')+money(p);$('scenario-pnl').className=p>=0?'positive':'negative';
 $('scenario-line')?.setAttribute('x1',g.x(s));$('scenario-line')?.setAttribute('x2',g.x(s));$('scenario-dot')?.setAttribute('cx',g.x(s));$('scenario-dot')?.setAttribute('cy',g.y(p));
}
function inspectPayoff(index){payoffIndex=Math.max(0,Math.min(currentPayoff.length-1,index));const p=currentPayoff[payoffIndex];$('payoff-tooltip').hidden=false;$('payoff-tooltip').textContent=`Expiry ${money(p.spot)} · payoff ${money(p.pnl)}`;$('payoff-chart').setAttribute('aria-label',$('payoff-tooltip').textContent);}
function chartOptions(host){return {width:host.clientWidth,height:host.clientHeight,layout:{background:{type:'solid',color:css('--surface')},textColor:css('--muted'),fontSize:11,fontFamily:'Roboto Mono, monospace'},grid:{vertLines:{visible:false},horzLines:{color:css('--grid')}},rightPriceScale:{borderColor:css('--line'),scaleMargins:{top:.13,bottom:.23}},timeScale:{borderColor:css('--line'),timeVisible:period!==1440,secondsVisible:false,rightOffset:5,barSpacing:7,tickMarkFormatter:time=>new Date(time*1000).toLocaleString('en-IN',period===1440?{day:'2-digit',month:'short',timeZone:'Asia/Kolkata'}:{hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'Asia/Kolkata'})},crosshair:{mode:0,vertLine:{color:css('--muted'),labelBackgroundColor:css('--raised')},horzLine:{color:css('--muted'),labelBackgroundColor:css('--raised')}},localization:{priceFormatter:v=>number(v),timeFormatter:t=>new Date(t*1000).toLocaleString('en-IN',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'Asia/Kolkata'})},handleScale:true,handleScroll:true};}
function destroyCharts(){for(const ref of chartRefs){ref.observer.disconnect();ref.chart.remove();}chartRefs=[];mainChart=null;priceSeries=null;pendingTrend=null;}
function createPriceChart(id,r,isMain){
 const host=$(id);host.innerHTML='';const chart=LightweightCharts.createChart(host,chartOptions(host));
 const series=chart.addCandlestickSeries({upColor:css('--plot'),downColor:css('--surface'),borderUpColor:css('--plot'),borderDownColor:css('--muted'),wickUpColor:css('--plot'),wickDownColor:css('--muted'),priceLineColor:css('--plot'),priceLineWidth:1,priceFormat:{type:'price',precision:2,minMove:.01}});
 const data=isMain?bars:seriesFor(r);series.setData(data.map(({volume,...b})=>b));
 const volume=chart.addHistogramSeries({priceFormat:{type:'volume'},priceScaleId:'volume',lastValueVisible:false,priceLineVisible:false});volume.priceScale().applyOptions({scaleMargins:{top:.85,bottom:0}});volume.setData(data.map(b=>({time:b.time,value:b.volume,color:css('--line')})));
 if(isMain){
  mainChart=chart;priceSeries=series;
  emaSeries=chart.addLineSeries({color:css('--ema'),lineWidth:1,lineStyle:2,priceLineVisible:false,lastValueVisible:false,title:'EMA 20'});
  vwapSeries=chart.addLineSeries({color:css('--vwap'),lineWidth:1,lineStyle:1,priceLineVisible:false,lastValueVisible:false,title:'VWAP'});
  const indicators=M.indicators(data);emaSeries.setData(indicators.map(i=>({time:i.time,value:i.ema})));vwapSeries.setData(indicators.map(i=>({time:i.time,value:i.vwap})));
  emaSeries.applyOptions({visible:$('ema-toggle').getAttribute('aria-pressed')==='true'});vwapSeries.applyOptions({visible:$('vwap-toggle').getAttribute('aria-pressed')==='true'});
  chart.subscribeCrosshairMove(e=>{const b=e.seriesData.get(series);if(b?.close)showOhlc(b,e.time);});
  const handleDrawing=e=>{if(!e.point||!e.time||drawing==='cross')return;const price=series.coordinateToPrice(e.point.y);if(price===null)return;const saved=drawingStore.get(key(active))||[];
   if(drawing==='level'){if(saved.length>=8){notify('Eight-drawing prototype limit. Clear drawings to start again.');return;}saved.push({kind:'level',price});drawingStore.set(key(active),saved);series.createPriceLine({price,color:css('--amber'),lineWidth:1,lineStyle:2,axisLabelVisible:true,title:'LEVEL'});notify(`Price level marked at ${money(price)}.`);}
   if(drawing==='trend'){if(!pendingTrend){pendingTrend={time:e.time,value:price};notify('Choose a second point at a different time.');return;}if(pendingTrend.time===e.time){notify('Choose a different time for the second point.');return;}const points=[pendingTrend,{time:e.time,value:price}].sort((a,b)=>a.time-b.time);saved.push({kind:'trend',points});drawingStore.set(key(active),saved);const line=chart.addLineSeries({color:css('--amber'),lineWidth:2,priceLineVisible:false,lastValueVisible:false});line.setData(points);pendingTrend=null;}
  };
  // Native clicks avoid the chart library swallowing the second rapid drawing point.
  let pointerStart=null;
  host.onpointerdown=e=>{pointerStart={x:e.clientX,y:e.clientY};};
  host.onclick=e=>{if(!pointerStart||Math.hypot(e.clientX-pointerStart.x,e.clientY-pointerStart.y)>5)return;const canvas=host.querySelector('canvas'),rect=canvas?.getBoundingClientRect();if(!rect)return;const x=e.clientX-rect.left,y=e.clientY-rect.top;if(x<0||y<0||x>rect.width||y>rect.height)return;handleDrawing({point:{x,y},time:chart.timeScale().coordinateToTime(x)});};
  for(const saved of drawingStore.get(key(active))||[]){if(saved.kind==='level')series.createPriceLine({price:saved.price,color:css('--amber'),lineWidth:1,lineStyle:2,axisLabelVisible:true,title:'LEVEL'});else{const line=chart.addLineSeries({color:css('--amber'),lineWidth:2,priceLineVisible:false,lastValueVisible:false});line.setData(saved.points);}}
  if(selectedStrike!==null&&active.kind!=='options')series.createPriceLine({price:selectedStrike,color:css('--amber'),lineWidth:1,lineStyle:2,axisLabelVisible:true,title:'STRIKE'});
  showOhlc(data.at(-1),data.at(-1).time);
  let cursor=data.length-1;host.tabIndex=0;host.setAttribute('role','region');host.setAttribute('aria-label','Interactive simulated price chart. Use arrow keys to inspect bars, or open the data table.');host.onkeydown=e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();cursor=Math.min(cursor,Number($('replay-range').value)-1);cursor=Math.max(0,Math.min(Number($('replay-range').value)-1,cursor+(e.key==='ArrowRight'?1:-1)));chart.setCrosshairPosition(data[cursor].close,data[cursor].time,series);showOhlc(data[cursor],data[cursor].time,true);};
 if(quad){const label=document.createElement('span');label.className='mini-chart-title active-pane-label';label.textContent=r.symbol+' · ACTIVE';host.append(label);}
 }else{const label=document.createElement('button');label.type='button';label.className='mini-chart-title mini-chart-selector';label.textContent=r.symbol+' · open';label.setAttribute('aria-label','Make '+r.symbol+' the active instrument');label.onclick=()=>activate(r);host.append(label);}
 chart.timeScale().fitContent();const observer=new ResizeObserver(()=>{if(host.clientWidth)chart.applyOptions({width:host.clientWidth,height:host.clientHeight});});observer.observe(host);chartRefs.push({chart,series,volume,observer,data});return chart;
}
function showOhlc(b,time,announce=false){const text=`O ${number(b.open)}  H ${number(b.high)}  L ${number(b.low)}  C ${number(b.close)}`;$('ohlc-readout').textContent=text;if(announce)$('chart-announcement').textContent=`${new Date(time*1000).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})}. ${text}`;}
function renderCharts(){
 if(!window.LightweightCharts){$('chart-unavailable').hidden=false;return;}
 destroyCharts();bars=seriesFor(active);$('chart-grid').classList.toggle('quad',quad);['compare-one','compare-two','compare-three'].forEach(id=>$(id).hidden=!quad);
 createPriceChart('main-chart',active,true);
 if(quad){const peers=['NIFTY','BANKNIFTY','SENSEX','FINNIFTY','INFY'].map(underlyingRecord).filter(r=>key(r)!==key(active)).slice(0,3);['compare-one','compare-two','compare-three'].forEach((id,i)=>createPriceChart(id,peers[i],false));}
 $('bar-table').innerHTML=`<table class="plain-table"><caption class="sr-only">Generated OHLC and volume, not historical prices</caption><thead><tr><th>Time IST</th><th>Open ₹</th><th>High ₹</th><th>Low ₹</th><th>Close ₹</th><th>Volume</th></tr></thead><tbody>${bars.map(b=>`<tr><td>${esc(new Date(b.time*1000).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}))}</td>${['open','high','low','close'].map(k=>`<td>${number(b[k])}</td>`).join('')}<td>${number(b.volume,0)}</td></tr>`).join('')}</tbody></table>`;
 applyReplay();
}
function applyReplay(){
 if(!chartRefs.length)return;const n=Number($('replay-range').value),b=bars.slice(0,n),ind=M.indicators(b),main=chartRefs[0];
 main.series.setData(b.map(({volume,...r})=>r));main.volume.setData(b.map(r=>({time:r.time,value:r.volume,color:css('--line')})));emaSeries?.setData(ind.map(i=>({time:i.time,value:i.ema})));vwapSeries?.setData(ind.map(i=>({time:i.time,value:i.vwap})));$('replay-count').textContent=`${n} / 150`;showOhlc(b.at(-1),b.at(-1).time);
}
function stopReplay(){if(replayTimer){clearInterval(replayTimer);replayTimer=null;}$('replay-button').setAttribute('aria-label','Play simulated chart replay');}
function showView(view){$('market-view').hidden=view!=='market';$('chart-workspace').hidden=view==='market';$('view-workspace').classList.toggle('active',view!=='market');$('view-market').classList.toggle('active',view==='market');$('view-workspace').setAttribute('aria-pressed',String(view!=='market'));$('view-market').setAttribute('aria-pressed',String(view==='market'));if(view==='market')renderMarket();}
const sectors={
 'BANKS & FINANCE':['HDFCBANK','ICICIBANK','SBIN','KOTAKBANK','AXISBANK','BAJFINANCE','BAJAJFINSV','HDFCLIFE','SBILIFE','JIOFIN'],
 'TECHNOLOGY':['TCS','INFY','HCLTECH','WIPRO','TECHM'],
 'ENERGY & UTILITIES':['RELIANCE','ONGC','NTPC','POWERGRID','COALINDIA','BPCL'],
 'CONSUMER':['HINDUNILVR','ITC','TITAN','ASIANPAINT','NESTLEIND','BRITANNIA','TRENT'],
 'AUTOMOBILES':['MARUTI','M&M','TVSMOTOR','BAJAJ-AUTO','EICHERMOT','HEROMOTOCO'],
 'INDUSTRY & MATERIALS':['LT','ULTRACEMCO','GRASIM','TATASTEEL','JSWSTEEL','HINDALCO','ADANIENT','ADANIPORTS'],
 'HEALTHCARE':['SUNPHARMA','DRREDDY','CIPLA','APOLLOHOSP','DIVISLAB'],
 'TELECOM':['BHARTIARTL'],
 'AVIATION':['INDIGO'],
 'DEFENCE':['BEL']
};
function marketRows(){let used=new Set();const groups=[];let total=0;for(const [sector,symbols] of Object.entries(sectors)){const rows=[];for(const symbol of symbols){const r=cashBySymbol.get(symbol);if(r&&!used.has(symbol)&&total<50){rows.push(r);used.add(symbol);total++;}}groups.push({sector,rows});}return groups;}
function renderMarket(){
 const groups=marketRows(),all=groups.flatMap(g=>g.rows),up=all.filter(r=>changeFor(r)>=0).length;
 document.querySelector('.view-heading p').textContent=`${all.length}-stock pulse · equally weighted, simulated moves. Select a tile to open its chart.`;
 document.querySelector('.market-footnote').textContent=`This pulse map covers a curated ${all.length}-stock sample, not the whole exchange. Group changes are unweighted means of shown simulations. The instrument search covers the imported catalog. Tile size is layout only, not market capitalisation.`;
 $('market-summary').innerHTML=`<div><strong>${all.length}</strong>sample stocks</div><div><strong class="positive">${up}</strong>up in simulation</div><div><strong class="negative">${all.length-up}</strong>down in simulation</div><div>Return scale: −3% to +3% · saturation shows magnitude</div>`;
 $('market-map').innerHTML=groups.filter(g=>g.rows.length).map(g=>{const mean=g.rows.reduce((s,r)=>s+changeFor(r),0)/g.rows.length;return `<section class="sector" style="flex-grow:${g.rows.length}"><div class="sector-heading">${esc(g.sector)}<span class="${mean>=0?'positive':'negative'}">${mean>=0?'+':''}${mean.toFixed(2)}%</span></div><div class="sector-grid">${g.rows.map(r=>{const change=changeFor(r),intensity=10+Math.min(3,Math.abs(change))/3*45;return `<button class="market-tile" data-record="${esc(key(r))}" style="background:color-mix(in srgb,var(--${change>=0?'rise':'fall'}) ${intensity}%,var(--surface))" aria-label="Open ${esc(r.symbol)}, simulated move ${changeText(r)}"><strong>${esc(r.symbol)}</strong><span>${changeText(r)}</span></button>`;}).join('')}</div></section>`;}).join('');
 $('market-table').innerHTML=`<table class="plain-table"><thead><tr><th>Symbol</th><th>Simulated price ₹</th><th>Simulated change</th></tr></thead><tbody>${all.map(r=>`<tr><td><button class="text-button" data-record="${esc(key(r))}">${esc(r.symbol)}</button></td><td>${number(recordPrice(r))}</td><td>${changeText(r)}</td></tr>`).join('')}</tbody></table>`;
}
function openUniverse(){if(!catalog){notify('Instrument catalog is still loading. Try again shortly.');return;}$('universe-dialog').showModal();renderUniverse();$('universe-query').focus();}
function renderUniverse(){
 const query=$('universe-query').value.trim().toLowerCase().split(/\s+/).filter(Boolean),exchange=$('universe-exchange').value;
 const matches=records.filter(r=>r.kind===category&&(exchange==='all'||(exchange==='NSE'?['NSE','NFO'].includes(r.exchange):['BSE','BFO'].includes(r.exchange)))&&query.every(q=>r.search.includes(q)));
 const shown=matches.slice(0,60);$('universe-result-count').textContent=`${matches.length.toLocaleString('en-IN')} matches · showing ${shown.length}${matches.length>60?' · narrow your search to find the rest':''}`;
 $('universe-results').innerHTML=shown.length?shown.map(r=>`<button class="universe-result" data-record="${esc(key(r))}"><strong>${esc(r.symbol)}</strong><span class="exchange">${esc(r.exchange)} / ${esc(r.kind==='cash'?'CASH':r.contract?.[6]||'INDEX')}</span><span class="description">${esc(r.name)}</span><span class="meta">${r.contract?esc(dateLabel(r.contract[3]))+' · lot '+r.contract[5]:'Open chart'}</span></button>`).join(''):'<p class="empty-state">No matching instruments in this catalog snapshot. Try a symbol, company name, underlying or strike.</p>';
}
function wire(){
 document.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();dialog.close();}}));
 document.addEventListener('click',e=>{const target=e.target.closest('[data-record]');if(target){const r=byKey.get(target.dataset.record);if(r)activate(r);}});
 ['open-universe','rail-universe','watch-add','watch-universe','instrument-picker'].forEach(id=>$(id).addEventListener('click',openUniverse));
 $('universe-close').onclick=()=>$('universe-dialog').close();$('universe-query').oninput=()=>{clearTimeout(queryTimer);queryTimer=setTimeout(renderUniverse,100);};$('universe-exchange').onchange=renderUniverse;
 document.querySelectorAll('[data-category]').forEach(b=>b.onclick=()=>{category=b.dataset.category;document.querySelectorAll('[data-category]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));renderUniverse();});
 document.addEventListener('keydown',e=>{if(e.key==='/'&&!['INPUT','SELECT','TEXTAREA'].includes(document.activeElement?.tagName)&&!$('help-dialog').open&&!$('universe-dialog').open){e.preventDefault();openUniverse();}});
 $('view-workspace').onclick=()=>{showView('workspace');renderCharts();};$('view-market').onclick=()=>showView('market');
 $('market-table-toggle').onclick=()=>{const show=$('market-table').hidden;$('market-table').hidden=!show;$('market-map').hidden=show;$('market-table-toggle').setAttribute('aria-pressed',String(show));$('market-table-toggle').textContent=show?'Map view':'Table view';};
 $('watch-mobile').onclick=()=>$('watch-panel').classList.toggle('mobile-open');
 $('pin-instrument').onclick=()=>{const at=watch.findIndex(r=>key(r)===key(active));if(at>=0)watch.splice(at,1);else watch.push(active);renderWatch();notify(at>=0?'Removed from session watchlist.':'Added to session watchlist. Nothing is saved between visits.');};
 $('guide-toggle').onclick=()=>{guided=!guided;$('guide-toggle').setAttribute('aria-pressed',String(guided));$('guide-note').hidden=!guided;};
 ['help-open','method-open'].forEach(id=>$(id).onclick=()=>$('help-dialog').showModal());$('help-close').onclick=()=>$('help-dialog').close();
 $('theme-toggle').onclick=()=>{const light=document.documentElement.dataset.theme==='light';document.documentElement.dataset.theme=light?'dark':'light';$('theme-toggle').setAttribute('aria-label',`Switch to ${light?'light':'dark'} theme`);renderCharts();renderPayoff();};
 document.querySelectorAll('[data-period]').forEach(b=>b.onclick=()=>{period=Number(b.dataset.period);document.querySelectorAll('[data-period]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));stopReplay();$('replay-range').value='150';renderCharts();});
 $('ema-toggle').onclick=()=>{const visible=$('ema-toggle').getAttribute('aria-pressed')!=='true';$('ema-toggle').setAttribute('aria-pressed',String(visible));emaSeries?.applyOptions({visible});};
 $('vwap-toggle').onclick=()=>{const visible=$('vwap-toggle').getAttribute('aria-pressed')!=='true';$('vwap-toggle').setAttribute('aria-pressed',String(visible));vwapSeries?.applyOptions({visible});};
 $('layout-toggle').onclick=()=>{quad=!quad;$('layout-toggle').setAttribute('aria-pressed',String(quad));$('layout-toggle').setAttribute('aria-label',quad?'Switch to single-chart layout':'Switch to four-chart layout');renderCharts();};
 $('focus-chart').onclick=()=>{const focused=$('workspace').classList.toggle('focus');$('focus-chart').setAttribute('aria-pressed',String(focused));$('focus-chart').setAttribute('aria-label',focused?'Restore complete workspace':'Expand chart workspace');};
 document.querySelectorAll('[data-tool]').forEach(b=>b.onclick=()=>{drawing=b.dataset.tool;pendingTrend=null;document.querySelectorAll('[data-tool]').forEach(x=>{x.classList.toggle('active',x===b);x.setAttribute('aria-pressed',String(x===b));});$('chart-status').textContent=drawing==='level'?'Select a price on the chart to mark a horizontal level.':drawing==='trend'?'Select two different time points to draw a trend line.':'Drag to pan · scroll to zoom · filled candles close up, hollow close down';});
 $('clear-drawings').onclick=()=>{drawingStore.delete(key(active));selectedStrike=null;renderCharts();renderChain();notify('Chart drawings cleared.');};
 $('price-table-toggle').onclick=()=>{const expanded=$('bar-table').hidden;$('bar-table').hidden=!expanded;$('price-table-toggle').setAttribute('aria-expanded',String(expanded));};
 $('replay-range').oninput=()=>{stopReplay();applyReplay();};$('replay-button').onclick=()=>{if(replayTimer){stopReplay();return;}if(Number($('replay-range').value)>=150)$('replay-range').value='50';$('replay-button').setAttribute('aria-label','Pause simulated chart replay');replayTimer=setInterval(()=>{const n=Number($('replay-range').value)+1;$('replay-range').value=String(n);applyReplay();if(n>=150)stopReplay();},180);};
 $('option-expiry').onchange=()=>{expiry=$('option-expiry').value;selectedStrike=null;renderChain();ensureStrategy();renderStrategy();renderCharts();};$('all-strikes').onchange=renderChain;
 $('side-buy').onclick=()=>setSide(1);$('side-sell').onclick=()=>setSide(-1);
 $('chain-body').onclick=e=>{const add=e.target.closest('[data-leg]'),chart=e.target.closest('[data-contract]'),strike=e.target.closest('[data-strike]');if(add){const r=byKey.get(add.dataset.leg);if(r)addLeg(r.contract);}if(chart){const r=byKey.get(chart.dataset.contract);if(r)activate(r);}if(strike){const price=Number(strike.dataset.strike);if(active.kind==='options'){const r=underlyingRecord(underlying(active));activate(r);}selectedStrike=price;renderChain();renderCharts();notify(`${number(price,0)} strike routed to the underlying chart.`);}};
 $('strategy-preset').onchange=()=>loadPreset($('strategy-preset').value);$('clear-legs').onclick=()=>loadPreset('empty');
 $('strategy-legs').onclick=e=>{const button=e.target.closest('[data-remove]');if(button){const legs=[...currentLegs()];legs.splice(Number(button.dataset.remove),1);strategies.set(stateKey(),legs);renderStrategy();}};
 $('strategy-legs').onchange=e=>{const input=e.target.closest('[data-qty]');if(!input)return;const n=input.valueAsNumber,i=Number(input.dataset.qty),valid=Number.isInteger(n)&&n>=1&&n<=100;$(`leg-error-${i}`).hidden=valid;input.setAttribute('aria-invalid',String(!valid));if(valid){currentLegs()[i].qty=n;renderStrategy();}};
 $('scenario-range').oninput=updateScenario;
 $('model-iv').oninput=()=>{iv=Number($('model-iv').value)/100;$('iv-value').textContent=(iv*100).toFixed(0)+'%';renderChain();if(active.kind==='options'){renderQuote();renderCharts();}renderWatch();};
 $('payoff-chart').onpointermove=e=>{const point=$('payoff-chart').createSVGPoint();point.x=e.clientX;point.y=e.clientY;const x=point.matrixTransform($('payoff-chart').getScreenCTM().inverse()).x,g=payoffGeometry();const value=g.lo+Math.max(0,Math.min(1,(x-44)/(g.width-55)))*(g.hi-g.lo);inspectPayoff(currentPayoff.reduce((best,p,i)=>Math.abs(p.spot-value)<Math.abs(currentPayoff[best].spot-value)?i:best,0));};
 $('payoff-chart').onpointerleave=()=>{$('payoff-tooltip').hidden=true;};$('payoff-chart').onfocus=()=>inspectPayoff(payoffIndex);$('payoff-chart').onblur=()=>{$('payoff-tooltip').hidden=true;};$('payoff-chart').onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();inspectPayoff(payoffIndex+(e.key==='ArrowRight'?1:-1));$('chart-announcement').textContent=$('payoff-tooltip').textContent;}};
 window.addEventListener('resize',()=>{if(active)renderPayoff();});
}
function setSide(value){side=value;$('side-buy').setAttribute('aria-pressed',String(value===1));$('side-sell').setAttribute('aria-pressed',String(value===-1));renderChain();}
async function start(){
 document.documentElement.dataset.theme='dark';
 try{
  const response=await fetch('catalog.json');if(!response.ok)throw Error('HTTP '+response.status);const data=await response.json();
  if(!Array.isArray(data.cash)||!Array.isArray(data.indices)||!Array.isArray(data.derivatives)||!data.meta?.retrievedAt)throw Error('Invalid catalog format');catalog=data;
  for(const row of catalog.cash){if(row.length<3||!row.every(v=>typeof v==='string'))continue;const r=record(...row,'cash');records.push(r);if(r.exchange==='NSE'||!cashBySymbol.has(r.symbol))cashBySymbol.set(r.symbol,r);}
  for(const row of catalog.indices){if(row.length<3||!row.every(v=>typeof v==='string'))continue;records.push(record(...row,'indices'));}
  for(const c of catalog.derivatives){if(c.length!==7||!Number.isFinite(c[4])||!Number.isInteger(c[5])||c[5]<1||!['CE','PE','FUT'].includes(c[6])||(c[6]!=='FUT'&&c[4]<=0)||!/^\d{4}-\d{2}-\d{2}$/.test(c[3]))continue;const r=record(c[0],c[1],c[2],c[6]==='FUT'?'futures':'options',c);records.push(r);if(!derivatives.has(c[2]))derivatives.set(c[2],[]);derivatives.get(c[2]).push(c);}
  records.forEach(r=>byKey.set(key(r),r));
  const options=records.filter(r=>r.kind==='options').length,futures=records.filter(r=>r.kind==='futures').length;
  $('catalog-count').textContent=records.length.toLocaleString('en-IN')+' instruments';$('catalog-date').textContent='Metadata snapshot · '+dateLabel(baseDate());
  $('universe-coverage').textContent=`${catalog.cash.length.toLocaleString('en-IN')} cash listings · ${options.toLocaleString('en-IN')} options · ${futures} futures · ${catalog.indices.length} indices`;
  $('connection-status').textContent=`${records.length.toLocaleString('en-IN')} catalog instruments · all prices simulated`;
  $('provenance-copy').textContent=`${catalog.cash.length.toLocaleString('en-IN')} NSE/BSE cash listings, ${options.toLocaleString('en-IN')} NFO/BFO equity options, ${futures} equity futures and ${catalog.indices.length} indices from the public Kite instrument snapshot retrieved ${dateLabel(baseDate())}. Cash listings include more than common shares. Expiries, strikes and lot sizes are metadata, not a real-time quote or a guarantee of tradability.`;
  active=underlyingRecord('NIFTY');watch=['NIFTY','BANKNIFTY','RELIANCE','HDFCBANK','ICICIBANK','INFY','TCS','SBIN','LT'].map(underlyingRecord);watch.forEach(r=>byKey.set(key(r),r));
  wire();renderTape();activate(active);
 }catch(error){$('catalog-count').textContent='Catalog unavailable';$('connection-status').textContent='Catalog failed to load';$('chain-empty').hidden=false;$('chain-empty').textContent='The local instrument catalog could not be loaded. Open this prototype through its HTTP server and reload. '+error.message;$('option-table').hidden=true;$('ohlc-readout').textContent='Catalog unavailable — see message below';console.error(error);}
}
start();
