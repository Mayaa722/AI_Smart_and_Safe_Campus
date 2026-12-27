import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import { apiFetch, connectSafetySocket, post } from '../api';
import { Suggestions } from '../components/ActionPanel';
import { Icon, LevelMark } from '../components/Icon';
import { ComingSoon, ErrorNote, OfflineBar, Taskbar } from '../components/Shell';
import { useToast } from '../components/Toast';
import { NAME } from '../lib/rules';
import { ago, duration, since, useNow } from '../lib/time';
import type { MedicalRequestItem, MedicalStatus, User } from '../types';

const ORDER: MedicalStatus[] = ['PENDING', 'ACKNOWLEDGED', 'DISPATCHED', 'HANDLED'];
const LABEL: Record<MedicalStatus, string> = { PENDING: 'New', ACKNOWLEDGED: 'Seen', DISPATCHED: 'Team on the way', HANDLED: 'Handled' };

interface Props {
  user: User;
  onSignOut: () => void;
  onExpired: () => void;
}

export function ClinicPortal({ user, onSignOut, onExpired }: Props) {
  const [requests, setRequests] = useState<MedicalRequestItem[]>([]);
  const [ready, setReady] = useState(false);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState('');
  const [toastArea, toast] = useToast();
  const now = useNow();

  const load = useCallback(async () => {
    try {
      setRequests(await apiFetch<MedicalRequestItem[]>('/safety/medical-requests'));
      setReady(true);
      setError('');
    } catch (err) {
      setError((err as Error).message);
    }
  }, []);

  const expired = useRef(onExpired);
  expired.current = onExpired;
  useEffect(() => {
    load();
    return connectSafetySocket((msg) => {
      if (msg.type === 'SESSION_EXPIRED') return expired.current();
      if (msg.type === 'MEDICAL_REQUEST_NEW') {
        toast(`New request: ${NAME[msg.data.incident_type as MedicalRequestItem['incident_type']]}, ${msg.data.location}`);
      }
      load();
    }, setConnected);
  }, [load, toast]);
  useEffect(() => {
    if (connected) return;
    const id = window.setInterval(load, 5000);
    return () => window.clearInterval(id);
  }, [connected, load]);

  // New first, then the ones further on. In each group the newest is on top.
  const sorted = [...requests].sort(
    (a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || Date.parse(b.created_at) - Date.parse(a.created_at),
  );
  const open = sorted.filter((r) => r.status !== 'HANDLED');
  const handled = sorted.filter((r) => r.status === 'HANDLED');
  const fresh = open.filter((r) => r.status === 'PENDING');
  const current = requests.find((r) => r.request_id === selected);
  const other = fresh.find((r) => r.request_id !== selected);

  // Something is always open, but a new request never replaces the one the Clinic is working on.
  const first = sorted[0]?.request_id ?? '';
  useEffect(() => {
    if (!current && first) setSelected(first);
  }, [current, first]);

  const list = (items: MedicalRequestItem[]) => (
    <ul className="request-list">
      {items.map((r) => (
        <li key={r.request_id} className={`${r.request_id === selected ? 'current' : ''}${r.status === 'PENDING' ? ' new' : ''}`}>
          <button
            type="button"
            className="cover"
            onClick={() => setSelected(r.request_id)}
            aria-current={r.request_id === selected ? 'true' : undefined}
            aria-label={`Open ${NAME[r.incident_type]}, ${r.location}, ${LABEL[r.status]}`}
          />
          <div>
            <b>{r.location}</b>
            <p>{NAME[r.incident_type]}</p>
            <p className="muted">Asked {ago(r.created_at, now)}</p>
          </div>
          <span>{LABEL[r.status]}</span>
        </li>
      ))}
    </ul>
  );

  return (
    <div className="app">
      <Taskbar
        area="Clinic"
        userName={user.name}
        connected={connected}
        links={[{ path: '', label: 'Medical requests', current: true }]}
        onRefresh={load}
        onSignOut={onSignOut}
      />
      <OfflineBar connected={connected} what="requests" />
      {other && (
        <div role="alert">
          <button type="button" className="notice urgent" onClick={() => setSelected(other.request_id)}>
            <LevelMark level="critical" size={26} />
            <b>New request</b>
            <span>
              {NAME[other.incident_type]}, {other.location}
            </span>
            <em>Open it</em>
          </button>
        </div>
      )}
      <main>
        <h1>
          {!ready
            ? 'Loading requests'
            : fresh.length
              ? `${fresh.length} new ${fresh.length === 1 ? 'request' : 'requests'}`
              : open.length
                ? 'No new requests'
                : 'Nobody needs help right now'}
        </h1>
        <ErrorNote>{error}</ErrorNote>
        <div className="clinic-grid">
          <aside>
            <section>
              <h2>Open requests</h2>
              {open.length ? list(open) : <p className="muted">New ones appear here by themselves.</p>}
            </section>
            {handled.length > 0 && (
              <section>
                <h2>Handled</h2>
                {list(handled)}
              </section>
            )}
          </aside>
          {current ? (
            <Request
              key={current.request_id}
              request={current}
              now={now}
              onChanged={async (message) => {
                toast(message);
                await load();
              }}
              onProblem={load}
            />
          ) : (
            ready && <p className="request nothing">When Security asks for medical help, the request opens here.</p>
          )}
        </div>
        <div className="below">
          <ComingSoon title="Medical teams">Who is on duty, and a map of the teams, are planned for GRAD II.</ComingSoon>
        </div>
      </main>
      {toastArea}
    </div>
  );
}

interface RequestProps {
  request: MedicalRequestItem;
  now: number;
  onChanged: (message: string) => Promise<void>;
  onProblem: () => void;
}

/** One request, with exactly one next step. */
function Request({ request: r, now, onChanged, onProblem }: RequestProps) {
  const [outcome, setOutcome] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const at = ORDER.indexOf(r.status);
  const finished = r.status === 'HANDLED';

  const move = async (status: MedicalStatus, message: string) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await post(`/safety/medical-requests/${r.request_id}/status`, {
        status,
        clinical_outcome: status === 'HANDLED' ? outcome.trim() : null,
      });
      await onChanged(message);
    } catch (err) {
      setError((err as Error).message);
      onProblem();
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className={`request${r.status === 'PENDING' ? ' new' : ''}`} aria-label="Request">
      <header>
        <p>{NAME[r.incident_type]}</p>
        <h2>{r.location}</h2>
        {finished ? (
          <p className="asked">Asked {ago(r.created_at, now)}</p>
        ) : (
          <p className="asked">
            <time>{duration(since(r.created_at, now))}</time> since Security asked
          </p>
        )}
      </header>
      <ol className="request-steps">
        {['Security asked', 'You saw it', 'Team on the way', 'Handled'].map((label, k) => {
          const done = k < at || finished;
          return (
            <li key={label} className={done ? 'done' : k === at ? 'now' : ''} aria-current={k === at ? 'step' : undefined}>
              <i>{done && <Icon name="check" size={18} />}</i>
              <b>{label}</b>
            </li>
          );
        })}
      </ol>
      <div className="request-action">
        <ErrorNote>{error}</ErrorNote>
        {r.status === 'PENDING' && (
          <>
            <h3>Security needs medical help</h3>
            <p>Tell them you have seen it.</p>
            <button type="button" className="button primary big" disabled={busy} onClick={() => move('ACKNOWLEDGED', 'Security can see that you saw it.')}>
              <Icon name="check" />
              I have seen it
            </button>
          </>
        )}
        {r.status === 'ACKNOWLEDGED' && (
          <>
            <h3>Is the team leaving now?</h3>
            <p>Security sees that help is on the way.</p>
            <button type="button" className="button primary big" disabled={busy} onClick={() => move('DISPATCHED', 'Security can see that the team is on the way.')}>
              <Icon name="medical" />
              The team is on the way
            </button>
          </>
        )}
        {r.status === 'DISPATCHED' && (
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              if (outcome.trim()) move('HANDLED', 'Handled. Security has been told.');
            }}
          >
            <h3>What happened?</h3>
            <p>Write it when the team is finished. Security can then finish the incident.</p>
            <label className="field">
              <span>Clinical outcome</span>
              <textarea
                rows={3}
                maxLength={4000}
                value={outcome}
                onChange={(e) => setOutcome(e.target.value)}
                placeholder="For example: one person treated on site, nobody taken to hospital"
              />
            </label>
            <Suggestions texts={['Treated on site', 'Taken to hospital', 'Nobody needed help']} onPick={setOutcome} />
            <button className="button primary big" disabled={busy || !outcome.trim()}>
              <Icon name="check" />
              Mark as handled
            </button>
          </form>
        )}
        {finished && (
          <>
            <h3>This request is handled</h3>
            <p className="own-words">{r.clinical_outcome}</p>
            <p>Security was told, and finishes the incident.</p>
          </>
        )}
      </div>
    </section>
  );
}
