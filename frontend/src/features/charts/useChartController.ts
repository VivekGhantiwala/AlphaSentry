import { useEffect, useRef, type RefObject } from 'react';
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts';

import type {
  Bar,
  Drawing,
  IndicatorState,
  Theme,
  TimeRange,
} from '../../domain/market';

export interface ChartController {
  setBars(bars: Bar[]): void;
  setAppearance(theme: Theme): void;
  setIndicators(indicators: IndicatorState): void;
  setDrawings(drawings: Drawing[]): void;
  setSelectedStrike(strike?: number): void;
  getVisibleRange(): TimeRange | undefined;
  setVisibleRange(range: TimeRange): void;
  fitContent(): void;
  zoom(factor: number): void;
  pan(direction: -1 | 1): void;
  resize(width: number, height: number): void;
  subscribeVisibleRangeChange(listener: (range: TimeRange) => void): () => void;
  dispose(): void;
}

export type ChartControllerFactory = (container: HTMLElement) => ChartController;

const palette = {
  dark: {
    background: '#121b26',
    text: '#96a9bf',
    grid: '#233140',
    rise: '#199e70',
    fall: '#e66767',
    ema: '#d95926',
    vwap: '#199e70',
    strike: '#3987e5',
    volume: '#293848',
  },
  light: {
    background: '#ffffff',
    text: '#52657d',
    grid: '#dce3ec',
    rise: '#008300',
    fall: '#e34948',
    ema: '#eb6834',
    vwap: '#1baf7a',
    strike: '#2a78d6',
    volume: '#ccd6e2',
  },
} as const;

const asTimestamp = (time: number) => time as UTCTimestamp;

function visibleRange(chart: IChartApi): TimeRange | undefined {
  const range = chart.timeScale().getVisibleRange();
  if (!range || typeof range.from !== 'number' || typeof range.to !== 'number') {
    return undefined;
  }
  return { from: range.from, to: range.to };
}

export function createChartController(container: HTMLElement): ChartController {
  let theme: Theme = 'dark';
  let bars: Bar[] = [];
  let indicators: IndicatorState = { ema20: false, vwap: false };
  let levelLines: IPriceLine[] = [];
  let trendSeries: ISeriesApi<'Line'>[] = [];
  let strikeLine: IPriceLine | undefined;

  const chart = createChart(container, {
    autoSize: false,
    layout: {
      background: { type: ColorType.Solid, color: palette.dark.background },
      textColor: palette.dark.text,
      fontFamily: 'Manrope, Arial, sans-serif',
    },
    grid: {
      vertLines: { color: palette.dark.grid },
      horzLines: { color: palette.dark.grid },
    },
    crosshair: { mode: 1 },
    rightPriceScale: { borderColor: palette.dark.grid },
    timeScale: { borderColor: palette.dark.grid, timeVisible: true },
  });
  const candles = chart.addSeries(CandlestickSeries, {
    upColor: palette.dark.rise,
    downColor: palette.dark.fall,
    borderVisible: false,
    wickUpColor: palette.dark.rise,
    wickDownColor: palette.dark.fall,
  });
  const volume = chart.addSeries(HistogramSeries, {
    priceFormat: { type: 'volume' },
    priceScaleId: 'volume',
    color: palette.dark.volume,
    lastValueVisible: false,
    priceLineVisible: false,
  });
  volume.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
  const ema = chart.addSeries(LineSeries, {
    color: palette.dark.ema,
    lineWidth: 2,
    lineStyle: LineStyle.Solid,
    title: 'EMA 20',
    priceLineVisible: false,
    lastValueVisible: false,
  });
  const vwap = chart.addSeries(LineSeries, {
    color: palette.dark.vwap,
    lineWidth: 2,
    lineStyle: LineStyle.Dashed,
    title: 'VWAP',
    priceLineVisible: false,
    lastValueVisible: false,
  });

  const tooltip = document.createElement('div');
  tooltip.className = 'chart-tooltip';
  tooltip.hidden = true;
  container.appendChild(tooltip);
  chart.subscribeCrosshairMove((event) => {
    const candle = event.seriesData.get(candles);
    if (!candle || !('close' in candle) || event.time === undefined) {
      tooltip.hidden = true;
      return;
    }
    const time = typeof event.time === 'number' ? event.time : undefined;
    const date = time ? new Date(time * 1000).toISOString().slice(0, 10) : '';
    tooltip.textContent = `${date}  O ${candle.open.toFixed(2)}  H ${candle.high.toFixed(2)}  L ${candle.low.toFixed(2)}  C ${candle.close.toFixed(2)}`;
    tooltip.hidden = false;
  });

  const refreshIndicators = () => {
    let emaValue = bars[0]?.close ?? 0;
    let weighted = 0;
    let totalVolume = 0;
    const emaData = bars.map((bar) => {
      emaValue += (bar.close - emaValue) * (2 / 21);
      return { time: asTimestamp(bar.time), value: emaValue };
    });
    const vwapData = bars.map((bar) => {
      const typical = (bar.high + bar.low + bar.close) / 3;
      weighted += typical * bar.volume;
      totalVolume += bar.volume;
      return {
        time: asTimestamp(bar.time),
        value: totalVolume ? weighted / totalVolume : typical,
      };
    });
    ema.setData(indicators.ema20 ? emaData : []);
    vwap.setData(indicators.vwap ? vwapData : []);
  };

  const controller: ChartController = {
    setBars(nextBars) {
      const range = visibleRange(chart);
      const logicalRange = chart.timeScale().getVisibleLogicalRange();
      const sameWindow = bars.length > 0 && nextBars.length > 0 &&
        bars[0].time === nextBars[0].time && bars.at(-1)?.time === nextBars.at(-1)?.time;
      bars = nextBars;
      candles.setData(
        bars.map(({ time, open, high, low, close }) => ({
          time: asTimestamp(time),
          open,
          high,
          low,
          close,
        })),
      );
      volume.setData(
        bars.map((bar) => ({
          time: asTimestamp(bar.time),
          value: bar.volume,
          color: palette[theme].volume,
        })),
      );
      refreshIndicators();
      if (sameWindow && logicalRange) chart.timeScale().setVisibleLogicalRange(logicalRange);
      else if (range && bars.length) controller.setVisibleRange(range);
      else if (bars.length) chart.timeScale().fitContent();
    },
    setAppearance(nextTheme) {
      theme = nextTheme;
      const colors = palette[theme];
      chart.applyOptions({
        layout: {
          background: { type: ColorType.Solid, color: colors.background },
          textColor: colors.text,
        },
        grid: {
          vertLines: { color: colors.grid },
          horzLines: { color: colors.grid },
        },
        rightPriceScale: { borderColor: colors.grid },
        timeScale: { borderColor: colors.grid },
      });
      candles.applyOptions({
        upColor: colors.rise,
        downColor: colors.fall,
        wickUpColor: colors.rise,
        wickDownColor: colors.fall,
      });
      volume.applyOptions({ color: colors.volume });
      ema.applyOptions({ color: colors.ema });
      vwap.applyOptions({ color: colors.vwap });
      strikeLine?.applyOptions({ color: colors.strike });
    },
    setIndicators(nextIndicators) {
      indicators = nextIndicators;
      refreshIndicators();
    },
    setDrawings(drawings) {
      levelLines.forEach((line) => candles.removePriceLine(line));
      trendSeries.forEach((series) => chart.removeSeries(series));
      levelLines = [];
      trendSeries = [];
      for (const drawing of drawings) {
        if (drawing.kind === 'level') {
          levelLines.push(
            candles.createPriceLine({
              price: drawing.price,
              color: palette[theme].ema,
              lineWidth: 1,
              lineStyle: LineStyle.Dashed,
              axisLabelVisible: true,
              title: 'LEVEL',
            }),
          );
        } else {
          const series = chart.addSeries(LineSeries, {
            color: palette[theme].ema,
            lineWidth: 2,
            priceLineVisible: false,
            lastValueVisible: false,
          });
          series.setData(
            drawing.points.map((point) => ({
              time: asTimestamp(point.time),
              value: point.price,
            })),
          );
          trendSeries.push(series);
        }
      }
    },
    setSelectedStrike(strike) {
      if (strikeLine) {
        candles.removePriceLine(strikeLine);
        strikeLine = undefined;
      }
      if (strike !== undefined) {
        strikeLine = candles.createPriceLine({
          price: strike,
          color: palette[theme].strike,
          lineWidth: 2,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: 'STRIKE',
        });
      }
    },
    getVisibleRange() {
      return visibleRange(chart);
    },
    setVisibleRange(range) {
      chart.timeScale().setVisibleRange({
        from: asTimestamp(range.from),
        to: asTimestamp(range.to),
      });
    },
    fitContent() {
      if (!bars.length) return;
      candles.priceScale().applyOptions({ autoScale: true });
      chart.timeScale().fitContent();
    },
    zoom(factor) {
      const range = chart.timeScale().getVisibleLogicalRange();
      if (!bars.length || !range || !Number.isFinite(factor) || factor <= 0) return;
      const center = (range.from + range.to) / 2;
      const width = Math.max(3, (range.to - range.from) * factor);
      if (Number.isFinite(width)) chart.timeScale().setVisibleLogicalRange({ from: center - width / 2, to: center + width / 2 });
    },
    pan(direction) {
      const range = chart.timeScale().getVisibleLogicalRange();
      if (!bars.length || !range) return;
      const shift = (range.to - range.from) * 0.2 * direction;
      chart.timeScale().setVisibleLogicalRange({ from: range.from + shift, to: range.to + shift });
    },
    resize(width, height) {
      if (width > 0 && height > 0) chart.resize(width, height);
    },
    subscribeVisibleRangeChange(listener) {
      const handler = (range: { from: Time; to: Time } | null) => {
        if (range && typeof range.from === 'number' && typeof range.to === 'number') {
          listener({ from: range.from, to: range.to });
        }
      };
      chart.timeScale().subscribeVisibleTimeRangeChange(handler);
      return () => chart.timeScale().unsubscribeVisibleTimeRangeChange(handler);
    },
    dispose() {
      chart.remove();
    },
  };

  return controller;
}

export function useChartController(
  containerRef: RefObject<HTMLDivElement | null>,
  factory: ChartControllerFactory,
  onVisibleRangeChange?: (range: TimeRange) => void,
): RefObject<ChartController | null> {
  const controllerRef = useRef<ChartController | null>(null);
  const rangeListenerRef = useRef(onVisibleRangeChange);
  rangeListenerRef.current = onVisibleRangeChange;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const controller = factory(container);
    controllerRef.current = controller;
    const unsubscribe = controller.subscribeVisibleRangeChange((range) =>
      rangeListenerRef.current?.(range),
    );
    const observer = new ResizeObserver(([entry]) => {
      if (entry) controller.resize(entry.contentRect.width, entry.contentRect.height);
    });
    observer.observe(container);

    return () => {
      observer.disconnect();
      unsubscribe();
      controller.dispose();
      controllerRef.current = null;
    };
  }, [containerRef, factory]);

  return controllerRef;
}
