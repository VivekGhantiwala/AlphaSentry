import { useEffect, useState } from 'react';
import {
  fetchOptionChain, fetchOptionPayoff,
  type OptionChainResponse, type OptionLeg, type OptionPayoffResponse,
} from '../../api/client';
import type { DataMode, Instrument, InstrumentId } from '../../domain/market';
import { PayoffChart } from './PayoffChart';

interface OptionsLabProps {
  instrument: Instrument;
  initialSpot: number;
  valuationAsOf: string;
  dataMode: DataMode;
  enabled?: boolean;
  onRouteStrike: (underlying: InstrumentId, strike: number) => void;
}

type Leg = OptionLeg & { key: number };
const money = (value: number) => value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function OptionsLab({ instrument, initialSpot, valuationAsOf, dataMode, enabled, onRouteStrike }: OptionsLabProps) {
  const scenarioEnabled = enabled ?? dataMode === 'synthetic';
  const [spot, setSpot] = useState(String(Number(initialSpot.toFixed(2))));
  const [iv, setIv] = useState('25');
  const [rate, setRate] = useState('6');
  const [expiry, setExpiry] = useState(instrument.expiry ?? '');
  const [side, setSide] = useState<1 | -1>(1);
  const [scenario, setScenario] = useState(String(Number(initialSpot.toFixed(2))));
  const [legs, setLegs] = useState<Leg[]>([]);
  const [nextKey, setNextKey] = useState(1);
  const [message, setMessage] = useState('');
  const [chainState, setChainState] = useState<{ key: string; response?: OptionChainResponse; error?: boolean }>();
  const [payoffState, setPayoffState] = useState<{ key: string; response?: OptionPayoffResponse; error?: boolean }>();
  const validInputs = spot !== '' && Number(spot) > 0 && Number(spot) <= 1e12 &&
    iv !== '' && Number(iv) > 0 && Number(iv) <= 500 && rate !== '' &&
    Number.isFinite(Number(rate)) && Math.abs(Number(rate)) <= 100 && /^\d{4}-\d{2}-\d{2}$/.test(valuationAsOf);
  const chainKey = validInputs && scenarioEnabled ? JSON.stringify({
    instrument: instrument.id, as_of: valuationAsOf, spot: Number(spot),
    volatility: Number(iv) / 100, rate: Number(rate) / 100, expiry: expiry || null,
  }) : '';
  const chain = chainState?.key === chainKey ? chainState.response : undefined;
  const validLots = legs.every(leg => Number.isInteger(leg.lots) && leg.lots > 0);
  const expiredLegs = legs.some(leg => leg.expiry < valuationAsOf);
  const payoffKey = scenarioEnabled && legs.length && validLots && !expiredLegs &&
    scenario !== '' && Number.isFinite(Number(scenario)) && Number(scenario) >= 0 ? JSON.stringify({
      as_of: valuationAsOf, underlying_price: Number(scenario),
      legs: legs.map(({ key: _key, ...leg }) => leg),
    }) : '';
  const payoff = payoffState?.key === payoffKey ? payoffState.response : undefined;

  useEffect(() => {
    if (!chainKey) return;
    const controller = new AbortController();
    fetchOptionChain(JSON.parse(chainKey), controller.signal)
      .then(response => { if (!controller.signal.aborted) setChainState({ key: chainKey, response }); })
      .catch(() => { if (!controller.signal.aborted) setChainState({ key: chainKey, error: true }); });
    return () => controller.abort();
  }, [chainKey]);

  useEffect(() => {
    if (!payoffKey) return;
    const controller = new AbortController();
    fetchOptionPayoff(JSON.parse(payoffKey), controller.signal)
      .then(response => { if (!controller.signal.aborted) setPayoffState({ key: payoffKey, response }); })
      .catch(() => { if (!controller.signal.aborted) setPayoffState({ key: payoffKey, error: true }); });
    return () => controller.abort();
  }, [payoffKey]);

  function addLeg(contract: OptionChainResponse['contracts'][number]) {
    if (!chain?.expiry) return;
    if (legs.length === 4) { setMessage('At most four legs per strategy.'); return; }
    if (legs.some(leg => leg.expiry !== chain.expiry || leg.underlying !== chain.underlying)) {
      setMessage('All legs must use the same underlying and expiry. Remove existing legs first.'); return;
    }
    setLegs([...legs, { key: nextKey, underlying: chain.underlying, expiry: chain.expiry,
      option_type: contract.option_type, strike: contract.strike, lot_size: contract.lot_size,
      lots: 1, side, entry_premium: contract.valuation.premium }]);
    setNextKey(nextKey + 1); setMessage('');
  }

  const strikes = [...new Set(chain?.contracts.map(contract => contract.strike) ?? [])];
  const inputError = !validLots ? 'Lots must be a positive whole number.' : expiredLegs
    ? 'Strategy expiry precedes the valuation date. Remove expired legs before modelling.' : message;

  return (
    <section className="options-lab" aria-label="Options lab">
      <header className="options-heading">
        <div><h2>Options lab</h2></div>
        <span className="mode-badge">MODEL VALUES · NOT QUOTES</span>
      </header>
      <p className="option-context">Valued as of <strong>{valuationAsOf || 'Not selected'}</strong> · {chain?.underlying ?? instrument.id}</p>
      {!scenarioEnabled ? (
        <p className="options-state" role="status">Historical contract data unavailable. No model chain substituted.</p>
      ) : <>
        <div className="option-inputs">
          <label>Assumed spot<input aria-label="Assumed spot" type="number" min="0.01" step="any" value={spot} onChange={event => setSpot(event.target.value)} /></label>
          <label>IV (%)<input aria-label="Assumed IV (%)" type="number" min="0.01" max="500" step="any" value={iv} onChange={event => setIv(event.target.value)} /></label>
          <label>Rate (%)<input aria-label="Assumed rate (%)" type="number" min="-100" max="100" step="any" value={rate} onChange={event => setRate(event.target.value)} /></label>
          <label>Expiry<select aria-label="Model expiry" value={expiry || chain?.expiry || ''} onChange={event => setExpiry(event.target.value)}>
            {(chain?.expiries ?? (expiry ? [expiry] : [])).map(value => <option key={value}>{value}</option>)}
            {!expiry && !chain?.expiry && <option value="">Unavailable</option>}
          </select></label>
          <label>New leg<select aria-label="Leg side" value={side} onChange={event => setSide(Number(event.target.value) as 1 | -1)}><option value="1">Buy model leg</option><option value="-1">Sell model leg</option></select></label>
        </div>
        {!validInputs ? <p role="status" className="options-state">Enter a positive spot, IV from 0–500%, rate from −100–100%, and a valuation date.</p>
          : chainState?.key === chainKey && chainState.error ? <p role="status" className="options-state">Options API unavailable. No prices substituted.</p>
          : !chain ? <p role="status" className="options-state">Loading model chain…</p>
          : chain.unavailable_reason ? <p role="status" className="options-state">{chain.unavailable_reason}</p>
          : <>
            <p className="limitation-copy">Local metadata snapshot · {strikes.length} of {chain.total_strikes} strikes nearest assumed spot. Entry premiums are captured on addition; IV edits affect new legs only.</p>
            <div className="table-scroll option-chain">
              <table aria-label="Model option chain"><thead><tr><th>Call model</th><th>Strike → chart</th><th>Put model</th></tr></thead><tbody>
                {strikes.map(strike => <tr key={strike}>
                  {(['CE', 'strike', 'PE'] as const).map(type => {
                    if (type === 'strike') return <td key={type}><button className="strike-button" aria-label={`Chart strike ${strike}`} onClick={() => onRouteStrike(chain.underlying as InstrumentId, strike)}>{money(strike)} ↗</button></td>;
                    const contract = chain.contracts.find(item => item.strike === strike && item.option_type === type);
                    return <td key={type}>{contract ? <button className="chain-contract" aria-label={`Add ${type} ${strike}`} onClick={() => addLeg(contract)}>
                      <strong>{money(contract.valuation.premium)}</strong><small>Δ {contract.valuation.delta.toFixed(3)} · lot {contract.lot_size}</small>
                    </button> : <span className="limitation-copy">Unavailable</span>}</td>;
                  })}
                </tr>)}
              </tbody></table>
            </div>
          </>}
        <section className="strategy-panel" aria-label="Hypothetical strategy">
          <div className="section-heading"><h3>Strategy <small>{legs.length}/4 legs</small></h3></div>
          {!legs.length && <p className="limitation-copy">No strategy legs yet.</p>}
          {legs.map((leg, index) => <div className="strategy-leg" key={leg.key}>
            <div><strong>{leg.side === 1 ? 'BUY' : 'SELL'} {leg.option_type} {money(leg.strike)}</strong><small>{leg.expiry} · {leg.lot_size} units/lot · entry {money(leg.entry_premium)}</small></div>
            <label>Lots<input aria-label={`Lots for leg ${index + 1}`} type="number" min="1" step="1" value={leg.lots || ''} onChange={event => setLegs(legs.map(item => item.key === leg.key ? { ...item, lots: Number(event.target.value) } : item))} /></label>
            <button className="text-button" aria-label={`Remove leg ${index + 1}`} onClick={() => { setLegs(legs.filter(item => item.key !== leg.key)); setMessage(''); }}>Remove</button>
          </div>)}
          {inputError && <p className="option-error" role="alert">{inputError}</p>}
          {legs.length > 0 && <>
            <label className="scenario-input">Scenario underlying price<input aria-label="Scenario underlying price" type="number" min="0" step="any" value={scenario} onChange={event => setScenario(event.target.value)} /></label>
            {payoff ? <>
              <dl className="risk-strip">
                <div><dt>Expiry P/L · before costs</dt><dd data-testid="scenario-payoff">{money(payoff.payoff)}</dd></div>
                <div><dt>Maximum loss</dt><dd data-testid="maximum-loss">{payoff.bounds.maximum_loss === null ? 'Unbounded' : money(payoff.bounds.maximum_loss)}</dd></div>
                <div><dt>Maximum profit</dt><dd>{payoff.bounds.maximum_profit === null ? 'Unbounded' : money(payoff.bounds.maximum_profit)}</dd></div>
                <div><dt>Net entry debit</dt><dd>{money(payoff.bounds.net_debit)}</dd></div>
              </dl>
              <p className="limitation-copy">Breakevens: {payoff.bounds.breakevens.map(money).join(' · ') || 'None'} · currency units, lot-scaled.</p>
            </> : <p className="options-state" role="status">{!payoffKey ? 'Risk unavailable for these inputs.' : payoffState?.key === payoffKey && payoffState.error ? 'Payoff API unavailable. No risk values substituted.' : 'Calculating exact expiry risk…'}</p>}
            <PayoffChart symbol={legs[0].underlying} points={payoff?.curve ?? []} />
          </>}
        </section>
        <p className="limitation-copy">European exercise · no dividends · assumed IV/rate · before transaction costs. Not a forecast, market quote or order. Strategy is session-only.</p>
      </>}
    </section>
  );
}
