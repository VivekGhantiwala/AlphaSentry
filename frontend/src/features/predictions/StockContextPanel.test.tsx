import { fireEvent,render,screen } from '@testing-library/react';
import { afterEach,expect,it,vi } from 'vitest';
import { context } from './testFixtures';
import { StockContextPanel } from './StockContextPanel';
afterEach(()=>vi.unstubAllGlobals());
it('shows reporting currency dated headlines and no fabricated valuation',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify(context))));
  render(<StockContextPanel symbol="NSE:INFY" asOf="2026-11-12"/>);
  expect(await screen.findByText('Infosys Limited')).toBeVisible();
  expect(screen.getByText(/20B USD/)).toBeVisible();
  expect(screen.getByText(/Publication availability is not verified/)).toBeVisible();
  expect(screen.getByRole('link',{name:'Company reports quarterly earnings'})).toHaveAttribute('rel','noopener noreferrer');
  expect(screen.getByText(/not a proven cause/i)).toBeVisible();
  expect(screen.getAllByText('Not verified')).toHaveLength(2);
});
it('drops stale company context when a different stock is selected',async()=>{
  let resolveOld:(response:Response)=>void=()=>{};
  const old=new Promise<Response>(resolve=>{resolveOld=resolve;});
  vi.stubGlobal('fetch',vi.fn().mockReturnValueOnce(old).mockResolvedValueOnce(new Response(JSON.stringify({...context,symbol:'NSE:TCS',company:'TCS'}))));
  const {rerender}=render(<StockContextPanel symbol="NSE:INFY" asOf="2026-11-12"/>);
  rerender(<StockContextPanel symbol="NSE:TCS" asOf="2026-11-12"/>);
  expect(await screen.findByText('TCS')).toBeVisible();
  resolveOld(new Response(JSON.stringify(context)));
  await Promise.resolve();
  expect(screen.queryByText('Infosys Limited')).not.toBeInTheDocument();
});
it('reload failure clears prior company facts instead of relabelling them fresh',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(context))).mockRejectedValueOnce(new Error('offline')));
  render(<StockContextPanel symbol="NSE:INFY" asOf="2026-11-12"/>);
  expect(await screen.findByText('Infosys Limited')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Reload stock check'}));
  expect(await screen.findByRole('alert')).toBeVisible();
  expect(screen.queryByText(/20B USD/)).not.toBeInTheDocument();
});
it('mismatched response identity never becomes selected-stock evidence',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({...context,symbol:'NSE:WRONG'}))));
  render(<StockContextPanel symbol="NSE:INFY" asOf="2026-11-12"/>);
  expect(await screen.findByRole('alert')).toHaveTextContent(/identity/i);
  expect(screen.queryByText(/20B USD/)).not.toBeInTheDocument();
});
