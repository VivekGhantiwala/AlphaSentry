import { useEffect, useRef } from 'react';
import type { Theme } from '../domain/market';

export function useWorkspaceUI(discoveryOpen: boolean, setDiscoveryOpen: (open: boolean) => void,
  validationId: string | undefined, theme: Theme) {
  const researchPanelRef = useRef<HTMLElement>(null);
  const previousValidationId = useRef(validationId);
  useEffect(() => {
    if (discoveryOpen) document.getElementById('instrument-query')?.focus();
  }, [discoveryOpen]);

  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      const editing = target.matches('input, textarea, select') || target.isContentEditable;
      if ((event.key === '/' && !editing) || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k')) {
        event.preventDefault();
        setDiscoveryOpen(true);
        document.getElementById('instrument-query')?.focus();
      }
      if (event.key === 'Escape' && !validationId) {
        setDiscoveryOpen(false);
        if (window.matchMedia('(max-width: 780px)').matches) document.getElementById('find-instruments')?.focus();
      }
    };
    document.addEventListener('keydown', shortcut);
    return () => document.removeEventListener('keydown', shortcut);
  }, [validationId]);

  useEffect(() => {
    if (validationId || previousValidationId.current) {
      researchPanelRef.current?.querySelector<HTMLButtonElement>(
        validationId ? '.validation-heading button' : '.validation-link',
      )?.focus();
    }
    previousValidationId.current = validationId;
  }, [validationId]);

  useEffect(() => {
    const pointer = () => { document.documentElement.dataset.inputMode = 'pointer'; };
    const keyboard = () => { document.documentElement.dataset.inputMode = 'keyboard'; };
    document.addEventListener('pointerdown', pointer, true);
    document.addEventListener('keydown', keyboard, true);
    return () => {
      document.removeEventListener('pointerdown', pointer, true);
      document.removeEventListener('keydown', keyboard, true);
    };
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  return researchPanelRef;
}
