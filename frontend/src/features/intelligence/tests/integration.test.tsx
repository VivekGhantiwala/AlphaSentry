import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import App from '../../../App';
import { forecast } from '../../predictions/testFixtures';
import { analysis, instrument, movers, summary, why } from './fixtures';
vi.mock('../../charts/ChartWorkspace',()=>({ChartWorkspace:()=> <div data-testid="legacy-chart">Legacy chart</div>}));
vi.mock('../AnalysisChart',()=>({AnalysisChart:()=> <div>Server chart</div>}));
beforeEach(()=>vi.stubGlobal('matchMedia',vi.fn(()=>({matches:false}))));
afterEach(()=>vi.unstubAllGlobals());
function routes(unknown=false) {
  const fetcher=vi.fn(async(input:RequestInfo|URL)=>{
    const url=String(input);
    if(url.includes('/api/instruments'))return Response.json({items:unknown?[]:[instrument],total:1});
    if(url.includes('/api/market/status'))return Response.json({catalog_count:1,counts:{cash:1},catalog_as_of:'2026-11-24',history_configured:false,live_connected:false});
    if(url.includes('/api/bars/'))return Response.json({status:'unavailable',bars:[],unavailable_reason:'FIXTURE ONLY / no legacy bars'});
    if(url.includes('/api/research/'))return Response.json({status:'unavailable',symbol:'NSE:INFY',data_mode:'historical',unavailable_reason:'FIXTURE ONLY',assumptions:[]});
    if(url.includes('/api/market/summary'))return Response.json(summary);
    if(url.includes('/api/market/gainers')||url.includes('/api/market/losers'))return Response.json(movers);
    if(url.includes('/api/analysis/'))return Response.json(url.endsWith('/why')?why:analysis);
    if(url==='/api/predictions')return Response.json({predictions:[{...forecast,symbol:instrument.id}],outcomes:[],models:[],metadata:{cash:{status:'ready',model_id:'m1',as_of:forecast.as_of}},running:false,schedule:{enabled:false}});
    throw new Error(`Unexpected fixture route ${url}`);
  });vi.stubGlobal('fetch',fetcher);return fetcher;
}
it('mover analysis resolves catalog independently and only explicit Open chart changes legacy selection', async () => {
  routes();
  render(<App/>);
  const legacy = screen.getByTestId('legacy-chart');
  // Hidden workspaces stay mounted: scope accessible queries to their actual view.
  const navigation = within(screen.getByRole('navigation', { name: 'Workspace sections' }));
  const chartMain = screen.getByRole('main');

  fireEvent.click(navigation.getByRole('button', { name: 'Market Movers', exact: true }));
  const moverMain = screen.getByRole('main');
  expect(moverMain).toBeVisible();
  expect(chartMain).not.toBeVisible();
  fireEvent.click(await within(moverMain).findByRole('button', { name: 'Analyze NSE:ALPHA' }));
  const analysisMain = screen.getByRole('main');
  expect(await within(analysisMain).findByRole('heading', { name: instrument.name })).toBeVisible();
  expect(moverMain).not.toBeVisible();
  expect(chartMain).not.toBeVisible();
  expect(screen.getByTestId('legacy-chart')).toBe(legacy);

  fireEvent.click(navigation.getByRole('link', { name: 'Signal Room', exact: true }));
  expect(chartMain).toBeVisible();
  expect(analysisMain).not.toBeVisible();
  const technical = within(chartMain).getByRole('button', { name: 'Technical analysis', exact: true });
  expect(technical).toBeVisible();
  expect(technical).toHaveAttribute('data-symbol', 'NSE:INFY');

  fireEvent.click(navigation.getByRole('button', { name: 'Stock Analysis', exact: true }));
  expect(analysisMain).toBeVisible();
  expect(chartMain).not.toBeVisible();
  fireEvent.click(within(analysisMain).getByRole('button', { name: 'Open chart', exact: true }));
  expect(chartMain).toBeVisible();
  expect(analysisMain).not.toBeVisible();
  expect(technical).toBeVisible();
  expect(technical).toHaveAttribute('data-symbol', instrument.id);
  expect(screen.getByTestId('legacy-chart')).toBe(legacy);
});
it('unknown movers fail catalog lookup without synthesizing instruments',async()=>{const f=routes(true);render(<App/>);fireEvent.click(screen.getByRole('button',{name:'Market Movers',exact:true}));fireEvent.click(await screen.findByRole('button',{name:'Analyze NSE:ALPHA'}));expect(await screen.findByText(/not available in the current NSE cash catalog/)).toBeVisible();expect(f.mock.calls.some(c=>String(c[0]).includes('/api/analysis/'))).toBe(false);});
it('prediction technical action stays separate from Inspect stock and Open chart',async()=>{routes();render(<App/>);fireEvent.click(screen.getByRole('button',{name:'Prediction',exact:true}));const action=await screen.findByRole('button',{name:'Technical analysis NSE:ALPHA'});expect(screen.getByRole('button',{name:'Inspect stock',exact:true})).toBeVisible();expect(screen.getByRole('button',{name:'Open chart',exact:true})).toBeVisible();fireEvent.click(action);expect(await screen.findByRole('heading',{name:instrument.name})).toBeVisible();});
it('search selection retains chart behavior with a separate visible analysis action',async()=>{routes();render(<App/>);fireEvent.change(screen.getByRole('searchbox'),{target:{value:'ALPHA'}});const search=await screen.findByRole('button',{name:/^NSE:ALPHA/});fireEvent.click(search);expect(screen.getByRole('button',{name:'Technical analysis',exact:true})).toHaveAttribute('data-symbol',instrument.id);expect(screen.queryByRole('heading',{name:'Targets'})).not.toBeInTheDocument();fireEvent.click(screen.getByRole('button',{name:'Technical analysis',exact:true}));expect(await screen.findByRole('heading',{name:instrument.name})).toBeVisible();});
it('offline demo explains provider UI disconnection without requesting new routes',async()=>{const f=routes();render(<App demo/>);fireEvent.click(screen.getByRole('button',{name:'Market Movers',exact:true}));expect(within(screen.getByRole('main')).getByText(/not connected in offline demo/i)).toBeVisible();fireEvent.click(screen.getByRole('button',{name:'Stock Analysis',exact:true}));expect(screen.getByTestId('analysis-disclaimer')).toBeVisible();await act(async()=>{});expect(f.mock.calls.some(c=>/\/api\/(analysis|market\/(gainers|losers|summary))/.test(String(c[0])))).toBe(false);});
