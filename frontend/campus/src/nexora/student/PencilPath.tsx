/** Home: the pencil draws the student's path (update spec D1). One line replaces the dark box and the "Due soon"
 * list: solid up to today, dotted after it. The pencil stands at the next step, with one button. Due dates are stops,
 * each course in its own colour (teal, amber, blue). The words and dates are real HTML; the drawing is decoration.
 * In Arabic the line and the pencil run from right to left (mirrored); the words are not. */
import type { StudentItem } from '../data';
import { usePrefs } from '../prefs';
import { href, withQuery } from '../router';
import { ErrorLine, Loading } from '../ui';

const COLOURS = ['var(--teal)', 'var(--amber, #B45309)', 'var(--link)'];
const W = 944;
const H = 380;
const HERE = 150;
const MAX_STOPS = 5;
const BUSY_WEEK = 4; // this many things due in the next 7 days make a busy week (picture edu-days)

export function Pencil({ x, y, scale = 0.85 }: { x: number; y: number; scale?: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${scale})`}>
      <g transform="rotate(38)">
        <path d="M0 0L-10 -26H10Z" fill="#F6DDB5" />
        <path d="M0 0L-4 -10H4Z" fill="#0F172A" />
        <path d="M-10 -26H10V-118H-10Z" fill="#0F766E" />
        <path d="M-3.5 -26H3.5V-118H-3.5Z" fill="#2FA39A" />
        <path d="M-10 -118H10V-128H-10Z" fill="#CBD5E1" />
        <path d="M-10 -128H10V-140Q10 -146 4 -146H-4Q-10 -146 -10 -140Z" fill="#F08FA0" />
      </g>
    </g>
  );
}

function curve(points: [number, number][]) {
  return points.reduce((d, [x, y], i) => {
    if (i === 0) return `M${x} ${y}`;
    const [px, py] = points[i - 1];
    const mx = (px + x) / 2;
    return `${d}C${mx} ${py} ${mx} ${y} ${x} ${y}`;
  }, '');
}

const YS = [232, 180, 226, 196, 236];

export function PencilPath({ next, due, loading, error, courses, firstDay, firstLecture }: {
  next: { title: string; to: string; button: string } | null;
  due: StudentItem[] | null;
  loading: boolean;
  error: string;
  courses: string[];
  firstDay: boolean;
  firstLecture: string;
}) {
  const { t, date } = usePrefs();
  const open = (due ?? []).filter((i) => !i.submission && i.due_at).sort((a, b) => (a.due_at ?? '').localeCompare(b.due_at ?? ''));
  const stops = open.slice(0, MAX_STOPS);
  const nothingDue = due !== null && open.length === 0;
  const first = firstDay && nothingDue;
  const tomorrow = new Date(Date.now() + 86400000).toDateString();
  const examTomorrow = stops.find((i) => i.kind === 'EXAM' && new Date(i.due_at!).toDateString() === tomorrow);
  const week = open.filter((i) => Date.parse(i.due_at!) <= Date.now() + 7 * 86400000).length;
  // picture edu-days: the exam comes first; a busy week otherwise
  const dayLine = first ? '' : examTomorrow ? t('One short review, then close the notebook.')
    : week >= BUSY_WEEK ? t('{n} things are due this week. Start with the smallest one.').replace('{n}', String(week)) : '';
  const xs = stops.map((_, i) => Math.round(HERE + 200 + (i * (W - HERE - 260)) / Math.max(1, stops.length - 1 || 1)));
  const pts: [number, number][] = [[-10, 320], [first ? 40 : HERE, 262], ...xs.map((x, i) => [x, YS[i]] as [number, number]), [W + 16, 200]];
  const solid = curve(pts.slice(0, 2));
  const all = curve(pts);
  const colour = (courseId: string) => COLOURS[Math.max(0, courses.indexOf(courseId)) % COLOURS.length];
  const here = pts[1];

  const hereBlock = (main: boolean) => (
    <>
      <p className="nx-muted">{t(first ? 'Your path starts here' : 'You are here')}</p>
      <h2 id={main ? 'nx-path-h' : undefined} dir="auto">{first ? t('Open your first lecture') : next ? next.title : t('Start with one lecture')}</h2>
      {dayLine && <p className="nx-path-day">{examTomorrow && <strong>{t('Exam tomorrow')}. </strong>}{dayLine}</p>}
      <a className="nx-btn main" href={first ? firstLecture : next ? next.to : href('courses')}>
        {first ? t('Open the lecture') : next ? next.button : t('Choose a lecture')}
      </a>
    </>
  );

  return (
    <section className="nx-path" aria-label={t(first ? 'Your path starts here' : 'You are here')}>
      {/* on a phone the path runs from top to bottom: the pencil in the first row, then one stop in each row */}
      <div className="nx-path-v">
        <div className="nx-pv-row nx-pv-here">
          <svg className="nx-pv-pen" viewBox="0 0 90 170" aria-hidden="true">
            <path className="nx-path-ln" d="M30 0C30 50 34 80 36 122" pathLength={1} fill="none" stroke="var(--teal)" strokeWidth="5" strokeLinecap="round" />
            <path d="M36 122C37 145 34 160 34 170" fill="none" stroke="var(--path-dots)" strokeWidth="3" strokeDasharray="2 9" strokeLinecap="round" />
            <Pencil x={36} y={122} scale={0.62} />
          </svg>
          <div className="nx-pv-text">{hereBlock(false)}</div>
        </div>
        {loading && !due && <Loading />}
        {error && <ErrorLine text={error} />}
        {nothingDue && !first && <p className="nx-muted">{t('Nothing is due this week.')}</p>}
        {stops.map((i, n) => (
          <a key={i.item_id} className="nx-pv-row nx-pv-stop" href={withQuery(href('course', i.course_id, 'assignments'), { item: i.item_id })}>
            <span className="nx-pv-rail" aria-hidden="true">
              <svg viewBox="0 0 90 100" preserveAspectRatio="none">
                <path d={`M34 0C34 30 ${n % 2 ? 58 : 22} 30 ${n % 2 ? 58 : 22} 50S34 70 34 100`} fill="none" stroke="var(--path-dots)" strokeWidth="3"
                  strokeDasharray="2 9" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
              </svg>
              <span className="nx-pv-dot" style={{ insetInlineStart: n % 2 ? 50 : 14, borderColor: colour(i.course_id) }} />
            </span>
            <span className="nx-pv-text">
              <span className="nx-path-date" style={{ color: colour(i.course_id) }}>{i === examTomorrow ? t('Exam tomorrow') : date(i.due_at!)}</span>
              <span dir="auto">{i.title}</span>
            </span>
          </a>
        ))}
        {open.length > MAX_STOPS && <a className="nx-link" href={href('calendar')}>{t('See all in the calendar')}</a>}
      </div>
      <svg className="nx-path-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMinYMid slice" aria-hidden="true">
        <path d={all} fill="none" stroke="var(--path-dots)" strokeWidth="3" strokeDasharray="2 11" strokeLinecap="round" />
        <path className="nx-path-ln" d={solid} pathLength={1} fill="none" stroke="var(--teal)" strokeWidth="6" strokeLinecap="round" />
        {xs.map((x, i) => (
          <circle key={stops[i].item_id} cx={x} cy={YS[i]} r="9" fill="var(--surface)" stroke={colour(stops[i].course_id)} strokeWidth="3" />
        ))}
        {examTomorrow && (
          <g transform={`translate(${xs[stops.indexOf(examTomorrow)]} ${YS[stops.indexOf(examTomorrow)] - 12})`}>
            <path d="M0 0V-40" stroke="var(--ink)" strokeWidth="3" strokeLinecap="round" />
            <path d="M0 -40L26 -32L0 -24Z" fill="var(--warn)" />
          </g>
        )}
        {nothingDue && !first && (
          <g transform="translate(760 110)" stroke="var(--warn)" strokeWidth="4" strokeLinecap="round">
            <circle r="26" fill="var(--warnbg, #FFF7E6)" />
            {[0, 45, 90, 135, 180, 225, 270, 315].map((a) => (
              <path key={a} d="M0 -38V-50" transform={`rotate(${a})`} />
            ))}
          </g>
        )}
        <g className="nx-path-pen">
          <Pencil x={here[0]} y={here[1]} />
        </g>
      </svg>
      <div className="nx-path-here">{hereBlock(true)}</div>
      {loading && !due && <div className="nx-path-note"><Loading /></div>}
      {error && <div className="nx-path-note"><ErrorLine text={error} /></div>}
      {nothingDue && !first && <p className="nx-path-note">{t('Nothing is due this week.')}</p>}
      <ol className="nx-path-stops">
        {stops.map((i, n) => (
          <li key={i.item_id} style={{ insetInlineStart: `${(xs[n] / W) * 100}%`, top: `${((YS[n] + 24) / H) * 100}%` }}>
            <a href={withQuery(href('course', i.course_id, 'assignments'), { item: i.item_id })}>
              <span className="nx-path-date" style={{ color: colour(i.course_id) }}>
                {i === examTomorrow ? t('Exam tomorrow') : date(i.due_at!)}
              </span>
              <span dir="auto">{i.title}</span>
            </a>
          </li>
        ))}
      </ol>
      {open.length > MAX_STOPS && (
        <a className="nx-path-more nx-link" href={href('calendar')}>{t('See all in the calendar')}</a>
      )}
    </section>
  );
}
