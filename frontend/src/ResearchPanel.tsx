import type { ComponentProps, RefObject } from 'react';
import { SessionReadout } from './features/market/SessionReadout';
import { ResearchDrawer } from './features/research/ResearchDrawer';
import { ValidationView } from './features/research/ValidationView';

export function ResearchPanel({panelRef, readout, drawer, validation}: {
  panelRef: RefObject<HTMLElement | null>;
  readout: ComponentProps<typeof SessionReadout>;
  drawer: ComponentProps<typeof ResearchDrawer>;
  validation?: ComponentProps<typeof ValidationView>;
}) {
  return <aside className="research-panel" id="research-panel" ref={panelRef}
    onKeyDown={event => { if (event.key === 'Escape') validation?.onClose(); }}>
    <SessionReadout {...readout}/>
    {validation ? <ValidationView {...validation}/> : <ResearchDrawer {...drawer}/>}
  </aside>;
}
