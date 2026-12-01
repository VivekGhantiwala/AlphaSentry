import { useEffect, useRef, useState } from 'react';
import type { OptionPayoffResponse } from '../../api/client';

type Point = OptionPayoffResponse['curve'][number];

export function PayoffChart({ points, symbol }: { points: Point[]; symbol: string }) {
  const [hovered, setHovered] = useState<number>();
  const svgRef = useRef<SVGSVGElement>(null);
  const previous = useRef<SVGSVGElement | undefined>(undefined);
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const old = previous.current;
    previous.current = svg.cloneNode(true) as SVGSVGElement;
    if (!old || document.documentElement.dataset.inputMode !== 'pointer' ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    old.setAttribute('aria-hidden', 'true'); old.classList.add('old-payoff');
    svg.parentElement?.appendChild(old);
    const outgoing = old.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 120 });
    const incoming = svg.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 120 });
    outgoing.onfinish = () => old.remove();
    return () => { outgoing.cancel(); incoming.cancel(); old.remove(); };
  }, [points]);

  if (!points.length) return null;
  const xMin = Math.min(...points.map(point => point.price));
  const xMax = Math.max(...points.map(point => point.price));
  const yMin = Math.min(0, ...points.map(point => point.payoff));
  const yMax = Math.max(0, ...points.map(point => point.payoff));
  const format = (value: number) => Math.abs(value) >= 1e7 ? value.toExponential(2) : value.toLocaleString('en-IN', { maximumFractionDigits: 2 });
  const left = Math.max(60, Math.max(format(yMin).length, format(yMax).length) * 7 + 16);
  const x = (value: number) => left + (value - xMin) / (xMax - xMin || 1) * (560 - left);
  const y = (value: number) => 200 - (value - yMin) / (yMax - yMin || 1) * 170;
  const inspected = hovered === undefined ? undefined : points[hovered];

  return <section className="payoff-chart" aria-label="Expiry payoff">
    <h3>Expiry payoff <small>Exact piecewise-linear values from Python</small></h3>
    <div className="payoff-stage">
      <svg ref={svgRef} viewBox="0 0 600 240" role="img" aria-label={`${symbol} expiry payoff, underlying price ${xMin} to ${xMax}; exact values in table below`}>
        {[yMin, 0, yMax].filter((value, index, all) => all.indexOf(value) === index).map(value => <g key={value}>
          <line className={value === 0 ? 'payoff-zero' : 'payoff-grid'} x1={left} x2="560" y1={y(value)} y2={y(value)} />
          <text x={left - 7} y={y(value) + 4} textAnchor="end">{format(value)}</text>
        </g>)}
        <polyline className="payoff-line" points={points.map(point => `${x(point.price)},${y(point.payoff)}`).join(' ')} />
        {points.map((point, index) => <g key={point.price} onPointerEnter={() => setHovered(index)} onPointerLeave={() => setHovered(undefined)}>
          <circle className="payoff-mark" cx={x(point.price)} cy={y(point.payoff)} r="4" />
          <circle fill="transparent" cx={x(point.price)} cy={y(point.payoff)} r="14" />
        </g>)}
        <text x={left} y="222">{format(xMin)}</text><text x="560" y="222" textAnchor="end">{format(xMax)}</text>
        <text x="310" y="238" textAnchor="middle">Underlying price at expiry</text>
      </svg>
      {inspected && <output className="payoff-tooltip">Price {format(inspected.price)} · P/L {format(inspected.payoff)}</output>}
    </div>
    <div className="table-scroll"><table aria-label="Expiry payoff data"><thead><tr><th>Underlying price</th><th>Expiry P/L</th></tr></thead><tbody>
      {points.map(point => <tr key={point.price}><td>{point.price.toFixed(2)}</td><td>{point.payoff.toFixed(2)}</td></tr>)}
    </tbody></table></div>
  </section>;
}
