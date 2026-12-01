import type { Bar, InstrumentId, Timeframe } from './market';

const intervalSeconds: Record<Timeframe, number> = {
  '5m': 300,
  '15m': 900,
  '1h': 3_600,
  '1D': 86_400,
};

const seedFor = (text: string) =>
  [...text].reduce(
    (seed, character) => (Math.imul(seed, 31) + character.charCodeAt(0)) >>> 0,
    7,
  );

const randomFor = (seedText: string) => {
  let seed = seedFor(seedText);
  return () => {
    seed = (Math.imul(seed, 1_664_525) + 1_013_904_223) >>> 0;
    return seed / 4_294_967_296;
  };
};

function timestamps(timeframe: Timeframe, count: number, asOf: string): number[] {
  const anchor = Date.parse(`${asOf}T10:00:00Z`) / 1_000;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf) || !Number.isFinite(anchor) ||
      new Date(anchor * 1_000).toISOString().slice(0, 10) !== asOf) return [];
  if (timeframe !== '1D') {
    const interval = intervalSeconds[timeframe];
    return Array.from({ length: count }, (_, index) =>
      anchor - (count - index - 1) * interval,
    );
  }

  const values: number[] = [];
  const cursor = new Date(anchor * 1_000);
  while (values.length < count) {
    const day = cursor.getUTCDay();
    if (day !== 0 && day !== 6) values.push(cursor.getTime() / 1_000);
    cursor.setUTCDate(cursor.getUTCDate() - 1);
  }
  return values.reverse();
}

export function syntheticBars(
  instrument: InstrumentId,
  timeframe: Timeframe,
  count = 180,
  asOf = '2026-10-30',
): Bar[] {
  const random = randomFor(`${instrument}|${timeframe}`);
  const base = 80 + (seedFor(instrument) % 2_400);
  let close = base;

  return timestamps(timeframe, count, asOf).map((time) => {
    const open = close;
    close = Math.max(1, open * (1 + (random() - 0.49) * 0.025));
    const high = Math.max(open, close) * (1 + random() * 0.008);
    const low = Math.min(open, close) * (1 - random() * 0.008);
    return {
      time,
      open,
      high,
      low,
      close,
      volume: Math.round(40_000 + random() * 480_000),
    };
  });
}
