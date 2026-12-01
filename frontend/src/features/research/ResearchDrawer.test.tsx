import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { components } from '../../api/schema';
import { ResearchDrawer, type ResearchLoadState } from './ResearchDrawer';
import { ValidationView, type ValidationLoadState } from './ValidationView';

type ResearchResponse = components['schemas']['ResearchResponse'];
type ExperimentResponse = components['schemas']['ExperimentResponse'];

const unavailableResearch: ResearchResponse = {
  data_mode: 'synthetic',
  as_of: '2026-10-30',
  dataset_id: null,
  experiment_id: null,
  model_id: null,
  score_semantics: 'Probability of positive next-session net return; not confidence or advice.',
  assumptions: ['Signal formed after session close.'],
  unavailable_reason: 'No validated daily dataset is configured.',
  status: 'unavailable',
  symbol: 'NSE:INFY',
  prediction: null,
};

const availableResearch: ResearchResponse = {
  ...unavailableResearch,
  data_mode: 'historical',
  dataset_id: 'dataset-sha-123',
  experiment_id: 'experiment-123',
  model_id: 'logistic-v1',
  unavailable_reason: null,
  status: 'available',
  prediction: 0.625,
};

const experiment: ExperimentResponse = {
  data_mode: 'historical',
  as_of: '2026-10-30',
  dataset_id: 'dataset-sha-123',
  experiment_id: 'experiment-123',
  model_id: 'logistic-v1',
  score_semantics: 'Saved out-of-sample experiment metrics; not a live forecast.',
  assumptions: ['No volume or market-impact screen in this initial software slice.'],
  unavailable_reason: null,
  manifest: {
    data: {
      source: 'licensed-fixture',
      coverage_start: '2024-01-01',
      coverage_end: '2026-10-30',
    },
    config: {
      top_k: 10,
      train_sessions: 252,
      validation_sessions: 63,
      test_sessions: 63,
      purge_sessions: 1,
    },
    hashes: {
      data_sha256: 'dataset-sha-123',
      model_sha256: 'model-sha-456',
      split_sha256: 'split-sha-789',
    },
  },
  metrics: {
    pr_auc: 0.41,
    pr_auc_status: 'available',
    precision_at_k: 0.52,
    prior_return_precision_at_k: 0.44,
    baseline_delta_precision_at_k: 0.08,
    brier_score: 0.19,
    turnover: 0.32,
    round_trip_cost_return: 0.001,
    maximum_drawdown: -0.12,
    sample_count: 1200,
    session_count: 126,
    calibration_table: [
      { bin: 0, count: 600, mean_probability: 0.31, event_rate: 0.29 },
      { bin: 1, count: 600, mean_probability: 0.68, event_rate: 0.64 },
    ],
    fold_statuses: [
      { fold: 0, model: 'available', calibration: 'sigmoid fitted on chronological validation' },
    ],
  },
};

function renderResearch(
  research: ResearchLoadState,
  overrides: Partial<React.ComponentProps<typeof ResearchDrawer>> = {},
) {
  const props: React.ComponentProps<typeof ResearchDrawer> = {
    analysisAsOf: '2026-10-30',
    context: 'instrument',
    mode: 'professional',
    onAnalysisAsOfChange: vi.fn(),
    onModeChange: vi.fn(),
    onOpenValidation: vi.fn(),
    onValuationAsOfChange: vi.fn(),
    research,
    valuationAsOf: '2026-10-30',
    ...overrides,
  };
  return { ...render(<ResearchDrawer {...props} />), props };
}

describe('ResearchDrawer', () => {
  it('does not turn missing prediction into zero probability', () => {
    renderResearch({ status: 'ready', response: { ...availableResearch, prediction: null } });
    expect(screen.queryByText('0.0%')).not.toBeInTheDocument();
    expect(screen.getByText('Research unavailable')).toBeVisible();
  });
  it('keeps unavailable synthetic evidence explicit without substituting a score', () => {
    renderResearch({ status: 'ready', response: unavailableResearch });

    expect(screen.getByRole('heading', { name: 'Instrument research' })).toBeVisible();
    expect(screen.getByText('Research unavailable')).toBeVisible();
    expect(screen.getByText('No validated daily dataset is configured.')).toBeVisible();
    expect(screen.getByText('Synthetic data')).toBeVisible();
    expect(screen.getByText('Data cutoff')).toBeVisible();
    expect(screen.getByText('2026-10-30', { selector: 'dd' })).toBeVisible();
    expect(screen.getByText('Conflicting evidence')).toBeVisible();
    expect(within(screen.getByText('Conflicting evidence').parentElement!).getByText('Not returned by research API.')).toBeVisible();
    expect(screen.queryByText(/62\.5%/)).not.toBeInTheDocument();
  });

  it('states probability semantics, baseline limits, and opens linked validation', () => {
    const onOpenValidation = vi.fn();
    renderResearch(
      { status: 'ready', response: availableResearch },
      { onOpenValidation },
    );

    expect(screen.getByText('62.5%')).toBeVisible();
    expect(screen.getAllByText(/Probability of positive next-session net return/)).toHaveLength(2);
    expect(screen.getAllByText(/not confidence or advice/i)).toHaveLength(2);
    expect(screen.getByText('Baseline comparison')).toBeVisible();
    expect(screen.getByText('Open validation to compare saved baselines.')).toBeVisible();
    expect(screen.getByText('experiment-123')).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'Open validation' }));
    expect(onOpenValidation).toHaveBeenCalledWith('experiment-123');
  });

  it('labels routed derivative evidence as underlying research', () => {
    renderResearch(
      { status: 'ready', response: availableResearch },
      { context: 'underlying' },
    );

    expect(screen.getByRole('heading', { name: 'Underlying research' })).toBeVisible();
    expect(screen.getByText(/Selected derivative is not being scored/)).toBeVisible();
  });
});

describe('ValidationView', () => {
  it('keeps experiment provenance visible independently of chart mode', () => {
    render(<ValidationView mode="professional" onModeChange={vi.fn()} onClose={vi.fn()}
      state={{ status: 'ready', response: { ...experiment, data_mode: 'synthetic' } }} />);
    expect(screen.getByText('Synthetic experiment')).toBeVisible();
  });

  it('does not display metrics when the artifact reports unavailability', () => {
    render(<ValidationView mode="professional" onModeChange={vi.fn()} onClose={vi.fn()}
      state={{ status: 'ready', response: { ...experiment, unavailable_reason: 'Artifact unavailable.' } }} />);
    expect(screen.getByText('Artifact unavailable.')).toBeVisible();
    expect(screen.queryByTestId('validation-metrics')).not.toBeInTheDocument();
  });
  it('shows chronological protocol, baselines, reliability, costs, and source identity', () => {
    const state: ValidationLoadState = { status: 'ready', response: experiment };
    render(<ValidationView onModeChange={vi.fn()} mode="professional" onClose={vi.fn()} state={state} />);

    expect(screen.getByRole('heading', { name: 'Validation evidence' })).toBeVisible();
    expect(screen.getByText('dataset-sha-123')).toBeVisible();
    expect(screen.getByText('PR-AUC')).toBeVisible();
    expect(screen.getByText('0.410')).toBeVisible();
    expect(screen.getByText('Precision@10')).toBeVisible();
    expect(screen.getByText('52.0%')).toBeVisible();
    expect(screen.getByText('Prior-return baseline')).toBeVisible();
    expect(screen.getByText('44.0%')).toBeVisible();
    expect(screen.getByText('+8.0 pp')).toBeVisible();
    expect(screen.getByText('32.0%')).toBeVisible();
    expect(screen.getByText('0.10%')).toBeVisible();
    expect(screen.getByText('-12.0%')).toBeVisible();
    expect(screen.getByText('Chronological fold 1')).toBeVisible();
    expect(screen.getByText(/Train 252.*Purge 1.*Validation 63.*Test 63/)).toBeVisible();
    expect(screen.getByRole('table', { name: 'Reliability data' })).toBeVisible();
  });

  it('explains terms in beginner mode without changing values', () => {
    const state: ValidationLoadState = { status: 'ready', response: experiment };
    const { rerender } = render(
      <ValidationView onModeChange={vi.fn()} mode="professional" onClose={vi.fn()} state={state} />,
    );
    const professionalMetrics = within(screen.getByTestId('validation-metrics')).getByText('0.410');
    expect(professionalMetrics).toBeVisible();
    expect(screen.queryByText(/ranking quality when positive outcomes are uncommon/i)).not.toBeInTheDocument();

    rerender(<ValidationView onModeChange={vi.fn()} mode="beginner" onClose={vi.fn()} state={state} />);
    expect(within(screen.getByTestId('validation-metrics')).getByText('0.410')).toBeVisible();
    expect(screen.getByText(/ranking quality when positive outcomes are uncommon/i)).toBeVisible();
  });

  it('prints metric unavailability instead of manufacturing a value', () => {
    const state: ValidationLoadState = {
      status: 'ready',
      response: {
        ...experiment,
        metrics: {
          ...experiment.metrics,
          pr_auc: null,
          pr_auc_status: 'unavailable: one class',
        },
      },
    };
    render(<ValidationView onModeChange={vi.fn()} mode="professional" onClose={vi.fn()} state={state} />);

    expect(screen.getByText('Unavailable: one class')).toBeVisible();
  });
});
