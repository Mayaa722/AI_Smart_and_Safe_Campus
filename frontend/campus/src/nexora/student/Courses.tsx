/** Courses, one course with its sections (in the side menu), one lecture, and one assignment (student side). */
import { FormEvent, useEffect, useMemo, useState } from 'react';
import { apiFetch } from '../../api';
import { openFile } from '../../student/study';
import { type Announcement, type Comment, kb, type Question, type StudentItem, type Submission, useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { href, useRoute } from '../router';
import { useInCourse } from '../Shell';
import { Empty, ErrorLine, Failed, GradTwo, Icon, Line, Loading, PageTitle, useSpan, useTimeLeft } from '../ui';
import { CourseCard, useStudent } from './shared';

// ---------- all courses ----------

export function StudentCourses() {
  const { t, count } = usePrefs();
  const { courses, error } = useStudent();
  return (
    <div className="nx-main">
      <div>
        <h1>{t('Your courses')}</h1>
        {courses && <p className="nx-muted">{t('This semester')}, {count(courses.length, 'course')}</p>}
      </div>
      <ErrorLine text={error} />
      {!courses && !error && <Loading />}
      {courses?.length === 0 && <Empty title={t('You are not in a course yet')} text={t('Your professor adds you. Then your courses appear here.')} />}
      <div className="nx-grid3">
        {courses?.map((c) => (
          <CourseCard key={c.course_id} course={c} />
        ))}
      </div>
      <GradTwo title="Live class quizzes" text="Real-time in-lecture polls and participation quizzes arrive in GRAD II." />
    </div>
  );
}

// ---------- one course ----------

interface CourseData {
  professors: string[];
  announcements: Announcement[];
  items: StudentItem[];
}

interface LectureDetail {
  lecture_id: string;
  title: string;
  sequence: number;
  files: { file_id: string; file_name: string }[];
  content: { content_id: string; content_type: 'SUMMARY' | 'EXPLANATION'; title: string | null; approved_by: string | null }[];
}

export function StudentCourse({ courseId, section }: { courseId: string; section: string }) {
  const { t, count } = usePrefs();
  const { query } = useRoute();
  const pinned = query.get('item');
  const { courses, lecturesOf, progress } = useStudent();
  const course = courses?.find((c) => c.course_id === courseId);
  const data = useLoad<CourseData>(`/education/student/courses/${courseId}`);
  const lectures = lecturesOf(courseId);
  const [details, setDetails] = useState<Record<string, LectureDetail>>({});

  useEffect(() => {
    if (!lectures || section !== 'lectures') return;
    lectures.forEach((l) =>
      apiFetch<LectureDetail>(`/education/student/lectures/${l.lecture_id}`).then(
        (d) => setDetails((all) => ({ ...all, [l.lecture_id]: d })),
        () => {},
      ),
    );
  }, [lectures, section]);

  if (courses && !course) return <div className="nx-main"><Failed text={t('This course is not open to you.')} /></div>;
  if (!course || (!data.data && !data.error)) return <div className="nx-main"><Loading /></div>;

  const items = data.data?.items ?? [];
  const todo = items
    .filter((i) => i.kind === 'ASSIGNMENT' && !i.submission && !i.published_at && (!i.due_at || new Date(i.due_at) > new Date()))
    .sort((a, b) => (a.item_id === pinned ? -1 : b.item_id === pinned ? 1 : (a.due_at ?? '9').localeCompare(b.due_at ?? '9')));
  const professors = data.data?.professors ?? course.professors;
  const names: Record<string, string> = { announcements: t('Announcements'), lectures: t('Lectures'), assignments: t('Assignments'), grades: t('Grades') };
  const practisedIds = new Set((progress?.lectures ?? []).filter((l) => l.quizzes > 0).map((l) => l.lecture_id));
  const what = (d: LectureDetail | undefined) => {
    if (!d) return '';
    const explanations = d.content.filter((c) => c.content_type === 'EXPLANATION').length;
    const summary = d.content.some((c) => c.content_type === 'SUMMARY');
    return [summary ? t('Summary') : '', explanations ? count(explanations, 'explanation') : ''].filter(Boolean).join(', ');
  };

  return (
    <div className="nx-main">
      <PageTitle title={names[section] ?? names.lectures} under={[course.title, ...professors].join(', ')} />
      <ErrorLine text={data.error} />
      {section === 'lectures' &&
        (lectures === null ? (
          <Loading />
        ) : lectures.length === 0 ? (
          <Empty title={t('Nothing published yet')} text={t('Lectures appear here after your professor publishes them.')} />
        ) : (
          <ul className="nx-lines" aria-label={t('Lectures')}>
            {lectures.map((l) => (
              <li key={l.lecture_id}>
                <Line to={href('lecture', l.lecture_id)} title={`${l.sequence}. ${l.title}`} sub={what(details[l.lecture_id])}
                  status={practisedIds.has(l.lecture_id) ? t('Practised') : ''} />
              </li>
            ))}
          </ul>
        ))}
      {section === 'assignments' && (
        <div className="nx-stack" style={{ gap: 24 }}>
          {todo.map((i) => <ToDo key={i.item_id} item={i} pinned={i.item_id === pinned} />)}
          <Earlier items={items.filter((i) => !todo.includes(i))} />
          {items.length === 0 && <Empty title={t('No assignments yet')} />}
        </div>
      )}
      {section === 'grades' && <Grades items={items} />}
      {section === 'announcements' && <Announcements list={data.data?.announcements ?? []} />}
    </div>
  );
}

// ---------- one lecture ----------

export function StudentLecture({ lectureId }: { lectureId: string }) {
  const { t, tf } = usePrefs();
  const { courses } = useStudent();
  const page = useLoad<LectureDetail & { course_id: string | null }>(`/education/student/lectures/${lectureId}`);
  useInCourse(page.data?.course_id, 'lectures');
  if (page.error) return <div className="nx-main"><Failed text={page.error} onRetry={page.reload} /></div>;
  if (!page.data) return <div className="nx-main"><Loading /></div>;
  const l = page.data;
  const course = courses?.find((c) => c.course_id === l.course_id);
  const summary = l.content.find((c) => c.content_type === 'SUMMARY');
  const explanations = l.content.filter((c) => c.content_type === 'EXPLANATION');
  const reading = (id: string) => `${href('reading', lectureId)}?content=${encodeURIComponent(id)}`;
  const file = l.files[0];
  return (
    <div className="nx-main">
      <PageTitle over={tf('lectureNo', { n: l.sequence })} title={l.title} />
      <div className="nx-tiles">
        {summary && (
          <a className="nx-tile main" href={reading(summary.content_id)}>
            <b>{t('Read the summary')}</b>
            <span>{t('About 1 minute')}</span>
          </a>
        )}
        <a className={`nx-tile${summary ? '' : ' main'}`} href={href('tutor', lectureId)}>
          <b>{t('Ask the tutor')}</b>
          <span>{t('About this lecture')}</span>
        </a>
        <a className="nx-tile" href={href('practice', lectureId)}>
          <b>{t('Practice quiz')}</b>
          <span>{t('3 to 15 questions')}</span>
        </a>
        <a className="nx-tile" href={href('timer', lectureId)}>
          <b>{t('Study timer')}</b>
          <span>{t('Rounds of study and rest')}</span>
        </a>
      </div>
      <section className="nx-stack" style={{ gap: 14 }}>
        <h2>{t('Also in this lecture')}</h2>
        <ul className="nx-lines">
          {explanations.map((e) => (
            <li key={e.content_id}>
              <Line to={reading(e.content_id)} title={e.title || t('Explanation')} sub={t('Explanation. About 1 minute to read.')} />
            </li>
          ))}
          {file && (
            <li>
              <Line onClick={() => openFile(`/education/student/files/${file.file_id}`, file.file_name).catch(() => {})} title={t('Lecture file')}
                sub={course?.professors.length ? tf('slidesFrom', { name: course.professors[0] }) : file.file_name} />
            </li>
          )}
        </ul>
      </section>
      <p className="nx-muted nx-small">
        {summary?.approved_by ? tf('reviewedBy', { name: summary.approved_by }) : !summary ? t('No summary is published for this lecture yet.') : ''}
      </p>
    </div>
  );
}

function ToDo({ item, pinned }: { item: StudentItem; pinned: boolean }) {
  const { t, tf, date } = usePrefs();
  const left = useTimeLeft(item.due_at);
  const span = useSpan();
  return (
    <section className="nx-card nx-split" aria-label={t('To do')} style={pinned ? { borderColor: 'var(--link)' } : undefined}>
      <div style={{ display: 'flex', gap: 18, alignItems: 'center' }}>
        {item.due_at && (
          <div className="nx-day">
            <b>{date(item.due_at, { day: 'numeric' })}</b>
            <span>{date(item.due_at, { month: 'short' })}</span>
          </div>
        )}
        <div>
          <h2 dir="auto">{item.title}</h2>
          <p className="nx-muted nx-small">
            {left !== null && left > 0 ? `${tf('daysLeft', { time: span(left) })}, ` : ''}
            {t('not handed in yet')}
          </p>
        </div>
      </div>
      <a className="nx-btn main" href={href('assignment', item.item_id)}>
        {t('Open assignment')}
      </a>
    </section>
  );
}

function Earlier({ items }: { items: StudentItem[] }) {
  const { t } = usePrefs();
  const status = useStatus();
  if (!items.length) return null;
  return (
    <section className="nx-card">
      <h2 style={{ marginBottom: 8 }}>{t('Earlier')}</h2>
      <ul className="nx-list hair open">
        {items.map((i) => (
          <li key={i.item_id} className="nx-split">
            <div>
              <div dir="auto" style={{ fontWeight: 600 }}>{i.title}</div>
              <div className="nx-muted nx-small">{status(i)}</div>
            </div>
            <a className="nx-link" href={href('assignment', i.item_id)}>
              {i.submission ? t('Review my work') : t('Open')}
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** One line about a piece of work: handed in, graded, the grade when it is shown. */
function useStatus() {
  const { t, tf, date } = usePrefs();
  return (i: StudentItem) => {
    if (i.kind === 'EXAM') return i.grade ? `${t('Exam')}, ${tf('outOf', { score: i.grade.score, max: i.max_score })}` : i.due_at ? `${t('Exam')}, ${date(i.due_at)}` : t('Exam');
    if (i.grade) return `${t('Graded')}, ${tf('outOf', { score: i.grade.score, max: i.max_score })}`;
    if (i.graded) return t('Graded. The grade appears when your professor shows the grades.');
    if (i.submission) return `${tf('handedInAt', { date: date(i.submission.submitted_at) })}${i.submission.late ? `, ${t('late')}` : ''}`;
    if (i.hand_in === 'ELSEWHERE') return t('Handed in outside Nexora');
    return t('Not handed in');
  };
}

function Grades({ items }: { items: StudentItem[] }) {
  const { t, tf } = usePrefs();
  const shown = items.filter((i) => i.grade);
  if (!shown.length) return <Empty title={t('No grades yet')} text={t('A grade appears here when your professor shows the grades.')} />;
  const got = shown.reduce((s, i) => s + (i.grade?.score ?? 0), 0);
  const max = shown.reduce((s, i) => s + i.max_score, 0);
  return (
    <div className="nx-stack" style={{ gap: 18 }}>
      <div className="nx-card tight">
        <div style={{ fontFamily: 'Cairo', fontWeight: 700, fontSize: 30 }}>{tf('outOf', { score: round(got), max: round(max) })}</div>
        <div className="nx-muted">{t('Your total so far')}</div>
      </div>
      <div className="nx-table-wrap">
        <table className="nx-table">
          <thead>
            <tr>
              <th scope="col">{t('Graded work')}</th>
              <th scope="col" className="num">{t('Your grade')}</th>
              <th scope="col" className="num">{t('Out of')}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((i) => (
              <tr key={i.item_id}>
                <th scope="row" style={{ textAlign: 'start', fontWeight: 500, padding: '14px 16px' }}>
                  <a href={href('assignment', i.item_id)} dir="auto">{i.title}</a>
                  {i.grade?.feedback && <div className="nx-muted nx-small" dir="auto">{i.grade.feedback}</div>}
                </th>
                <td className="num">{i.grade?.score}</td>
                <td className="num">{i.max_score}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const round = (n: number) => Math.round(n * 100) / 100;

function Announcements({ list }: { list: Announcement[] }) {
  const { t, tf, date } = usePrefs();
  if (!list.length) return <Empty title={t('No announcements yet')} />;
  return (
    <ul className="nx-list" style={{ listStyle: 'none' }}>
      {list.map((a) => (
        <li key={a.announcement_id} className="nx-stack" style={{ gap: 6 }}>
          <h2 dir="auto" style={{ fontSize: 19 }}>{a.title}</h2>
          <p className="nx-muted nx-small">
            <bdi>{tf('postedBy', { name: a.posted_by, date: date(a.posted_at, { day: 'numeric', month: 'short', year: 'numeric' }) })}</bdi>
          </p>
          <p dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{a.text}</p>
        </li>
      ))}
    </ul>
  );
}

// ---------- one assignment ----------

interface ItemPage extends StudentItem {
  course: { course_id: string; code: string; title: string };
  questions: Question[];
  answers: Record<string, number>;
  review_open: boolean;
  right_answers_shown: boolean;
  comments: Comment[];
}

const ACCEPT = '.pdf,.doc,.docx,.ppt,.pptx,.zip';

export function StudentAssignment({ itemId }: { itemId: string }) {
  const { t, tf, date } = usePrefs();
  const page = useLoad<ItemPage>(`/education/student/items/${itemId}`);
  const left = useTimeLeft(page.data?.due_at);
  const span = useSpan();
  useInCourse(page.data?.course.course_id, 'assignments');

  if (page.error) return <div className="nx-main"><Failed text={page.error} onRetry={page.reload} /></div>;
  if (!page.data) return <div className="nx-main"><Loading /></div>;
  const item = page.data;
  const passed = left !== null && left < 0;
  const closed = Boolean(item.published_at) || (passed && Boolean(item.submission));

  let time = '';
  if (item.submission && item.due_at) {
    const diff = new Date(item.due_at).getTime() - new Date(item.submission.submitted_at).getTime();
    time = diff >= 0 ? tf('early', { time: span(diff) }) : tf('late', { time: span(diff) });
  } else if (left !== null) time = left > 0 ? tf('daysLeft', { time: span(left) }) : tf('late', { time: span(left) });

  return (
    <div className="nx-main narrow">
      <PageTitle title={item.title} under={item.course.title} />
      <section className="nx-card nx-stack">
        <div className="nx-actions" style={{ gap: '6px 28px' }}>
          {item.due_at && (
            <span>
              <strong>{t('Due')}:</strong> {date(item.due_at, { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}
            </span>
          )}
          <span className="nx-muted">
            {t('Graded out of')} {item.max_score}
          </span>
        </div>
        {item.instructions && <p dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{item.instructions}</p>}
        {item.file && (
          <button type="button" className="nx-link" onClick={() => openFile(`/education/student/items/${itemId}/file`, item.file!.file_name).catch(() => {})}>
            {t('Open')} <bdi style={{ marginInlineStart: 6 }}>{item.file.file_name}</bdi>
          </button>
        )}
      </section>

      {item.kind === 'ASSIGNMENT' && (
        <section className="nx-card" aria-label={t('Status of your work')} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 16 }}>
          <Fact label={t('Your work')} value={item.submission ? t('Handed in') : item.hand_in === 'ELSEWHERE' ? t('Handed in outside Nexora') : t('Not handed in yet')} />
          <Fact
            label={t('Grade')}
            value={item.grade ? tf('outOf', { score: item.grade.score, max: item.max_score }) : item.graded ? t('Graded, not shown yet') : t('Not graded yet')}
          />
          {time && <Fact label={t('Time')} value={time} />}
        </section>
      )}

      {item.grade?.feedback && (
        <section className="nx-card">
          <h2 style={{ marginBottom: 6 }}>{t('Feedback')}</h2>
          <p dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{item.grade.feedback}</p>
        </section>
      )}

      {item.kind === 'ASSIGNMENT' && item.hand_in === 'FILE' && <FileHandIn item={item} closed={closed} onDone={page.reload} />}
      {item.kind === 'ASSIGNMENT' && item.hand_in === 'QUESTIONS' && <Answers item={item} closed={closed || passed} onDone={page.reload} />}
      {item.kind === 'ASSIGNMENT' && item.hand_in === 'ELSEWHERE' && (
        <p className="nx-msg note">{t('Hand this in the way your professor explained. Nothing is handed in here.')}</p>
      )}

      <Comments item={item} onChange={(comments) => page.set({ ...item, comments })} />
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="nx-muted nx-small">{label}</div>
      <div style={{ fontWeight: 600 }}>{value}</div>
    </div>
  );
}

function FileHandIn({ item, closed, onDone }: { item: ItemPage; closed: boolean; onDone: () => void }) {
  const { t, tf, date } = usePrefs();
  const [picked, setPicked] = useState<File[] | null>(null);
  const { busy, error, run } = useAction();
  const files = item.submission?.files ?? [];
  const add = (list: FileList | null) => list && setPicked((old) => [...(old ?? []), ...Array.from(list)].slice(0, 10));

  const send = () =>
    run('send', async () => {
      const body = new FormData();
      picked!.forEach((f) => body.append('files', f));
      await apiFetch<Submission>(`/education/student/items/${item.item_id}/submission`, { method: 'POST', body });
      setPicked(null);
      onDone();
    });

  return (
    <section className="nx-card nx-stack" aria-label={t('Your files')}>
      <div className="nx-split">
        <h2>{t('Your files')}</h2>
        {item.submission && (
          <span role="status" className="nx-muted nx-small">
            {tf('handedInAt', { date: date(item.submission.submitted_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) })}
            {item.submission.late && `, ${t('late')}`}
          </span>
        )}
      </div>

      {picked === null && files.length > 0 && (
        <ul className="nx-list hair open">
          {files.map((f) => (
            <li key={f.file_id} className="nx-split" style={{ padding: '10px 0' }}>
              <button type="button" className="nx-link" style={{ minHeight: 0 }} onClick={() => openFile(`/education/student/submission-files/${f.file_id}`, f.file_name).catch(() => {})}>
                <bdi>{f.file_name}</bdi>
              </button>
              <span className="nx-muted nx-small">{kb(f.size_bytes)}</span>
            </li>
          ))}
        </ul>
      )}

      {picked !== null && (
        <ul className="nx-list hair open">
          {picked.map((f, i) => (
            <li key={`${f.name}${i}`} className="nx-split" style={{ padding: '10px 0' }}>
              <bdi>{f.name}</bdi>
              <button type="button" className="nx-btn quiet" aria-label={`${t('Remove')} ${f.name}`} onClick={() => setPicked(picked.filter((_, j) => j !== i))}>
                {t('Remove')}
              </button>
            </li>
          ))}
        </ul>
      )}

      {!closed && (picked !== null || files.length === 0) && (
        <label className="nx-choice" style={{ alignItems: 'center', borderStyle: 'dashed' }}>
          <Icon.upload />
          <span>
            <strong style={{ display: 'block' }}>{picked?.length ? t('Add a file') : t('Choose files')}</strong>
            <span className="nx-help">{t('PDF, Word, PowerPoint or ZIP. You can add more than one.')}</span>
          </span>
          <input type="file" multiple accept={ACCEPT} className="sr" onChange={(e) => { add(e.target.files); e.target.value = ''; }} />
        </label>
      )}
      <ErrorLine text={error} />
      <div className="nx-actions">
        {picked !== null && picked.length > 0 && (
          <button type="button" className="nx-btn main" disabled={busy !== ''} onClick={send}>
            {busy ? t('Handing in…') : t('Hand in')}
          </button>
        )}
        {picked !== null && files.length > 0 && (
          <button type="button" className="nx-btn" onClick={() => setPicked(null)}>
            {t('Cancel')}
          </button>
        )}
        {picked === null && files.length > 0 && !closed && (
          <button type="button" className="nx-btn" onClick={() => setPicked([])}>
            {t('Change my files')}
          </button>
        )}
      </div>
      <p className="nx-muted nx-small">
        {closed ? t('This assignment is closed, so your files cannot change.') : t('You can change your files until the due date. Only you and your professor can see them.')}
      </p>
    </section>
  );
}

function Answers({ item, closed, onDone }: { item: ItemPage; closed: boolean; onDone: () => void }) {
  const { t, tf, count } = usePrefs();
  const [chosen, setChosen] = useState<Record<string, number>>({});
  const { busy, error, run } = useAction();
  const done = Boolean(item.submission);
  const answers = done ? item.answers : chosen;
  const left = item.questions.length - Object.keys(chosen).length;

  const send = () => {
    if (!window.confirm(t('Hand in your answers? They cannot change afterwards.'))) return;
    void run('send', async () => {
      await apiFetch(`/education/student/items/${item.item_id}/answers`, { method: 'POST', body: JSON.stringify({ answers: chosen }) });
      onDone();
    });
  };

  const when = { HANDED_IN: t('now'), GRADED: t('after it is graded'), GRADES_SHOWN: t('when the grades are shown') }[item.review_from];

  return (
    <div className="nx-stack" style={{ gap: 20 }}>
      {done && (
        <section className="nx-msg good" role="status">
          <strong>{t('Handed in')}</strong>
          {!item.review_open && <p>{tf('reviewOpens', { when })}</p>}
          {item.review_open && !item.right_answers_shown && <p>{t('The right answers appear after the due date.')}</p>}
        </section>
      )}
      {(!done || item.review_open) && (
        <ol className="nx-stack" style={{ listStyle: 'none', padding: 0, margin: 0, gap: 20 }}>
          {item.questions.map((q) => (
            <li key={q.question_id} className="nx-card nx-stack" style={{ gap: 10 }}>
              <div className="nx-split">
                <h2 dir="auto" style={{ fontSize: 18 }}>
                  {q.position}. <AiInline text={q.text} />
                </h2>
                <span className="nx-muted nx-small">{count(q.points, 'point')}</span>
              </div>
              {q.options.map((o, i) => {
                const mine = answers[q.question_id] === i;
                const right = item.right_answers_shown && q.correct === i;
                return (
                  <button
                    key={i}
                    type="button"
                    dir="auto"
                    className="nx-option"
                    aria-pressed={mine}
                    disabled={done || closed}
                    onClick={() => setChosen({ ...chosen, [q.question_id]: i })}
                    style={done ? { cursor: 'default' } : undefined}
                  >
                    <span style={{ flex: 1 }}>
                      <AiInline text={o} />
                    </span>
                    {done && mine && <span className="nx-small nx-muted">{t('Your answer')}</span>}
                    {right && <span className="nx-small nx-right">{t('Right answer')}</span>}
                  </button>
                );
              })}
            </li>
          ))}
        </ol>
      )}
      {!done && !closed && (
        <div className="nx-actions">
          <button type="button" className="nx-btn main" disabled={left > 0 || busy !== ''} onClick={send}>
            {t('Hand in')}
          </button>
          <span className="nx-muted nx-small">{left > 0 ? `${count(left, 'question')} ${t('left to answer')}` : t('Answers cannot change after you hand them in.')}</span>
        </div>
      )}
      {!done && closed && <p className="nx-msg note">{t('The due date has passed, so this can no longer be handed in.')}</p>}
      <ErrorLine text={error} />
    </div>
  );
}

/** A question or an answer: text people wrote, which can hold a formula. */
const AiInline = ({ text }: { text: string }) => <bdi>{text}</bdi>;

function Comments({ item, onChange }: { item: ItemPage; onChange: (c: Comment[]) => void }) {
  const { t, date } = usePrefs();
  const [open, setOpen] = useState(item.comments.length > 0);
  const [text, setText] = useState('');
  const { busy, error, run } = useAction();
  const send = (e: FormEvent) => {
    e.preventDefault();
    void run('send', async () => {
      onChange(await apiFetch<Comment[]>(`/education/student/items/${item.item_id}/comments`, { method: 'POST', body: JSON.stringify({ text }) }));
      setText('');
    });
  };
  const sorted = useMemo(() => item.comments, [item.comments]);
  return (
    <section className="nx-card nx-stack">
      <h2>
        <button type="button" className="nx-plain" style={{ fontSize: 'inherit', fontWeight: 'inherit', padding: 0, color: 'var(--ink)' }} aria-expanded={open} onClick={() => setOpen(!open)}>
          {t('Comments')} ({sorted.length}) <Icon.down />
        </button>
      </h2>
      {open && (
        <>
          {sorted.map((c) => (
            <div key={c.comment_id}>
              <div className="nx-small">
                <strong><bdi>{c.author}</bdi></strong> <span className="nx-muted">{date(c.created_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</span>
              </div>
              <p dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{c.text}</p>
            </div>
          ))}
          <form className="nx-stack" onSubmit={send} style={{ gap: 8 }}>
            <div className="nx-field">
              <label htmlFor="nx-comment">{t('Write to your professor about this assignment')}</label>
              <textarea id="nx-comment" className="nx-input" dir="auto" rows={2} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />
            </div>
            <ErrorLine text={error} />
            <div>
              <button type="submit" className="nx-btn" disabled={!text.trim() || busy !== ''}>
                {t('Send')}
              </button>
            </div>
          </form>
        </>
      )}
    </section>
  );
}

