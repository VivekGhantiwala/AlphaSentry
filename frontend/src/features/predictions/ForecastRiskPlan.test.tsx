import { fireEvent,render,screen } from '@testing-library/react';
import { afterEach,expect,it,vi } from 'vitest';
import { forecast } from './testFixtures';
import { ForecastRiskPlan } from './ForecastRiskPlan';
afterEach(()=>vi.unstubAllGlobals());
it('shows reference entry stop and three exact hypothetical targets',()=>{
  render(<ForecastRiskPlan forecast={forecast}/>);
  for(const amount of ['₹100.00','₹94.00','₹106.00','₹112.00','₹118.00']) expect(screen.getByText(amount)).toBeVisible();
  expect(screen.getByText('Stop-loss')).toBeVisible();
  expect(screen.getByText(/Targets are scenarios/)).toBeInTheDocument();
  expect(screen.queryByText(/will go up/i)).not.toBeInTheDocument();
});
it('does not create levels for an old forecast missing a frozen risk plan',()=>{
  render(<ForecastRiskPlan forecast={{...forecast,risk_plan:null}}/>);
  expect(screen.getByText(/No frozen risk plan/)).toBeVisible();
  expect(screen.queryByText('₹94.00')).not.toBeInTheDocument();
});
it('example sizing only requests the chosen frozen forecast after user input',async()=>{
  const fetcher=vi.fn(async(_input:RequestInfo|URL,_init?:RequestInit)=>new Response(JSON.stringify({quantity:1,risk_budget:10,modeled_loss:6.2,reference_notional:100,estimated_total_cost:.2,capital:1000,risk_percent:1,warning:'Gaps can exceed modeled loss.'})));
  vi.stubGlobal('fetch',fetcher);
  render(<ForecastRiskPlan forecast={forecast}/>);
  fireEvent.click(screen.getByText('Example sizing'));
  fireEvent.change(screen.getByLabelText('Example capital (₹)'),{target:{value:'1000'}});
  fireEvent.click(screen.getByRole('button',{name:'Estimate size'}));
  expect(await screen.findByText('1 share')).toBeVisible();
  expect(JSON.parse(fetcher.mock.calls[0][1]!.body as string).forecast_id).toBe('a'.repeat(32));
});
