/** Beside the chat: the student's own check-ins, as a tree that grows and a calendar. */
import { X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import type { CheckIn } from '../types';
import { readStored, store, usePeriod } from './colour';
import { GlimTree } from './GlimTree';
import { LineChart } from './LineChart';
import { ErrorNote } from './parts';
import { dateTime, shortDate } from './study';

const MOODS = ['Very low', 'Low', 'Okay', 'Good', 'Very good'];
const HIDDEN = 'glim_tree_hidden'; // localStorage: the student does not want the tree
const dayOf = (when: string | Date) => new Date(when).toDateString();
const longDay = (d: Date) => d.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'short' });

interface Props {
  /** The "trends" consent. null = not known. */
  allowed: boolean | null;
  onAllow: () => void;
  onCheckIn: () => void;
  onClose: () => void;
}

export function GlimMoodLog({ allowed, onAllow, onCheckIn, onClose }: Props) {
  const [history, setHistory] = useState<CheckIn[] | null>(null); // newest first
  const [error, setError] = useState('');

  useEffect(() => {
    if (!allowed) return;
    let stopped = false;
    setError('');
    apiFetch<CheckIn[]>('/wellbeing/student/check-ins?limit=365')
      .then((list) => !stopped && setHistory(list))
      .catch((err) => !stopped && setError(`Your check-ins could not be loaded. ${err.message}`));
    return () => {
      stopped = true;
    };
  }, [allowed]);

  return (
    <aside className="glim-today glim-moodlog" aria-label="My mood over time">
      <div className="glim-card-head">
        <div>
          <h2>My mood over time</h2>
          <p className="glim-small">Only you can see this.</p>
        </div>
        <button type="button" className="glim-button glim-icon-button" aria-label="Close my mood over time" onClick={onClose}>
          <X size={18} aria-hidden="true" />
        </button>
      </div>
      {allowed === null ? (
        <p className="glim-small">Your privacy settings could not be checked. Please try again later.</p>
      ) : !allowed ? (
        <div>
          <p>This view is off. Turn on the mood and stress chart to see your check-ins over time.</p>
          <button type="button" className="glim-button primary wide" onClick={onAllow}>
            Open Privacy &amp; Consent
          </button>
        </div>
      ) : history === null ? (
        error ? <ErrorNote text={error} /> : <p className="glim-small" role="status">Loading your check-ins…</p>
      ) : history.length === 0 ? (
        <div>
          <p>Your tree starts with your first check-in.</p>
          <button type="button" className="glim-button primary wide" onClick={onCheckIn}>
            Check in
          </button>
        </div>
      ) : (
        <History history={history} />
      )}
    </aside>
  );
}

function History({ history }: { history: CheckIn[] }) {
  const [hidden, setHidden] = useState(() => readStored(HIDDEN) === '1');
  const [picked, setPicked] = useState<Date | null>(null);
  const [year, setYear] = useState(false);
  const period = usePeriod();

  // One day counts once. The newest check-in stands for the day; the best mood decides leaf or water.
  const days = new Map<string, { last: CheckIn; best: number }>();
  history.forEach((h) => {
    const day = days.get(dayOf(h.submitted_at));
    if (day) day.best = Math.max(day.best, h.mood);
    else days.set(dayOf(h.submitted_at), { last: h, best: h.mood });
  });
  const good = [...days.values()].filter((d) => d.best >= 4).length;
  const other = days.size - good;

  const today = new Date();
  today.setHours(12, 0, 0, 0);
  const daysFromToday = (n: number) => {
    const d = new Date(today);
    d.setDate(d.getDate() + n);
    return d;
  };
  // A week is the last 7 days. A month is four whole weeks, Sunday first, ending with this week.
  const cells = Array.from({ length: period === 'week' ? 7 : 28 }, (_, i) =>
    daysFromToday(period === 'week' ? i - 6 : i - 21 - today.getDay()),
  );
  const span = period === 'week' ? '7 days' : '4 weeks';
  const inSpan = cells.map((d) => days.get(dayOf(d))).filter((d) => d !== undefined);
  const average = inSpan.length ? Math.round(inSpan.reduce((sum, d) => sum + d.last.mood, 0) / inSpan.length) : 0;
  const shown = picked ? days.get(dayOf(picked))?.last : undefined;
  const from = new Date(cells[0]);
  from.setHours(0, 0, 0, 0);
  const chart = history.filter((h) => new Date(h.submitted_at) >= from).reverse();

  const hide = (value: boolean) => {
    setHidden(value);
    store(HIDDEN, value ? '1' : '0');
  };

  return (
    <>
      {hidden ? (
        <button type="button" className="glim-link" onClick={() => hide(false)}>
          Show my tree
        </button>
      ) : (
        <div className="glim-tree">
          <GlimTree leaves={good} drops={other} />
          <p>
            {good} good {good === 1 ? 'day' : 'days'} and {other} other {other === 1 ? 'day' : 'days'} you checked in. Your tree
            never wilts.
          </p>
          <button type="button" className="glim-link" onClick={() => hide(true)}>
            Hide my tree
          </button>
        </div>
      )}

      <div>
        <p className="glim-week">
          {inSpan.length
            ? `In the last ${span} you checked in on ${inSpan.length} ${inSpan.length === 1 ? 'day' : 'days'}. Mostly ${MOODS[average - 1].toLowerCase()}.`
            : `No check-ins in the last ${span}. That is fine.`}
        </p>
        <div className="glim-calendar">
          {cells.slice(0, 7).map((d) => (
            <span key={dayOf(d)} aria-hidden="true">
              {'SMTWTFS'[d.getDay()]}
            </span>
          ))}
          {cells.map((d) => {
            const mood = days.get(dayOf(d))?.last.mood;
            return (
              <button
                key={dayOf(d)}
                type="button"
                disabled={d > today}
                data-mood={mood}
                aria-current={dayOf(d) === dayOf(today) ? 'date' : undefined}
                aria-pressed={picked !== null && dayOf(picked) === dayOf(d)}
                aria-label={`${longDay(d)}: ${mood ? MOODS[mood - 1] : 'no check-in'}`}
                onClick={() => setPicked(d)}
              >
                {d.getDate()}
              </button>
            );
          })}
        </div>
        <p className="glim-small glim-day" aria-live="polite">
          {!picked
            ? 'Tap a day to see it.'
            : shown
              ? `${longDay(picked)}: mood ${MOODS[shown.mood - 1].toLowerCase()}, stress ${shown.stress} of 5.`
              : `${longDay(picked)}: no check-in.`}
        </p>
        <ul className="glim-legend">
          {MOODS.map((m, i) => (
            <li key={m}>
              <i data-mood={i + 1} />
              {m}
            </li>
          ))}
        </ul>
      </div>

      <div>
        <button type="button" className="glim-link" aria-expanded={year} onClick={() => setYear(!year)}>
          {year ? 'Hide the year' : 'See my year'}
        </button>
        {year && <Year days={days} today={today} />}
      </div>

      {chart.length > 0 && (
        <details className="glim-lines">
          <summary>See mood and stress as lines</summary>
          <p className="glim-small">1 is very low. 5 is very good for mood, and very high for stress.</p>
          <LineChart
            title="Mood and stress from your check-ins"
            series={[
              { name: 'Mood', color: '#0d9488', values: chart.map((c) => c.mood) },
              { name: 'Stress', color: '#c2410c', values: chart.map((c) => c.stress) },
            ]}
            points={chart.map((c) => ({ short: shortDate(c.submitted_at), long: dateTime(c.submitted_at) }))}
            ticks={[1, 2, 3, 4, 5]}
            format={String}
          />
        </details>
      )}
    </>
  );
}

/** The last twelve months, one row each, one small square for each day. */
function Year({ days, today }: { days: Map<string, { last: CheckIn }>; today: Date }) {
  const months = Array.from({ length: 12 }, (_, i) => new Date(today.getFullYear(), today.getMonth() - 11 + i, 1, 12));
  return (
    <div className="glim-year">
      {months.map((first) => {
        const length = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
        const moods = Array.from({ length }, (_, i) => {
          const d = new Date(first.getFullYear(), first.getMonth(), i + 1, 12);
          return d > today ? null : (days.get(dayOf(d))?.last.mood ?? 0);
        });
        const logged = moods.filter((m) => m).length;
        const name = first.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
        return (
          <div key={name} className="glim-month" role="img" aria-label={`${name}: ${logged} days with a check-in`}>
            <span>{first.toLocaleDateString('en-GB', { month: 'short' })}</span>
            {moods.map((mood, i) => (mood === null ? null : <i key={i} data-mood={mood || undefined} title={`${i + 1} ${name}: ${mood ? MOODS[mood - 1] : 'no check-in'}`} />))}
          </div>
        );
      })}
    </div>
  );
}
