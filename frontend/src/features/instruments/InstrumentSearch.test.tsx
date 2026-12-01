import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Instrument } from '../../domain/market';
import { InstrumentSearch } from './InstrumentSearch';
import { searchInstruments } from '../../api/client';
afterEach(() => vi.unstubAllGlobals());

const ALPHA: Instrument = {
  id: 'NSE:ALPHA',
  exchange: 'NSE',
  symbol: 'ALPHA',
  name: 'Alpha Industries',
  kind: 'cash',
};

describe('InstrumentSearch', () => {
  it('preserves catalog index symbols containing spaces through the real client', async () => {
    const index = { id: 'NSE:NIFTY 50', exchange: 'NSE', symbol: 'NIFTY 50', name: 'Nifty 50', kind: 'index' };
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [index], next_cursor: null }))));
    const results = await searchInstruments('NIFTY');
    expect(results).toHaveLength(1);
    expect(results[0].id).toBe('NSE:NIFTY 50');
  });
  it('renders search results and returns exchange-qualified selection', async () => {
    const onSelect = vi.fn();
    const search = vi.fn(async () => [ALPHA]);
    render(<InstrumentSearch onSelect={onSelect} search={search} />);

    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'alpha' } });

    await waitFor(() => expect(search).toHaveBeenLastCalledWith('alpha', expect.any(AbortSignal)));
    fireEvent.click(await screen.findByRole('button', { name: /NSE:ALPHA/ }));
    expect(onSelect).toHaveBeenCalledWith(ALPHA);
  });

  it('shows loading, no-results, and API-unavailable states', async () => {
    let finish: (value: Instrument[]) => void = () => undefined;
    const search = vi.fn(
      () => new Promise<Instrument[]>((resolve) => { finish = resolve; }),
    );
    const { rerender } = render(
      <InstrumentSearch onSelect={vi.fn()} search={search} />,
    );

    expect(await screen.findByText('Searching universe…')).toBeVisible();
    finish([]);
    expect(await screen.findByText('No instruments match this search.')).toBeVisible();

    const unavailable = vi.fn(async () => {
      throw new Error('API unavailable');
    });
    rerender(<InstrumentSearch onSelect={vi.fn()} search={unavailable} />);
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'beta' } });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Instrument API unavailable. Chart session remains local.',
    );
  });
});
