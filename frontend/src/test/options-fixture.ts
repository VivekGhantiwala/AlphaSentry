export const provenance = {
  data_mode: 'synthetic', as_of: '2026-10-30', dataset_id: null,
  experiment_id: null, model_id: 'black-scholes-v1',
  score_semantics: 'Deterministic model value, not a market quote.',
  assumptions: ['European exercise.', 'No dividends.', 'Payoff excludes transaction costs.'],
  unavailable_reason: null,
};
export const chain = {
  ...provenance, underlying: 'NSE:ALPHA', expiry: '2026-12-31',
  expiries: ['2026-12-31', '2027-01-28'], total_strikes: 1,
  contracts: [
    { id: 'NFO:ALPHA26DEC100CE', strike: 100, lot_size: 25, option_type: 'CE',
      valuation: { premium: 10, delta: 0.6, gamma: 0.02, theta_per_day: -0.03, vega_per_vol_point: 0.2 } },
    { id: 'NFO:ALPHA26DEC100PE', strike: 100, lot_size: 25, option_type: 'PE',
      valuation: { premium: 7, delta: -0.4, gamma: 0.02, theta_per_day: -0.02, vega_per_vol_point: 0.2 } },
  ],
};
export const payoff = {
  ...provenance, model_id: 'expiry-payoff-v1', payoff: 100,
  bounds: { net_debit: -250, maximum_loss: null, maximum_profit: 250, breakevens: [110] },
  curve: [{ price: 80, payoff: 250 }, { price: 100, payoff: 250 }, { price: 110, payoff: 0 }, { price: 120, payoff: -250 }],
};
