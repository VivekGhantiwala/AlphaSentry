import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { Bar } from '../../domain/market';
import type { ChartController } from './useChartController';
import { ChartWorkspace } from './ChartWorkspace';

const BARS: Bar[] = [
  { time: 1_700_000_000, open: 100, high: 103, low: 99, close: 102, volume: 500 },
  { time: 1_700_086_400, open: 102, high: 104, low: 101, close: 103, volume: 650 },
];

function fakeController(): ChartController {
  return {
    setBars: vi.fn(),
    setAppearance: vi.fn(),
    setIndicators: vi.fn(),
    setDrawings: vi.fn(),
    setSelectedStrike: vi.fn(),
    getVisibleRange: vi.fn(() => ({ from: BARS[0].time, to: BARS[1].time })),
    setVisibleRange: vi.fn(),
    fitContent: vi.fn(),
    zoom: vi.fn(),
    pan: vi.fn(),
    resize: vi.fn(),
    subscribeVisibleRangeChange: vi.fn(() => () => undefined),
    dispose: vi.fn(),
  };
}

describe('ChartWorkspace', () => {
  it('updates one mounted controller in place and disposes only on unmount', () => {
    const controller = fakeController();
    const factory = vi.fn(() => controller);
    const { rerender, unmount } = render(
      <ChartWorkspace
        bars={BARS}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: false, vwap: false }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        selectedStrike={undefined}
        status="ready"
        theme="dark"
      />,
    );

    rerender(
      <ChartWorkspace
        bars={BARS}
        controllerFactory={factory}
        drawings={[{ id: 1, kind: 'level', price: 101 }]}
        indicators={{ ema20: true, vwap: true }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        selectedStrike={105}
        status="ready"
        theme="light"
      />,
    );

    expect(factory).toHaveBeenCalledTimes(1);
    expect(controller.setAppearance).toHaveBeenLastCalledWith('light');
    expect(controller.setIndicators).toHaveBeenLastCalledWith({ ema20: true, vwap: true });
    expect(controller.setDrawings).toHaveBeenLastCalledWith([
      { id: 1, kind: 'level', price: 101 },
    ]);
    expect(controller.setSelectedStrike).toHaveBeenLastCalledWith(105);
    expect(controller.dispose).not.toHaveBeenCalled();

    unmount();
    expect(controller.dispose).toHaveBeenCalledTimes(1);
  });

  it('fits a fresh instrument to its own bar range without recreating controller', () => {
    const controller = fakeController();
    const factory = vi.fn(() => controller);
    const { rerender } = render(
      <ChartWorkspace
        bars={BARS}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: false, vwap: false }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        status="ready"
        theme="dark"
      />,
    );
    vi.mocked(controller.setVisibleRange).mockClear();

    rerender(
      <ChartWorkspace
        bars={BARS}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: false, vwap: false }}
        instrument="NSE:BETA"
        sessionKey="NSE:BETA|1D"
        status="ready"
        theme="dark"
      />,
    );

    expect(factory).toHaveBeenCalledTimes(1);
    expect(controller.setVisibleRange).toHaveBeenCalledWith({
      from: BARS[0].time,
      to: BARS[1].time,
    });
  });

  it('fits a changed cutoff range without recreating controller', () => {
    const controller = fakeController();
    const factory = vi.fn(() => controller);
    const { rerender } = render(
      <ChartWorkspace
        bars={BARS}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: false, vwap: false }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        status="ready"
        theme="dark"
      />,
    );
    vi.mocked(controller.setVisibleRange).mockClear();
    const shiftedBars = BARS.map((bar) => ({ ...bar, time: bar.time - 2_592_000 }));

    rerender(
      <ChartWorkspace
        bars={shiftedBars}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: false, vwap: false }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        status="ready"
        theme="dark"
      />,
    );

    expect(factory).toHaveBeenCalledTimes(1);
    expect(controller.setVisibleRange).toHaveBeenCalledWith({
      from: shiftedBars[0].time,
      to: shiftedBars[1].time,
    });
  });

  it('keeps toolbar focus during routine chart updates', () => {
    const controller = fakeController();
    const factory = vi.fn(() => controller);
    const { rerender } = render(
      <ChartWorkspace
        bars={BARS}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: false, vwap: false }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        status="ready"
        theme="dark"
      />,
    );
    const tableButton = screen.getByRole('button', { name: 'View data table' });
    tableButton.focus();

    rerender(
      <ChartWorkspace
        bars={BARS}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: true, vwap: false }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        status="ready"
        theme="light"
      />,
    );

    expect(tableButton).toHaveFocus();
  });

  it('does not echo a native range but restores external and identical cross-session ranges', () => {
    const controller = fakeController();
    const factory = vi.fn(() => controller);
    let notify: ((range: { from: number; to: number }) => void) | undefined;
    vi.mocked(controller.subscribeVisibleRangeChange).mockImplementation(listener => { notify = listener; return () => undefined; });
    const onRange = vi.fn();
    const props = { bars: BARS, controllerFactory: factory, drawings: [], indicators: { ema20: false, vwap: false }, instrument: 'NSE:ALPHA' as const, sessionKey: 'NSE:ALPHA|1D', status: 'ready' as const, theme: 'dark' as const, onVisibleRangeChange: onRange };
    const { rerender } = render(<ChartWorkspace {...props} />);
    vi.mocked(controller.setVisibleRange).mockClear();
    const nativeRange = { from: BARS[0].time, to: BARS[1].time };
    notify!(nativeRange);
    expect(onRange).toHaveBeenCalledWith(nativeRange);
    rerender(<ChartWorkspace {...props} visibleRange={nativeRange} />);
    expect(controller.setVisibleRange).not.toHaveBeenCalled();
    rerender(<ChartWorkspace {...props} visibleRange={{ ...nativeRange }} />);
    expect(controller.setVisibleRange).toHaveBeenLastCalledWith(nativeRange);
    const externalRange = { from: BARS[0].time + 10, to: BARS[1].time - 10 };
    rerender(<ChartWorkspace {...props} visibleRange={externalRange} />);
    expect(controller.setVisibleRange).toHaveBeenLastCalledWith(externalRange);
    vi.mocked(controller.setVisibleRange).mockClear();
    rerender(<ChartWorkspace {...props} sessionKey="NSE:BETA|1D" visibleRange={nativeRange} />);
    expect(controller.setVisibleRange).toHaveBeenLastCalledWith(nativeRange);
  });

  it('does not echo earlier native events or attribute them to a loading stock', () => {
    const controller = fakeController();
    let notify!: (range: {from:number; to:number}) => void;
    vi.mocked(controller.subscribeVisibleRangeChange).mockImplementation(listener => { notify = listener; return () => undefined; });
    const props = {instrument:'NSE:ALPHA' as const, sessionKey:'NSE:ALPHA|1D', status:'ready' as const, bars:BARS, drawings:[], indicators:{ema20:false,vwap:false}, theme:'dark' as const, controllerFactory:()=>controller, onVisibleRangeChange:vi.fn()};
    const {rerender} = render(<ChartWorkspace {...props}/>);
    const before = {from:BARS[0].time, to:BARS[1].time};
    const after = {from:before.from + 10, to:before.to - 10};
    vi.mocked(controller.setVisibleRange).mockClear();
    notify(before); notify(after);
    rerender(<ChartWorkspace {...props} visibleRange={before}/>);
    rerender(<ChartWorkspace {...props} visibleRange={after}/>);
    expect(controller.setVisibleRange).not.toHaveBeenCalled();
    props.onVisibleRangeChange.mockClear();
    rerender(<ChartWorkspace {...props} instrument="NSE:BETA" sessionKey="NSE:BETA|1D" status="loading" bars={[]}/>);
    notify(after);
    expect(props.onVisibleRangeChange).not.toHaveBeenCalled();
  });

  it('offers a non-hover table view and explicit unavailable state', () => {
    const controller = fakeController();
    const factory = vi.fn(() => controller);
    const { rerender } = render(
      <ChartWorkspace
        bars={BARS}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: false, vwap: false }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        status="ready"
        theme="dark"
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'View data table' }));
    const table = screen.getByRole('table', { name: 'NSE:ALPHA price data' });
    expect(table).toBeVisible();
    expect(within(table).getAllByText('103.00')).toHaveLength(2);

    rerender(
      <ChartWorkspace
        bars={[]}
        controllerFactory={factory}
        drawings={[]}
        indicators={{ ema20: false, vwap: false }}
        instrument="NSE:ALPHA"
        sessionKey="NSE:ALPHA|1D"
        status="unavailable"
        unavailableReason="Historical bars are not configured."
        theme="dark"
      />,
    );

    expect(screen.getByText('Historical bars are not configured.')).toBeVisible();
  });
});
