/** Study days in My progress (update spec E3, picture edu-gaps): one line for the month, solid on a day with a finished
 * quiz, a Tutor question or a finished timer round, a small dotted gap on the other days. It never starts again from
 * zero. Only the student sees it. The dates are in the page as text for a screen reader; the line is decoration. */
import { useLoad } from '../data';
import { usePrefs } from '../prefs';
import { ErrorLine, Loading } from '../ui';
import { Pencil } from './PencilPath';

interface Days {
  month: string;
  today: string;
  days: { day: string; studied: boolean }[];
  count: number;
}

const W = 900;
const H = 220;

export function StudyDays() {
  const { t, count, date } = usePrefs();
  const data = useLoad<Days>('/education/student/study-days');
  if (data.error) return <ErrorLine text={data.error} />;
  if (!data.data) return <Loading />;
  const d = data.data;
  const length = new Date(Number(d.month.slice(0, 4)), Number(d.month.slice(5, 7)), 0).getDate(); // days in the month
  const x = (i: number) => 30 + (i * (W - 60)) / length;
  const y = (i: number) => H / 2 + Math.sin(i / 2.2) * 46;
  const piece = (i: number) => {
    const pts = Array.from({ length: 9 }, (_, k) => [x(i + k / 8), y(i + k / 8)]);
    return pts.map(([px, py], k) => `${k ? 'L' : 'M'}${px.toFixed(1)} ${py.toFixed(1)}`).join('');
  };
  const here = d.days.length;
  const studied = d.days.filter((s) => s.studied);
  return (
    <section className="nx-stack" aria-labelledby="nx-gaps-h">
      <div>
        <h2 id="nx-gaps-h">{d.count ? t('You studied {days} this month').replace('{days}', count(d.count, 'day')) : t('No study days yet this month')}</h2>
        <p className="nx-muted">{t('The line has small gaps, and it goes on.')}</p>
      </div>
      <div className="nx-gaps">
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" aria-hidden="true">
          <path d={Array.from({ length }, (_, i) => piece(i)).join('')} fill="none" stroke="var(--path-dots)" strokeWidth="3" strokeDasharray="2 10" strokeLinecap="round" />
          {d.days.map((s, i) => s.studied && <path key={s.day} d={piece(i)} fill="none" stroke="var(--teal)" strokeWidth="7" strokeLinecap="round" />)}
          <Pencil x={x(here)} y={y(here)} scale={0.6} />
        </svg>
      </div>
      <p className="sr">{studied.length ? studied.map((s) => date(s.day, { day: 'numeric', month: 'short' })).join(', ') : ''}</p>
      <p>{t('A missed day is only a gap. Nothing is lost, and the next day starts from where you stopped.')}</p>
    </section>
  );
}
