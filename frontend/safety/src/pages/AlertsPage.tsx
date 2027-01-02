import { LensPicture } from '../components/Brand';
import { Evidence } from '../components/Evidence';
import { Icon, LevelMark } from '../components/Icon';
import { ComingSoon } from '../components/Shell';
import {
  becameFire,
  beingHandled,
  CLINIC_SAYS,
  dangerName,
  isLate,
  levelOf,
  NAME,
  REVIEW_SECONDS,
  waitingForReview,
} from '../lib/rules';
import { go, incidentPath } from '../lib/route';
import { ago, duration, since, useNow } from '../lib/time';
import type { IncidentItem } from '../types';

/** Security's first page: on the left the campus does not know yet, on the right it was alerted. */
export function AlertsPage({ incidents, ready }: { incidents: IncidentItem[]; ready: boolean }) {
  const waiting = waitingForReview(incidents);
  const handled = beingHandled(incidents);
  const watching = ready && waiting.length === 0 && !handled.some(becameFire);
  const tone = waiting.some(isLate) || handled.some(becameFire) ? ' danger' : waiting.length ? ' waiting' : '';
  const title = !ready
    ? 'Loading incidents'
    : waiting.length > 0
      ? `${waiting.length} waiting for your review`
      : watching
        ? 'Nothing is waiting for your review'
        : 'Smoke became fire. Update the alert.';

  return (
    <main className="alerts">
      <h1 className={watching ? 'unseen' : `band${tone}`}>{title}</h1>
      <div className="route">
        {watching ? (
          <section className="on-watch">
            <p>
              <Icon name="hornOff" size={22} />
              Your review
            </p>
            <h2>On watch</h2>
            <p>No detection is waiting. New ones appear here by themselves.</p>
            <LensPicture />
          </section>
        ) : (
          <section className="before">
            <p className="side-title">
              <Icon name="hornOff" size={22} />
              Campus does not know yet
            </p>
            <h2>
              <i />
              Your review
            </h2>
            <div className="review-list">
              {waiting.map((i) => (
                <ReviewCard key={i.incident_id} incident={i} />
              ))}
              {ready && waiting.length === 0 && (
                <div className="calm">
                  <LensPicture size={128} />
                  <p>
                    <b>No detection is waiting.</b>
                    <br />
                    New ones appear here by themselves.
                  </p>
                </div>
              )}
            </div>
          </section>
        )}
        <div className="gate" />
        <section className="after">
          <p className="side-title">
            <Icon name={handled.length ? 'horn' : 'hornOff'} size={22} />
            {handled.length ? 'Campus was alerted' : 'No campus alert is active'}
          </p>
          <h2>
            <i />
            {handled.length === 0
              ? 'Nothing is being handled'
              : handled.length === 1
                ? '1 incident being handled'
                : `${handled.length} separate incidents being handled`}
          </h2>
          <div className="handled-list">
            {handled.map((i) => (
              <HandledCard key={i.incident_id} incident={i} />
            ))}
          </div>
        </section>
      </div>
      <div className="note">
        <ComingSoon title="Evacuation map">3D campus routes are planned for GRAD II.</ComingSoon>
      </div>
    </main>
  );
}

function OpenLink({ incident, verb }: { incident: IncidentItem; verb: string }) {
  return (
    <a
      className="cover"
      href={`#/${incidentPath(incident.incident_id)}`}
      aria-label={`${verb} ${NAME[incident.event_type]}, ${incident.location}`}
    />
  );
}

/** Its color tells the danger. After the review limit every card is red. */
function ReviewCard({ incident: i }: { incident: IncidentItem }) {
  const passed = since(i.detected_at, useNow());
  const late = isLate(i);
  const kind = i.event_type.toLowerCase() as 'fire' | 'smoke' | 'violence';
  return (
    <article className={`review-card ${late ? 'late' : `is-${kind}`}`}>
      <OpenLink incident={i} verb="Review" />
      <Evidence incident={i} />
      <div className="body">
        <div>
          <h3>
            {late ? <LevelMark level="critical" size={34} /> : <Icon name={kind} size={30} />}
            {late ? `Urgent ${NAME[i.event_type].toLowerCase()}` : dangerName(i)}
          </h3>
          <p>{i.location}</p>
          {i.status === 'FOOTAGE_REVIEW' && <p>Footage being reviewed</p>}
        </div>
        <div className="waited">
          <time>{duration(late ? passed : Math.max(0, REVIEW_SECONDS * 1000 - passed))}</time>
          <span>{late ? `without review, limit ${REVIEW_SECONDS} s` : 'until urgent'}</span>
        </div>
        {late && i.review_note && <p className="tag wide">{i.review_note}</p>}
        <span className="button strong wide">Review now</span>
      </div>
    </article>
  );
}

function HandledCard({ incident: i }: { incident: IncidentItem }) {
  const now = useNow();
  const fire = becameFire(i);
  const at = ['CONFIRMED', 'MEDICAL_RESPONSE', 'RESPONDING'].indexOf(i.status);
  const clinicSkipped = i.status === 'RESPONDING' && !i.medical_request;
  const next = fire
    ? 'The first alert said smoke. Tell the campus it is a fire.'
    : i.status === 'CONFIRMED'
      ? 'Does anyone need medical help?'
      : i.status === 'RESPONDING'
        ? 'Close it when the area is safe.'
        : `${CLINIC_SAYS[i.medical_request?.status ?? 'PENDING']}. Nothing to do now.`;
  const action = fire
    ? { to: 'update', label: 'Update the alert', icon: 'horn' as const }
    : i.status === 'CONFIRMED'
      ? { to: 'clinic', label: 'Request the Clinic', icon: 'medical' as const }
      : i.status === 'RESPONDING'
        ? { to: 'close', label: 'Close incident', icon: 'check' as const }
        : null;

  return (
    <article className={`handled-card${fire ? ' is-urgent' : ''}`}>
      <OpenLink incident={i} verb="Open" />
      <Evidence incident={i} />
      <div className="who">
        <h3>
          <LevelMark level={levelOf(i)} size={21} />
          {fire ? 'Urgent: smoke became fire' : NAME[i.event_type]}
        </h3>
        <p>{i.location}</p>
        {i.reviewed_at && <p className="muted">Alerted {ago(i.reviewed_at, now)}</p>}
      </div>
      <ol className="small-line">
        {['Alert sent', clinicSkipped ? 'Clinic not needed' : 'Clinic', 'Response', 'Closed'].map((label, k) => (
          <li key={label} className={k < at ? 'done' : k === at ? 'now' : ''} aria-current={k === at ? 'step' : undefined}>
            <i>{k < at && <Icon name="check" size={13} />}</i>
            {label}
          </li>
        ))}
      </ol>
      <div className="next">
        <p>{next}</p>
        {action && (
          <button type="button" className="button outline" onClick={() => go(`${incidentPath(i.incident_id)}/${action.to}`)}>
            <Icon name={action.icon} size={18} />
            {action.label}
          </button>
        )}
      </div>
    </article>
  );
}
