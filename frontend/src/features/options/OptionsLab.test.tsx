import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { OptionsLab } from './OptionsLab';

import { chain, payoff } from '../../test/options-fixture';

function stubApi(empty = false) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const request = JSON.parse(String(init?.body));
    return new Response(JSON.stringify(url.endsWith('/chain')
      ? { ...chain, expiry: request.expiry ?? chain.expiry, ...(empty ? { contracts: [], unavailable_reason: 'No matching listed contracts.' } : {}) }
      : payoff), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
}
function mount() {
  return render(<OptionsLab dataMode="synthetic" initialSpot={100}
    instrument={{ id: 'NSE:ALPHA', exchange: 'NSE', symbol: 'ALPHA', name: 'Alpha', kind: 'cash' }}
    onRouteStrike={vi.fn()} valuationAsOf="2026-10-30" />);
}
afterEach(() => vi.unstubAllGlobals());

describe('OptionsLab', () => {
  it('adds and removes captured model-premium legs and shows API risk without reinterpretation', async () => {
    stubApi(); mount();
    fireEvent.change(screen.getByLabelText('Leg side'), { target: { value: '-1' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Add CE 100' }));
    expect(screen.getByLabelText('Lots for leg 1')).toHaveValue(1);
    await waitFor(() => expect(screen.getByTestId('maximum-loss')).toHaveTextContent('Unbounded'));
    expect(screen.getByTestId('scenario-payoff')).toHaveTextContent('100.00');
    expect(screen.getByRole('table', { name: 'Expiry payoff data' })).toBeVisible();
    expect(within(screen.getByRole('table', { name: 'Expiry payoff data' })).getAllByText('250.00')).toHaveLength(2);
    fireEvent.click(screen.getByRole('button', { name: 'Remove leg 1' }));
    expect(screen.getByText('No strategy legs yet.')).toBeVisible();
    expect(screen.queryByTestId('maximum-loss')).not.toBeInTheDocument();
  });

  it('rejects invalid lots and mixed expiries without showing stale risk', async () => {
    stubApi(); mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Add CE 100' }));
    await screen.findByTestId('maximum-loss');
    fireEvent.change(screen.getByLabelText('Lots for leg 1'), { target: { value: '1.5' } });
    expect(screen.getByRole('alert')).toHaveTextContent('positive whole number');
    expect(screen.queryByTestId('maximum-loss')).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Lots for leg 1'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText('Model expiry'), { target: { value: '2027-01-28' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Add PE 100' }));
    expect(screen.getByRole('alert')).toHaveTextContent('same underlying and expiry');
    expect(screen.getAllByLabelText(/Lots for leg/)).toHaveLength(1);
  });

  it('does not fabricate a chain when local metadata is absent', async () => {
    stubApi(true); mount();
    expect(await screen.findByText('No matching listed contracts.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Add CE 100' })).not.toBeInTheDocument();
  });
});
