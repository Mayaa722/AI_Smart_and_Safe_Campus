import { FormEvent, useState } from 'react';
import { apiFetch, post } from '../api';
import { becameFire, CLINIC_SAYS, isAlerted, isFinished, SEVERITY } from '../lib/rules';
import { useDraft } from '../lib/drafts';
import { go, videoPath } from '../lib/route';
import { duration } from '../lib/time';
import type { EventType, IncidentItem, MedicalStatus, Severity } from '../types';
import { Icon } from './Icon';
import { PlacePicker } from './PlacePicker';
import { ErrorNote } from './Shell';

const QUESTION: Record<EventType, string> = {
  FIRE: 'Is this a real fire?',
  SMOKE: 'Is this real smoke?',
  VIOLENCE: 'Is this a real fight?',
};
const ENDED: Record<EventType, string[]> = {
  FIRE: ['Fire put out, nobody hurt', 'Put out by the fire brigade', 'People checked by the Clinic'],
  SMOKE: ['Cause found and fixed', 'Smoke cleared, nobody hurt', 'Nothing found on site'],
  VIOLENCE: ['People separated by security', 'Calmed down, nobody hurt', 'Police took over'],
};
const CLINIC_STEPS: [MedicalStatus, string][] = [
  ['PENDING', 'Request sent'],
  ['ACKNOWLEDGED', 'Seen by the Clinic'],
  ['DISPATCHED', 'Team on the way'],
  ['HANDLED', 'Handled'],
];

interface Props {
  incident: IncidentItem;
  hasVideo: boolean;
  /** 'clinic' when the page was opened with "Request the Clinic" */
  start?: string;
  onAlert: (kind: 'confirm' | 'update') => void;
  onChanged: (message: string) => Promise<void>;
  onProblem: () => void;
}

/** The decision box: only the actions that the incident's state allows. */
export function ActionPanel({ incident: i, hasVideo, start, onAlert, onChanged, onProblem }: Props) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(start === 'clinic');
  const [reason, setReason] = useDraft(`${i.incident_id} reason`);
  const [dismissing, setDismissing] = useState(reason !== '');
  const [place, setPlace] = useState(i.location);
  const [outcome, setOutcome] = useDraft(`${i.incident_id} outcome`);

  const base = `/safety/incidents/${i.incident_id}`;
  const run = async (action: () => Promise<unknown>, message: string) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await action();
      await onChanged(message);
    } catch (err) {
      setError((err as Error).message);
      onProblem(); // the state may have changed meanwhile: show the current one
    } finally {
      setBusy(false);
    }
  };
  const submit = (action: () => void) => (e: FormEvent) => {
    e.preventDefault();
    action();
  };

  const fire = becameFire(i);
  const told = Boolean(i.alerts?.length);
  const heading =
    i.status === 'CLOSED'
      ? 'The campus was alerted, then told it is safe'
      : told
        ? 'Every student and professor was alerted'
        : isFinished(i)
          ? 'The campus was never alerted'
          : 'Campus does not know yet';
  const updateButton = (
    <button type="button" className={`button${fire ? ' strong big' : ''}`} disabled={busy} onClick={() => onAlert('update')}>
      <Icon name="horn" />
      Send an updated alert
    </button>
  );

  return (
    <section className={`decision ${told ? 'told' : ''}`} aria-label="Decision">
      <header>
        <Icon name={told ? 'horn' : 'hornOff'} size={26} />
        <h3>{heading}</h3>
      </header>
      <ErrorNote>{error}</ErrorNote>

      {i.status === 'PENDING_REVIEW' && (
        <>
          <h2>{QUESTION[i.event_type]}</h2>
          {i.event_type === 'VIOLENCE' && <p>Watch the footage before you decide.</p>}
          {dismissing ? (
            <form className="form" onSubmit={submit(() => reason.trim() && run(() => post(`${base}/dismiss`, { reason: reason.trim() }), 'Incident dismissed. No alert was sent.'))}>
              <label className="field">
                <span>Why is it not real?</span>
                <textarea autoFocus rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: steam from cooking" />
              </label>
              <Suggestions texts={['False alarm', 'Steam or dust', 'Drill or test']} onPick={setReason} />
              <div className="row">
                <button className="button primary" disabled={busy || !reason.trim()}>
                  Dismiss incident
                </button>
                <button type="button" className="button" onClick={() => {
                  setDismissing(false);
                  setReason('');
                }}>
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <div className="actions">
              <button type="button" className="button strong big" disabled={busy} onClick={() => onAlert('confirm')}>
                <Icon name="horn" />
                Yes, alert the campus
              </button>
              <small>You check the text before anything is sent.</small>
              <button type="button" className="button big" disabled={busy} onClick={() => setDismissing(true)}>
                <Icon name="close" />
                No, dismiss it
              </button>
              <button type="button" className="button big" disabled={busy} onClick={() => run(() => post(`${base}/footage-review`), 'You are reviewing the footage.')}>
                <Icon name="eye" />
                Not sure, review the footage
              </button>
            </div>
          )}
        </>
      )}

      {i.status === 'FOOTAGE_REVIEW' && (
        <>
          <h2>You are reviewing the footage</h2>
          <p>Watch the moment it was detected. You can confirm or dismiss after you finish.</p>
          <div className="actions">
            {hasVideo && i.upload_id && (
              <button type="button" className="button big" onClick={() => go(videoPath(i.upload_id!, i.video_offset_seconds))}>
                <Icon name="play" />
                Watch the video{i.video_offset_seconds != null && ` at ${duration(i.video_offset_seconds * 1000)}`}
              </button>
            )}
            <button type="button" className="button primary big" disabled={busy} onClick={() => run(() => post(`${base}/footage-reviewed`), 'Footage review finished. You can decide now.')}>
              <Icon name="check" />
              Finish footage review
            </button>
          </div>
        </>
      )}

      {i.status === 'PENDING_REVIEW' && (
        <div className="severity" role="group" aria-label="Severity">
          <span>Severity</span>
          <div>
            {(Object.keys(SEVERITY) as Severity[]).map((s) => (
              <button
                key={s}
                type="button"
                aria-pressed={i.severity === s}
                disabled={busy}
                onClick={() =>
                  i.severity !== s &&
                  run(
                    () => apiFetch(`${base}/severity`, { method: 'PATCH', body: JSON.stringify({ severity: s }) }),
                    `Severity changed to ${SEVERITY[s].toLowerCase()}`,
                  )
                }
              >
                {SEVERITY[s]}
              </button>
            ))}
          </div>
        </div>
      )}

      {fire && (
        <>
          <h2>Tell the campus it is a fire</h2>
          <p>Your first alert said smoke. The fire alert is ready to check; nothing is sent by itself.</p>
          <div className="actions">{updateButton}</div>
        </>
      )}

      {i.status === 'CONFIRMED' && (
        <>
          {fire ? (
            <p className="then">
              <b>Then:</b> does anyone need medical help?
            </p>
          ) : (
            <h2>Does anyone need medical help?</h2>
          )}
          {asking ? (
            <form className="form" onSubmit={submit(() => place.trim() && run(() => post(`${base}/medical-request`, { location: place.trim() }), 'Request sent to the Clinic.'))}>
              <PlacePicker title="Where should the team go?" value={place} onPick={setPlace} />
              <label className="field">
                <span>Place, or type it yourself</span>
                <input value={place} maxLength={200} onChange={(e) => setPlace(e.target.value)} />
              </label>
              <div className="row">
                <button className="button primary" disabled={busy || !place.trim()}>
                  <Icon name="medical" />
                  Send request to the Clinic
                </button>
                <button type="button" className="button" onClick={() => setAsking(false)}>
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <div className={fire ? 'row' : 'actions'}>
              <button type="button" className={`button${fire ? '' : ' primary big'}`} disabled={busy} onClick={() => setAsking(true)}>
                <Icon name="medical" />
                {fire ? 'Request the Clinic' : 'Yes, request the Clinic'}
              </button>
              <button type="button" className={`button${fire ? '' : ' big'}`} disabled={busy} onClick={() => run(() => post(`${base}/respond`), 'The response has started.')}>
                No, start the response
              </button>
            </div>
          )}
        </>
      )}

      {i.status === 'MEDICAL_RESPONSE' && i.medical_request && (
        <>
          <h2 className={fire ? 'second' : ''}>{CLINIC_SAYS[i.medical_request.status]}</h2>
          <p>The Clinic moves this forward. The response starts by itself when they finish.</p>
          <ol className="clinic-steps">
            {CLINIC_STEPS.map(([status, label], k) => {
              const done = k <= CLINIC_STEPS.findIndex(([s]) => s === i.medical_request!.status);
              return (
                <li key={status} className={done ? 'done' : ''}>
                  <i>{done && <Icon name="check" size={14} />}</i>
                  {label}
                </li>
              );
            })}
          </ol>
        </>
      )}

      {i.status === 'RESPONDING' && (
        <>
          <h2 className={fire ? 'second' : ''}>Is the area safe again?</h2>
          <p>Closing tells everyone who was alerted that it is all clear.</p>
          <form className="form" onSubmit={submit(() => outcome.trim() && run(() => post(`${base}/close`, { final_outcome: outcome.trim() }), 'Incident closed. All clear sent to the campus.'))}>
            <label className="field">
              <span>What happened in the end?</span>
              <textarea rows={3} maxLength={4000} value={outcome} onChange={(e) => setOutcome(e.target.value)} placeholder="For example: small fire put out by staff, nobody hurt" />
            </label>
            <Suggestions texts={ENDED[i.event_type]} onPick={setOutcome} />
            <div className="row">
              <button className="button primary" disabled={busy || !outcome.trim()}>
                <Icon name="check" />
                Close and send all clear
              </button>
            </div>
          </form>
        </>
      )}

      {isAlerted(i) && !fire && <div className="also">{updateButton}</div>}

      {isFinished(i) && (
        <>
          <h2>{i.status === 'CLOSED' ? 'Closed' : i.status === 'DISMISSED' ? 'Dismissed' : 'Logged only'}</h2>
          {i.status === 'LOGGED' && <p>The smoke was too weak to need a review.</p>}
          {(i.final_outcome || i.dismissal_reason) && <p className="own-words">{i.final_outcome || i.dismissal_reason}</p>}
          {i.status === 'CLOSED' && <p>The campus received the all clear.</p>}
          <p className="muted">This record can no longer be changed.</p>
        </>
      )}
    </section>
  );
}

export function Suggestions({ texts, onPick }: { texts: string[]; onPick: (text: string) => void }) {
  return (
    <div className="suggestions">
      {texts.map((t) => (
        <button key={t} type="button" onClick={() => onPick(t)}>
          {t}
        </button>
      ))}
    </div>
  );
}
