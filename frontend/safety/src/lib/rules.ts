import type { ActionType, EventType, IncidentItem, MedicalStatus, Severity } from '../types';

/** REVIEW_TIMEOUT_SECONDS of the backend, which does not send it. Change both together. */
export const REVIEW_SECONDS = 60;

export const NAME: Record<EventType, string> = { FIRE: 'Fire', SMOKE: 'Smoke', VIOLENCE: 'Violence' };
/** The name of the danger on a warning. A borderline violence score is only a possible one. */
export const dangerName = (i: IncidentItem) =>
  i.event_type === 'VIOLENCE' && i.review_note ? 'Possible violence' : NAME[i.event_type];
export const SEVERITY: Record<Severity, string> = { LOW: 'Low', MEDIUM: 'Medium', HIGH: 'High', CRITICAL: 'Critical' };
export const ACTION: Record<ActionType, string> = {
  EVACUATE: 'Evacuate',
  AVOID_AREA: 'Avoid area',
  SHELTER_IN_PLACE: 'Shelter in place',
};
export const ACTION_HINT: Record<ActionType, string> = {
  EVACUATE: 'Leave the building now',
  AVOID_AREA: 'Stay away from this place',
  SHELTER_IN_PLACE: 'Stay inside, doors closed',
};
export const CLINIC_SAYS: Record<MedicalStatus, string> = {
  PENDING: 'Clinic has not answered yet',
  ACKNOWLEDGED: 'Clinic has seen the request',
  DISPATCHED: 'Medical team is on the way',
  HANDLED: 'Clinic has finished',
};

export const inReview = (i: IncidentItem) => i.status === 'PENDING_REVIEW' || i.status === 'FOOTAGE_REVIEW';
export const isAlerted = (i: IncidentItem) =>
  i.status === 'CONFIRMED' || i.status === 'MEDICAL_RESPONSE' || i.status === 'RESPONDING';
export const isFinished = (i: IncidentItem) =>
  i.status === 'CLOSED' || i.status === 'DISMISSED' || i.status === 'LOGGED';

/** Urgent, first reason: nobody reviewed it in time. */
export const isLate = (i: IncidentItem) => inReview(i) && i.priority === 'URGENT';

/** Urgent, second reason: the campus was told about smoke, and it is now a fire. Over once a newer alert is sent. */
export function becameFire(i: IncidentItem): boolean {
  if (!isAlerted(i) || i.event_type !== 'FIRE' || i.priority !== 'URGENT' || i.alerts?.length !== 1) return false;
  // Without an escalation only the change from smoke to fire can have made it urgent.
  // An incident that was also reviewed late is told apart by the alert that was sent.
  const told = i.alerts[0].instructions;
  return i.escalated_at === null || (/smoke/i.test(told) && !/fire/i.test(told));
}

export const isUrgent = (i: IncidentItem) => isLate(i) || becameFire(i);

export type Level = 'critical' | 'warning' | 'normal';
export const levelOf = (i: IncidentItem): Level =>
  isUrgent(i) || i.severity === 'HIGH' || i.severity === 'CRITICAL'
    ? 'critical'
    : i.severity === 'MEDIUM'
      ? 'warning'
      : 'normal';

const time = (iso: string | null) => (iso ? Date.parse(iso) : 0);

/** Urgent first, then the one that has waited longest. */
export const waitingForReview = (all: IncidentItem[]) =>
  all
    .filter(inReview)
    .sort((a, b) => Number(isLate(b)) - Number(isLate(a)) || time(a.detected_at) - time(b.detected_at));

/** Urgent first, then the newest alert. */
export const beingHandled = (all: IncidentItem[]) =>
  all
    .filter(isAlerted)
    .sort((a, b) => Number(becameFire(b)) - Number(becameFire(a)) || time(b.reviewed_at) - time(a.reviewed_at));

export const whyUrgent = (i: IncidentItem) =>
  becameFire(i)
    ? 'The campus was told about smoke. It is now a fire.'
    : `Not reviewed within ${REVIEW_SECONDS} seconds.`;
