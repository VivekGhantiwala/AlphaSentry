import type { components } from '../../api/schema';

type ResearchResponse = components['schemas']['ResearchResponse'];
export type ExplanationMode = 'beginner' | 'professional';

export type ResearchLoadState =
  | { status: 'loading' }
  | { status: 'error' }
  | { status: 'ready'; response: ResearchResponse };

interface ResearchDrawerProps {
  analysisAsOf: string;
  valuationAsOf: string;
  context: 'instrument' | 'underlying';
  mode: ExplanationMode;
  research: ResearchLoadState;
  onAnalysisAsOfChange: (asOf: string) => void;
  onValuationAsOfChange: (asOf: string) => void;
  onModeChange: (mode: ExplanationMode) => void;
  onOpenValidation: (experimentId: string) => void;
}

export function ExplanationDensity({ mode, onModeChange }: {
  mode: ExplanationMode;
  onModeChange: (mode: ExplanationMode) => void;
}) {
  return (
      <div className="density-switch" aria-label="Explanation density">
        <button
          aria-pressed={mode === 'beginner'}
          onClick={() => onModeChange('beginner')}
          type="button"
        >Beginner</button>
        <button
          aria-pressed={mode === 'professional'}
          onClick={() => onModeChange('professional')}
          type="button"
        >Professional</button>
      </div>
  );
}

export function ResearchDrawer({
  analysisAsOf,
  valuationAsOf,
  context,
  mode,
  research,
  onAnalysisAsOfChange,
  onValuationAsOfChange,
  onModeChange,
  onOpenValidation,
}: ResearchDrawerProps) {
  const response = research.status === 'ready' ? research.response : undefined;
  const hasPrediction = response?.status === 'available' &&
    typeof response.prediction === 'number' && Number.isFinite(response.prediction) &&
    response.prediction >= 0 && response.prediction <= 1;

  return (
    <>
      <header>
        
        <h2>{context === 'underlying' ? 'Underlying research' : 'Instrument research'}</h2>
        {context === 'underlying' && (
          <p className="context-note">
            Selected derivative is not being scored; evidence targets its explicitly routed underlying.
          </p>
        )}
      </header>

      <ExplanationDensity mode={mode} onModeChange={onModeChange} />

      <dl className="date-grid">
        <div>
          <dt>Analysis as of</dt>
          <dd>
            <input
              aria-label="Analysis as of"
              onChange={(event) => onAnalysisAsOfChange(event.target.value)}
              type="date"
              value={analysisAsOf}
            />
          </dd>
        </div>
        <div>
          <dt>Options valued as of</dt>
          <dd>
            <input
              aria-label="Options valued as of"
              onChange={(event) => onValuationAsOfChange(event.target.value)}
              type="date"
              value={valuationAsOf}
            />
          </dd>
        </div>
      </dl>

      <div className="research-result" aria-live="polite">
        {research.status === 'loading' && (
          <><span className="status-dot" />Loading validated record…</>
        )}
        {research.status === 'error' && (
          <>
            <span className="status-dot unavailable" />
            <strong>Research API unavailable</strong>
            <p>No prediction substituted. Start FastAPI to load saved evidence.</p>
          </>
        )}
        {response && !hasPrediction && (
          <>
            <span className="status-dot unavailable" />
            <strong>Research unavailable</strong>
            <p>{response.unavailable_reason ?? 'No valid probability was returned.'}</p>
          </>
        )}
        {response && hasPrediction && (
          <>
            <span className="status-dot available" />
            <strong>{(response.prediction! * 100).toFixed(1)}%</strong>
            <p>{response.score_semantics}</p>
          </>
        )}
      </div>

      {response && (
        <>
          <dl className="provenance-grid" aria-label="Research provenance">
            <div><dt>Data mode</dt><dd>{response.data_mode === 'synthetic' ? 'Synthetic data' : response.data_mode}</dd></div>
            <div><dt>Data cutoff</dt><dd data-testid="research-cutoff">{response.as_of}</dd></div>
            <div><dt>Dataset</dt><dd>{response.dataset_id ?? 'Not configured'}</dd></div>
            <div><dt>Model</dt><dd>{response.model_id ?? 'Not configured'}</dd></div>
            <div><dt>Experiment</dt><dd>{response.experiment_id ?? 'Not configured'}</dd></div>
          </dl>

          <section className="evidence-availability" aria-label="Evidence availability">
            <div>
              <strong>Feature values</strong>
              <p>Not returned by research API.</p>
            </div>
            <div>
              <strong>Baseline comparison</strong>
              <p>{response.experiment_id ? 'Open validation to compare saved baselines.' : 'No saved experiment is linked.'}</p>
            </div>
            <div>
              <strong>Supporting conditions</strong>
              <p>Not returned by research API.</p>
            </div>
            <div>
              <strong>Conflicting evidence</strong>
              <p>Not returned by research API.</p>
            </div>
            <div>
              <strong>Prior-only analogs</strong>
              <p>Not returned by research API.</p>
            </div>
          </section>

          {response.experiment_id && (
            <button
              className="validation-link"
              onClick={() => onOpenValidation(response.experiment_id!)}
              type="button"
            >Open validation</button>
          )}

          <div className="assumption-note">
            <span>Interpretation</span>
            <p>{response.score_semantics}</p>
            {response.assumptions.length > 0 && (
              <ul>
                {response.assumptions.map((assumption) => <li key={assumption}>{assumption}</li>)}
              </ul>
            )}
          </div>
        </>
      )}
    </>
  );
}
