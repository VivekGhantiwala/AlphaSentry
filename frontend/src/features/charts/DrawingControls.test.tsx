import { useReducer } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { createWorkspaceState, workspaceReducer } from '../../state/workspace';
import { DrawingControls } from './DrawingControls';

function DrawingsHarness() {
  const [state, dispatch] = useReducer(workspaceReducer, undefined, () => {
    let initial = createWorkspaceState('NSE:ALPHA', '2026-10-30');
    for (const price of [100, 200, 200]) initial = workspaceReducer(initial, { type: 'addDrawing', drawing: { kind: 'level', price } });
    return initial;
  });
  return <>
    <DrawingControls drawings={state.drawings} lastClose={100} disabled={false}
      onAdd={drawing => dispatch({ type: 'addDrawing', drawing })}
      onUpdate={(index, drawing) => dispatch({ type: 'updateDrawing', index, drawing })}
      onRemove={index => dispatch({ type: 'removeDrawing', index })}
      onClear={() => dispatch({ type: 'clearDrawings' })} />
    <output aria-label="Stored prices">{state.drawings.map(drawing => drawing.kind === 'level' ? drawing.price : 'trend').join(',')}</output>
  </>;
}

it('keeps unsaved drafts attached to the same drawing when an earlier duplicate-priced row is removed', () => {
  render(<DrawingsHarness />);
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Level 2 price', exact: true }), { target: { value: '250' } });
  fireEvent.click(screen.getByRole('button', { name: 'Remove drawing 1', exact: true }));
  expect(screen.getByLabelText('Stored prices')).toHaveTextContent('200,200');
  expect(screen.getByRole('spinbutton', { name: 'Level 1 price', exact: true })).toHaveValue(250);
  expect(screen.getByRole('spinbutton', { name: 'Level 2 price', exact: true })).toHaveValue(200);
  fireEvent.click(screen.getByRole('button', { name: 'Save level 2', exact: true }));
  expect(screen.getByLabelText('Stored prices')).toHaveTextContent('200,200');
  fireEvent.click(screen.getByRole('button', { name: 'Save level 1', exact: true }));
  expect(screen.getByLabelText('Stored prices')).toHaveTextContent('250,200');
});

it('keeps keyboard focus on Save when a changed level price is committed', () => {
  render(<DrawingsHarness />);
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Level 2 price', exact: true }), { target: { value: '250' } });
  const save = screen.getByRole('button', { name: 'Save level 2', exact: true });
  save.focus();
  fireEvent.click(save);
  expect(screen.getByLabelText('Stored prices')).toHaveTextContent('100,250,200');
  expect(save).toHaveFocus();
});
