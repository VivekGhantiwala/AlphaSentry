import { useEffect, useMemo, useState } from 'react';
import type { Bar } from '../../domain/market';

export function useChartReplay(bars: Bar[], key: string) {
  const [state, setState] = useState<{ key: string; position: number; playing: boolean }>();
  useEffect(() => setState(undefined), [key]);
  const active = state?.key === key && bars.length > 0;
  const position = active ? Math.min(state.position, bars.length) : bars.length;
  const playing = active && state.playing;
  useEffect(() => {
    if (!playing || !bars.length) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      setState(current => {
        if (!current || current.key !== key) return current;
        const next = Math.min(current.position + 1, bars.length);
        return { ...current, position: next, playing: next < bars.length };
      });
    }, 650);
    return () => window.clearInterval(timer);
  }, [playing, key, bars.length]);
  const visibleBars = useMemo(() => active ? bars.slice(0, position) : bars, [active, bars, position]);
  return {
    bars: visibleBars,
    active, position, playing,
    start: () => setState({ key, position: Math.max(1, bars.length - 60), playing: false }),
    exit: () => setState(undefined),
    seek: (value: number) => setState({ key, position: value, playing: false }),
    toggle: () => setState({ key, position: position >= bars.length ? 1 : position, playing: !playing }),
  };
}

export function ReplayControls({ replay, total }: { replay: ReturnType<typeof useChartReplay>; total: number }) {
  return <div className="replay-controls" aria-label="Chart replay">
    {replay.active ? <>
      <button className="secondary-button" onClick={replay.toggle}>{replay.playing ? 'Pause replay' : 'Play replay'}</button>
      <input aria-label="Replay position" type="range" min="1" max={total} value={replay.position} onChange={event => replay.seek(Number(event.target.value))}/>
      <span className="replay-position">{replay.position} / {total}</span>
      <button className="text-button" onClick={replay.exit}>Exit replay</button>
      <small>Chart replay only. Research cutoff and option assumptions stay unchanged.</small>
    </> : <><span>Drag to pan · scroll to zoom</span><button className="text-button" disabled={total < 2} onClick={replay.start}>Replay chart</button></>}
  </div>;
}
