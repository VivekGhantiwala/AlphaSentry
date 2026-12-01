import type { Bar } from '../../domain/market';
import { formatPrice, summarizeBars } from '../../domain/marketSummary';

export function SessionReadout({ bars, synthetic, replaying }: { bars: Bar[]; synthetic: boolean; replaying: boolean }) {
  const summary = summarizeBars(bars);
  return <section className="session-readout" aria-label="Chart measurements">
    <header><h2>In this chart</h2><span className="readout-tag">{replaying ? 'REPLAY' : synthetic ? 'SIMULATED' : 'HISTORICAL'}</span></header>
    {summary ? <>
      <div className="readout-range"><span>Range across {bars.length} bars</span><strong>{formatPrice(summary.low)} <span>—</span> {formatPrice(summary.high)}</strong>
        <meter min="0" max="100" value={summary.rangePosition} aria-label="Last close position within displayed bar range"/>
        <div><span>Period low</span><span>Period high</span></div>
      </div>
      <dl className="readout-stats"><div><dt>Change vs prior bar</dt><dd>{summary.changePercent === null ? '—' : `${summary.changePercent >= 0 ? '+' : ''}${summary.changePercent.toFixed(2)}%`}</dd></div>
        <div><dt>Relative volume</dt><dd>{summary.relativeVolume === null ? '—' : `${summary.relativeVolume.toFixed(2)}×`}</dd></div>
      </dl>
      <p>Volume compares the last bar with up to 20 preceding bars. Descriptive measurements, not predictions.</p>
    </> : <p>Measurements appear when chart data is available. No substitute values.</p>}
  </section>;
}
