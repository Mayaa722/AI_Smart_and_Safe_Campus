/** The study timer page, the small timer at the top of the other pages, and the study time in My progress
 * (update spec D3, pictures edu-timer*, edu-dalil-timer). Study time is only for the student: it is not a grade.
 * Nothing here says that the timer helps learning: the studies do not agree about it. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Dalil } from '../Dalil';
import { Joud } from '../Joud';
import { useLoad } from '../data';
import { useInCourse } from '../Shell';
import { usePrefs } from '../prefs';
import { href } from '../router';
import { sketchFor } from '../sketches';
import { joudName } from '../texts';
import { ErrorLine, Loading } from '../ui';
import { Pencil } from './PencilPath';
import { useStudent } from './shared';
import { breakNow, clock, openFor, pause, setChoice, stopRound, study, useTimer } from './timerStore';

export const COURSE_COLOURS = ['var(--teal)', 'var(--amber, #B45309)', 'var(--link)'];

interface LectureHead {
  title: string;
  course_id: string | null;
}

/** A mark fills only when its round is finished. During a round the line names that round: "Round 1 of 4". */
function Rounds({ done, of, during }: { done: number; of: number; during: boolean }) {
  const { t } = usePrefs();
  return (
    <div className="nx-tm-rounds">
      <span aria-hidden="true">
        {Array.from({ length: of }, (_, i) => <i key={i} className={i < done ? 'on' : ''} />)}
      </span>
      <span>
        {during
          ? t('Round {n} of {of}').replace('{n}', String(Math.min(done + 1, of))).replace('{of}', String(of))
          : t('{n} of {of} rounds').replace('{n}', String(done)).replace('{of}', String(of))}
      </span>
    </div>
  );
}

/** The lecture's drawing from the checked set, drawn as the round goes on. No drawing fits: the pencil draws a line.
 * The pencil's tip stands where the drawing has got to. */
const LINE = 'M6 60C26 30 40 70 58 44S86 26 94 30';
function Drawing({ title, progress }: { title: string; progress: number }) {
  const raw = useMemo(() => sketchFor(title), [title]);
  const art = raw ? raw.replace(/#0F172A/gi, 'currentColor').replace(/width="\d+" height="\d+"/, 'width="100%" height="100%"') : null;
  const line = useRef<SVGPathElement>(null);
  const [tip, setTip] = useState<[number, number]>([6, 60]);
  useLayoutEffect(() => {
    if (art) return setTip([4 + progress * 92, 40]);
    const path = line.current;
    if (!path) return;
    const at = path.getPointAtLength(path.getTotalLength() * progress);
    setTip([at.x, at.y]);
  }, [art, progress]);
  const p = Math.round(progress * 1000) / 10;
  return (
    <div className="nx-tm-art" aria-hidden="true">
      {art && (
        <>
          <div className="nx-tm-sk base" dangerouslySetInnerHTML={{ __html: art }} />
          <div className="nx-tm-sk ink" style={{ clipPath: `inset(0 ${100 - p}% 0 0)` }} dangerouslySetInnerHTML={{ __html: art }} />
        </>
      )}
      <svg className="nx-tm-sk" viewBox="0 0 100 80" width="100%" height="100%" style={{ overflow: 'visible' }}>
        {!art && (
          <>
            <path ref={line} d={LINE} fill="none" stroke="var(--tm-grey)" strokeWidth="3" strokeLinecap="round" />
            <path d={LINE} fill="none" stroke="var(--teal)" strokeWidth="3.4" strokeLinecap="round" pathLength={1} strokeDasharray="1" strokeDashoffset={1 - progress} />
          </>
        )}
        <Pencil x={tip[0]} y={tip[1]} scale={0.24} />
      </svg>
    </div>
  );
}

export function StudyTimer({ lectureId }: { lectureId: string }) {
  const { t, lang } = usePrefs();
  const { courses } = useStudent();
  const lecture = useLoad<LectureHead>(`/education/student/lectures/${lectureId}`);
  const timer = useTimer();
  const [ownOpen, setOwnOpen] = useState(false);
  const course = courses?.find((c) => c.course_id === lecture.data?.course_id);
  const place = lecture.data ? [course?.title ?? t('My material'), lecture.data.title].join(', ') : '';
  useInCourse(lecture.data?.course_id, 'lectures');

  useEffect(() => {
    if (lecture.data) openFor(lectureId, lecture.data.course_id, place);
  }, [lecture.data, lectureId, place]);

  if (lecture.error) return <div className="nx-main"><ErrorLine text={lecture.error} /></div>;
  if (!lecture.data || !timer.state) return <div className="nx-main"><Loading /></div>;
  const s = timer.state;
  const { limits, phase } = timer;
  const other = s.lectureId !== lectureId; // a round of another lecture is still going
  const choosing = phase === 'idle' && !other;
  const resting = phase === 'rest';
  const next = Math.min(s.done, limits.rounds_in_a_set);
  const own = limits.own;
  const step = (which: 'study' | 'rest', by: number) => {
    const range = own[which];
    const value = Math.min(range.max, Math.max(range.min, s[which] + by * range.step));
    setChoice(which === 'study' ? value : s.study, which === 'rest' ? value : s.rest, true);
  };
  const joud = joudName(lang);

  return (
    <div className="nx-main">
      <div className="nx-tm-head">
        {phase === 'study' && <Dalil holds="timer" size={96} />}
        <h1>{t('Study timer')}</h1>
      </div>
      {other && (
        <p className="nx-muted">
          {t('A round is still going for {place}.').replace('{place}', s.place)}{' '}
          <a className="nx-link" href={href('timer', s.lectureId)}>{t('Go to it')}</a>
        </p>
      )}
      <section className={`nx-tm${resting ? ' rest' : ''}`} aria-live="off">
        <div className="nx-tm-side">
          {resting ? <Joud mood="breathe" size={230} /> : <Drawing title={lecture.data.title} progress={timer.progress} />}
        </div>
        <div className="nx-tm-panel">
          <p className="nx-muted" dir="auto">{resting ? t('Break with {name}').replace('{name}', joud) : s.place}</p>
          <p className="nx-tm-clock" role="timer" aria-label={t('Time left')}>{clock(timer.left)}</p>
          <p className="nx-tm-say">
            {resting
              ? s.longRest ? t('Four rounds. That is a good day. Take a long rest.') : t('Look far away, drink some water, or play something small.')
              : phase === 'study' ? t('The pencil draws while you study.')
              : phase === 'paused' ? t('Paused. The drawing waits for you.')
              : t('{study} minutes of study, then {rest} of rest.').replace('{study}', String(s.study)).replace('{rest}', String(s.rest))}
          </p>
          <Rounds done={next} of={limits.rounds_in_a_set} during={!other && (phase === 'study' || phase === 'paused')} />
          {choosing && (
            <>
              <div className="nx-tm-choice" role="group" aria-label={t('Length of a round')}>
                {limits.presets.map((p) => (
                  <button key={p.study} type="button" aria-pressed={!s.own && s.study === p.study}
                    onClick={() => { setOwnOpen(false); setChoice(p.study, p.rest, false); }}>
                    {t('{n} min').replace('{n}', String(p.study))}
                  </button>
                ))}
                <button type="button" aria-pressed={s.own} onClick={() => { setOwnOpen(true); setChoice(s.study, s.rest, true); }}>{t('My own')}</button>
              </div>
              {(s.own || ownOpen) && (
                <div className="nx-tm-own">
                  {(['study', 'rest'] as const).map((which) => (
                    <div key={which} className="row">
                      <b>{which === 'study' ? t('Study') : t('Break')}</b>
                      <button type="button" aria-label={which === 'study' ? t('Shorter study') : t('Shorter break')} disabled={s[which] <= own[which].min} onClick={() => step(which, -1)}>−</button>
                      <span>{t('{n} min').replace('{n}', String(s[which]))}</span>
                      <button type="button" aria-label={which === 'study' ? t('Longer study') : t('Longer break')} disabled={s[which] >= own[which].max} onClick={() => step(which, 1)}>+</button>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
          {!other && (
            <div className="nx-actions">
              {phase === 'study' && <button type="button" className="nx-btn dark" onClick={pause}>{t('Pause')}</button>}
              {phase === 'paused' && <button type="button" className="nx-btn dark" onClick={study}>{t('Continue')}</button>}
              {phase === 'idle' && <button type="button" className="nx-btn dark" onClick={study}>{s.done > 0 && s.done < limits.rounds_in_a_set ? t('Start round {n}').replace('{n}', String(s.done + 1)) : t('Start')}</button>}
              {resting && <button type="button" className="nx-btn dark" onClick={s.roundId ? study : () => { stopRound(); study(); }}>{t('Back to study')}</button>}
              {resting ? (
                <a className="nx-btn" href={href('wellbeing', 'lamps')}>{t('Light the lamps')}</a>
              ) : (
                <button type="button" className="nx-btn" onClick={breakNow}>{t('Break now')}</button>
              )}
              {phase === 'paused' && <button type="button" className="nx-link" onClick={stopRound}>{t('End this round')}</button>}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}

/** The small timer at the top of the other pages while a round or a break is going (edu-timer-mini). */
export function MiniTimer() {
  const { t } = usePrefs();
  const timer = useTimer();
  const s = timer.state;
  if (!s || timer.phase === 'idle') return null;
  const round = Math.min(s.done + (s.roundId ? 1 : 0), timer.limits.rounds_in_a_set);
  return (
    <a className="nx-tm-mini" href={href('timer', s.lectureId)}>
      <svg viewBox="-20 -130 110 140" width="22" height="26" aria-hidden="true"><Pencil x={0} y={0} scale={0.8} /></svg>
      <b>{clock(timer.left)}</b>
      <span>{timer.phase === 'rest' ? t('Break') : timer.phase === 'paused' ? t('Paused') : t('Round {n}').replace('{n}', String(round))}</span>
    </a>
  );
}

interface StudyTime {
  week_start: string;
  today: string;
  days: { day: string; rounds: { course_id: string | null; minutes: number }[] }[];
  courses: { course_id: string | null; title: string | null; minutes: number }[];
  total: number;
}

/** Study time in My progress (edu-timer-log): one stroke for each finished round, a longer round a longer stroke. */
export function StudyStrokes() {
  const { t, lang } = usePrefs();
  const { courses } = useStudent();
  const [again, setAgain] = useState(0);
  useEffect(() => {
    const changed = () => setAgain((n) => n + 1);
    window.addEventListener('nx-study-time-changed', changed);
    return () => window.removeEventListener('nx-study-time-changed', changed);
  }, []);
  const week = useLoad<StudyTime>('/education/student/study-time', [again]);
  const length = (minutes: number) => {
    const h = Math.floor(minutes / 60);
    const m = minutes % 60;
    return h ? (m ? t('{h} h {m} min').replace('{h}', String(h)).replace('{m}', String(m)) : t('{h} h').replace('{h}', String(h))) : t('{n} min').replace('{n}', String(m));
  };
  const order = (courses ?? []).map((c) => c.course_id);
  const colour = (id: string | null) => (id ? COURSE_COLOURS[Math.max(0, order.indexOf(id)) % COURSE_COLOURS.length] : 'var(--muted)');
  const dayName = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(lang === 'ar' ? 'ar-EG' : 'en-GB', { weekday: 'short' });

  if (week.error) return <ErrorLine text={week.error} />;
  if (!week.data) return <Loading />;
  const w = week.data;
  return (
    <section className="nx-stack" aria-labelledby="nx-tm-log-h">
      <div>
        <h2 id="nx-tm-log-h">{w.total ? t('{time} this week').replace('{time}', length(w.total)) : t('No timer rounds this week')}</h2>
        <p className="nx-muted">{t('One stroke is one round. A longer round is a longer stroke. Only you can see this.')}</p>
      </div>
      <ol className="nx-tm-log">
        {w.days.map((d) => {
          const minutes = d.rounds.reduce((a, r) => a + r.minutes, 0);
          return (
            <li key={d.day} className={d.day === w.today ? 'today' : ''}>
              <span className="strokes" aria-hidden="true">
                {d.rounds.map((r, i) => (
                  <i key={i} style={{ width: `${14 + (r.minutes / 120) * 86}%`, background: colour(r.course_id) }} />
                ))}
              </span>
              <b>{dayName(d.day)}</b>
              <span className="nx-muted nx-small">{minutes ? length(minutes) : t('No study')}</span>
            </li>
          );
        })}
      </ol>
      {w.courses.length > 0 && (
        <ul className="nx-tm-courses">
          {w.courses.map((c) => (
            <li key={c.course_id ?? 'own'} style={{ borderInlineStartColor: colour(c.course_id) }}>
              <b dir="auto">{c.title ?? t('My material')}</b>
              <span className="nx-muted">{length(c.minutes)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
