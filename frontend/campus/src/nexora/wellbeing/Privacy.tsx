/** Privacy and settings (update spec A2): the five switches, the new ones below (all off at first), the colour of the
 * space, and "Delete my data". Switches that do nothing yet stay marked "Coming soon · GRAD II". */
import { useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import { usePrefs } from '../prefs';
import { Dialog, HelpLine, useNamed } from './Talk';
import { COLOURS, type Consent, WB, forgetColour, setColour, useColour } from './wbData';

type Key = keyof Consent;

export function Privacy({ consent, onConsent }: { consent: Consent | null; onConsent: (c: Consent) => void }) {
  const { t } = usePrefs();
  const named = useNamed();
  const colour = useColour();
  const [busy, setBusy] = useState<Key | ''>('');
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [deleted, setDeleted] = useState(false);

  const change = async (key: Key, on: boolean) => {
    setBusy(key);
    setError('');
    try {
      onConsent(await apiFetch<Consent>(`${WB}/consent`, { method: 'PUT', body: JSON.stringify({ [key]: on }) }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy('');
    }
  };

  const common = consent ? { consent, busy: busy !== '', onChange: (k: Key, on: boolean) => void change(k, on) } : null!;
  return (
    <>
      <div>
        <h1 className="pt">{t('Privacy and settings')}</h1>
        <p className="q">{t('You can change your mind at any time.')}</p>
        <p className="q">{t('Dalil can’t see anything you tell Joud.')}</p>
      </div>
      {error && <p className="err" role="alert" style={{ marginTop: 12 }}>{error}</p>}
      {consent === null ? (
        <p className="q" style={{ marginTop: 20 }}>{t('Your privacy settings could not be checked. Please try again later.')}</p>
      ) : (
        <>
          <section className="card" style={{ marginTop: 20 }}>
            <h2>{t('What you allow')}</h2>
            <p className="q" style={{ marginBottom: 8 }}>{t('Each of these starts off.')}</p>
            <Switch {...common} k="chat" title={t('Save my chats')} text={t('They are encrypted. When this is off, a chat disappears after 30 minutes without activity.')} />
            <Switch {...common} k="trends" title={t('Show my mood over time')} text={t('Only you can see it.')} />
            <Switch {...common} k="grades" title={named('Let {name} notice my grades and due dates')}
              text={named('So {name} can say something kind after a low grade, or help before a busy week. Nobody else gets anything from this.')} />
            <Switch {...common} k="therapist" title={t('Send safety alerts to the campus therapist')}
              text={t('When this is off, no alert is created. The therapist never gets the text of your chat.')} />
          </section>
          <section className="card" style={{ marginTop: 16 }}>
            <h2>{t('Planned for later')}</h2>
            <p className="q" style={{ marginBottom: 8 }}>{t('Your choice is kept, but nothing is analysed or shared yet.')}</p>
            <Switch {...common} k="analysis" title={t('Look for patterns in my check-ins')} text={named('{name} could notice a hard week.')} later />
            <Switch {...common} k="academic" title={t('Share well-being context with academic staff')} text={t('Who sees it, and what exactly, is still to be agreed.')} later />
          </section>
          <section className="card" style={{ marginTop: 16 }}>
            <Switch {...common} k="streak" title={t('Show my streak')} text={t('Needs “Show my mood over time”. Hiding it deletes nothing.')}
              off={consent.trends ? undefined : t('Turn on “Show my mood over time” first.')} />
            <Switch {...common} k="reminder" title={named('Evening reminder from {name}')} text={t('At most one message a day, in the Nexora bell.')} />
            <Switch {...common} k="popups" title={named('{name}’s pop-ups around Nexora')} text={named('At most two a day. When this is off, {name} stays in Well-being.')} />
          </section>
          <KeptWriting refresh={deleted} />
          <section className="card" style={{ marginTop: 16 }}>
            <h2 style={{ marginBottom: 12 }} id="nx-colour">{t('Colour of this space')}</h2>
            <div className="co" role="group" aria-labelledby="nx-colour">
              {COLOURS.map((c) => (
                <button key={c.id} type="button" aria-pressed={colour === c.id} style={{ ['--k' as string]: c.dot }} onClick={() => setColour(c.id)}>
                  {t(c.name)}
                </button>
              ))}
            </div>
          </section>
          <p style={{ marginTop: 20 }}>
            <button type="button" className="nx-btn" style={{ color: 'var(--bad)' }} onClick={() => setDeleting(true)}>
              {t('Delete my data')}
            </button>
          </p>
          {deleted && <p role="status" className="q" style={{ marginTop: 8 }}>{t('Your Well-being data was deleted.')}</p>}
        </>
      )}
      <HelpLine consent={consent} />
      {deleting && <DeleteData onClose={() => setDeleting(false)} onDone={() => { forgetColour(); setDeleted(true); }} />}
    </>
  );
}

interface Kept {
  entry_id: string;
  kind: 'worry' | 'list' | 'hello';
  text: string;
  created_at: string;
}
const KIND: Record<Kept['kind'], string> = { worry: 'Put the worry in a box', list: 'Write tomorrow’s list', hello: 'Write a hello to a friend' };

/** What the student kept from "Put the worry in a box", tomorrow's list and a hello (GET /journal). Only the student
 * can open it; it is stored encrypted, and "Delete my data" deletes all of it. */
function KeptWriting({ refresh }: { refresh: boolean }) {
  const { t, date } = usePrefs();
  const [list, setList] = useState<Kept[] | null>(null);
  const [open, setOpen] = useState('');
  const [error, setError] = useState('');
  useEffect(() => {
    apiFetch<Kept[]>(`${WB}/journal`).then(setList, () => setList(null));
  }, [refresh]);
  const remove = async (id: string) => {
    setError('');
    try {
      await apiFetch(`${WB}/journal/${id}`, { method: 'DELETE' });
      setList((l) => (l ?? []).filter((k) => k.entry_id !== id));
    } catch (e) {
      setError((e as Error).message);
    }
  };
  if (list === null) return null;
  return (
    <section className="card kw" style={{ marginTop: 16 }} aria-labelledby="nx-kept">
      <h2 id="nx-kept">{t('What you kept')}</h2>
      <p className="q" style={{ marginBottom: 8 }}>{t('Only you can open it. It is stored locked.')}</p>
      {list.length === 0 ? (
        <p className="q">{t('Nothing kept yet. When you write in the worry box, a list or a hello, you can choose to keep it.')}</p>
      ) : (
        <ul>
          {list.map((k) => (
            <li key={k.entry_id}>
              <div className="kw-h">
                <span>
                  <b>{t(KIND[k.kind] ?? k.kind)}</b> · {date(k.created_at)}
                </span>
                <span className="row">
                  <button type="button" className="nx-btn" aria-expanded={open === k.entry_id} onClick={() => setOpen(open === k.entry_id ? '' : k.entry_id)}>
                    {open === k.entry_id ? t('Close') : t('Open')}
                  </button>
                  <button type="button" className="nx-btn" style={{ color: 'var(--bad)' }} onClick={() => void remove(k.entry_id)}>{t('Delete')}</button>
                </span>
              </div>
              {open === k.entry_id && <p className="kw-t" dir="auto">{k.text}</p>}
            </li>
          ))}
        </ul>
      )}
      {error && <p className="err" role="alert">{error}</p>}
    </section>
  );
}

interface SwitchProps {
  k: Key;
  title: string;
  text: string;
  later?: boolean;
  off?: string;
  consent: Consent;
  busy: boolean;
  onChange: (k: Key, on: boolean) => void;
}

/** One switch. Outside the page, so the keyboard focus stays on it after a change. */
function Switch({ k, title, text, later, off, consent, busy, onChange }: SwitchProps) {
  const { t } = usePrefs();
  return (
    <div className="sw">
      <div>
        <b id={`nx-sw-${k}`}>{title}</b>
        <p>{text}</p>
        {later && <span className="g2">{t('Coming soon · GRAD II')}</span>}
        {off && <p style={{ fontSize: 14 }}>{off}</p>}
      </div>
      <label className="tg">
        <input type="checkbox" role="switch" aria-labelledby={`nx-sw-${k}`} checked={consent[k]}
          disabled={busy || (!!off && !consent[k])} onChange={(e) => onChange(k, e.target.checked)} />
        <i />
      </label>
    </div>
  );
}

function DeleteData({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { t } = usePrefs();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const confirm = async () => {
    setBusy(true);
    setError('');
    try {
      await apiFetch(`${WB}/data`, { method: 'DELETE' });
      onDone();
      onClose();
    } catch (e) {
      setError(`${t('Not everything was deleted. Please try again.')} (${(e as Error).message})`);
      setBusy(false);
    }
  };
  return (
    <Dialog title={t('Delete my data?')} onClose={() => !busy && onClose()}>
      <p>{t('This deletes your chats, check-ins and the colour of this space, a schedule you added to a chat, what you kept in the worry box or a list, your “Did this help?” answers and which pop-ups you saw. It can’t be undone. Your switches stay as they are, and so do your courses and grades.')}</p>
      {error && <p className="err" role="alert" style={{ marginTop: 8 }}>{error}</p>}
      <div className="row">
        <button type="button" className="nx-btn red" disabled={busy} onClick={confirm}>{busy ? t('Deleting…') : t('Delete')}</button>
        <button type="button" className="nx-btn" disabled={busy} onClick={onClose}>{t('Cancel')}</button>
      </div>
    </Dialog>
  );
}
