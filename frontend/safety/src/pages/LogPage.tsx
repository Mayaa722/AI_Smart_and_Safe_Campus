import { useState } from 'react';
import { Choice } from '../components/Choice';
import { Evidence } from '../components/Evidence';
import { Icon, LevelMark } from '../components/Icon';
import { isFinished, levelOf, NAME } from '../lib/rules';
import { incidentPath } from '../lib/route';
import { clock, dayName, duration, roughly, startOfToday, useNow } from '../lib/time';
import type { IncidentItem } from '../types';

const TYPES = { ALL: 'All', FIRE: 'Fire', SMOKE: 'Smoke', VIOLENCE: 'Violence' };
const ENDS = { ALL: 'All', CLOSED: 'Closed', DISMISSED: 'Dismissed', LOGGED: 'Logged only' };
const TIMES = { TODAY: 'Today', WEEK: 'Last 7 days', MONTH: 'Last 30 days', ALL: 'All time' };
const DAY = 86400000;
const PAGE = 50;

/** Finished incidents, read only. The backend filters by status only, so the other filters work here. */
export function LogPage({ incidents, ready }: { incidents: IncidentItem[]; ready: boolean }) {
  const [type, setType] = useState<keyof typeof TYPES>('ALL');
  const [end, setEnd] = useState<keyof typeof ENDS>('ALL');
  const [when, setWhen] = useState<keyof typeof TIMES>('MONTH');
  const [shown, setShown] = useState(PAGE);
  const now = useNow();

  const from = { TODAY: startOfToday(now), WEEK: now - 7 * DAY, MONTH: now - 30 * DAY, ALL: 0 }[when];
  const list = incidents
    .filter(
      (i) =>
        isFinished(i) &&
        (type === 'ALL' || i.event_type === type) &&
        (end === 'ALL' || i.status === end) &&
        Date.parse(i.detected_at) >= from,
    )
    .sort((a, b) => Date.parse(b.detected_at) - Date.parse(a.detected_at));

  return (
    <main className="log">
      <div className="page-title">
        <div>
          <h1>Incident log</h1>
          <p>Finished incidents, read only.</p>
        </div>
      </div>
      <div className="filters">
        <Choice name="Type" options={TYPES} value={type} onChange={setType} />
        <Choice name="How it ended" options={ENDS} value={end} onChange={setEnd} />
      </div>
      <div className="count">
        <p role="status">{!ready ? 'Loading' : `${list.length} ${list.length === 1 ? 'incident' : 'incidents'}`}</p>
        <label>
          <span>When</span>
          <select value={when} onChange={(e) => setWhen(e.target.value as keyof typeof TIMES)}>
            {(Object.keys(TIMES) as (keyof typeof TIMES)[]).map((t) => (
              <option key={t} value={t}>
                {TIMES[t]}
              </option>
            ))}
          </select>
        </label>
      </div>
      {list.length > 0 && (
        <ul className="log-list">
          {list.slice(0, shown).map((i) => (
            <LogRow key={i.incident_id} incident={i} now={now} />
          ))}
        </ul>
      )}
      {list.length > shown && (
        <button type="button" className="button more" onClick={() => setShown((n) => n + PAGE)}>
          Show more
        </button>
      )}
      {ready && list.length === 0 && (
        <div className="empty">
          <b>No incident matches.</b>
          <button
            type="button"
            className="button"
            onClick={() => {
              setType('ALL');
              setEnd('ALL');
              setWhen('ALL');
            }}
          >
            Show all
          </button>
        </div>
      )}
    </main>
  );
}

function LogRow({ incident: i, now }: { incident: IncidentItem; now: number }) {
  const passed = (to: string | null) => (to ? Date.parse(to) - Date.parse(i.detected_at) : 0);
  const [end, note] =
    i.status === 'LOGGED'
      ? ['Logged only', 'No review needed']
      : i.status === 'DISMISSED'
        ? ['Dismissed', `Reviewed in ${duration(passed(i.reviewed_at))}`]
        : ['Closed', `After ${roughly(passed(i.closed_at))}`];
  return (
    <li>
      <a className="cover" href={`#/${incidentPath(i.incident_id)}`} aria-label={`Open ${NAME[i.event_type]}, ${i.location}, ${end}`} />
      <Evidence incident={i} />
      <div className="what-where">
        <h3>
          <LevelMark level={levelOf(i)} />
          {NAME[i.event_type]}
        </h3>
        <p>{i.location}</p>
        <p className="muted">
          {dayName(i.detected_at, now)}, {clock(i.detected_at)}
        </p>
      </div>
      <div className="ended">
        <b>{end}</b>
        <p className="muted">{note}</p>
      </div>
      <Icon name="next" />
    </li>
  );
}
