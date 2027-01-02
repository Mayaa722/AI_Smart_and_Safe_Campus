/** The campus alerts on every student and professor page. A confirmed danger opens a red window with the alarm until
 * the person presses "I understand"; a red line then stays at the top until Security closes the incident, and a green
 * "All clear" window opens. Every danger is red. */
import { ReactElement, ReactNode, useEffect, useRef, useState } from 'react';
import { apiFetch } from '../../api';
import type { CampusAlert } from '../../types';
import { usePrefs } from '../prefs';
import { play } from './sound';
import './safety.css';

const TITLE: Record<string, { long: string; short: string }> = {
  FIRE: { long: 'Fire on campus', short: 'Fire' },
  SMOKE: { long: 'Smoke on campus', short: 'Smoke' },
  VIOLENCE: { long: 'Security incident', short: 'Security incident' },
};
const OTHER = { long: 'Safety alert', short: 'Safety alert' };

const ORDER: Record<string, { text: string; sign: () => ReactElement }> = {
  EVACUATE: { text: 'Leave now if you are near', sign: ExitSign },
  AVOID_AREA: { text: 'Stay away', sign: HandSign },
  SHELTER_IN_PLACE: { text: 'Stay inside', sign: InsideSign },
};
const order = (alert: CampusAlert) => ORDER[alert.action_type] ?? ORDER.AVOID_AREA;
const title = (alert: CampusAlert) => TITLE[alert.event_type ?? ''] ?? OTHER;

// The window already says what and where: the opening line of the system's own text would only repeat it.
const OPENING = /^(Fire reported at|Smoke reported at|A security incident is being handled at) /;
/** One step for each sentence. */
export function steps(instructions: string): string[] {
  const sentences = instructions.split(/(?<=[.!?؟])\s+|\n+/).map((s) => s.trim()).filter(Boolean);
  return sentences.length > 1 && OPENING.test(sentences[0]) ? sentences.slice(1) : sentences;
}

const read = <T,>(store: Storage, key: string, other: T): T => {
  try {
    return JSON.parse(store.getItem(key) || '') as T;
  } catch {
    return other;
  }
};

/** `alerts`: the active ones, or null while they are not known (then nothing changes on the screen). */
export function SafetyAlerts({ userId, alerts, onAcknowledged }: { userId: string; alerts: CampusAlert[] | null; onAcknowledged: (id: string) => void }) {
  const { t } = usePrefs();
  // several people can use one browser, so each has their own list
  const seenKey = `nx-understood:${userId}`;
  const openKey = `nx-open-alerts:${userId}`;
  const [seen, setSeen] = useState<string[]>(() => read(localStorage, seenKey, []));
  const [shown, setShown] = useState(''); // "See the details" opens a window again
  const [cleared, setCleared] = useState<CampusAlert[]>([]);

  // An alert that was open here and is gone from the list: its incident is closed. Also after a lost connection
  // or a page refresh, because the open ones are kept for this tab.
  useEffect(() => {
    if (!alerts) return;
    const before = read<CampusAlert[]>(sessionStorage, openKey, []);
    const gone = before.filter((b) => !alerts.some((a) => a.alert_id === b.alert_id));
    sessionStorage.setItem(openKey, JSON.stringify(alerts.filter((a) => !a.replaced)));
    if (gone.length) setCleared((list) => [...list, ...gone]);
  }, [alerts, openKey]);

  // understood in another tab: this one stops ringing too
  useEffect(() => {
    const follow = (e: StorageEvent) => e.key === seenKey && setSeen(read(localStorage, seenKey, []));
    window.addEventListener('storage', follow);
    return () => window.removeEventListener('storage', follow);
  }, [seenKey]);

  const active = (alerts ?? []).filter((a) => !a.replaced);
  const fresh = active.find((a) => !a.acknowledged && !seen.includes(a.alert_id));
  const open = fresh ?? active.find((a) => a.alert_id === shown);

  const understand = (alert: CampusAlert) => {
    const next = [...new Set([...read<string[]>(localStorage, seenKey, []), alert.alert_id])].slice(-50);
    localStorage.setItem(seenKey, JSON.stringify(next));
    setSeen(next);
    setShown('');
    if (!alert.acknowledged) {
      apiFetch(`/campus/alerts/${alert.alert_id}/acknowledge`, { method: 'POST' }).then(() => onAcknowledged(alert.alert_id), () => {});
    }
  };

  return (
    <>
      {active.map((a) => (
        <div key={a.alert_id} className="nxs-line" role="status">
          <b>
            {t(title(a).short)}
            {a.location && <>: <bdi>{a.location}</bdi></>}
          </b>
          <span>{t(order(a).text)}</span>
          <button type="button" onClick={() => setShown(a.alert_id)}>{t('See the details')}</button>
        </div>
      ))}
      {open ? (
        <DangerWindow key={open.alert_id} alert={open} ringing={open === fresh} onClose={() => understand(open)} />
      ) : (
        cleared[0] && <ClearWindow key={`clear-${cleared[0].alert_id}`} alert={cleared[0]} onClose={() => setCleared((list) => list.slice(1))} />
      )}
    </>
  );
}

function DangerWindow({ alert, ringing, onClose }: { alert: CampusAlert; ringing: boolean; onClose: () => void }) {
  const { t, date } = usePrefs();
  const { text, sign: Sign } = order(alert);
  const list = steps(alert.instructions);
  useEffect(() => {
    if (ringing) return play('alarm'); // play gives back the function that stops the sound
  }, [ringing]);
  return (
    <SignWindow kind="danger" sign={<Sign />} order={t(text)} title={t(title(alert).long)} place={alert.location} button={t('I understand')} onClose={onClose}>
      {list.length > 1 ? (
        <ol id="nxs-d">{list.map((s, i) => <li key={i}><span dir="auto">{s}</span></li>)}</ol>
      ) : (
        <p id="nxs-d" dir="auto">{list[0]}</p>
      )}
      <p className="from">
        {t('Security confirmed this alert.')} {date(alert.sent_at, { hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short' })}
        <br />
        {t('Help line')}: <bdi>123456 (DEMO NUMBER, NOT REAL)</bdi>
      </p>
    </SignWindow>
  );
}

function ClearWindow({ alert, onClose }: { alert: CampusAlert; onClose: () => void }) {
  const { t } = usePrefs();
  useEffect(() => {
    return play('clear');
  }, []);
  return (
    <SignWindow kind="clear" sign={<CheckSign />} order={t('You are safe to return')} title={t('All clear')} place={alert.location} button={t('OK')} onClose={onClose}>
      <p id="nxs-d">{t('The incident is over. You can return to normal activity.')}</p>
      <p className="from">{t('Security closed this incident.')}</p>
    </SignWindow>
  );
}

/** On top of everything, also of an open dialog. Only its button closes it. */
function SignWindow({ kind, sign, order: orderText, title: heading, place, button, onClose, children }: {
  kind: 'danger' | 'clear';
  sign: ReactNode;
  order: string;
  title: string;
  place?: string;
  button: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const box = useRef<HTMLDialogElement>(null);
  const ok = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const dialog = box.current!;
    const before = document.activeElement as HTMLElement | null;
    const open = () => {
      if (!dialog.open) dialog.showModal();
      ok.current?.focus({ preventScroll: true });
    };
    open();
    // a browser can close a dialog after Escape is pressed twice
    dialog.addEventListener('close', open);
    return () => {
      dialog.removeEventListener('close', open);
      dialog.close();
      before?.focus?.({ preventScroll: true });
    };
  }, []);
  return (
    <dialog ref={box} className={`nxs-window ${kind}`} role="alertdialog" aria-labelledby="nxs-t" aria-describedby="nxs-d"
      onCancel={(e) => e.preventDefault()} onKeyDown={(e) => e.key === 'Escape' && e.preventDefault()}>
      <div className="sign">
        {sign}
        <p>{orderText}</p>
      </div>
      <div className="body">
        <h2 id="nxs-t">{heading}</h2>
        {place && <p className="place"><bdi>{place}</bdi></p>}
        {children}
        <button ref={ok} type="button" className="ok" onClick={onClose}>{button}</button>
      </div>
    </dialog>
  );
}

// ---------- the signs ----------

const LINE = { fill: 'none', stroke: 'currentColor', strokeLinecap: 'round', strokeLinejoin: 'round' } as const;

/** a person running out through a door */
function ExitSign() {
  return (
    <svg viewBox="0 0 200 200" aria-hidden="true">
      <path d="M118 16h66v168h-66" {...LINE} strokeLinecap="butt" strokeWidth="12" />
      <g {...LINE} strokeWidth="17">
        <path d="M92 74 74 116" />
        <path d="m74 116 30 20-8 40" />
        <path d="m74 116-16 30H24" />
        <path d="m90 78 24 18 22-10" />
        <path d="M88 76 58 78 42 102" />
      </g>
      <circle cx="108" cy="46" r="16" fill="currentColor" />
    </svg>
  );
}

/** a raised hand */
function HandSign() {
  return (
    <svg viewBox="0 0 200 200" aria-hidden="true">
      <path d="M62 12h76l50 50v76l-50 50H62l-50-50V62Z" {...LINE} strokeWidth="11" />
      <g {...LINE} strokeWidth="16">
        <path d="M76 104V64" />
        <path d="M97 98V50" />
        <path d="M118 98V56" />
        <path d="M138 106V74" />
      </g>
      <path d="M68 98h78v22c0 24-15 38-37 38-17 0-27-8-36-22l-23-32c-5-8 5-16 12-10l15 14Z" fill="currentColor" />
    </svg>
  );
}

/** a person inside a building */
function InsideSign() {
  return (
    <svg viewBox="0 0 200 200" aria-hidden="true">
      <path d="M16 92 100 20l84 72M34 80v104h132V80" {...LINE} strokeWidth="12" />
      <circle cx="100" cy="94" r="16" fill="currentColor" />
      <path d="M72 164v-16a28 28 0 0 1 56 0v16Z" fill="currentColor" />
    </svg>
  );
}

function CheckSign() {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" r="28" fill="currentColor" />
      <path d="m19 33 9 9 17-19" fill="none" stroke="var(--fill)" strokeWidth="6.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
