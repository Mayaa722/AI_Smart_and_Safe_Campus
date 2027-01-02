/** A month of exams and assignments (student and professor). On a phone it is a list. Course filters, a Today
 * button, and an icon for each kind with a key under the month (Maya 2027-01-02). */
import { ReactNode, useMemo, useState } from 'react';
import { usePrefs } from './prefs';
import { Icon } from './ui';

export interface CalendarEntry {
  id: string;
  when: string;
  title: string;
  sub: string;
  to: string;
  /** shown after the title, such as "draft, only you see it" */
  note?: string;
  kind: 'EXAM' | 'ASSIGNMENT';
  courseId: string;
  course: string;
}

/** Decoration: the kind is also said in words (the key, and the note of each entry). */
function KindIcon({ kind }: { kind: CalendarEntry['kind'] }) {
  return (
    <svg className="nx-cal-ic" width="14" height="14" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      {kind === 'EXAM' ? <path d="M4 14V2.5M4 3h8l-2 3 2 3H4" /> : <path d="M4 1.8h5.5L12.5 5v9.2h-8.5zM9.5 1.8V5h3M6.5 8.5h4M6.5 11h4" />}
    </svg>
  );
}

const key = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;

export function Calendar({ entries, title, intro }: { entries: CalendarEntry[]; title: string; intro?: ReactNode }) {
  const { t, date, lang } = usePrefs();
  const thisMonth = () => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  };
  const [month, setMonth] = useState(thisMonth);
  const [course, setCourse] = useState('');
  const courses = useMemo(() => [...new Map(entries.map((e) => [e.courseId, e.course])).entries()], [entries]);
  const shown = useMemo(() => entries.filter((e) => !course || e.courseId === course), [entries, course]);
  const byDay = useMemo(() => {
    const map: Record<string, CalendarEntry[]> = {};
    shown.forEach((e) => (map[key(new Date(e.when))] ??= []).push(e));
    return map;
  }, [shown]);

  const first = new Date(month);
  const start = new Date(first);
  start.setDate(1 - first.getDay()); // weeks start on Sunday
  const days = Array.from({ length: 42 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
  const weeks = days[35].getMonth() !== month.getMonth() ? days.slice(0, 35) : days;
  const today = key(new Date());
  const inMonth = shown
    .filter((e) => {
      const d = new Date(e.when);
      return d.getMonth() === month.getMonth() && d.getFullYear() === month.getFullYear();
    })
    .sort((a, b) => a.when.localeCompare(b.when));
  const weekday = (i: number) => new Date(2023, 0, 1 + i).toLocaleDateString(lang === 'ar' ? 'ar-EG-u-nu-latn' : 'en-GB', { weekday: 'short' });
  const move = (n: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1));

  return (
    <div className="nx-main wide">
      <div className="nx-split">
        <div>
          <h1>{title}</h1>
          {intro}
        </div>
        <div className="nx-actions">
          <button type="button" className="nx-btn" aria-label={t('Month before')} onClick={() => move(-1)}>
            <Icon.back />
          </button>
          <h2 aria-live="polite" style={{ minWidth: 170, textAlign: 'center' }}>
            {date(month, { month: 'long', year: 'numeric' })}
          </h2>
          <button type="button" className="nx-btn" aria-label={t('Next month')} onClick={() => move(1)}>
            <Icon.forward />
          </button>
        </div>
      </div>

      <div className="nx-actions">
        <button type="button" className="nx-btn" onClick={() => setMonth(thisMonth())}>
          {t('Today')}
        </button>
        {courses.length > 0 && (
          <div className="nx-seg" role="group" aria-label={t('Course')}>
            <button type="button" aria-pressed={course === ''} onClick={() => setCourse('')}>{t('All courses')}</button>
            {courses.map(([id, name]) => (
              <button key={id} type="button" aria-pressed={course === id} onClick={() => setCourse(id)}>
                <bdi>{name}</bdi>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="nx-cal" role="table" aria-label={date(month, { month: 'long', year: 'numeric' })}>
        {Array.from({ length: 7 }, (_, i) => (
          <div key={`h${i}`} className="head" role="columnheader">
            {weekday(i)}
          </div>
        ))}
        {weeks.map((d) => {
          const k = key(d);
          const out = d.getMonth() !== month.getMonth();
          return (
            <div key={k} className={`${out ? 'out' : ''}${k === today ? ' today' : ''}`} role="cell">
              <b>{d.getDate()}</b>
              {(byDay[k] ?? []).map((e) => (
                <a key={e.id} href={e.to} title={e.sub}>
                  <KindIcon kind={e.kind} />
                  <span dir="auto">
                    {e.title}
                    {e.note && <em className="nx-muted" style={{ fontStyle: 'normal' }}> · {e.note}</em>}
                  </span>
                </a>
              ))}
            </div>
          );
        })}
      </div>

      <section className="nx-phone-only nx-card" hidden={inMonth.length === 0}>
        <ul className="nx-list hair open">
          {inMonth.map((e) => (
            <li key={e.id}>
              <a href={e.to} className="nx-due">
                <div className="nx-day">
                  <b>{date(e.when, { day: 'numeric' })}</b>
                  <span>{date(e.when, { month: 'short' })}</span>
                </div>
                <div>
                  <div className="t" dir="auto" style={{ fontWeight: 600 }}><KindIcon kind={e.kind} /> {e.title}</div>
                  <div className="nx-muted nx-small" dir="auto">
                    {e.sub}
                    {e.note && ` · ${e.note}`}
                  </div>
                </div>
                <Icon.next />
              </a>
            </li>
          ))}
        </ul>
      </section>
      {inMonth.length === 0 && <p className="nx-muted" style={{ marginTop: -16 }}>{t('Nothing in this month.')}</p>}
      <ul className="nx-cal-key" aria-label={t('Key')}>
        <li><KindIcon kind="EXAM" /> {t('Exam')}</li>
        <li><KindIcon kind="ASSIGNMENT" /> {t('Assignment')}</li>
      </ul>
    </div>
  );
}
