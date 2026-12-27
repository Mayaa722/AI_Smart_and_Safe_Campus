import { inReview, isLate, levelOf, NAME } from '../lib/rules';
import { go, incidentPath } from '../lib/route';
import type { IncidentItem } from '../types';
import { LevelMark } from './Icon';

const STATUS: Partial<Record<IncidentItem['status'], string>> = {
  CONFIRMED: 'Confirmed. The campus was alerted.',
  MEDICAL_RESPONSE: 'With the Clinic.',
  RESPONDING: 'The response is under way.',
  CLOSED: 'Closed.',
  DISMISSED: 'Dismissed.',
  LOGGED: 'Too weak for a review. It was only logged.',
};

/** What a video or a camera found, with the way to the incident. */
export function Found({ incident: i }: { incident: IncidentItem }) {
  const waiting = inReview(i);
  const late = isLate(i);
  return (
    <div className={`found${late ? ' urgent' : waiting ? ' waiting' : ''}`}>
      <LevelMark level={waiting && !late ? 'warning' : levelOf(i)} size={30} />
      <div>
        <b>
          {i.review_note && waiting ? 'Possible violence' : NAME[i.event_type]}, {i.location}
        </b>
        <p>
          {waiting ? `${late ? 'Urgent. ' : ''}The campus does not know yet. It waits for your review.` : STATUS[i.status]}
        </p>
      </div>
      <button type="button" className={`button${late ? ' strong' : waiting ? ' primary' : ''}`} onClick={() => go(incidentPath(i.incident_id))}>
        {waiting ? 'Review now' : 'Open incident'}
      </button>
    </div>
  );
}
