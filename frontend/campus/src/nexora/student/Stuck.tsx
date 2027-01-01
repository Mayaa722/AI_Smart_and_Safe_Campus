/** "What is in the way?" (update spec E2, picture edu-dalil-stuck). It opens from the Tutor page, so the menu does not
 * grow. Five reasons, three ways each. Every way uses what exists now: the Tutor (its answers come from the lecture and
 * say that no person checked them), the practice quiz, the summary, My progress and the study timer. The question a
 * way starts is only put in the Tutor's box: the student still presses send. "Draw it for me" uses only the checked
 * drawings: no good drawing, no card. The reason the student picks is not saved anywhere, so nobody else sees it. */
import { type ReactNode, useState } from 'react';
import { Dalil } from '../Dalil';
import { type StudentItem, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { href, useRoute, withQuery } from '../router';
import { useInCourse } from '../Shell';
import { sketchFor } from '../sketches';
import { ErrorLine, Loading } from '../ui';
import { useStudent } from './shared';

type Why = 'get' | 'forget' | 'five' | 'exam' | 'start';
const REASONS: [Why, string][] = [
  ['get', 'I don’t get it'], ['forget', 'I keep forgetting'], ['five', 'I have 5 minutes'], ['exam', 'The exam is close'], ['start', 'I can’t start'],
];
const EXAM_CLOSE_DAYS = 7; // the same as EXAM_CLOSE_DAYS in backend/app/core/limits.py

interface Way {
  title: string;
  sub: string;
  to?: string;
  icon: 'talk' | 'draw' | 'teach' | 'quiz' | 'read' | 'list' | 'timer';
  tint: 'teal' | 'amber' | 'blue';
}

interface LectureHead {
  title: string;
  course_id: string | null;
  content: { content_id: string; content_type: string }[];
}

const ICONS: Record<Way['icon'], ReactNode> = {
  talk: <><path d="M14 14H86V62H40L24 76V62H14Z" /><path d="M28 30H64M28 44H54" /></>,
  draw: <><circle cx="50" cy="20" r="8" /><circle cx="34" cy="44" r="8" /><circle cx="66" cy="44" r="8" /><circle cx="24" cy="68" r="7" className="f" /><circle cx="46" cy="68" r="7" className="f" /><path d="M45 26L38 37M55 26L62 37M30 51L26 61M38 51L43 61" /></>,
  teach: <><path d="M14 14H86V60H14Z" /><path d="M24 48L40 34L52 42L74 24" /><path d="M50 60V70M50 70L36 78M50 70L64 78" /></>,
  quiz: <><circle cx="30" cy="28" r="8" /><circle cx="30" cy="54" r="8" className="f" /><path d="M48 28H80M48 54H80" /></>,
  read: <><path d="M50 22C40 16 26 16 14 20V72C26 68 40 68 50 74C60 68 74 68 86 72V20C74 16 60 16 50 22Z" /><path d="M50 22V74" /></>,
  list: <><path d="M20 22H80M20 42H80M20 62H60" /></>,
  timer: <><circle cx="50" cy="48" r="28" /><path d="M50 48V32M50 48L62 56M42 12H58" /></>,
};

function WayCard({ way }: { way: Way }) {
  const { t } = usePrefs();
  const body = (
    <>
      <span className={`nx-st-pic ${way.tint}`} aria-hidden="true">
        <svg viewBox="0 0 100 86" width="110" height="94" fill="none" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">{ICONS[way.icon]}</svg>
      </span>
      <b>{t(way.title)}</b>
      <span className="nx-muted">{t(way.sub)}</span>
    </>
  );
  return <li>{way.to ? <a className="nx-st-way" href={way.to}>{body}</a> : <div className="nx-st-way">{body}</div>}</li>;
}

export function Stuck({ lectureId }: { lectureId: string }) {
  const { t } = usePrefs();
  const { query } = useRoute();
  const { courses } = useStudent();
  const lecture = useLoad<LectureHead>(`/education/student/lectures/${lectureId}`);
  const due = useLoad<StudentItem[]>('/education/student/deadlines');
  const topic = query.get('topic') ?? '';
  const [why, setWhy] = useState<Why>(REASONS.some(([w]) => w === query.get('why')) ? (query.get('why') as Why) : 'get');
  const [drawn, setDrawn] = useState(false);
  useInCourse(lecture.data?.course_id, 'lectures');

  if (lecture.error) return <div className="nx-main"><ErrorLine text={lecture.error} /></div>;
  if (!lecture.data) return <div className="nx-main"><Loading /></div>;
  const l = lecture.data;
  const course = courses?.find((c) => c.course_id === l.course_id);
  const about = topic || l.title;
  const drawing = sketchFor(about);
  const summary = l.content.find((c) => c.content_type === 'SUMMARY');
  const reading = summary ? withQuery(href('reading', lectureId), { content: summary.content_id }) : null;
  const tutor = (ask: string) => withQuery(href('tutor', lectureId), { ask });
  // "The exam is close" needs a real exam date in the calendar, for this course
  const soon = Date.now() + EXAM_CLOSE_DAYS * 86_400_000;
  const exam = (due.data ?? []).find((i) => i.kind === 'EXAM' && i.course_id === l.course_id && i.due_at && Date.parse(i.due_at) >= Date.now() && Date.parse(i.due_at) <= soon);
  const reasons = REASONS.filter(([w]) => w !== 'exam' || exam);

  const ways: Record<Why, (Way | null)[]> = {
    get: [
      { title: 'Say it simpler', sub: 'Short words, and one example from real life', to: tutor(t('Explain {topic} in short words, with one example from real life.').replace('{topic}', about)), icon: 'talk', tint: 'teal' },
      drawing ? { title: 'Draw it for me', sub: 'The same idea as a picture', icon: 'draw', tint: 'amber' } : null,
      { title: 'Let me explain it', sub: 'You teach, and Dalil finds the missing part', to: tutor(t('I will explain {topic} in my own words. Tell me what is missing or wrong: ').replace('{topic}', about)), icon: 'teach', tint: 'blue' },
    ],
    forget: [
      { title: 'Test me', sub: 'A few questions, then the right answers', to: href('practice', lectureId), icon: 'quiz', tint: 'teal' },
      reading ? { title: 'Read the summary', sub: 'About 1 minute', to: reading, icon: 'read', tint: 'amber' } : null,
      { title: 'Concepts to go back to', sub: 'From your practice quizzes', to: href('progress'), icon: 'list', tint: 'blue' },
    ],
    five: [
      reading ? { title: 'Read the summary', sub: 'About 1 minute', to: reading, icon: 'read', tint: 'teal' } : null,
      { title: 'One question to Dalil', sub: 'Ask the part you need now', to: href('tutor', lectureId), icon: 'talk', tint: 'amber' },
      { title: 'Three questions', sub: 'A short practice quiz', to: href('practice', lectureId), icon: 'quiz', tint: 'blue' },
    ],
    exam: [
      { title: 'Concepts to go back to', sub: 'From your practice quizzes', to: href('progress'), icon: 'list', tint: 'teal' },
      { title: 'Test me', sub: 'A few questions, then the right answers', to: href('practice', lectureId), icon: 'quiz', tint: 'amber' },
      { title: 'Study timer', sub: 'Rounds of study and rest', to: href('timer', lectureId), icon: 'timer', tint: 'blue' },
    ],
    start: [
      { title: 'Fifteen minutes', sub: 'One short round with the study timer', to: href('timer', lectureId), icon: 'timer', tint: 'teal' },
      reading ? { title: 'Read the summary', sub: 'About 1 minute', to: reading, icon: 'read', tint: 'amber' } : null,
      { title: 'One small question', sub: 'Dalil asks, you answer', to: tutor(t('Ask me one small question about {topic}.').replace('{topic}', about)), icon: 'talk', tint: 'blue' },
    ],
  };
  const shown = ways[why].filter((w): w is Way => w !== null);

  return (
    <div className="nx-main">
      <div className="nx-st-head">
        <Dalil holds="summary" size={110} />
        <div>
          <h1>{t('What is in the way?')}</h1>
          <p className="nx-muted" dir="auto">{[l.title, course?.title].filter(Boolean).join(', ')}</p>
        </div>
      </div>
      <div className="nx-st-reasons" role="group" aria-label={t('What is in the way?')}>
        {reasons.map(([w, label]) => (
          <button key={w} type="button" aria-pressed={why === w} onClick={() => { setWhy(w); setDrawn(false); }}>{t(label)}</button>
        ))}
      </div>
      <ul className="nx-st-ways">
        {shown.map((w) => (w.icon === 'draw' ? (
          <li key={w.title}>
            <button type="button" className="nx-st-way" aria-expanded={drawn} onClick={() => setDrawn(!drawn)}>
              <span className="nx-st-pic amber" aria-hidden="true">
                <svg viewBox="0 0 100 86" width="110" height="94" fill="none" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">{ICONS.draw}</svg>
              </span>
              <b>{t(w.title)}</b>
              <span className="nx-muted">{t(w.sub)}</span>
            </button>
          </li>
        ) : <WayCard key={w.title} way={w} />))}
      </ul>
      {why === 'get' && drawn && drawing && (
        <figure className="nx-st-drawing">
          <div aria-hidden="true" dangerouslySetInnerHTML={{ __html: drawing.replace(/#0F172A/gi, 'currentColor') }} />
          <figcaption dir="auto">{about}</figcaption>
        </figure>
      )}
      <p className="nx-muted nx-small">{t('Dalil answers from the lecture. No person has checked these answers.')}</p>
    </div>
  );
}
