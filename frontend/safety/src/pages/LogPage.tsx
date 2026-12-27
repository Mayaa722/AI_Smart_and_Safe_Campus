import { useState } from 'react';
import { Evidence } from '../components/Evidence';
import { Icon, LevelMark } from '../components/Icon';
import { isFinished, levelOf, NAME } from '../lib/rules';
import { incidentPath } from '../lib/route';
import { clock, dayName, duration, startOfToday, useNow } from '../lib/time';
import type { IncidentItem } from '../types';

const TYPES = { ALL: 'All', FIRE: 'Fire', SMOKE: 'Smoke', VIOLENCE: 'Violence' };
const ENDS = { ALL: 'All', CLOSED: 'Closed', DISMISSED: 'Dismissed', LOGGED: 'Logged only' };
const TIMES = { TODAY: 'Today', WEEK: '7 days', MONTH: '30 days', ALL: 'All' };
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

  const days: { name: string; items: IncidentItem[] }[] = [];
  for (const i of list.slice(0, shown)) {
    const name = dayName(i.detected_at, now);
    if (days[days.length - 1]?.name !== name) days.push({ name, items: [] });
    days[days.length - 1].items.push(i);
  }

  return (
    <main>
      <div className="page-title">
        <div>
          <h1>Incident log</h1>
          <p>Finished incidents. You can open them, but not change them.</p>
        </div>
      </div>
      <div className="filters">
        <Filter name="Type" options={TYPES} value={type} onChange={setType} />
        <Filter name="How it ended" options={ENDS} value={end} onChange={setEnd} />
        <Filter name="When" options={TIMES} value={when} onChange={setWhen} />
      </div>
      <p className="count" role="status">
        {!ready ? 'Loading' : `${list.length} ${list.length === 1 ? 'incident' : 'incidents'}`}
      </p>
      {days.map((d) => (
        <section key={d.name} className="log-day">
          <h2>{d.name}</h2>
          <ul>
            {d.items.map((i) => (
              <LogRow key={i.incident_id} incident={i} />
            ))}
          </ul>
        </section>
      ))}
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

function Filter<T extends string>({ name, options, value, onChange }: { name: string; options: Record<T, string>; value: T; onChange: (v: T) => void }) {
  return (
    <div className="filter" role="group" aria-label={name}>
      <span>{name}</span>
      <div>
        {(Object.keys(options) as T[]).map((o) => (
          <button key={o} type="button" aria-pressed={value === o} onClick={() => onChange(o)}>
            {options[o]}
          </button>
        ))}
      </div>
    </div>
  );
}

function LogRow({ incident: i }: { incident: IncidentItem }) {
  const dismissed = i.status === 'DISMISSED';
  const reached = i.status === 'LOGGED' ? 1 : dismissed ? 3 : 4;
  // A dismissed incident ends before the mark where the campus is told.
  const steps = dismissed ? ['Detected', 'Reviewed', 'Dismissed'] : ['Detected', 'Reviewed', 'Campus alerted', 'Closed'];
  const passed = (to: string | null) => (to ? duration(Date.parse(to) - Date.parse(i.detected_at)) : '');
  const [end, note] =
    i.status === 'LOGGED'
      ? ['Logged only', 'No review needed']
      : i.status === 'DISMISSED'
        ? ['Dismissed', `Reviewed in ${passed(i.reviewed_at)}`]
        : ['Closed', `After ${passed(i.closed_at)}`];
  return (
    <li>
      <a className="cover" href={`#/${incidentPath(i.incident_id)}`} aria-label={`Open ${NAME[i.event_type]}, ${i.location}, ${end}`} />
      <Evidence incident={i} />
      <div>
        <h3>
          <LevelMark level={levelOf(i)} />
          {NAME[i.event_type]}
        </h3>
        <p>{i.location}</p>
        <p className="muted">{clock(i.detected_at)}</p>
      </div>
      <ol className={`trip reached-${reached}${dismissed ? ' dismissed' : ''}`}>
        {steps.map((label, k) => (
          <li key={label} className={k < reached ? 'on' : ''}>
            <i />
            {k < reached && <span>{label}</span>}
          </li>
        ))}
      </ol>
      <div>
        <b>{end}</b>
        <p className="muted">{note}</p>
      </div>
      <Icon name="next" />
    </li>
  );
}
