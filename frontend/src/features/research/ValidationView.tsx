import type { components } from '../../api/schema';
import { ExplanationDensity, type ExplanationMode } from './ResearchDrawer';

type ExperimentResponse = components['schemas']['ExperimentResponse'];

export type ValidationLoadState =
  | { status: 'loading'; experimentId: string }
  | { status: 'error'; experimentId: string }
  | { status: 'ready'; response: ExperimentResponse };

interface ValidationViewProps {
  mode: ExplanationMode;
  onModeChange: (mode: ExplanationMode) => void;
  state: ValidationLoadState;
  onClose: () => void;
}

type UnknownRecord = Record<string, unknown>;

const asRecord = (value: unknown): UnknownRecord =>
  value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as UnknownRecord
    : {};

const numberAt = (record: UnknownRecord, key: string): number | null =>
  typeof record[key] === 'number' && Number.isFinite(record[key])
    ? record[key] as number
    : null;

const stringAt = (record: UnknownRecord, key: string): string | null =>
  typeof record[key] === 'string' ? record[key] as string : null;

const recordsAt = (record: UnknownRecord, key: string): UnknownRecord[] =>
  Array.isArray(record[key]) ? (record[key] as unknown[]).map(asRecord) : [];

const percent = (value: number | null, digits = 1) =>
  value === null ? 'Unavailable' : `${(value * 100).toFixed(digits)}%`;

const decimal = (value: number | null) =>
  value === null ? 'Unavailable' : value.toFixed(3);

const unavailableLabel = (status: string | null) => {
  if (!status) return 'Unavailable';
  return status.charAt(0).toUpperCase() + status.slice(1);
};

function Metric({
  label,
  value,
  help,
}: {
  label: string;
  value: string;
  help?: string;
}) {
  return (
    <div className="validation-metric">
      <dt>{label}</dt>
      <dd>{value}</dd>
      {help && <small>{help}</small>}
    </div>
  );
}

export function ValidationView({ mode, state, onClose, onModeChange }: ValidationViewProps) {
  if (state.status !== 'ready' || state.response.unavailable_reason) {
    return (
      <section className="validation-view" aria-live="polite">
        <header className="validation-heading">
          <div><span className="eyebrow">Validate</span><h2>Validation evidence</h2></div>
          <button autoFocus className="text-button" onClick={onClose} type="button">Back to research</button>
        </header>
      <ExplanationDensity mode={mode} onModeChange={onModeChange} />
        <div className="validation-state" role="status">
          {state.status === 'ready' ? state.response.unavailable_reason : state.status === 'loading'
            ? `Loading experiment ${state.experimentId}…`
            : `Experiment ${state.experimentId} is unavailable. No metrics substituted.`}
        </div>
      </section>
    );
  }

  const { response } = state;
  const metrics = asRecord(response.metrics);
  const manifest = asRecord(response.manifest);
  const config = asRecord(manifest.config);
  const hashes = asRecord(manifest.hashes);
  const data = asRecord(manifest.data);
  const topK = numberAt(config, 'top_k') ?? 10;
  const baselineDelta = numberAt(metrics, 'baseline_delta_precision_at_k');
  const prAuc = numberAt(metrics, 'pr_auc');
  const prAucStatus = stringAt(metrics, 'pr_auc_status');
  const reliability = recordsAt(metrics, 'calibration_table');
  const folds = recordsAt(metrics, 'fold_statuses');
  const trainSessions = numberAt(config, 'train_sessions');
  const validationSessions = numberAt(config, 'validation_sessions');
  const testSessions = numberAt(config, 'test_sessions');
  const purgeSessions = numberAt(config, 'purge_sessions');
  const splitProtocol = [
    `Train ${trainSessions ?? 'unavailable'}`,
    `Purge ${purgeSessions ?? 'unavailable'}`,
    `Validation ${validationSessions ?? 'unavailable'}`,
    `Purge ${purgeSessions ?? 'unavailable'}`,
    `Test ${testSessions ?? 'unavailable'}`,
  ].join(' → ');

  return (
    <section className="validation-view">
      <header className="validation-heading">
        <div>
          <span className="eyebrow">Validate</span>
          <h2>Validation evidence</h2>
          <p>{response.score_semantics}</p>
        </div>
        <button className="text-button" onClick={onClose} type="button">Back to research</button>
      </header>
      <ExplanationDensity mode={mode} onModeChange={onModeChange} />

      <dl className="validation-identity">
        <div><dt>Evidence data mode</dt><dd>{response.data_mode.charAt(0).toUpperCase() + response.data_mode.slice(1)} experiment</dd></div>
        <div><dt>Evidence as of</dt><dd>{response.as_of}</dd></div>
        <div><dt>Experiment</dt><dd>{response.experiment_id ?? 'Unavailable'}</dd></div>
        <div><dt>Source ID</dt><dd>{response.dataset_id ?? stringAt(hashes, 'data_sha256') ?? 'Unavailable'}</dd></div>
        <div><dt>Model</dt><dd>{response.model_id ?? 'Unavailable'}</dd></div>
        <div><dt>Coverage</dt><dd>{stringAt(data, 'coverage_start') ?? 'Unavailable'} → {stringAt(data, 'coverage_end') ?? response.as_of}</dd></div>
      </dl>

      <dl className="validation-metrics" data-testid="validation-metrics">
        <Metric
          help={mode === 'beginner' ? 'PR-AUC measures ranking quality when positive outcomes are uncommon.' : undefined}
          label="PR-AUC"
          value={prAuc === null ? unavailableLabel(prAucStatus) : decimal(prAuc)}
        />
        <Metric
          help={mode === 'beginner' ? `Share of selected names that were positive, averaged by session.` : undefined}
          label={`Precision@${topK}`}
          value={percent(numberAt(metrics, 'precision_at_k'))}
        />
        <Metric label="Prior-return baseline" value={percent(numberAt(metrics, 'prior_return_precision_at_k'))} />
        <Metric
          label="Baseline delta"
          value={baselineDelta === null ? 'Unavailable' : `${baselineDelta >= 0 ? '+' : ''}${(baselineDelta * 100).toFixed(1)} pp`}
        />
        <Metric
          help={mode === 'beginner' ? 'Lower Brier score means probabilities better matched outcomes.' : undefined}
          label="Brier score"
          value={decimal(numberAt(metrics, 'brier_score'))}
        />
        <Metric label="Turnover" value={percent(numberAt(metrics, 'turnover'))} />
        <Metric label="Round-trip costs" value={percent(numberAt(metrics, 'round_trip_cost_return'), 2)} />
        <Metric label="Maximum drawdown" value={percent(numberAt(metrics, 'maximum_drawdown'))} />
        <Metric label="Samples" value={numberAt(metrics, 'sample_count')?.toLocaleString('en-IN') ?? 'Unavailable'} />
      </dl>

      <section className="fold-evidence" aria-labelledby="fold-heading">
        <div className="section-heading">
          <div><span className="eyebrow">Chronology</span><h3 id="fold-heading">Walk-forward folds</h3></div>
          <code>{splitProtocol}</code>
        </div>
        <p className="limitation-copy">Current API reports fold protocol and status, not exact date boundaries.</p>
        {folds.length ? (
          <div className="fold-list">
            {folds.map((fold, index) => (
              <article key={`${String(fold.fold)}-${index}`}>
                <strong>Chronological fold {(numberAt(fold, 'fold') ?? index) + 1}</strong>
                <span>{stringAt(fold, 'model') ?? 'Model status unavailable'}</span>
                <small>{stringAt(fold, 'calibration') ?? 'Calibration status unavailable'}</small>
              </article>
            ))}
          </div>
        ) : <p>Fold status unavailable.</p>}
      </section>

      <section className="reliability-evidence" aria-labelledby="reliability-heading">
        <div className="section-heading">
          <div><span className="eyebrow">Calibration</span><h3 id="reliability-heading">Reliability</h3></div>
        </div>
        {reliability.length ? (
          <div className="table-scroll">
            <table aria-label="Reliability data">
              <thead><tr><th>Bin</th><th>Count</th><th>Mean probability</th><th>Event rate</th></tr></thead>
              <tbody>
                {reliability.map((row, index) => (
                  <tr key={`${String(row.bin)}-${index}`}>
                    <td>{numberAt(row, 'bin') ?? index}</td>
                    <td>{numberAt(row, 'count')?.toLocaleString('en-IN') ?? 'Unavailable'}</td>
                    <td>{percent(numberAt(row, 'mean_probability'))}</td>
                    <td>{percent(numberAt(row, 'event_rate'))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p>Reliability data unavailable.</p>}
      </section>

      <section className="validation-limitations">
        <span className="eyebrow">Assumptions & limits</span>
        <ul>
          {response.assumptions.map((assumption) => <li key={assumption}>{assumption}</li>)}
          {stringAt(metrics, 'survivorship_limit') && <li>{stringAt(metrics, 'survivorship_limit')}</li>}
          {stringAt(metrics, 'adjustment_limit') && <li>{stringAt(metrics, 'adjustment_limit')}</li>}
        </ul>
      </section>
    </section>
  );
}
