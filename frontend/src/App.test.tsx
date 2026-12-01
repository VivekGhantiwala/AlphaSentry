import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from './App';

vi.mock('./features/charts/ChartWorkspace', () => ({
  ChartWorkspace: () => <div>chart</div>,
}));

describe('demo shell', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('labels synthetic demo data without historical claims', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/market/status')) return Response.json({ catalog_count: 3, counts: { cash: 3, index: 0, option: 14, future: 0 }, catalog_as_of: '2026-10-01', history_configured: true, live_connected: false });
      if (url.includes('/api/bars/')) return Response.json({ status: 'available', data_mode: 'synthetic', symbol: 'NSE:ALPHA', as_of: '2026-09-30', last_session: '2026-09-30', bars: [], source: 'AlphaSentry independently generated demo fixture', licence_notes: 'No vendor data', price_adjustment: 'Not applicable', sha256: 'a'.repeat(64), warnings: ['DEMO DATA — synthetic; not market evidence.'], unavailable_reason: null });
      if (url.includes('/api/research/')) return Response.json({ data_mode: 'synthetic', as_of: '2026-09-30', dataset_id: null, experiment_id: null, model_id: null, score_semantics: 'Demo only', assumptions: [], unavailable_reason: 'No saved experiment', status: 'unavailable', symbol: 'NSE:ALPHA', prediction: null });
      throw new Error(`Unexpected request: ${url}`);
    }));

    render(<App demo />);

    expect(await screen.findByText('DEMO DATA · SYNTHETIC')).toBeVisible();
    expect(screen.queryByText('REAL HISTORY')).not.toBeInTheDocument();
    expect(screen.getByText('Independently generated fixture. Real analytical code.')).toBeVisible();
    expect(screen.getByText('Generated daily bars')).toBeVisible();
    expect(screen.getByRole('button', { name: '5m' })).toBeDisabled();
  });
});
