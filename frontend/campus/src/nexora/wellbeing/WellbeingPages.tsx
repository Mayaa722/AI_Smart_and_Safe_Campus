/** Well-being inside Nexora (update spec part A): Talk to Joud, My mood, Privacy and settings, and breathing. The
 * frame (bell, emergency box, dark mode, Arabic) is the shared Shell. */
import { useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import { Mood } from './Mood';
import { Privacy } from './Privacy';
import { Breathe, Hello, Talk } from './Talk';
import { type Consent, type JoudState, WB, useColour } from './wbData';
import './wb.css';

/** The pages in the menu, under Well-being. */
export const WB_PAGES = ['talk', 'mood', 'privacy'] as const;
export type WbPage = (typeof WB_PAGES)[number] | 'breathe';
export const wbPage = (id: string): WbPage => ((['talk', 'mood', 'privacy', 'breathe'] as string[]).includes(id) ? (id as WbPage) : 'talk');

export function WellbeingPage({ page }: { page: WbPage }) {
  const [consent, setConsent] = useState<Consent | null>(null);
  const [state, setState] = useState<JoudState | null>(null);
  const colour = useColour();

  useEffect(() => {
    apiFetch<Consent>(`${WB}/consent`).then(setConsent, () => setConsent(null)); // never a wrong On or Off
    apiFetch<JoudState>(`${WB}/state`).then(setState, () => setState({ hello: true, streak: true, reminder: true, popups: true }));
  }, [page]);
  // the colour of the space, on the frame
  useEffect(() => {
    const root = document.querySelector<HTMLElement>('.nx');
    if (root) root.dataset.colour = colour;
    return () => {
      if (root) delete root.dataset.colour;
    };
  }, [colour]);

  if (page === 'talk' && state && !state.hello)
    return (
      <div className="nx-wb">
        <Hello onStart={() => apiFetch<JoudState>(`${WB}/state/hello`, { method: 'POST' }).then(setState, () => setState({ ...state, hello: true }))} />
      </div>
    );
  return (
    <div className="nx-wb">
      {page === 'mood' ? (
        <Mood consent={consent} />
      ) : page === 'privacy' ? (
        <Privacy consent={consent} onConsent={setConsent} />
      ) : page === 'breathe' ? (
        <Breathe consent={consent} />
      ) : state ? (
        <Talk consent={consent} state={state} onConsent={setConsent} onState={setState} />
      ) : null}
    </div>
  );
}
