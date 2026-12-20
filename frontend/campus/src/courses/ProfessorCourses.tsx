/** The professor's courses: a list of courses, and one page per course with its lectures, students and grades. */
import { ArrowLeft, BookOpen, Pencil, Plus } from 'lucide-react';
import { FormEvent, useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { ErrorNote } from '../student/parts';
import type { Course, LectureSummary } from '../types';
import { Assignments, type Book, Grades } from './Gradebook';
import { Participants } from './Participants';
import { type Announcement, Announcements, Tabs, useAction } from './shared';

const PROF = '/education/professor';

interface Props {
  courses: Course[];
  courseId: string;
  onSelect: (courseId: string) => void;
  /** Loads the courses and the lectures of the other professor pages again. */
  onChanged: () => Promise<void>;
  onOpenLecture: (lectureId: string, page: 'lectures' | 'review') => void;
}

export function ProfessorCourses({ courses, courseId, onSelect, onChanged, onOpenLecture }: Props) {
  const [open, setOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const course = courses.find((c) => c.course_id === courseId);

  if (open && course) {
    return <CoursePage key={course.course_id} course={course} courses={courses} onBack={() => setOpen(false)} onChanged={onChanged} onOpenLecture={onOpenLecture} />;
  }
  return (
    <>
      <div className="card-head" style={{ marginBottom: 0 }}>
        <h2 className="section-title">
          <BookOpen size={18} color="#2563eb" /> My courses
        </h2>
        {!adding && (
          <button className="btn btn-primary btn-sm" onClick={() => setAdding(true)}>
            <Plus size={14} /> Add a course
          </button>
        )}
      </div>
      {adding && (
        <CourseForm
          button="Create course"
          onCancel={() => setAdding(false)}
          onSave={async (values) => {
            const made = await apiFetch<Course>(`${PROF}/courses`, { method: 'POST', body: JSON.stringify(values) });
            await onChanged();
            onSelect(made.course_id);
            setAdding(false);
            setOpen(true);
          }}
        />
      )}
      {courses.length === 0 && !adding && <div className="card muted">You have no courses yet. Add your first one.</div>}
      <div className="grid-3">
        {courses.map((c) => (
          <button
            key={c.course_id}
            className="card course-card"
            onClick={() => {
              onSelect(c.course_id);
              setOpen(true);
            }}
          >
            <span className="pill pill-blue">{c.code}</span>
            <strong>{c.title}</strong>
            <span className="muted">Open course</span>
          </button>
        ))}
      </div>
    </>
  );
}

function CourseForm({ course, button, onSave, onCancel }: { course?: Course; button: string; onSave: (v: { code: string; title: string }) => Promise<void>; onCancel: () => void }) {
  const [code, setCode] = useState(course?.code ?? '');
  const [title, setTitle] = useState(course?.title ?? '');
  const { busy, error, run } = useAction();
  return (
    <form
      className="card form-row"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        void run(() => onSave({ code, title }));
      }}
    >
      <div className="field" style={{ flex: '0 1 160px' }}>
        <label htmlFor="course-code">Course code</label>
        <input id="course-code" className="input" maxLength={30} placeholder="CSCI101" value={code} onChange={(e) => setCode(e.target.value)} required />
      </div>
      <div className="field" style={{ flex: '1 1 260px' }}>
        <label htmlFor="course-title">Course name</label>
        <input id="course-title" className="input" maxLength={200} placeholder="Introduction to Programming" value={title} onChange={(e) => setTitle(e.target.value)} required />
      </div>
      <button className="btn btn-primary" type="submit" disabled={busy || !code.trim() || !title.trim()}>
        {button}
      </button>
      <button className="btn btn-outline" type="button" onClick={onCancel}>
        Cancel
      </button>
      <div style={{ flexBasis: '100%' }}>
        <ErrorNote text={error} />
      </div>
    </form>
  );
}

type Tab = 'lectures' | 'participants' | 'assignments' | 'grades' | 'announcements';

interface PageProps {
  course: Course;
  courses: Course[];
  onBack: () => void;
  onChanged: () => Promise<void>;
  onOpenLecture: Props['onOpenLecture'];
}

function CoursePage({ course, courses, onBack, onChanged, onOpenLecture }: PageProps) {
  const [tab, setTab] = useState<Tab>('lectures');
  const [renaming, setRenaming] = useState(false);
  const [book, setBook] = useState<Book | null>(null);
  const [error, setError] = useState('');

  const loadBook = useCallback(
    () => apiFetch<Book>(`${PROF}/courses/${course.course_id}/gradebook`).then(setBook),
    [course.course_id],
  );
  useEffect(() => {
    loadBook().catch((err) => setError(err.message));
  }, [loadBook]);

  return (
    <>
      <div className="card-head" style={{ marginBottom: 0 }}>
        <div>
          <button className="link-button" onClick={onBack}>
            <ArrowLeft size={14} /> All courses
          </button>
          <h2 className="reader-title">
            {course.code}: {course.title}
          </h2>
        </div>
        {!renaming && (
          <button className="btn btn-outline btn-sm" onClick={() => setRenaming(true)}>
            <Pencil size={14} /> Rename course
          </button>
        )}
      </div>
      {renaming && (
        <CourseForm
          course={course}
          button="Save"
          onCancel={() => setRenaming(false)}
          onSave={async (values) => {
            await apiFetch(`${PROF}/courses/${course.course_id}`, { method: 'PUT', body: JSON.stringify(values) });
            await onChanged();
            setRenaming(false);
          }}
        />
      )}
      <Tabs<Tab>
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'lectures', label: 'Lectures' },
          { id: 'participants', label: `Participants${book ? ` (${book.participants.length})` : ''}` },
          { id: 'assignments', label: 'Assignments' },
          { id: 'grades', label: 'Exams & grades' },
          { id: 'announcements', label: 'Announcements' },
        ]}
      />
      <ErrorNote text={error} />
      {tab === 'lectures' && <CourseLectures course={course} courses={courses} onChanged={onChanged} onOpenLecture={onOpenLecture} />}
      {tab === 'participants' && book && <Participants course={course} people={book.participants} reload={loadBook} />}
      {tab === 'assignments' && book && <Assignments course={course} book={book} reload={loadBook} />}
      {tab === 'grades' && book && <Grades course={course} book={book} reload={loadBook} />}
      {tab === 'announcements' && <CourseNews courseId={course.course_id} />}
    </>
  );
}

// ---------- lectures ----------

type Lecture = LectureSummary & { hidden: boolean };

function CourseLectures({ course, courses, onChanged, onOpenLecture }: Omit<PageProps, 'onBack'>) {
  const [lectures, setLectures] = useState<Lecture[] | null>(null);
  const [title, setTitle] = useState('');
  const [target, setTarget] = useState(course.course_id);
  const [editing, setEditing] = useState('');
  const [deleting, setDeleting] = useState('');
  const [done, setDone] = useState('');
  const { busy, error, run } = useAction();

  const load = useCallback(
    () => apiFetch<Lecture[]>(`${PROF}/courses/${course.course_id}/lectures`).then(setLectures),
    [course.course_id],
  );
  useEffect(() => {
    void run(load);
  }, [load]);

  const change = (work: () => Promise<unknown>, message = '') =>
    run(async () => {
      setDone('');
      await work();
      await Promise.all([load(), onChanged()]);
      setDone(message);
    });
  const nameOf = (id: string) => courses.find((c) => c.course_id === id)?.code ?? '';

  const add = (e: FormEvent) => {
    e.preventDefault();
    void change(async () => {
      await apiFetch(`${PROF}/courses/${target}/lectures`, { method: 'POST', body: JSON.stringify({ title }) });
      setTitle('');
    }, target === course.course_id ? '' : `The lecture was added to ${nameOf(target)}.`);
  };

  const shown = lectures?.filter((l) => !l.hidden) ?? [];
  const deleted = lectures?.filter((l) => l.hidden) ?? [];
  return (
    <>
      <form className="card form-row" onSubmit={add}>
        <div className="field" style={{ flex: '1 1 240px' }}>
          <label htmlFor="lecture-title">New lecture</label>
          <input id="lecture-title" className="input" maxLength={200} placeholder="Lecture title" value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div className="field" style={{ flex: '0 1 220px' }}>
          <label htmlFor="lecture-course">In course</label>
          <select id="lecture-course" className="select" value={target} onChange={(e) => setTarget(e.target.value)}>
            {courses.map((c) => (
              <option key={c.course_id} value={c.course_id}>
                {c.code}: {c.title}
              </option>
            ))}
          </select>
        </div>
        <button className="btn btn-primary" type="submit" disabled={busy || !title.trim()}>
          <Plus size={15} /> Add lecture
        </button>
      </form>
      <ErrorNote text={error} />
      {done && <div className="note" role="status">{done}</div>}

      <div className="card">
        {lectures && shown.length === 0 && <p className="muted">This course has no lectures yet.</p>}
        <ul className="plain-list">
          {shown.map((l) => (
            <li key={l.lecture_id}>
              {editing === l.lecture_id ? (
                <LectureForm
                  lecture={l}
                  courses={courses}
                  busy={busy}
                  onCancel={() => setEditing('')}
                  onSave={(values) =>
                    change(
                      async () => {
                        await apiFetch(`${PROF}/lectures/${l.lecture_id}`, { method: 'PATCH', body: JSON.stringify(values) });
                        setEditing('');
                      },
                      values.course_id === l.course_id ? '' : `"${values.title}" was moved to ${nameOf(values.course_id)}. Its files and AI notes moved with it.`,
                    )
                  }
                />
              ) : (
                <>
                  <span>
                    <span className="muted">{l.sequence}.</span> <strong>{l.title}</strong>
                  </span>
                  {deleting === l.lecture_id ? (
                    <span className="row">
                      <span className="muted">Students will no longer see it. You can restore it later.</span>
                      <button
                        className="btn btn-danger btn-sm"
                        disabled={busy}
                        onClick={() =>
                          change(async () => {
                            await apiFetch(`${PROF}/lectures/${l.lecture_id}/hide`, { method: 'POST' });
                            setDeleting('');
                          })
                        }
                      >
                        Delete lecture
                      </button>
                      <button className="btn btn-outline btn-sm" onClick={() => setDeleting('')}>
                        Keep it
                      </button>
                    </span>
                  ) : (
                    <span className="row">
                      <button className="btn btn-outline btn-sm" onClick={() => onOpenLecture(l.lecture_id, 'lectures')}>
                        Files
                      </button>
                      <button className="btn btn-outline btn-sm" onClick={() => onOpenLecture(l.lecture_id, 'review')}>
                        AI notes
                      </button>
                      <button className="btn btn-outline btn-sm" onClick={() => setEditing(l.lecture_id)}>
                        Rename or move
                      </button>
                      <button className="btn btn-outline btn-sm" onClick={() => setDeleting(l.lecture_id)}>
                        Delete
                      </button>
                    </span>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
      </div>

      {deleted.length > 0 && (
        <details className="card">
          <summary>Deleted lectures ({deleted.length})</summary>
          <ul className="plain-list" style={{ marginTop: 12 }}>
            {deleted.map((l) => (
              <li key={l.lecture_id}>
                <span>{l.title}</span>
                <button
                  className="btn btn-outline btn-sm"
                  disabled={busy}
                  onClick={() => change(() => apiFetch(`${PROF}/lectures/${l.lecture_id}/restore`, { method: 'POST' }))}
                >
                  Restore
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

interface LectureFormProps {
  lecture: Lecture;
  courses: Course[];
  busy: boolean;
  onSave: (values: { title: string; course_id: string }) => void;
  onCancel: () => void;
}

function LectureForm({ lecture, courses, busy, onSave, onCancel }: LectureFormProps) {
  const [title, setTitle] = useState(lecture.title);
  const [courseId, setCourseId] = useState(lecture.course_id!);
  return (
    <form
      className="form-row"
      style={{ width: '100%' }}
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ title: title.trim(), course_id: courseId });
      }}
    >
      <input className="input" style={{ flex: '1 1 200px' }} aria-label="Lecture title" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
      <select className="select" style={{ flex: '0 1 220px' }} aria-label="Course" value={courseId} onChange={(e) => setCourseId(e.target.value)}>
        {courses.map((c) => (
          <option key={c.course_id} value={c.course_id}>
            {c.code}: {c.title}
          </option>
        ))}
      </select>
      <button className="btn btn-primary btn-sm" type="submit" disabled={busy || !title.trim()}>
        Save
      </button>
      <button className="btn btn-outline btn-sm" type="button" onClick={onCancel}>
        Cancel
      </button>
    </form>
  );
}

// ---------- announcements ----------

function CourseNews({ courseId }: { courseId: string }) {
  const [list, setList] = useState<Announcement[] | null>(null);
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const { busy, error, run } = useAction();
  const path = `${PROF}/courses/${courseId}/announcements`;
  const load = useCallback(() => apiFetch<Announcement[]>(path).then(setList), [path]);
  useEffect(() => {
    void run(load);
  }, [load]);
  return (
    <>
      <form
        className="card add-file"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            await apiFetch(path, { method: 'POST', body: JSON.stringify({ title, text }) });
            setTitle('');
            setText('');
            await load();
          });
        }}
      >
        <div className="field">
          <label htmlFor="news-title">Title</label>
          <input id="news-title" className="input" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="news-text">Message to the students</label>
          <textarea id="news-text" className="textarea" rows={4} maxLength={10000} value={text} onChange={(e) => setText(e.target.value)} />
        </div>
        <ErrorNote text={error} />
        <button className="btn btn-primary btn-sm" style={{ alignSelf: 'flex-start' }} type="submit" disabled={busy || !title.trim() || !text.trim()}>
          Post announcement
        </button>
      </form>
      {list && (
        <Announcements
          list={list}
          onDelete={(a) =>
            run(async () => {
              await apiFetch(`${PROF}/announcements/${a.announcement_id}`, { method: 'DELETE' });
              await load();
            })
          }
        />
      )}
    </>
  );
}
