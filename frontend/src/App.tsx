import { useEffect, useReducer, useRef, useState } from 'react';
import { fetchExperiment, fetchResearch, fetchMarketStatus, lookupInstrument, type MarketStatusResponse } from './api/client';
import type { Instrument, InstrumentId } from './domain/market';
import { useChartReplay } from './features/charts/ChartReplay';
import { eligibleCash } from './features/intelligence/intelligence';
import { SignalRoom } from './SignalRoom';
import { MarketMovers } from './features/intelligence/MarketMovers';
import { CashStudy } from './features/intelligence/CashStudy';
import { CashMovers } from './features/intelligence/CashMovers';
import { StockAnalysis } from './features/intelligence/StockAnalysis';
import { useHistoricalBars } from './features/market/useHistoricalBars';
import { PredictionWorkspace } from './features/predictions/PredictionWorkspace';
import type { ExplanationMode, ResearchLoadState } from './features/research/ResearchDrawer';
import type { ValidationLoadState } from './features/research/ValidationView';
import { ResearchPanel } from './ResearchPanel';
import { useWorkspaceUI } from './state/useWorkspaceUI';
import { createWorkspaceState, workspaceReducer } from './state/workspace';
import { DEMO_INSTRUMENT, INITIAL_INSTRUMENT } from './state/workspaceInstruments';
import { DiscoveryPanel, WorkspaceHeader, type View } from './WorkspaceShell';

const EMPTY_BARS: never[] = [];

export default function App({ demo = false }: { demo?: boolean }) {
  const initialInstrument = demo ? DEMO_INSTRUMENT : INITIAL_INSTRUMENT;
  const initialAsOf = demo ? '2026-09-30' : new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const [workspace, dispatch] = useReducer(
    workspaceReducer,
    createWorkspaceState(initialInstrument.id, initialAsOf, demo ? 'synthetic' : 'historical'),
  );
  const [view, setView] = useState<View>('chart');
  const [analysisInstrument, setAnalysisInstrument] = useState<Instrument>();
  const [analysisMessage, setAnalysisMessage] = useState('');
  const [analysisCutoff,setAnalysisCutoff]=useState<string>();
  const analysisLookup = useRef<AbortController | null>(null);
  const beginLookup = () => { analysisLookup.current?.abort(); const controller=new AbortController(); analysisLookup.current=controller; return controller; };
  const navigate = (next: typeof view) => {
    analysisLookup.current?.abort(); setView(next);
  };
  const openAnalysis = async (symbol: string, cutoff?:string) => {
    setAnalysisCutoff(cutoff);
    navigate('analysis'); setAnalysisInstrument(undefined);
    if (demo) return;
    if (!(cashMode?/^NSE:[A-Z0-9&._-]{1,64}$/:/^NSE:[A-Z0-9&-]{1,20}$/).test(symbol)) { setAnalysisMessage('Analysis unavailable: NSE cash stocks only.'); return; }
    const controller=beginLookup();
    setAnalysisMessage('Resolving stock in the current catalog…');
    try {
      const instrument=await lookupInstrument(symbol,controller.signal,{kind:'cash',exchange:'NSE',exact:cashMode});
      if(controller.signal.aborted || instrument===undefined)return;
      if (!instrument || !eligibleCash(instrument,cashMode)) { setAnalysisMessage('Analysis unavailable: stock is not available in the current NSE cash catalog.'); return; }
      setAnalysisInstrument(instrument); setAnalysisMessage('');
    } catch (error: unknown) {
      if (!controller.signal.aborted) setAnalysisMessage(error instanceof Error ? error.message : 'Cash catalog unavailable. Please retry from the source selection.');
    }
  };
  useEffect(() => () => { analysisLookup.current?.abort(); }, []);
  const [selectedInstrument, setSelectedInstrument] = useState(initialInstrument);
  const [research, setResearch] = useState<ResearchLoadState>({ status: 'loading' });
  const [explanationMode, setExplanationMode] = useState<ExplanationMode>('professional');
  const [validationId, setValidationId] = useState<string>();
  const [validation, setValidation] = useState<ValidationLoadState>();
  const [marketStatus, setMarketStatus] = useState<MarketStatusResponse>();
  const cashMode=marketStatus?.source_profile==='upstox-research';
  const [statusError, setStatusError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [watchlist, setWatchlist] = useState<Instrument[]>([initialInstrument]);
  const [discoveryOpen, setDiscoveryOpen] = useState(false);
  const history = useHistoricalBars(workspace.chartInstrument, workspace.analysisAsOf, demo || workspace.dataMode === 'historical', refresh);

  useEffect(() => {
    const controller = new AbortController();
    setStatusError(false);
    fetchMarketStatus(controller.signal).then(response => {
      if (!controller.signal.aborted) setMarketStatus(response);
    }).catch(() => { if (!controller.signal.aborted) setStatusError(true); });
    return () => controller.abort();
  }, [refresh]);

  const researchPanelRef = useWorkspaceUI(discoveryOpen, setDiscoveryOpen, validationId, workspace.theme);

  useEffect(() => {
    const controller = new AbortController();
    setResearch({ status: 'loading' });
    fetchResearch(
      workspace.researchTarget,
      workspace.analysisAsOf,
      controller.signal,
    )
      .then((response) => setResearch({ status: 'ready', response }))
      .catch((error: unknown) => {
        if (!(error instanceof DOMException && error.name === 'AbortError')) {
          setResearch({ status: 'error' });
        }
      });
    return () => controller.abort();
  }, [workspace.analysisAsOf, workspace.researchTarget]);

  useEffect(() => {
    if (!validationId) {
      setValidation(undefined);
      return;
    }
    const controller = new AbortController();
    setValidation({ status: 'loading', experimentId: validationId });
    fetchExperiment(validationId, controller.signal)
      .then((response) => setValidation({ status: 'ready', response }))
      .catch((error: unknown) => {
        if (!(error instanceof DOMException && error.name === 'AbortError')) {
          setValidation({ status: 'error', experimentId: validationId });
        }
      });
    return () => controller.abort();
  }, [validationId]);

  const sourceBars = history.response?.bars ?? EMPTY_BARS;
  const replay = useChartReplay(sourceBars, `${workspace.chartInstrument}|${workspace.timeframe}|${workspace.analysisAsOf}|${workspace.dataMode}|${refresh}`);

  const selectInstrument = (instrument: Instrument) => {
    analysisLookup.current?.abort();
    setValidationId(undefined);
    setDiscoveryOpen(false);
    if (window.matchMedia('(max-width: 780px)').matches) document.getElementById('find-instruments')?.focus();
    setSelectedInstrument(instrument);
    dispatch({ type: 'selectInstrument', instrument: instrument.id });
  };

  const openUnderlying = (underlying: InstrumentId) => {
    setValidationId(undefined);
    dispatch({ type: 'openUnderlying', underlying });
  };

  const openValidation = (experimentId: string) => {
    setValidation({ status: 'loading', experimentId });
    setValidationId(experimentId);
  };

  const openStudyChart = () => { if (analysisInstrument) { selectInstrument(analysisInstrument); if(cashMode && analysisCutoff)dispatch({type:'setAnalysisAsOf',asOf:analysisCutoff}); navigate('chart'); } };
  return (
    <div className="app-shell">
      <WorkspaceHeader demo={demo} workspace={workspace} view={view} navigate={next=>{if(next==='analysis' && cashMode) void openAnalysis(selectedInstrument.id);else navigate(next);}} dispatch={dispatch}/>
      <main hidden={view !== 'movers'}>{cashMode?<CashMovers active={view==='movers'} onAnalyze={openAnalysis}/>:<MarketMovers active={view === 'movers'} demo={demo} onAnalyze={openAnalysis}/>}</main>
      <main hidden={view !== 'analysis'}>
        {cashMode ? <CashStudy active={view==='analysis'} instrument={analysisInstrument} asOf={analysisCutoff ?? workspace.analysisAsOf} theme={workspace.theme} message={analysisMessage} onOpenChart={openStudyChart}/>
          : marketStatus?.source_profile==='upstox' ? <section className="intelligence-page"><h1>Stock Analysis</h1><p>Upstox is in chart-only mode. Restart the API with the NSE cash research launcher to study the last completed session.</p></section>
          : <StockAnalysis active={view==='analysis'} instrument={analysisInstrument} selectionMessage={analysisMessage} theme={workspace.theme} demo={demo} onOpenChart={openStudyChart}/>}
      </main>
      <main className="prediction-page" hidden={view !== 'prediction'}>
        <PredictionWorkspace key={cashMode?selectedInstrument.id:'default'} selectedCash={cashMode} onAnalyze={demo ? undefined : openAnalysis} active={view === 'prediction'} analysisAsOf={workspace.analysisAsOf} demo={demo} selectedInstrument={selectedInstrument} onOpenInstrument={async (symbol,cutoff) => {
          const controller=beginLookup(); const instrument=await lookupInstrument(symbol,controller.signal,{exact:cashMode});
          if(controller.signal.aborted || instrument===undefined)return;
          if (!instrument) throw new Error('Saved instrument is not in the current catalog.');
          selectInstrument(instrument); if(cashMode && cutoff)dispatch({type:'setAnalysisAsOf',asOf:cutoff}); navigate('chart');
        }}/>
      </main>
      <main className="workspace" id="workspace" hidden={view !== 'chart'}>
        <DiscoveryPanel discoveryOpen={discoveryOpen} watchlist={watchlist} selectedInstrument={selectedInstrument}
          selectInstrument={selectInstrument} statusError={statusError} marketStatus={marketStatus}/>
        <SignalRoom minuteEligible={cashMode && marketStatus?.research_basis==='provider_reported' && view==='chart' && workspace.analysisAsOf===initialAsOf && selectedInstrument.kind==='cash'} masterCash={cashMode} demo={demo} workspace={workspace} dispatch={dispatch} selectedInstrument={selectedInstrument}
          history={history} replay={replay} totalBars={sourceBars.length} discoveryOpen={discoveryOpen}
          toggleDiscovery={() => setDiscoveryOpen(open => !open)} refresh={() => setRefresh(value => value + 1)}
          watched={watchlist.some(item => item.id === selectedInstrument.id)}
          toggleWatch={() => setWatchlist(items => items.some(item => item.id === selectedInstrument.id) ? items.filter(item => item.id !== selectedInstrument.id) : [...items, selectedInstrument])}
          openAnalysis={openAnalysis} openUnderlying={openUnderlying} routeStrike={(underlying, strike) => {
            setValidationId(undefined);
            dispatch({type: 'routeStrikeToUnderlying', underlying, strike});
          }}/>
        <ResearchPanel panelRef={researchPanelRef} readout={{bars: replay.bars, synthetic: demo, replaying: replay.active}}
          drawer={{analysisAsOf: workspace.analysisAsOf, valuationAsOf: workspace.valuationAsOf, context: workspace.researchContext,
            mode: explanationMode, research, onModeChange: setExplanationMode, onOpenValidation: openValidation,
            onAnalysisAsOfChange: asOf => dispatch({type: 'setAnalysisAsOf', asOf}),
            onValuationAsOfChange: asOf => dispatch({type: 'setValuationAsOf', asOf})}}
          validation={validationId ? {mode: explanationMode, onModeChange: setExplanationMode,
            state: validation ?? {status: 'loading', experimentId: validationId}, onClose: () => setValidationId(undefined)} : undefined}/>
      </main>
    </div>
  );
}
