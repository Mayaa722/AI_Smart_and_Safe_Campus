/** The small Free / Paid switch on the pages that use AI (Maya, 2 January 2027). It is only for that page and starts
 * with the choice from AI settings. Professors always see it; students only when a professor lets them. The server
 * checks that too. Paid asks once in each visit. Nothing is ever changed without the user pressing something. */
import { useRef, useState } from 'react';
import { useLoad } from './data';
import { usePrefs } from './prefs';
import { ErrorLine } from './ui';

export type Writer = 'gemini' | 'luna';

interface Choice {
  writer: Writer;
  can_choose: boolean;
  students_may_choose: boolean;
  paid_today: { used: number; limit: number };
}

export interface PageWriter {
  writer: Writer;
  can: boolean;
  /** The writer of the last request this page sent, to say "the paid AI failed" only when it was paid. */
  used: Writer | null;
  pick: (w: Writer) => void;
  /** What goes in the request body: the page's writer only when the switch is shown. */
  body: () => { writer?: Writer };
  useFree: () => void;
}

/** Paid asks only when it is pressed and was not already accepted in this visit. */
export function asksFirst(from: Writer, to: Writer, alreadyAsked: boolean) {
  return to === 'luna' && from !== 'luna' && !alreadyAsked;
}

export function usePageWriter(base: '/education/student' | '/education/professor'): PageWriter {
  const { t } = usePrefs();
  const choice = useLoad<Choice>(`${base}/ai-choice`);
  const [picked, setPicked] = useState<Writer | null>(null);
  const [used, setUsed] = useState<Writer | null>(null);
  const asked = useRef(false);
  const can = Boolean(choice.data?.can_choose);
  const writer: Writer = (can && picked) || choice.data?.writer || 'gemini';
  return {
    writer,
    can,
    used,
    pick: (w) => {
      if (asksFirst(writer, w, asked.current)) {
        if (!window.confirm(t('This uses paid calls. Continue?'))) return;
        asked.current = true;
      }
      setPicked(w);
    },
    body: () => {
      setUsed(writer);
      return can ? { writer } : {};
    },
    useFree: () => {
      setPicked('gemini');
      setUsed(null);
    },
  };
}

export function WriterSwitch({ w }: { w: PageWriter }) {
  const { t } = usePrefs();
  if (!w.can) return null;
  return (
    <div className="nx-seg nx-writer" role="group" aria-label={t('Free or Paid')}>
      {(['gemini', 'luna'] as Writer[]).map((x) => (
        <button key={x} type="button" aria-pressed={w.writer === x} className={w.writer === x ? 'on' : ''} onClick={() => w.pick(x)}>
          {t(x === 'luna' ? 'Paid' : 'Free')}
        </button>
      ))}
    </div>
  );
}

/** Small "Gemini" or "Luna", while it works and on the result. */
export function WriterTag({ writer }: { writer?: string | null }) {
  const { t } = usePrefs();
  if (writer !== 'gemini' && writer !== 'luna') return null;
  return (
    <span className="nx-writer-tag" title={t('Written by')}>
      {writer === 'luna' ? 'Luna' : 'Gemini'}
    </span>
  );
}

/** An error; when the request was paid it says so clearly, with "Use free" (only for someone who may choose). */
export function PageError({ w, error }: { w: PageWriter; error: string }) {
  const { t } = usePrefs();
  if (!error) return null;
  if (w.used !== 'luna') return <ErrorLine text={error} />;
  return (
    <div className="nx-aiset-fail nx-writer-fail" role="alert">
      <strong>{t('The paid AI failed.')}</strong>
      <span>{t(error)}</span>
      {w.can && (
        <button type="button" className="nx-btn main" onClick={w.useFree}>
          {t('Use free')}
        </button>
      )}
    </div>
  );
}
