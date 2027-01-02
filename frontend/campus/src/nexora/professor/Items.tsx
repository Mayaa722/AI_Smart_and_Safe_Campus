/** Assignments and exams, professor side: new and edit, the handed-in work, one student's work, the calendar. */
import { FormEvent, useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import { openFile } from '../../student/study';
import { Calendar } from '../Calendar';
import { type Comment, type GradeValue, type HandIn, type Item, kb, type Participant, type Question, type ReviewFrom, type Submission, useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { go, href } from '../router';
import { Back } from '../student/shared';
import { useInCourse } from '../Shell';
import { Empty, ErrorLine, Failed, Loading } from '../ui';
import type { ProfessorItem } from './Home';

/** Keeps the course's Assignments marked in the side menu. */
function InCourse({ id }: { id?: string }) {
  useInCourse(id, 'assignments');
  return null;
}

interface Course {
  course_id: string;
  code: string;
  title: string;
}

interface EditItem extends Item {
  course: Course;
  questions: Question[];
  has_work: boolean;
}

interface QuestionDraft {
  text: string;
  options: string[];
  correct: number;
  points: number;
}

/** A date in the browser's own time for <input type="datetime-local">, and back. */
const toLocal = (iso: string | null) => {
  if (!iso) return '';
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};
const fromLocal = (value: string) => (value ? new Date(value).toISOString() : null);

export function ItemEditor({ courseId, itemId }: { courseId?: string; itemId?: string }) {
  const { t } = usePrefs();
  const existing = useLoad<EditItem>(itemId ? `/education/professor/items/${itemId}` : null);
  const courses = useLoad<Course[]>('/education/professor/courses');
  const old = existing.data;
  const course = old?.course ?? courses.data?.find((c) => c.course_id === courseId);

  const [kind, setKind] = useState<'ASSIGNMENT' | 'EXAM'>('ASSIGNMENT');
  const [title, setTitle] = useState('');
  const [instructions, setInstructions] = useState('');
  const [due, setDue] = useState('');
  const [maxScore, setMaxScore] = useState('10');
  const [handIn, setHandIn] = useState<HandIn>('FILE');
  const [reviewFrom, setReviewFrom] = useState<ReviewFrom>('GRADES_SHOWN');
  const [questions, setQuestions] = useState<QuestionDraft[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [dropFile, setDropFile] = useState(false);
  const { busy, error, setError, run } = useAction();

  useEffect(() => {
    if (!old) return;
    setKind(old.kind);
    setTitle(old.title);
    setInstructions(old.instructions);
    setDue(toLocal(old.due_at));
    setMaxScore(String(old.max_score));
    setHandIn(old.hand_in);
    setReviewFrom(old.review_from);
    setQuestions(old.questions.map((q) => ({ text: q.text, options: q.options, correct: q.correct ?? 0, points: q.points })));
  }, [old]);

  if (existing.error) return <div className="nx-main"><Failed text={existing.error} onRetry={existing.reload} /></div>;
  if ((itemId && !old) || !courses.data) return <div className="nx-main"><Loading /></div>;
  if (!course) return <div className="nx-main"><Failed text={t('This course is not one of yours.')} /></div>;

  const exam = kind === 'EXAM';
  const how: HandIn = exam ? 'ELSEWHERE' : handIn;
  const locked = Boolean(old?.has_work);
  const questionsOk = how !== 'QUESTIONS' || (questions.length > 0 && questions.every((q) => q.text.trim() && q.options.filter((o) => o.trim()).length >= 2 && q.points > 0));
  const ready = title.trim() && due && questionsOk;

  const body = (show?: boolean) => {
    const all: Record<string, unknown> = {
      kind,
      title: title.trim(),
      instructions,
      due_at: fromLocal(due),
      hand_in: how,
      review_from: reviewFrom,
    };
    if (how !== 'QUESTIONS') all.max_score = Number(maxScore);
    if (how === 'QUESTIONS') all.questions = questions.map((q) => ({ ...q, options: q.options.filter((o) => o.trim()) }));
    if (show !== undefined) all.show = show;
    if (!old) return all;
    // only what changed: some things lock once students handed in
    const before: Record<string, unknown> = {
      title: old.title,
      instructions: old.instructions,
      due_at: old.due_at ? new Date(old.due_at).toISOString() : null,
      hand_in: old.hand_in,
      review_from: old.review_from,
      max_score: old.max_score,
      questions: old.questions.map((q) => ({ text: q.text, options: q.options, correct: q.correct, points: q.points })),
    };
    const changed: Record<string, unknown> = {};
    Object.entries(all).forEach(([k, v]) => {
      if (k === 'kind') return;
      if (k === 'show' || JSON.stringify(v) !== JSON.stringify(before[k])) changed[k] = v;
    });
    return changed;
  };

  const save = (show?: boolean) => {
    if (!ready) return setError(t('Write a title and choose a due date first.'));
    void run('save', async () => {
      const saved = old
        ? await apiFetch<Item>(`/education/professor/items/${old.item_id}`, { method: 'PATCH', body: JSON.stringify(body(show)) })
        : await apiFetch<Item>(`/education/professor/courses/${course.course_id}/items`, { method: 'POST', body: JSON.stringify(body(show)) });
      if (file) {
        const data = new FormData();
        data.append('file', file);
        await apiFetch(`/education/professor/items/${saved.item_id}/file`, { method: 'PUT', body: data });
      } else if (dropFile) {
        await apiFetch(`/education/professor/items/${saved.item_id}/file`, { method: 'DELETE' });
      }
      go('course', course.course_id, 'assignments');
    });
  };

  const remove = () => {
    if (!old || !window.confirm(t('Delete it for everyone?'))) return;
    void run('delete', async () => {
      try {
        await apiFetch(`/education/professor/items/${old.item_id}`, { method: 'DELETE' });
      } catch (err) {
        if (!window.confirm(`${(err as Error).message}. ${t('Delete it for good?')}`)) return;
        await apiFetch(`/education/professor/items/${old.item_id}?with_grades=true`, { method: 'DELETE' });
      }
      go('course', course.course_id, 'assignments');
    });
  };

  const setQ = (i: number, change: Partial<QuestionDraft>) => setQuestions(questions.map((q, j) => (j === i ? { ...q, ...change } : q)));
  const total = questions.reduce((s, q) => s + (Number(q.points) || 0), 0);

  return (
    <div className="nx-main narrow">
      <InCourse id={course.course_id} />
      <h1>{old ? `${t('Edit')}: ${old.title}` : t('New assignment')}</h1>
      {locked && <p className="nx-msg note">{t('Some students handed in already, so how they hand it in and the questions cannot change.')}</p>}

      <section className="nx-card nx-stack" style={{ gap: 18 }}>
        {!old && (
          <div className="nx-seg" role="group" aria-label={t('Assignment')}>
            <button type="button" aria-pressed={!exam} onClick={() => setKind('ASSIGNMENT')}>{t('Assignment')}</button>
            <button type="button" aria-pressed={exam} onClick={() => setKind('EXAM')}>{t('Exam')}</button>
          </div>
        )}
        <div className="nx-field">
          <label htmlFor="nx-it">{t('Title')}</label>
          <input id="nx-it" className="nx-input" dir="auto" maxLength={200} placeholder={t('For example: Assignment 3')} value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div className="nx-field">
          <label htmlFor="nx-ii">{t('What should students do?')}</label>
          <textarea id="nx-ii" className="nx-input" dir="auto" maxLength={10000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
        </div>
        <div className="nx-field">
          <label htmlFor="nx-if">{t('File, if there is one')}</label>
          {old?.file && !dropFile && !file && (
            <div className="nx-actions">
              <button type="button" className="nx-link" onClick={() => openFile(`/education/professor/items/${old.item_id}/file`, old.file!.file_name).catch(() => {})}>
                <bdi>{old.file.file_name}</bdi>
              </button>
              <button type="button" className="nx-btn quiet" onClick={() => setDropFile(true)}>{t('Remove')}</button>
            </div>
          )}
          <input id="nx-if" type="file" accept=".pdf,.doc,.docx,.ppt,.pptx,.zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
        <div className="nx-actions" style={{ alignItems: 'flex-end' }}>
          <div className="nx-field" style={{ flex: '1 1 240px' }}>
            <label htmlFor="nx-id">{t('Due date')}</label>
            <input id="nx-id" className="nx-input" type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
          </div>
          <div className="nx-field" style={{ flex: '1 1 160px' }}>
            <label htmlFor="nx-im">{t('Graded out of')}</label>
            {how === 'QUESTIONS' ? (
              <output id="nx-im" className="nx-input" style={{ display: 'flex', alignItems: 'center' }}>{total}</output>
            ) : (
              <input id="nx-im" className="nx-input" inputMode="decimal" value={maxScore} onChange={(e) => setMaxScore(e.target.value)} />
            )}
          </div>
        </div>
      </section>

      {!exam && (
        <section className="nx-card nx-stack">
          <h2 id="nx-how">{t('How do students hand it in?')}</h2>
          <div role="radiogroup" aria-labelledby="nx-how" className="nx-stack" style={{ gap: 8 }}>
            {(
              [
                ['FILE', 'Upload a file in Nexora'],
                ['QUESTIONS', 'Answer questions in Nexora'],
                ['ELSEWHERE', 'Somewhere else, like on paper'],
              ] as [HandIn, string][]
            ).map(([v, label]) => (
              <label key={v} className="nx-choice">
                <input type="radio" name="nx-how" checked={handIn === v} disabled={locked} onChange={() => setHandIn(v)} />
                <span>{t(label)}</span>
              </label>
            ))}
          </div>
        </section>
      )}

      {how === 'QUESTIONS' && (
        <section className="nx-card nx-stack">
          <h2>{t('Questions')}</h2>
          <p className="nx-muted nx-small">{t('Mark the right answer.')} {t('Nexora marks these answers for you, and you can change any grade.')}</p>
          {questions.map((q, i) => (
            <fieldset key={i} className="nx-stack" style={{ border: '1px solid var(--line)', borderRadius: 12, padding: 16, gap: 10 }} disabled={locked}>
              <legend className="nx-label" style={{ padding: '0 6px' }}>{t('Question')} {i + 1}</legend>
              <textarea className="nx-input" dir="auto" aria-label={`${t('Question')} ${i + 1}`} style={{ minHeight: 60 }} value={q.text} onChange={(e) => setQ(i, { text: e.target.value })} />
              {q.options.map((o, j) => (
                <div key={j} style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                  <input type="radio" name={`nx-right-${i}`} aria-label={`${t('Right answer')} ${j + 1}`} checked={q.correct === j} onChange={() => setQ(i, { correct: j })} style={{ width: 18, height: 18 }} />
                  <input className="nx-input" dir="auto" aria-label={`${t('Answer')} ${j + 1}`} value={o} onChange={(e) => setQ(i, { options: q.options.map((x, k) => (k === j ? e.target.value : x)) })} />
                  {q.options.length > 2 && (
                    <button type="button" className="nx-btn quiet" onClick={() => setQ(i, { options: q.options.filter((_, k) => k !== j), correct: q.correct === j ? 0 : q.correct > j ? q.correct - 1 : q.correct })}>
                      {t('Remove')}
                    </button>
                  )}
                </div>
              ))}
              <div className="nx-actions">
                {q.options.length < 8 && <button type="button" className="nx-btn quiet" onClick={() => setQ(i, { options: [...q.options, ''] })}>{t('Add an answer')}</button>}
                <label className="nx-actions" style={{ gap: 8 }}>
                  {t('Points')}
                  <input className="nx-input" inputMode="decimal" style={{ width: 80 }} value={q.points} onChange={(e) => setQ(i, { points: Number(e.target.value) || 0 })} />
                </label>
                <button type="button" className="nx-btn quiet" onClick={() => setQuestions(questions.filter((_, k) => k !== i))}>{t('Delete question')}</button>
              </div>
            </fieldset>
          ))}
          {!locked && (
            <div>
              <button type="button" className="nx-btn" onClick={() => setQuestions([...questions, { text: '', options: ['', ''], correct: 0, points: 1 }])}>
                {t('Add a question')}
              </button>
            </div>
          )}
          <p className="nx-help">{t('Right answers stay hidden until the due date, so nobody can share them early.')}</p>
        </section>
      )}

      {!exam && how !== 'ELSEWHERE' && (
        <section className="nx-card nx-stack">
          <h2 id="nx-rev">{t('When can students review their work?')}</h2>
          <div role="radiogroup" aria-labelledby="nx-rev" className="nx-stack" style={{ gap: 8 }}>
            {(
              [
                ['HANDED_IN', 'Right after', 'As soon as they hand it in'],
                ['GRADED', 'When it is graded', 'Each student, once you grade their work'],
                ['GRADES_SHOWN', 'With the grades', 'Everyone, when you show the grades'],
              ] as [ReviewFrom, string, string][]
            ).map(([v, label, help]) => (
              <label key={v} className="nx-choice">
                <input type="radio" name="nx-rev" checked={reviewFrom === v} onChange={() => setReviewFrom(v)} />
                <span>
                  <strong style={{ display: 'block', fontWeight: 600 }}>{t(label)}</strong>
                  <span className="nx-help">{t(help)}</span>
                </span>
              </label>
            ))}
          </div>
        </section>
      )}

      <ErrorLine text={error} />
      <div className="nx-actions">
        {(!old || old.draft) && (
          <>
            <button type="button" className="nx-btn main" disabled={busy !== '' || !ready} onClick={() => save(true)}>{t('Show to students')}</button>
            <button type="button" className="nx-btn" disabled={busy !== '' || !title.trim()} onClick={() => save(false)}>{t('Save as a draft')}</button>
          </>
        )}
        {old && !old.draft && (
          <button type="button" className="nx-btn main" disabled={busy !== '' || !ready} onClick={() => save()}>{t('Save changes')}</button>
        )}
        {old && <button type="button" className="nx-btn danger" disabled={busy !== ''} onClick={remove}>{t('Delete assignment')}</button>}
      </div>
      <p className="nx-muted nx-small">{ready ? t('Students see it in this course, in “Due soon” and in their calendar.') : t('Write a title and choose a due date first.')}</p>
    </div>
  );
}

// ---------- handed-in work ----------

interface WorkRow extends Participant {
  submission: Submission | null;
  grade: GradeValue | null;
}
interface Work {
  item: Item;
  course: Course;
  students: WorkRow[];
}

export function HandedIn({ itemId }: { itemId: string }) {
  const { t, tf, date, count } = usePrefs();
  const work = useLoad<Work>(`/education/professor/items/${itemId}/work`);
  const { busy, error, run } = useAction();
  if (work.error) return <div className="nx-main"><Failed text={work.error} onRetry={work.reload} /></div>;
  if (!work.data) return <div className="nx-main"><Loading /></div>;
  const { item, course, students } = work.data;
  const handed = students.filter((s) => s.submission);
  const show = (visible: boolean) => run('show', async () => { await apiFetch(`/education/professor/items/${itemId}/${visible ? 'publish' : 'unpublish'}`, { method: 'POST' }); await work.reload(); });

  return (
    <div className="nx-main">
      <InCourse id={course.course_id} />
      <div className="nx-split">
        <div>
          <h1 dir="auto">{item.title}</h1>
          <p className="nx-muted">
            {item.due_at && <>{t('Due')} {date(item.due_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })} · </>}
            {item.hand_in === 'ELSEWHERE' ? t('Handed in outside Nexora') : `${t('Handed in')}: ${tf('ofTotal', { n: handed.length, of: students.length })}`}
          </p>
        </div>
        <div className="nx-actions">
          {item.hand_in === 'FILE' && handed.length > 0 && (
            <button type="button" className="nx-btn" onClick={() => openFile(`/education/professor/items/${itemId}/files.zip`, `${item.title}.zip`).catch(() => {})}>
              {t('Download all files')}
            </button>
          )}
          {!item.draft &&
            (item.published_at ? (
              <button type="button" className="nx-btn" disabled={busy !== ''} onClick={() => show(false)}>{t('Hide them again')}</button>
            ) : (
              <button type="button" className="nx-btn main" disabled={busy !== ''} onClick={() => show(true)}>{t('Show grades to students')}</button>
            ))}
          <a className="nx-btn quiet" href={href('item-edit', itemId)}>{t('Edit')}</a>
        </div>
      </div>
      <p className={`nx-msg ${item.published_at ? 'good' : 'note'}`}>
        {item.published_at ? t('Students can see these grades.') : t('Students can’t see these grades until you show them in Grades.')}
      </p>
      <ErrorLine text={error} />
      {students.length === 0 ? (
        <Empty title={t('No students yet')} text={t('Only the students you add can see this course.')} />
      ) : (
        <div className="nx-table-wrap">
          <table className="nx-table">
            <thead>
              <tr>
                <th scope="col">{t('Name')}</th>
                <th scope="col">{t('Handed in')}</th>
                <th scope="col">{item.hand_in === 'FILE' ? t('Files') : t('Answers')}</th>
                <th scope="col" className="num">{t('Grade')}</th>
              </tr>
            </thead>
            <tbody>
              {students.map((s) => (
                <tr key={s.participant_id}>
                  <td>
                    <a href={href('work', itemId, s.participant_id)}><bdi>{s.name}</bdi></a>
                  </td>
                  <td>
                    {s.submission ? (
                      <>
                        {date(s.submission.submitted_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}
                        {s.submission.late && <span className="nx-wrong"> · {t('late')}</span>}
                      </>
                    ) : (
                      <span className="nx-muted">{t('Not handed in yet')}</span>
                    )}
                  </td>
                  <td>{s.submission ? (item.hand_in === 'FILE' ? count(s.submission.files.length, 'file') : t('Answered')) : '—'}</td>
                  <td className="num">{s.grade ? tf('outOf', { score: s.grade.score, max: item.max_score }) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="nx-muted nx-small">{t('Click a file to open it. Each student’s work is private between you and that student.')}</p>
    </div>
  );
}

interface OneWork {
  item: Item;
  course: Course;
  student: Participant;
  submission: Submission | null;
  questions: Question[];
  answers: Record<string, number>;
  grade: GradeValue | null;
  comments: Comment[];
}

export function StudentWork({ itemId, participantId }: { itemId: string; participantId: string }) {
  const { t, tf, date, count } = usePrefs();
  const one = useLoad<OneWork>(`/education/professor/items/${itemId}/work/${participantId}`);
  const all = useLoad<Work>(`/education/professor/items/${itemId}/work`);
  const [score, setScore] = useState('');
  const [feedback, setFeedback] = useState('');
  const [reply, setReply] = useState('');
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction();
  useEffect(() => {
    setScore(one.data?.grade ? String(one.data.grade.score) : '');
    setFeedback(one.data?.grade?.feedback ?? '');
    setSaved(false);
  }, [one.data]);

  if (one.error) return <div className="nx-main"><Failed text={one.error} onRetry={one.reload} /></div>;
  if (!one.data) return <div className="nx-main"><Loading /></div>;
  const w = one.data;
  const list = all.data?.students ?? [];
  const at = list.findIndex((s) => s.participant_id === participantId);
  const before = at > 0 ? list[at - 1] : null;
  const after = at >= 0 && at < list.length - 1 ? list[at + 1] : null;

  const saveGrade = (e: FormEvent) => {
    e.preventDefault();
    void run('grade', async () => {
      await apiFetch(`/education/professor/items/${itemId}/grades`, {
        method: 'PUT',
        body: JSON.stringify({ grades: [{ participant_id: participantId, score: score.trim() === '' ? null : Number(score), feedback: feedback || null }] }),
      });
      setSaved(true);
      await one.reload();
    });
  };
  const send = (e: FormEvent) => {
    e.preventDefault();
    void run('reply', async () => {
      const comments = await apiFetch<Comment[]>(`/education/professor/items/${itemId}/work/${participantId}/comments`, { method: 'POST', body: JSON.stringify({ text: reply }) });
      one.set({ ...w, comments });
      setReply('');
    });
  };

  return (
    <div className="nx-main">
      <InCourse id={all.data?.course.course_id} />
      <Back to={href('work', itemId)} label={w.item.title} />
      <div className="nx-split">
        <div>
          <h1><bdi>{w.student.name}</bdi></h1>
          <p className="nx-muted">
            <bdi>{w.item.title}</bdi> ·{' '}
            {w.submission ? `${tf('handedInAt', { date: date(w.submission.submitted_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) })}${w.submission.late ? `, ${t('late')}` : ''}` : t('Not handed in yet')}
          </p>
        </div>
        <div className="nx-actions">
          {before && <a className="nx-btn" href={href('work', itemId, before.participant_id)}>{t('Student before')}</a>}
          {after && <a className="nx-btn" href={href('work', itemId, after.participant_id)}>{t('Next student')}</a>}
        </div>
      </div>

      <div className="nx-row" style={{ alignItems: 'flex-start' }}>
        <div className="nx-stack" style={{ flex: '2 1 480px', gap: 20 }}>
          {w.submission && w.item.hand_in === 'FILE' && (
            <section className="nx-card">
              <h2 style={{ marginBottom: 6 }}>{t('Files')}</h2>
              <ul className="nx-list hair open">
                {w.submission.files.map((f) => (
                  <li key={f.file_id} className="nx-split" style={{ padding: '10px 0' }}>
                    <button type="button" className="nx-link" style={{ minHeight: 0 }} onClick={() => openFile(`/education/professor/submission-files/${f.file_id}`, f.file_name).catch(() => {})}>
                      <bdi>{f.file_name}</bdi>
                    </button>
                    <span className="nx-muted nx-small">{kb(f.size_bytes)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {w.questions.length > 0 && w.submission && (
            <ol className="nx-stack" style={{ listStyle: 'none', padding: 0, margin: 0, gap: 12 }}>
              {w.questions.map((q) => {
                const chosen = w.answers[q.question_id];
                const right = chosen === q.correct;
                return (
                  <li key={q.question_id} className="nx-card tight nx-stack" style={{ gap: 4 }}>
                    <div className="nx-split">
                      <strong dir="auto">{q.position}. {q.text}</strong>
                      <span className={right ? 'nx-right' : 'nx-wrong'}>{right ? tf('ofTotal', { n: q.points, of: q.points }) : tf('ofTotal', { n: 0, of: q.points })}</span>
                    </div>
                    <div className="nx-small">{t('Their answer')}: <bdi>{q.options[chosen] ?? '—'}</bdi></div>
                    {!right && <div className="nx-small nx-right">{t('Right answer')}: <bdi>{q.options[q.correct ?? 0]}</bdi></div>}
                  </li>
                );
              })}
            </ol>
          )}
          {!w.submission && <Empty title={t('Not handed in yet')} />}

          <section className="nx-card nx-stack">
            <h2>{t('Comments')}</h2>
            {w.comments.length === 0 && <p className="nx-muted nx-small">{t('No comments yet. When a student writes to you about this assignment, it appears here.')}</p>}
            {w.comments.map((c) => (
              <div key={c.comment_id}>
                <div className="nx-small"><strong><bdi>{c.author}</bdi></strong> <span className="nx-muted">{date(c.created_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</span></div>
                <p dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{c.text}</p>
              </div>
            ))}
            {!w.student.pending && (
              <form className="nx-stack" style={{ gap: 8 }} onSubmit={send}>
                <textarea className="nx-input" dir="auto" aria-label={t('Comments')} rows={2} maxLength={4000} value={reply} onChange={(e) => setReply(e.target.value)} />
                <div><button type="submit" className="nx-btn" disabled={!reply.trim() || busy !== ''}>{t('Send')}</button></div>
              </form>
            )}
          </section>
        </div>

        <form className="nx-card nx-stack" style={{ flex: '1 1 280px' }} onSubmit={saveGrade}>
          <h2>{t('Grade')}</h2>
          <div className="nx-field">
            <label htmlFor="nx-gs">{t('Grade')} ({t('out of')} {w.item.max_score})</label>
            <input id="nx-gs" className="nx-input" inputMode="decimal" value={score} onChange={(e) => setScore(e.target.value)} />
          </div>
          <div className="nx-field">
            <label htmlFor="nx-gf">{t('Feedback')}</label>
            <textarea id="nx-gf" className="nx-input" dir="auto" maxLength={10000} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
          </div>
          <ErrorLine text={error} />
          <div className="nx-actions">
            <button type="submit" className="nx-btn main" disabled={busy !== ''}>{t('Save changes')}</button>
            {saved && <span className="nx-right nx-small" role="status">{t('Saved')}</span>}
          </div>
          <p className="nx-muted nx-small">{w.item.published_at ? t('Students can see these grades.') : t('Students can’t see these grades until you show them in Grades.')}</p>
          {w.questions.length > 0 && <p className="nx-help">{count(w.questions.length, 'question')}</p>}
        </form>
      </div>
    </div>
  );
}

export function ProfessorCalendar() {
  const { t, date } = usePrefs();
  const items = useLoad<ProfessorItem[]>('/education/professor/items');
  if (!items.data) return <div className="nx-main">{items.error ? <ErrorLine text={items.error} /> : <Loading />}</div>;
  const entries = items.data
    .filter((i) => i.due_at)
    .map((i) => ({
      id: i.item_id,
      when: i.due_at!,
      title: i.title,
      sub: `${i.course_title}, ${date(i.due_at!, { hour: '2-digit', minute: '2-digit' })}`,
      to: href('work', i.item_id),
      note: i.draft ? t('draft, only you see it') : i.kind === 'EXAM' ? t('exam') : i.to_grade ? `${i.to_grade} ${t('to grade')}` : undefined,
      kind: i.kind,
      courseId: i.course_id,
      course: i.course_title,
    }));
  return <Calendar entries={entries} title={t('Calendar')} />;
}
