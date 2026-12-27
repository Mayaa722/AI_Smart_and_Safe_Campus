/** Beside the chat: the student's own check-ins, one period at a time, with a small tree that grows. */
import { X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import type { CheckIn } from '../types';
import { readStored, store, usePeriod } from './colour';
import { GlimTree } from './GlimTree';
import { ErrorNote } from './parts';

const MOODS = ['Very low', 'Low', 'Okay', 'Good', 'Very good'];
// The mouth of each face, from very low to very good
const MOUTHS = ['M7 17q5-6 10 0', 'M8 16q4-3 8 0', 'M8 15h8', 'M8 14q4 3 8 0', 'M7 13q5 7 10 0'];
const HIDDEN = 'glim_tree_hidden'; // localStorage: the student does not want the tree
const dayOf = (when: string | Date) => new Date(when).toDateString();
const longDay = (d: Date) => d.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'short' });
/** How many days had each mood, from very low to very good. */
const count = (moods: number[]) => MOODS.map((_, i) => moods.filter((m) => m === i + 1).length);
/** The most common mood, 1 to 5. In a tie, the one nearest the average, so a mixed week is not called very low. */
function common(counts: number[]): number {
  const total = counts.reduce((sum, n) => sum + n, 0);
  const average = counts.reduce((sum, n, i) => sum + n * (i + 1), 0) / total;
  const most = Math.max(...counts);
  const tied = counts.map((n, i) => (n === most ? i + 1 : 0)).filter(Boolean);
  return tied.sort((a, b) => Math.abs(a - average) - Math.abs(b - average) || b - a)[0];
}
const mostly = (counts: number[]) => MOODS[common(counts) - 1].toLowerCase();

/** One day counts once. The newest check-in stands for the day; the best mood decides leaf or water. */
type Days = Map<string, { last: CheckIn; best: number }>;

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
  const days: Days = new Map();
  history.forEach((h) => {
    const day = days.get(dayOf(h.submitted_at));
    if (day) day.best = Math.max(day.best, h.mood);
    else days.set(dayOf(h.submitted_at), { last: h, best: h.mood });
  });
  const start = usePeriod(); // the period chosen in Settings opens first
  const [tab, setTab] = useState<'week' | 'month' | 'year'>(start);
  useEffect(() => setTab(start), [start]);
  const today = new Date();
  today.setHours(12, 0, 0, 0);

  return (
    <>
      <Tree days={days} />
      <div className="glim-tabs" role="group" aria-label="Period">
        {(['week', 'month', 'year'] as const).map((t) => (
          <button type="button" key={t} aria-pressed={t === tab} onClick={() => setTab(t)}>
            {t === 'week' ? 'Week' : t === 'month' ? 'Month' : 'Year'}
          </button>
        ))}
      </div>
      {tab === 'week' ? <Week days={days} today={today} /> : tab === 'month' ? <Month days={days} today={today} /> : <Year days={days} today={today} />}
    </>
  );
}

/** A good day adds a leaf, any other day with a check-in adds water. */
function Tree({ days }: { days: Days }) {
  const [hidden, setHidden] = useState(() => readStored(HIDDEN) === '1');
  const good = [...days.values()].filter((d) => d.best >= 4).length;
  const other = days.size - good;
  const hide = (value: boolean) => {
    setHidden(value);
    store(HIDDEN, value ? '1' : '0');
  };
  if (hidden) {
    return (
      <button type="button" className="glim-link" onClick={() => hide(false)}>
        Show my tree
      </button>
    );
  }
  return (
    <div className="glim-tree">
      <GlimTree leaves={good} drops={other} />
      <div>
        <p>
          {good} good {good === 1 ? 'day' : 'days'} and {other} other {other === 1 ? 'day' : 'days'} you checked in. Your tree
          never wilts.
        </p>
        <button type="button" className="glim-link" onClick={() => hide(true)}>
          Hide my tree
        </button>
      </div>
    </div>
  );
}

/** A round face for a mood; an empty dashed circle for a day without one. */
function Face({ mood, size }: { mood?: number; size: number }) {
  return (
    <span className="glim-mark" data-mood={mood} style={{ width: size, height: size }}>
      {mood && (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true">
          <path d="M9 9.5h.01M15 9.5h.01" strokeWidth="2.6" />
          <path d={MOUTHS[mood - 1]} />
        </svg>
      )}
    </span>
  );
}

function Week({ days, today }: { days: Days; today: Date }) {
  const week = Array.from({ length: 7 }, (_, i) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - 6 + i, 12));
  const moods = week.map((d) => days.get(dayOf(d))?.last.mood).filter((m) => m !== undefined);
  return (
    <div>
      <p className="glim-says">
        {moods.length
          ? `You checked in on ${moods.length} of the last 7 days. Mostly ${mostly(count(moods))}.`
          : 'No check-ins in the last 7 days. That is fine.'}
      </p>
      <ul className="glim-weekdays">
        {week.map((d) => {
          const mood = days.get(dayOf(d))?.last.mood;
          return (
            <li key={dayOf(d)}>
              <b>{d.toLocaleDateString('en-GB', { weekday: 'short' })}</b>
              <Face mood={mood} size={32} />
              <span>{mood ? MOODS[mood - 1] : 'No check-in'}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Month({ days, today }: { days: Days; today: Date }) {
  const [picked, setPicked] = useState<Date | null>(null);
  const first = new Date(today.getFullYear(), today.getMonth(), 1, 12);
  const dates = Array.from({ length: new Date(today.getFullYear(), today.getMonth() + 1, 0).getDate() }, (_, i) =>
    new Date(today.getFullYear(), today.getMonth(), i + 1, 12),
  );
  const moods = dates.map((d) => days.get(dayOf(d))?.last.mood).filter((m) => m !== undefined);
  const shown = picked ? days.get(dayOf(picked))?.last : undefined;
  const name = today.toLocaleDateString('en-GB', { month: 'long' });
  return (
    <div>
      <p className="glim-says">{moods.length ? `${name}: mostly ${mostly(count(moods))}.` : `${name}: no check-ins yet. That is fine.`}</p>
      <div className="glim-calendar">
        {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((d, i) => (
          <b key={i} aria-hidden="true">
            {d}
          </b>
        ))}
        {Array.from({ length: first.getDay() }, (_, i) => (
          <i key={i} />
        ))}
        {dates.map((d) => {
          const mood = days.get(dayOf(d))?.last.mood;
          return (
            <button
              key={dayOf(d)}
              type="button"
              disabled={d > today}
              aria-current={dayOf(d) === dayOf(today) ? 'date' : undefined}
              aria-pressed={picked !== null && dayOf(picked) === dayOf(d)}
              aria-label={`${longDay(d)}: ${mood ? MOODS[mood - 1] : 'no check-in'}`}
              onClick={() => setPicked(d)}
            >
              <Face mood={mood} size={30} />
              <small>{d.getDate()}</small>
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
    </div>
  );
}

const STYLES = ['Months', 'Bars', 'Path'] as const;
const STYLE = 'glim_year_style'; // localStorage: which way the year is drawn

/** The last twelve months, drawn in the way the student likes. */
function Year({ days, today }: { days: Days; today: Date }) {
  const [style, setStyle] = useState(() => STYLES.find((s) => s === readStored(STYLE)) ?? 'Months');
  const [picked, setPicked] = useState(11);
  const months = Array.from({ length: 12 }, (_, i) => {
    const first = new Date(today.getFullYear(), today.getMonth() - 11 + i, 1, 12);
    const length = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
    const moods = Array.from({ length }, (_, d) => days.get(dayOf(new Date(first.getFullYear(), first.getMonth(), d + 1, 12)))?.last.mood).filter(
      (m) => m !== undefined,
    );
    const counts = count(moods);
    return {
      short: first.toLocaleDateString('en-GB', { month: 'short' }),
      name: first.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }),
      total: moods.length,
      counts,
      top: moods.length ? common(counts) : undefined,
      average: moods.length ? moods.reduce((sum, m) => sum + m, 0) / moods.length : 0,
    };
  });
  const logged = months.filter((m) => m.total).length;
  const all = MOODS.map((_, i) => months.reduce((sum, m) => sum + m.counts[i], 0));
  const month = months[picked];
  const choose = (s: (typeof STYLES)[number]) => {
    setStyle(s);
    store(STYLE, s);
  };
  const mix = (counts: number[]) => (
    <span className="glim-mix">
      {counts.map((n, i) => (n ? <i key={i} data-mood={i + 1} style={{ flex: n }} title={`${MOODS[i]}: ${n}`} /> : null))}
    </span>
  );

  return (
    <div>
      <p className="glim-says">
        {logged ? `${logged} of 12 months with check-ins. Mostly ${mostly(all)}.` : 'No check-ins this year. That is fine.'}
      </p>
      <div className="glim-styles" role="group" aria-label="Year style">
        {STYLES.map((s) => (
          <button type="button" key={s} aria-pressed={s === style} onClick={() => choose(s)}>
            {s}
          </button>
        ))}
      </div>
      <div className={`glim-year ${style.toLowerCase()}`}>
        {months.map((m, i) => (
          <button
            type="button"
            key={m.name}
            aria-pressed={i === picked}
            aria-label={`${m.name}: ${m.total ? `mostly ${MOODS[m.top! - 1].toLowerCase()}` : 'no check-ins'}`}
            onClick={() => setPicked(i)}
          >
            {style === 'Months' && (
              <>
                <Face mood={m.top} size={30} />
                <small>{m.short}</small>
              </>
            )}
            {style === 'Bars' && (
              <>
                <small>{m.short}</small>
                {m.total ? mix(m.counts) : <span className="glim-none" />}
              </>
            )}
            {style === 'Path' && (
              <>
                {m.total > 0 && (
                  <>
                    <Face mood={Math.round(m.average)} size={20} />
                    <span className="glim-stem" style={{ height: (m.average - 1) * 28 }} />
                  </>
                )}
                <small>{m.short[0]}</small>
              </>
            )}
          </button>
        ))}
      </div>
      <div className="glim-month" aria-live="polite">
        <strong>{month.name}</strong>
        {month.total ? (
          <>
            {mix(month.counts)}
            <p>
              {month.total} {month.total === 1 ? 'day' : 'days'} checked in:{' '}
              {month.counts.map((n, i) => (n ? `${MOODS[i].toLowerCase()} ${n}` : '')).filter(Boolean).join(', ')}.
            </p>
          </>
        ) : (
          <p>No check-ins, and that is fine.</p>
        )}
      </div>
    </div>
  );
}
