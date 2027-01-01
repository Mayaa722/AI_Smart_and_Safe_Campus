/** My mood (update spec A2): week, month and year, and the tree that grows with check-ins. Days are Cairo days, as the
 * server counts them. A day without a check-in says so, and is not a bad day. Only the student sees this. */
import { useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import { usePrefs } from '../prefs';
import { href } from '../router';
import { Tree } from './Tree';
import { HelpLine, useDays } from './Talk';
import { type CheckIn, type Consent, Face, MOODS, type Streak, WB, cairoToday } from './wbData';

/** The most common mood, 1 to 5. In a tie, the one nearest the average (Manar's rule). */
function common(moods: number[]): number {
  const counts = MOODS.map((_, i) => moods.filter((m) => m === i + 1).length);
  const average = moods.reduce((s, m) => s + m, 0) / moods.length;
  const most = Math.max(...counts);
  const tied = counts.map((n, i) => (n === most ? i + 1 : 0)).filter(Boolean);
  return tied.sort((a, b) => Math.abs(a - average) - Math.abs(b - average) || b - a)[0];
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const noon = (y: number, m: number, d: number) => new Date(y, m, d, 12);

export function Mood({ consent }: { consent: Consent | null }) {
  const { t, lang, count } = usePrefs();
  const [list, setList] = useState<CheckIn[] | null>(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState<'week' | 'month' | 'year'>('week');
  const [streak, setStreak] = useState<Streak | null>(null);
  const days = useDays();

  useEffect(() => {
    if (!consent?.trends) return;
    apiFetch<CheckIn[]>(`${WB}/check-ins?limit=365`).then(setList, (e) => setError((e as Error).message));
    apiFetch<Streak>(`${WB}/streak`).then(setStreak, () => setStreak(null));
  }, [consent?.trends, consent?.streak]);
  // the day after a very low day, and while the light is out, the page says nothing about the streak
  const lit = streak?.shown && streak.days > 0 && streak.state !== 'care' ? streak : null;

  const locale = lang === 'ar' ? 'ar-EG' : 'en-GB';
  const [y, m, d] = cairoToday().split('-').map(Number);
  const today = noon(y, m - 1, d);
  const byDay = new Map((list ?? []).filter((c) => c.day).map((c) => [c.day!, c.mood]));
  const monthDays = Array.from({ length: new Date(y, m, 0).getDate() }, (_, i) => noon(y, m - 1, i + 1)).filter((x) => x <= today);
  const thisMonth = monthDays.filter((x) => byDay.has(iso(x))).length;
  const good = [...byDay.values()].filter((v) => v >= 4).length;

  return (
    <>
      <div>
        <h1 className="pt">{t('My mood')}</h1>
        <p className="q">{t('Only you can see this.')}</p>
      </div>
      {consent === null ? null : !consent.trends ? (
        <div className="card" style={{ marginTop: 20 }}>
          <p>{t('This view is off. Turn on “Show my mood over time” to see your check-ins here.')}</p>
          <p style={{ marginTop: 12 }}>
            <a className="nx-btn main" href={href('wellbeing', 'privacy')}>{t('Privacy and settings')}</a>
          </p>
        </div>
      ) : list === null ? (
        <p className={error ? 'err' : 'q'} role={error ? 'alert' : 'status'} style={{ marginTop: 20 }}>
          {error || t('Loading…')}
        </p>
      ) : (
        <>
          <div className="tr">
            <Tree leaves={good} drops={byDay.size - good} />
            <div>
              <p style={{ fontWeight: 600 }}>
                {t('You checked in on {days} in {month}.')
                  .replace('{days}', count(thisMonth, 'day'))
                  .replace('{month}', today.toLocaleDateString(locale, { month: 'long' }))}
              </p>
              <p className="q">{t('A good day adds a leaf. Any other day adds water. Your tree never wilts.')}</p>
            </div>
          </div>
          {lit && (
            <div className="card stk">
              <span className={`orb${lit.state === 'dim' || lit.state === 'ends' ? ' dm' : ''}`} aria-hidden="true" />
              <div>
                <h2>{days('{n}-day streak', lit.days)}</h2>
                <p className="q">{t('Miss one day and your light gets dim. Miss two days in a row and it goes out.')}</p>
              </div>
            </div>
          )}
          <div className="seg" role="group" aria-label={t('Period')}>
            {(['week', 'month', 'year'] as const).map((p) => (
              <button key={p} type="button" aria-pressed={tab === p} onClick={() => setTab(p)}>
                {t(p === 'week' ? 'Week' : p === 'month' ? 'Month' : 'Year')}
              </button>
            ))}
          </div>
          <div className="card" style={{ marginTop: 16 }}>
            {tab === 'week' && (
              <div className="wk">
                {Array.from({ length: 7 }, (_, i) => noon(y, m - 1, d - 6 + i)).map((x) => {
                  const mood = byDay.get(iso(x)) ?? 0;
                  return (
                    <div key={iso(x)}>
                      <b>{x.toLocaleDateString(locale, { weekday: 'short' })}</b>
                      <Face mood={mood} size={44} />
                      <span>{mood ? t(MOODS[mood - 1]) : t('No check-in')}</span>
                    </div>
                  );
                })}
              </div>
            )}
            {tab === 'month' && (
              <div className="mo">
                {Array.from({ length: new Date(y, m, 0).getDate() }, (_, i) => noon(y, m - 1, i + 1)).map((x) => {
                  const mood = byDay.get(iso(x)) ?? 0;
                  return (
                    <div key={iso(x)} aria-label={`${x.toLocaleDateString(locale, { day: 'numeric', month: 'long' })}: ${mood ? t(MOODS[mood - 1]) : t('No check-in')}`}>
                      <Face mood={mood} size={34} />
                      <span aria-hidden="true">{x.getDate()}</span>
                    </div>
                  );
                })}
              </div>
            )}
            {tab === 'year' && (
              <>
                <div className="yr">
                  {Array.from({ length: 12 }, (_, i) => {
                    const moods = [...byDay].filter(([day]) => day.startsWith(`${y}-${String(i + 1).padStart(2, '0')}`)).map(([, v]) => v);
                    const top = moods.length ? common(moods) : 0;
                    const name = noon(y, i, 1).toLocaleDateString(locale, { month: 'short' });
                    return (
                      <div key={i} aria-label={`${name}: ${top ? t(MOODS[top - 1]) : t('No check-in')}`}>
                        <Face mood={top} size={38} />
                        <span aria-hidden="true">{name}</span>
                      </div>
                    );
                  })}
                </div>
                <p className="q" style={{ marginTop: 16 }}>{t('Each face is the most common mood of that month.')}</p>
              </>
            )}
          </div>
          <p style={{ marginTop: 16 }}>
            <a className="nx-btn main" href={href('wellbeing', 'talk')}>{t('Check in today')}</a>
          </p>
        </>
      )}
      <HelpLine consent={consent} />
    </>
  );
}
