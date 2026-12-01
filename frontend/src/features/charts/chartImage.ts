// Name the data canvas rather than flattening sibling controls and the attribution link under role=img.
export function labelChartImage(host: HTMLElement | null, label: string) {
  const plot = host?.querySelector('canvas');
  plot?.setAttribute('role', 'img');
  plot?.setAttribute('aria-label', label);
}

export function sessionRange(from?: number, to?: number) {
  const day = (time: number) => new Date(time * 1000).toISOString().slice(0, 10);
  return from === undefined || to === undefined ? 'no sessions' : `${day(from)} to ${day(to)}`;
}
