import { clock, duration } from '../lib/time';
import type { IncidentItem, MedicalStatus } from '../types';
import { Icon } from './Icon';

const MEDICAL: Record<MedicalStatus, string> = { PENDING: 'Asked', ACKNOWLEDGED: 'Seen', DISPATCHED: 'On the way', HANDLED: 'Handled' };
const NOW: Partial<Record<IncidentItem['status'], number>> = {
  DETECTED: 0,
  PENDING_REVIEW: 1,
  FOOTAGE_REVIEW: 1,
  CONFIRMED: 3,
  MEDICAL_RESPONSE: 3,
  RESPONDING: 4,
  CLOSED: 6,
};

/** How far the incident is. The thick mark stands where the campus is told. */
export function StepBar({ incident: i }: { incident: IncidentItem }) {
  if (i.status === 'LOGGED') return <p className="muted step-note">Weak smoke: only logged, no review was needed.</p>;
  if (i.status === 'DISMISSED') {
    return (
      <ol className="steps short">
        {[
          ['Detected', clock(i.detected_at)],
          ['Reviewed', i.reviewed_at ? clock(i.reviewed_at) : ''],
          ['Dismissed', 'No alert was sent'],
        ].map(([label, note]) => (
          <Step key={label} label={label} note={note} state="done" />
        ))}
      </ol>
    );
  }
  const now = NOW[i.status] ?? 0;
  const firstAlert = i.alerts?.[i.alerts.length - 1];
  const steps: [string, string][] = [
    ['Detected', clock(i.detected_at)],
    [
      'Your review',
      i.status === 'FOOTAGE_REVIEW'
        ? 'Footage'
        : i.reviewed_at
          ? `Took ${duration(Date.parse(i.reviewed_at) - Date.parse(i.detected_at))}`
          : 'Waiting',
    ],
    ['Campus alerted', firstAlert ? clock(firstAlert.sent_at) : ''],
    ['Medical help', i.medical_request ? MEDICAL[i.medical_request.status] : now > 3 ? 'Not needed' : ''],
    ['Response', now === 4 ? 'Under way' : ''],
    ['Closed', i.closed_at ? clock(i.closed_at) : ''],
  ];
  return (
    <ol className="steps">
      {steps.map(([label, note], k) => (
        <Step key={label} label={label} note={note} state={k < now ? 'done' : k === now ? 'now' : 'later'} gate={k === 2} />
      ))}
    </ol>
  );
}

function Step({ label, note, state, gate }: { label: string; note: string; state: 'done' | 'now' | 'later'; gate?: boolean }) {
  return (
    <li className={`${state}${gate ? ' gate-step' : ''}`} aria-current={state === 'now' ? 'step' : undefined}>
      <i>{state === 'done' && <Icon name="check" size={15} />}</i>
      <b>{label}</b>
      {note && <small>{note}</small>}
    </li>
  );
}
