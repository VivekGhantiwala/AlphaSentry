import { useEffect, useId, useRef, useState } from 'react';
import { labelChartImage, sessionRange } from './chartImage';
import { DrawingControls } from './DrawingControls';
import './chart-controls.css';

import type {
  Bar,
  Drawing,
  StoredDrawing,
  IndicatorState,
  InstrumentId,
  Theme,
  TimeRange,
} from '../../domain/market';
import {
  createChartController,
  useChartController,
  type ChartControllerFactory,
} from './useChartController';

interface ChartWorkspaceProps {
  instrument: InstrumentId;
  sessionKey: string;
  bars: Bar[];
  theme: Theme;
  indicators: IndicatorState;
  drawings: StoredDrawing[];
  selectedStrike?: number;
  visibleRange?: TimeRange;
  status: 'loading' | 'ready' | 'unavailable';
  unavailableReason?: string;
  onVisibleRangeChange?: (range: TimeRange) => void;
  onAddDrawing?: (drawing: Drawing) => void;
  onUpdateDrawing?: (index: number, drawing: Drawing) => void;
  onRemoveDrawing?: (index: number) => void;
  onClearDrawings?: () => void;
  controllerFactory?: ChartControllerFactory;
}

export function ChartWorkspace({
  instrument,
  sessionKey,
  bars,
  theme,
  indicators,
  drawings,
  selectedStrike,
  visibleRange,
  status,
  unavailableReason,
  onVisibleRangeChange,
  onAddDrawing,
  onUpdateDrawing,
  onRemoveDrawing,
  onClearDrawings,
  controllerFactory = createChartController,
}: ChartWorkspaceProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const nativeRanges = useRef(new WeakMap<TimeRange, string>());
  const rangeContext = `${sessionKey}|${bars[0]?.time}|${bars.at(-1)?.time}`;
  const restoredContextRef = useRef<string | null>(null);
  const controllerRef = useChartController(
    containerRef,
    controllerFactory,
    range => {
      if (status !== 'ready' || !bars.length || restoredContextRef.current !== rangeContext) return;
      labelChartImage(containerRef.current, `${instrument} price chart, ${sessionRange(range.from, range.to)}`);
      nativeRanges.current.set(range, rangeContext);
      onVisibleRangeChange?.(range);
    },
  );
  const helpId = useId();
  const ready = status === 'ready' && bars.length > 0;
  const [showTable, setShowTable] = useState(false);
  const from = ready ? visibleRange?.from ?? bars[0]?.time : undefined;
  const to = ready ? visibleRange?.to ?? bars.at(-1)?.time : undefined;
  useEffect(() => {
    labelChartImage(containerRef.current, `${instrument} price chart, ${sessionRange(from, to)}`);
  }, [instrument, from, to]);
  useEffect(() => controllerRef.current?.setBars(bars), [bars, controllerRef]);
  useEffect(
    () => controllerRef.current?.setAppearance(theme),
    [controllerRef, theme],
  );
  useEffect(
    () => controllerRef.current?.setIndicators(indicators),
    [controllerRef, indicators],
  );
  useEffect(
    () => controllerRef.current?.setDrawings(drawings),
    [controllerRef, drawings],
  );
  useEffect(
    () => controllerRef.current?.setSelectedStrike(selectedStrike),
    [controllerRef, selectedStrike],
  );
  useEffect(() => {
    const contextChanged = restoredContextRef.current !== rangeContext;
    restoredContextRef.current = rangeContext;
    if (status !== 'ready' || !bars.length) return;
    if (visibleRange) {
      // React can deliver several native events out of order relative to effects.
      // Never feed one back into the chart as an external viewport restoration.
      const echo = nativeRanges.current.get(visibleRange) === rangeContext;
      if (contextChanged || !echo) controllerRef.current?.setVisibleRange(visibleRange);
    } else if (contextChanged) {
      controllerRef.current?.setVisibleRange({ from: bars[0].time, to: bars[bars.length - 1].time });
    }
  }, [bars, controllerRef, rangeContext, status, visibleRange]);

  return (
    <section
      aria-busy={status === 'loading'}
      aria-label={`${instrument} chart workspace`}
      className="chart-workspace"
      data-drawing-count={drawings.length}
      data-selected-strike={selectedStrike}
      data-testid="chart-workspace"
      data-visible-range={visibleRange ? `${visibleRange.from}:${visibleRange.to}` : undefined}
    >
      <header className="chart-heading">
        <div>
          
          <h2>{instrument}</h2>
        </div>
        <div className="chart-heading-actions">
          <div className="series-legend" aria-label="Visible chart series">
            <span><i className="legend-candle" />Price</span>
            {indicators.ema20 && <span><i className="legend-ema" />EMA 20</span>}
            {indicators.vwap && <span><i className="legend-vwap" />VWAP</span>}
          </div>
          <button
            className="text-button"
            onClick={() => setShowTable((visible) => !visible)}
            type="button"
          >
            {showTable ? 'Hide data table' : 'View data table'}
          </button>
        </div>
      </header>

      <div className="chart-navigation" role="group" aria-label="Chart navigation">
        <button className="text-button" type="button" disabled={!ready} onClick={() => controllerRef.current?.fitContent()}>Fit chart</button>
        <button className="text-button" type="button" disabled={!ready} onClick={() => controllerRef.current?.zoom(0.8)}>Zoom in</button>
        <button className="text-button" type="button" disabled={!ready} onClick={() => controllerRef.current?.zoom(1.25)}>Zoom out</button>
        <button className="text-button" type="button" disabled={!ready} onClick={() => controllerRef.current?.pan(-1)}>Pan left</button>
        <button className="text-button" type="button" disabled={!ready} onClick={() => controllerRef.current?.pan(1)}>Pan right</button>
        <p id={helpId}>Drag to pan · scroll or pinch to zoom. Focus chart: ← → pan, + / − zoom, Home fit.</p>
      </div>
      {onAddDrawing && onUpdateDrawing && onRemoveDrawing && onClearDrawings && <DrawingControls
        key={sessionKey} drawings={drawings} lastClose={bars.at(-1)?.close} disabled={!ready}
        onAdd={onAddDrawing} onUpdate={onUpdateDrawing} onRemove={onRemoveDrawing} onClear={onClearDrawings}
      />}
      <div className="chart-frame">
        <div className="chart-canvas" data-testid="price-chart" ref={containerRef}
          tabIndex={ready ? 0 : -1} role="group" aria-label={`${instrument} interactive price chart`} aria-describedby={helpId}
          onKeyDown={event => {
            if (!ready || event.target !== event.currentTarget || event.ctrlKey || event.metaKey || event.altKey) return;
            const controller = controllerRef.current;
            switch (event.key) {
              case 'ArrowLeft': controller?.pan(-1); break;
              case 'ArrowRight': controller?.pan(1); break;
              case '+': case '=': controller?.zoom(0.8); break;
              case '-': controller?.zoom(1.25); break;
              case 'Home': controller?.fitContent(); break;
              default: return;
            }
            event.preventDefault();
          }} />
        {status !== 'ready' && (
          <div className="chart-state" role="status">
            <span className="eyebrow">
              {status === 'loading' ? 'Loading session' : 'Data unavailable'}
            </span>
            <strong>
              {status === 'loading'
                ? 'Holding chart frame…'
                : unavailableReason ?? 'No bars are available for this session.'}
            </strong>
          </div>
        )}
      </div>

      {showTable && (
        <div className="table-scroll">
          <table aria-label={`${instrument} price data`}>
            <thead>
              <tr>
                <th>Date</th>
                <th>Open</th>
                <th>High</th>
                <th>Low</th>
                <th>Close</th>
                <th>Volume</th>
              </tr>
            </thead>
            <tbody>
              {bars.map((bar) => (
                <tr key={bar.time}>
                  <td>{new Date(bar.time * 1000).toISOString().slice(0, 10)}</td>
                  <td>{bar.open.toFixed(2)}</td>
                  <td>{bar.high.toFixed(2)}</td>
                  <td>{bar.low.toFixed(2)}</td>
                  <td>{bar.close.toFixed(2)}</td>
                  <td>{bar.volume.toLocaleString('en-IN')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
