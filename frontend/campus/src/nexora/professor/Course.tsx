/** One course, professor side: Lectures, Assignments, Students, Grades and Announcements. */
import { FormEvent, useEffect, useMemo, useState } from 'react';
import { apiFetch } from '../../api';
import { CoursePicture } from '../CoursePicture';
import { type Announcement, type Content, type CourseView, type GradeValue, type Item, type Lecture, type Material, type Participant, type Submission, useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { href, useRoute, withQuery } from '../router';
import { Back } from '../student/shared';
import { Empty, ErrorLine, Failed, Loading, Tabs } from '../ui';
import type { ProfessorItem } from './Home';

type Tab = 'lectures' | 'assignments' | 'students' | 'grades' | 'announcements';

export interface Book {
  items: Item[];
  participants: (Participant & { grades: Record<string, GradeValue>; submissions: Record<string, Submission>; last_opened_at: string | null })[];
}

interface LectureDetail extends Lecture {
  materials: Material[];
  content: Content[];
}

export function ProfessorCourse({ courseId }: { courseId: string }) {
  const { t, count } = usePrefs();
  const { parts } = useRoute();
  const tab = (['lectures', 'assignments', 'students', 'grades', 'announcements'].includes(parts[2]) ? parts[2] : 'lectures') as Tab;
  const courses = useLoad<CourseView[]>('/education/professor/courses');
  const course = courses.data?.find((c) => c.course_id === courseId);
  const lectures = useLoad<Lecture[]>(`/education/professor/courses/${courseId}/lectures`);
  const book = useLoad<Book>(`/education/professor/courses/${courseId}/gradebook`);

  if (courses.error) return <div className="nx-main"><Failed text={courses.error} onRetry={courses.reload} /></div>;
  if (!courses.data) return <div className="nx-main"><Loading /></div>;
  if (!course) return <div className="nx-main"><Failed text={t('This course is not one of yours.')} /></div>;
  const shown = (lectures.data ?? []).filter((l) => !l.hidden);
  const students = book.data?.participants.length ?? 0;

  return (
    <div className="nx-main wide">
      <Back to={href('courses')} label={t('All courses')} />
      <div className="nx-split">
        <div style={{ display: 'flex', gap: 22, alignItems: 'center' }}>
          <div style={{ width: 150 }}>
            <CoursePicture course={course} height={84} />
          </div>
          <div>
            <h1 dir="auto">{course.title}</h1>
            <p className="nx-muted">
              <bdi>{course.code}</bdi> · {count(shown.length, 'lecture')}, {count(students, 'student')}
            </p>
          </div>
        </div>
        <div className="nx-actions">
          {tab === 'lectures' && (
            <>
              <a className="nx-btn" href={withQuery(href('draft'), { course: courseId })}>{t('New draft')}</a>
              <a className="nx-btn main" href={withQuery(href('upload'), { course: courseId })}>{t('Upload a lecture')}</a>
            </>
          )}
          {tab === 'assignments' && <a className="nx-btn main" href={href('item-new', courseId)}>{t('New assignment')}</a>}
        </div>
      </div>
      <Tabs<Tab>
        label={course.title}
        value={tab}
        onChange={(id) => (window.location.hash = href('course', courseId, id))}
        tabs={[
          { id: 'lectures', label: t('Lectures') },
          { id: 'assignments', label: t('Assignments') },
          { id: 'students', label: t('Students') },
          { id: 'grades', label: t('Grades') },
          { id: 'announcements', label: t('Announcements') },
        ]}
      />
      <div role="tabpanel" className="nx-stack" style={{ gap: 24 }}>
        {tab === 'lectures' && <Lectures courseId={courseId} lectures={lectures} />}
        {tab === 'assignments' && <Assignments courseId={courseId} />}
        {tab === 'students' && <Students courseId={courseId} book={book} />}
        {tab === 'grades' && <Grades book={book} />}
        {tab === 'announcements' && <Announcements courseId={courseId} />}
      </div>
    </div>
  );
}

// ---------- lectures ----------

function Lectures({ courseId, lectures }: { courseId: string; lectures: ReturnType<typeof useLoad<Lecture[]>> }) {
  const { t, count } = usePrefs();
  const [details, setDetails] = useState<Record<string, LectureDetail>>({});
  const { error, run } = useAction();
  useEffect(() => {
    lectures.data?.forEach((l) =>
      apiFetch<LectureDetail>(`/education/professor/lectures/${l.lecture_id}`).then((d) => setDetails((all) => ({ ...all, [l.lecture_id]: d })), () => {}),
    );
  }, [lectures.data]);

  if (lectures.error) return <Failed text={lectures.error} onRetry={lectures.reload} />;
  if (!lectures.data) return <Loading />;
  const shown = lectures.data.filter((l) => !l.hidden);
  const hidden = lectures.data.filter((l) => l.hidden);
  const act = (id: string, action: 'hide' | 'restore') => run(action, async () => { await apiFetch(`/education/professor/lectures/${id}/${action}`, { method: 'POST' }); await lectures.reload(); });

  const summary = (d?: LectureDetail) => {
    if (!d) return '…';
    const s = d.content.filter((c) => c.content_type === 'SUMMARY');
    if (s.some((c) => c.status === 'PUBLISHED')) return t('Published');
    const draft = s.find((c) => c.status === 'VALIDATED' || c.status === 'APPROVED');
    if (draft) return draft.warnings.length ? `${t('New draft')}, ${count(draft.warnings.length, 'warning')}` : t('New draft');
    if (d.materials.some((m) => m.status === 'PROCESSING')) return t('Reading the file');
    if (d.materials.some((m) => m.status === 'FAILED')) return t('File not read');
    return t('None');
  };
  const explanations = (d?: LectureDetail) => {
    if (!d) return '…';
    const e = d.content.filter((c) => c.content_type === 'EXPLANATION');
    const pub = e.filter((c) => c.status === 'PUBLISHED').length;
    const todo = e.filter((c) => c.status === 'VALIDATED' || c.status === 'APPROVED').length;
    if (!pub && !todo) return t('None');
    return [pub && `${pub} ${t('published')}`, todo && `${todo} ${t('to review')}`].filter(Boolean).join(', ');
  };
  const waiting = (d?: LectureDetail) => d?.content.find((c) => c.status === 'VALIDATED' || c.status === 'APPROVED');

  return (
    <>
      <ErrorLine text={error} />
      {shown.length === 0 ? (
        <Empty title={t('No lectures yet')} text={t('Upload the first one. Students see nothing until you approve and publish it.')}>
          <a className="nx-btn main" href={withQuery(href('upload'), { course: courseId })}>{t('Upload a lecture')}</a>
        </Empty>
      ) : (
        <div className="nx-table-wrap">
          <table className="nx-table">
            <thead>
              <tr>
                <th scope="col">{t('Lecture')}</th>
                <th scope="col">{t('Summary')}</th>
                <th scope="col">{t('Explanations')}</th>
                <th scope="col">{t('Actions')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((l) => {
                const d = details[l.lecture_id];
                const draft = waiting(d);
                return (
                  <tr key={l.lecture_id}>
                    <th scope="row" style={{ textAlign: 'start', fontWeight: 500, padding: '14px 16px' }}>
                      {l.sequence}. <bdi>{l.title}</bdi>
                    </th>
                    <td>{summary(d)}</td>
                    <td>{explanations(d)}</td>
                    <td>
                      <div className="nx-actions" style={{ gap: 4 }}>
                        {draft ? (
                          <a className="nx-btn quiet" href={href('review', draft.content_id)}>{t('Review')}</a>
                        ) : (
                          <a className="nx-btn quiet" href={href('lecture', l.lecture_id)}>{t('Open')}</a>
                        )}
                        <button type="button" className="nx-btn quiet" onClick={() => act(l.lecture_id, 'hide')}>{t('Hide')}</button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {hidden.length > 0 && (
        <section className="nx-card">
          <h2>{t('Hidden lectures')}</h2>
          <p className="nx-muted nx-small">{t('Students can’t see these. Restoring one brings back everything published in it.')}</p>
          <ul className="nx-list hair open">
            {hidden.map((l) => (
              <li key={l.lecture_id} className="nx-split">
                <bdi>{l.title}</bdi>
                <button type="button" className="nx-btn" onClick={() => act(l.lecture_id, 'restore')}>{t('Restore')}</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="nx-card">
        <h2 style={{ marginBottom: 6 }}>{t('Later in this course')}</h2>
        <ul className="nx-list hair open">
          {['Live class quizzes', 'Face attendance', 'Student analytics'].map((x) => (
            <li key={x} className="nx-split nx-muted">
              <span>{t(x)}</span>
              <span className="nx-soon-tag">{t('Coming soon · GRAD II')}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

// ---------- assignments ----------

export function useReviewWords() {
  const { t } = usePrefs();
  return { HANDED_IN: t('Right after'), GRADED: t('When it is graded'), GRADES_SHOWN: t('With the grades') } as const;
}

function Assignments({ courseId }: { courseId: string }) {
  const { t, tf, date } = usePrefs();
  const items = useLoad<ProfessorItem[]>('/education/professor/items');
  const review = useReviewWords();
  if (items.error) return <Failed text={items.error} onRetry={items.reload} />;
  if (!items.data) return <Loading />;
  const mine = items.data.filter((i) => i.course_id === courseId);
  if (!mine.length)
    return (
      <Empty title={t('No assignments yet')} text={t('New assignments appear here and in the students’ “Due soon”.')}>
        <a className="nx-btn main" href={href('item-new', courseId)}>{t('New assignment')}</a>
      </Empty>
    );
  return (
    <div className="nx-table-wrap">
      <table className="nx-table">
        <thead>
          <tr>
            <th scope="col">{t('Assignment')}</th>
            <th scope="col">{t('Due')}</th>
            <th scope="col" className="num">{t('Out of')}</th>
            <th scope="col">{t('Handed in')}</th>
            <th scope="col">{t('Status')}</th>
            <th scope="col">{t('Students can review')}</th>
            <th scope="col">{t('Actions')}</th>
          </tr>
        </thead>
        <tbody>
          {mine.map((i) => (
            <tr key={i.item_id}>
              <th scope="row" style={{ textAlign: 'start', fontWeight: 500, padding: '14px 16px' }}>
                <bdi>{i.title}</bdi>
                {i.kind === 'EXAM' && <span className="nx-muted"> · {t('Exam')}</span>}
              </th>
              <td>{i.due_at ? date(i.due_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—'}</td>
              <td className="num">{i.max_score}</td>
              <td>{i.hand_in === 'ELSEWHERE' ? t('Outside Nexora') : tf('ofTotal', { n: i.handed_in, of: i.students })}</td>
              <td>{i.draft ? t('Draft, only you see it') : i.published_at ? t('Grades shown') : t('Shown to students')}</td>
              <td>{i.kind === 'EXAM' ? '—' : review[i.review_from]}</td>
              <td>
                <div className="nx-actions" style={{ gap: 4 }}>
                  <a className="nx-btn quiet" href={href('work', i.item_id)}>{t('Open work')}</a>
                  <a className="nx-btn quiet" href={href('item-edit', i.item_id)}>{t('Edit')}</a>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------- students ----------

function Students({ courseId, book }: { courseId: string; book: ReturnType<typeof useLoad<Book>> }) {
  const { t, date } = usePrefs();
  const [form, setForm] = useState({ student_number: '', name: '', email: '' });
  const [find, setFind] = useState('');
  const { busy, error, run } = useAction();
  const [done, setDone] = useState('');

  const add = (e: FormEvent) => {
    e.preventDefault();
    void run('add', async () => {
      const res = await apiFetch<{ errors?: { problem: string }[] }>(`/education/professor/courses/${courseId}/participants`, { method: 'POST', body: JSON.stringify(form) });
      if (res?.errors?.length) throw new Error(res.errors[0].problem);
      setForm({ student_number: '', name: '', email: '' });
      await book.reload();
    });
  };
  const upload = (file: File | undefined) =>
    file &&
    run('import', async () => {
      const body = new FormData();
      body.append('file', file);
      const res = await apiFetch<any>(`/education/professor/courses/${courseId}/participants/import`, { method: 'POST', body });
      setDone(`${t('Students added')}: ${res.added}. ${t('Changed')}: ${res.updated}.${res.errors?.length ? ` ${t('Not added')}: ${res.errors.map((x: any) => `${t('line')} ${x.line} (${x.problem})`).join('; ')}` : ''}`);
      await book.reload();
    });
  const remove = (p: Participant) => {
    if (!window.confirm(`${t('Remove')} ${p.name}?`)) return;
    void run('remove', async () => {
      await apiFetch(`/education/professor/participants/${p.participant_id}`, { method: 'DELETE' });
      await book.reload();
    });
  };

  const people = (book.data?.participants ?? []).filter((p) => !find || `${p.name} ${p.student_number} ${p.email}`.toLowerCase().includes(find.toLowerCase()));

  return (
    <>
      <form className="nx-card nx-stack" onSubmit={add}>
        <h2>{t('Add a student')}</h2>
        <div className="nx-actions" style={{ alignItems: 'flex-end' }}>
          <div className="nx-field" style={{ flex: '1 1 160px' }}>
            <label htmlFor="nx-sn">{t('Student ID')}</label>
            <input id="nx-sn" className="nx-input" required maxLength={100} value={form.student_number} onChange={(e) => setForm({ ...form, student_number: e.target.value })} />
          </div>
          <div className="nx-field" style={{ flex: '2 1 200px' }}>
            <label htmlFor="nx-sname">{t('Name')}</label>
            <input id="nx-sname" className="nx-input" dir="auto" required maxLength={200} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </div>
          <div className="nx-field" style={{ flex: '2 1 220px' }}>
            <label htmlFor="nx-semail">{t('Email')}</label>
            <input id="nx-semail" className="nx-input" type="email" required maxLength={300} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </div>
          <button type="submit" className="nx-btn main" disabled={busy !== ''}>{t('Add')}</button>
        </div>
        <label className="nx-help">
          {t('Or add a list from Excel or CSV:')}{' '}
          <input type="file" accept=".csv,.xlsx" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ''; }} />
        </label>
        {done && <p className="nx-msg good" role="status">{done}</p>}
        <ErrorLine text={error} />
      </form>

      {book.error && <Failed text={book.error} onRetry={book.reload} />}
      {book.data && book.data.participants.length === 0 && <Empty title={t('No students yet')} text={t('Only the students you add can see this course.')} />}
      {book.data && book.data.participants.length > 0 && (
        <>
          <div className="nx-field" style={{ maxWidth: 360 }}>
            <label htmlFor="nx-find">{t('Find a student')}</label>
            <input id="nx-find" className="nx-input" dir="auto" value={find} onChange={(e) => setFind(e.target.value)} />
          </div>
          <div className="nx-table-wrap">
            <table className="nx-table">
              <thead>
                <tr>
                  <th scope="col">{t('Name')}</th>
                  <th scope="col">{t('Student ID')}</th>
                  <th scope="col">{t('Email')}</th>
                  <th scope="col">{t('Last opened the course')}</th>
                  <th scope="col"><span className="sr">{t('Actions')}</span></th>
                </tr>
              </thead>
              <tbody>
                {people.map((p) => (
                  <tr key={p.participant_id}>
                    <td><bdi>{p.name}</bdi>{p.pending && <span className="nx-muted nx-small"> · {t('no account yet')}</span>}</td>
                    <td><bdi>{p.student_number}</bdi></td>
                    <td><bdi>{p.email}</bdi></td>
                    <td>{p.last_opened_at ? date(p.last_opened_at) : '—'}</td>
                    <td><button type="button" className="nx-btn quiet" onClick={() => remove(p)}>{t('Remove')}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {people.length === 0 && <p className="nx-muted">{t('No student has that name in this course.')}</p>}
        </>
      )}
    </>
  );
}

// ---------- grades ----------

function Grades({ book }: { book: ReturnType<typeof useLoad<Book>> }) {
  const { t } = usePrefs();
  const items = (book.data?.items ?? []).filter((i) => !i.draft);
  const [itemId, setItemId] = useState('');
  const item = items.find((i) => i.item_id === itemId) ?? items[0];
  const [edits, setEdits] = useState<Record<string, { score: string; feedback: string }>>({});
  const { busy, error, run } = useAction();
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    setEdits({});
    setSaved(false);
  }, [item?.item_id]);

  const rows = useMemo(() => book.data?.participants ?? [], [book.data]);
  if (book.error) return <Failed text={book.error} onRetry={book.reload} />;
  if (!book.data) return <Loading />;
  if (!item) return <Empty title={t('No grades yet')} text={t('Grades appear here after you make an assignment.')} />;
  if (!rows.length) return <Empty title={t('No students yet')} text={t('Only the students you add can see this course.')} />;

  const value = (pid: string) => edits[pid] ?? { score: rows.find((r) => r.participant_id === pid)?.grades[item.item_id]?.score?.toString() ?? '', feedback: rows.find((r) => r.participant_id === pid)?.grades[item.item_id]?.feedback ?? '' };
  const save = () =>
    run('save', async () => {
      const grades = Object.entries(edits).map(([participant_id, v]) => ({ participant_id, score: v.score.trim() === '' ? null : Number(v.score), feedback: v.feedback || null }));
      if (grades.length) await apiFetch(`/education/professor/items/${item.item_id}/grades`, { method: 'PUT', body: JSON.stringify({ grades }) });
      setEdits({});
      setSaved(true);
      await book.reload();
    });
  const show = (visible: boolean) => run('show', async () => { await apiFetch(`/education/professor/items/${item.item_id}/${visible ? 'publish' : 'unpublish'}`, { method: 'POST' }); await book.reload(); });
  const graded = rows.filter((r) => r.grades[item.item_id]).length;

  return (
    <>
      <div className="nx-seg" role="group" aria-label={t('Assignment')}>
        {items.map((i) => (
          <button key={i.item_id} type="button" aria-pressed={i.item_id === item.item_id} onClick={() => setItemId(i.item_id)}>
            <bdi>{i.title}</bdi>
          </button>
        ))}
      </div>
      <div className={`nx-msg ${item.published_at ? 'good' : 'note'}`} role="status">
        {item.published_at
          ? t('Students can see these grades.')
          : graded === rows.length
            ? t('Everyone is graded. Students still can’t see these grades.')
            : t('Grade everyone, then show the grades. Students can’t see them yet.')}
      </div>
      <div className="nx-table-wrap">
        <table className="nx-table">
          <thead>
            <tr>
              <th scope="col">{t('Name')}</th>
              <th scope="col">{t('Handed in')}</th>
              <th scope="col" className="num">{t('Grade')} / {item.max_score}</th>
              <th scope="col">{t('Feedback')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => {
              const v = value(p.participant_id);
              return (
                <tr key={p.participant_id}>
                  <td><bdi>{p.name}</bdi></td>
                  <td>{p.submissions[item.item_id] ? t('Handed in') : '—'}</td>
                  <td className="num">
                    <input className="nx-input" inputMode="decimal" aria-label={`${t('Grade')}: ${p.name}`} value={v.score} onChange={(e) => setEdits({ ...edits, [p.participant_id]: { ...v, score: e.target.value } })} />
                  </td>
                  <td>
                    <input className="nx-input" dir="auto" aria-label={`${t('Feedback')}: ${p.name}`} value={v.feedback} onChange={(e) => setEdits({ ...edits, [p.participant_id]: { ...v, feedback: e.target.value } })} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <ErrorLine text={error} />
      <div className="nx-actions">
        <button type="button" className="nx-btn main" disabled={busy !== '' || !Object.keys(edits).length} onClick={save}>{t('Save changes')}</button>
        {item.published_at ? (
          <button type="button" className="nx-btn" disabled={busy !== ''} onClick={() => show(false)}>{t('Hide them again')}</button>
        ) : (
          <button type="button" className="nx-btn" disabled={busy !== '' || Object.keys(edits).length > 0} onClick={() => show(true)}>{t('Show grades to students')}</button>
        )}
        {saved && <span className="nx-right nx-small" role="status">{t('Saved')}</span>}
      </div>
      <p className="nx-muted nx-small">{t('Students count only the grades you have shown. Practice quizzes and tutor chats are private to each student, so they never appear here.')}</p>
    </>
  );
}

// ---------- announcements ----------

function Announcements({ courseId }: { courseId: string }) {
  const { t, date } = usePrefs();
  const list = useLoad<Announcement[]>(`/education/professor/courses/${courseId}/announcements`);
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const { busy, error, run } = useAction();
  const post = (e: FormEvent) => {
    e.preventDefault();
    void run('post', async () => {
      await apiFetch(`/education/professor/courses/${courseId}/announcements`, { method: 'POST', body: JSON.stringify({ title, text }) });
      setTitle('');
      setText('');
      await list.reload();
    });
  };
  const remove = (id: string) => {
    if (!window.confirm(t('Delete for everyone?'))) return;
    void run('del', async () => { await apiFetch(`/education/professor/announcements/${id}`, { method: 'DELETE' }); await list.reload(); });
  };
  return (
    <>
      <form className="nx-card nx-stack" onSubmit={post}>
        <h2>{t('New announcement')}</h2>
        <div className="nx-field">
          <label htmlFor="nx-at">{t('Title')}</label>
          <input id="nx-at" className="nx-input" dir="auto" required maxLength={200} placeholder={t('For example: No lecture on Sunday')} value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div className="nx-field">
          <label htmlFor="nx-am">{t('Message')}</label>
          <textarea id="nx-am" className="nx-input" dir="auto" required maxLength={10000} value={text} onChange={(e) => setText(e.target.value)} />
        </div>
        <ErrorLine text={error} />
        <div>
          <button type="submit" className="nx-btn main" disabled={busy !== '' || !title.trim() || !text.trim()}>{t('Post announcement')}</button>
        </div>
      </form>
      {list.data?.length === 0 && <p className="nx-muted">{t('Nothing posted yet.')}</p>}
      <ul className="nx-list" style={{ listStyle: 'none' }}>
        {list.data?.map((a) => (
          <li key={a.announcement_id} className="nx-stack" style={{ gap: 6 }}>
            <div className="nx-split">
              <h3 dir="auto">{a.title}</h3>
              <button type="button" className="nx-btn quiet" onClick={() => remove(a.announcement_id)}>{t('Delete')}</button>
            </div>
            <p className="nx-muted nx-small">{t('Posted')} {date(a.posted_at, { day: 'numeric', month: 'short', year: 'numeric' })}</p>
            <p dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{a.text}</p>
          </li>
        ))}
      </ul>
    </>
  );
}
