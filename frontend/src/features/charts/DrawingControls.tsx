import { useId, useState, type FormEvent } from 'react';
import type { Drawing, StoredDrawing } from '../../domain/market';

interface DrawingControlsProps {
  drawings: StoredDrawing[];
  lastClose?: number;
  disabled: boolean;
  onAdd: (drawing: Drawing) => void;
  onUpdate: (index: number, drawing: Drawing) => void;
  onRemove: (index: number) => void;
  onClear: () => void;
}

function positivePrice(value: string): number | undefined {
  const price = Number(value);
  return value.trim() !== '' && Number.isFinite(price) && price > 0 ? price : undefined;
}

function LevelEditor({ price, index, onSave, disabled }: { price: number; index: number; onSave: (price: number) => void; disabled: boolean }) {
  const [draft, setDraft] = useState(String(price));
  const [error, setError] = useState(false);
  const id = useId();
  return <form className="chart-level-editor" noValidate onSubmit={event => {
    event.preventDefault();
    const value = positivePrice(draft);
    setError(value === undefined);
    if (value !== undefined) onSave(value);
  }}>
    <label htmlFor={id}>Level {index + 1} price</label>
    <input id={id} type="number" min="0" step="any" value={draft} disabled={disabled}
      aria-invalid={error} aria-describedby={error ? `${id}-error` : undefined}
      onChange={event => { setDraft(event.target.value); setError(false); }} />
    <button className="text-button" type="submit" disabled={disabled}>Save level {index + 1}</button>
    {error && <span id={`${id}-error`} role="alert">Enter a finite positive price.</span>}
  </form>;
}

export function DrawingControls({ drawings, lastClose, disabled, onAdd, onUpdate, onRemove, onClear }: DrawingControlsProps) {
  const [draft, setDraft] = useState<string>();
  const [error, setError] = useState(false);
  const id = useId();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const price = draft === undefined ? lastClose : positivePrice(draft);
    const valid = price !== undefined && Number.isFinite(price) && price > 0;
    setError(!valid);
    if (valid) onAdd({ kind: 'level', price });
  };
  return <div className="chart-drawings" aria-label="Chart drawings">
    <form className="chart-level-add" noValidate onSubmit={submit}>
      <label htmlFor={id}>Level price</label>
      <input id={id} type="number" min="0" step="any" value={draft ?? lastClose?.toFixed(2) ?? ''}
        disabled={disabled} aria-invalid={error} aria-describedby={error ? `${id}-error` : `${id}-hint`}
        onChange={event => { setDraft(event.target.value); setError(false); }} />
      <button className="secondary-button" type="submit" disabled={disabled}>Add level</button>
      <small id={`${id}-hint`}>Defaults to the latest close.</small>
      {error && <span id={`${id}-error`} role="alert">Enter a finite positive price.</span>}
    </form>
    {drawings.length > 0 && <details className="chart-drawing-list" open>
      <summary>Drawings ({drawings.length})</summary>
      <ul>{drawings.map((drawing, index) => <li key={drawing.id}>
        {drawing.kind === 'level' ? <LevelEditor price={drawing.price} index={index} disabled={disabled}
          onSave={price => onUpdate(index, { kind: 'level', price })} /> : <span>Trend line {index + 1}</span>}
        <button className="text-button" type="button" disabled={disabled} onClick={() => onRemove(index)}>Remove drawing {index + 1}</button>
      </li>)}</ul>
      <button className="text-button" type="button" disabled={disabled} onClick={onClear}>Clear drawings</button>
    </details>}
  </div>;
}
