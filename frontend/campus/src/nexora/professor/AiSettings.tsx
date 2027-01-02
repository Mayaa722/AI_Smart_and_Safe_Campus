/** AI settings (Maya, 2 January 2027): a professor chooses who writes, free Gemini or paid OpenAI Luna. The server
 * checks it is a professor, and it never sends a key: only "ready", "not_set" or "refused" for each one. */
import { useState } from 'react';
import { apiFetch } from '../../api';
import { useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { ErrorLine, Failed, Loading, PageTitle } from '../ui';

export type Writer = 'gemini' | 'luna';
export type KeyState = 'ready' | 'not_set' | 'refused';

export interface AiSettingsView {
  writer: Writer;
  default: Writer;
  keys: Record<'gemini' | 'groq' | 'openai' | 'openrouter', KeyState>;
  paid_today: { used: number; limit: number };
  paid_failure: { at: string; message: string } | null;
  students_may_choose: boolean;
}

export const WRITER_LABEL: Record<Writer, string> = { gemini: 'Free: Gemini', luna: 'Paid: OpenAI Luna' };
export const KEY_LABEL: Record<KeyState, string> = { ready: 'Ready', not_set: 'Not set', refused: 'Refused' };
const KEY_NAMES = [['gemini', 'Gemini'], ['groq', 'Groq'], ['openai', 'OpenAI'], ['openrouter', 'OpenRouter']] as const;

/** Pressing Paid asks first; pressing the one in use does nothing. */
export function needsAsking(from: Writer, to: Writer) {
  return to === 'luna' && from !== 'luna';
}

export function AiSettings() {
  const { t, tf } = usePrefs();
  const load = useLoad<AiSettingsView>('/education/professor/ai-settings');
  const { busy, error, run } = useAction();
  const [fresh, setFresh] = useState<AiSettingsView | null>(null);
  const view = fresh ?? load.data;

  if (load.loading && !view) return <Loading />;
  if (!view) return <Failed text={load.error} onRetry={load.reload} />;

  const letStudents = (on: boolean) =>
    void run('students', async () => {
      setFresh(await apiFetch<AiSettingsView>('/education/professor/ai-settings', { method: 'PUT', body: JSON.stringify({ students_may_choose: on }) }));
    });

  const choose = (to: Writer) => {
    if (to === view.writer) return;
    if (needsAsking(view.writer, to) && !window.confirm(t('This uses paid calls. Continue?'))) return;
    void run(to, async () => {
      setFresh(await apiFetch<AiSettingsView>('/education/professor/ai-settings', { method: 'PUT', body: JSON.stringify({ writer: to }) }));
    });
  };

  return (
    <div className="nx-main narrow">
      <PageTitle title={t('AI settings')} under={t('Who writes the summaries, explanations, tutor answers and quizzes.')} />

      {view.writer === 'luna' && view.paid_failure && (
        <div className="nx-aiset-fail" role="alert">
          <strong>{t('The paid AI failed.')}</strong>
          <span>{t(view.paid_failure.message)}</span>
          <span>{t('It stays on paid until you choose.')}</span>
          <button type="button" className="nx-btn main" disabled={busy !== ''} onClick={() => choose('gemini')}>{t('Use free')}</button>
        </div>
      )}

      <section className="nx-card nx-stack" aria-label={t('Writer')}>
        <div className="nx-aiset-choice" role="group" aria-label={t('Writer')}>
          {(['gemini', 'luna'] as Writer[]).map((w) => (
            <button key={w} type="button" className={`nx-aiset-btn${view.writer === w ? ' on' : ''}`} aria-pressed={view.writer === w}
              disabled={busy !== ''} onClick={() => choose(w)}>
              <span className="name">{t(WRITER_LABEL[w])}</span>
              {view.writer === w && <span className="nx-aiset-tag">{t('In use')}</span>}
            </button>
          ))}
        </div>
        <ErrorLine text={error} />
        <p className="nx-muted" style={{ margin: 0 }}>
          {t('The change is at once. Work that already started finishes with its old writer.')}{' '}
          {tf('startsAgainWith', { writer: t(WRITER_LABEL[view.default]) })}
        </p>
        <label className="nx-aiset-let">
          <input type="checkbox" checked={view.students_may_choose} disabled={busy !== ''} onChange={(e) => letStudents(e.target.checked)} />
          <span>
            <strong>{t('Let students choose Free or Paid')}</strong>
            <small className="nx-muted">{t('Off when the backend starts again. Paid calls of everyone count in the same daily limit.')}</small>
          </span>
        </label>
      </section>

      <section className="nx-card nx-stack" aria-label={t('Keys')}>
        <h2 style={{ margin: 0 }}>{t('Keys')}</h2>
        <ul className="nx-aiset-keys">
          {KEY_NAMES.map(([id, name]) => (
            <li key={id}>
              <span>{name}</span>
              <span className={`nx-aiset-state ${view.keys[id]}`}>{t(KEY_LABEL[view.keys[id]])}</span>
            </li>
          ))}
        </ul>
        <p style={{ margin: 0 }}>
          <strong>{t('Paid calls today')}:</strong> {tf('nOfM', { n: view.paid_today.used, m: view.paid_today.limit })}
        </p>
      </section>
    </div>
  );
}
