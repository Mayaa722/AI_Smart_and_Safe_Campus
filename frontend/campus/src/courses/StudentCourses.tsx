/** The student's courses: news, lectures, assignments, grades and classmates. Also the deadlines on the dashboard. */
import { ArrowLeft, BookOpen, CalendarClock, FileText, Upload } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { ErrorNote } from '../student/parts';
import { openFile, type Study } from '../student/study';
import type { Course, LectureSummary } from '../types';
import { percent, total } from './Gradebook';
import { type Announcement, Announcements, fullDate, type Grade, type GradeItem, type Submission, Tabs, useAction } from './shared';

const STUD = '/education/student';

interface MyItem extends GradeItem {
  submission: Submission | null;
  /** null = not graded, or not published yet. */
  grade: Grade | null;
}

interface CourseData {
  professors: string[];
  announcements: Announcement[];
  items: MyItem[];
  classmates: string[];
}

type Tab = 'news' | 'lectures' | 'assignments' | 'grades' | 'people';

interface Props {
  study: Study;
  courseId: string;
  onSelect: (courseId: string) => void;
  onOpenLecture: (lectureId: string) => void;
}

export function StudentCourses({ study, courseId, onSelect, onOpenLecture }: Props) {
  const open = study.courses.find((c) => c.course.course_id === courseId);
  if (open) return <CoursePage key={courseId} {...open} onBack={() => onSelect('')} onOpenLecture={onOpenLecture} />;
  return (
    <>
      <h2 className="section-title">
        <BookOpen size={18} color="#2563eb" /> My courses
      </h2>
      <ErrorNote text={study.error} />
      {study.loading && <div className="card muted">Loading…</div>}
      {!study.loading && study.courses.length === 0 && <div className="card muted">You are not in a course yet. Your professor adds you.</div>}
      <div className="grid-3">
        {study.courses.map(({ course, lectures }) => (
          <button key={course.course_id} className="card course-card" onClick={() => onSelect(course.course_id)}>
            <span className="pill pill-blue">{course.code}</span>
            <strong>{course.title}</strong>
            <span className="muted">
              {lectures.length} {lectures.length === 1 ? 'lecture' : 'lectures'}
            </span>
          </button>
        ))}
      </div>
    </>
  );
}

interface PageProps {
  course: Course;
  lectures: LectureSummary[];
  onBack: () => void;
  onOpenLecture: (lectureId: string) => void;
}

function CoursePage({ course, lectures, onBack, onOpenLecture }: PageProps) {
  const [tab, setTab] = useState<Tab>('news');
  const [data, setData] = useState<CourseData | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(() => apiFetch<CourseData>(`${STUD}/courses/${course.course_id}`).then(setData), [course.course_id]);
  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [load]);
  const grades = Object.fromEntries((data?.items ?? []).map((i) => [i.item_id, i.grade ?? undefined]));

  return (
    <>
      <div>
        <button className="link-button" onClick={onBack}>
          <ArrowLeft size={14} /> All courses
        </button>
        <h2 className="reader-title">
          {course.code}: {course.title}
        </h2>
        {data && data.professors.length > 0 && <p className="muted">Taught by {data.professors.join(', ')}</p>}
      </div>
      <Tabs<Tab>
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'news', label: 'Announcements' },
          { id: 'lectures', label: 'Lectures' },
          { id: 'assignments', label: 'Assignments' },
          { id: 'grades', label: 'Grades' },
          { id: 'people', label: 'Participants' },
        ]}
      />
      <ErrorNote text={error} />
      {tab === 'lectures' && (
        <div className="card">
          {lectures.length === 0 && <p className="muted">Nothing is published yet.</p>}
          <ul className="plain-list">
            {lectures.map((l) => (
              <li key={l.lecture_id}>
                <strong>{l.title}</strong>
                <button className="btn btn-primary btn-sm" onClick={() => onOpenLecture(l.lecture_id)}>
                  Open
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {data && tab === 'news' && <Announcements list={data.announcements} />}
      {data && tab === 'assignments' && <MyAssignments items={data.items.filter((i) => i.kind === 'ASSIGNMENT')} reload={load} />}
      {data && tab === 'grades' && (
        <div className="card">
          {data.items.length === 0 ? (
            <p className="muted">There are no exams or assignments yet.</p>
          ) : (
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th>Exam or assignment</th>
                    <th>Grade</th>
                    <th>Out of</th>
                    <th>Percentage</th>
                    <th>Feedback</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((i) => (
                    <tr key={i.item_id}>
                      <td>
                        {i.title}
                        <div className="muted">{i.due_at ? fullDate(i.due_at) : 'No date'}</div>
                      </td>
                      <td>{i.grade ? <strong>{i.grade.score}</strong> : <span className="muted">Not published yet</span>}</td>
                      <td>{i.max_score}</td>
                      <td>{i.grade && percent(total([i], { [i.item_id]: i.grade }))}</td>
                      <td className="plain-text">{i.grade?.feedback}</td>
                    </tr>
                  ))}
                  <tr>
                    <td>
                      <strong>Course total</strong>
                      <div className="muted">Only published grades count</div>
                    </td>
                    <td />
                    <td />
                    <td>
                      <strong>{percent(total(data.items, grades))}</strong>
                    </td>
                    <td />
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
      {data && tab === 'people' && (
        <div className="card">
          <h3 className="card-title">Professor</h3>
          <p>{data.professors.join(', ')}</p>
          <h3 className="card-title" style={{ marginTop: 18 }}>
            Students ({data.classmates.length})
          </h3>
          <ul className="plain-list">
            {data.classmates.map((name, i) => (
              <li key={i}>{name}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

function MyAssignments({ items, reload }: { items: MyItem[]; reload: () => Promise<void> }) {
  if (items.length === 0) return <div className="card muted">There are no assignments yet.</div>;
  return (
    <>
      {items.map((i) => (
        <Assignment key={i.item_id} item={i} reload={reload} />
      ))}
    </>
  );
}

function Assignment({ item, reload }: { item: MyItem; reload: () => Promise<void> }) {
  const [file, setFile] = useState<File | null>(null);
  const [fileField, setFileField] = useState(0);
  const { busy, error, run } = useAction();
  const work = item.submission;
  const closed = item.published_at !== null;
  const overdue = !work && item.due_at !== null && new Date(item.due_at) < new Date();
  return (
    <article className="card">
      <div className="card-head" style={{ marginBottom: 6 }}>
        <h3 className="card-title">{item.title}</h3>
        <span className={`pill ${work ? (work.late ? 'pill-warning' : 'pill-success') : overdue ? 'pill-danger' : 'pill-muted'}`}>
          {work ? (work.late ? 'Handed in late' : 'Handed in') : overdue ? 'Overdue' : 'Not handed in'}
        </span>
      </div>
      <p className="muted">
        {item.due_at ? `Due ${fullDate(item.due_at)}` : 'No due date'}, out of {item.max_score}
      </p>
      {item.instructions && <p className="plain-text">{item.instructions}</p>}
      {item.grade && (
        <div className="note">
          <p>
            Your grade: <strong>{item.grade.score}</strong> of {item.max_score}
          </p>
          {item.grade.feedback && <p className="plain-text">{item.grade.feedback}</p>}
        </div>
      )}
      {work && (
        <p style={{ margin: '12px 0' }}>
          <button className="link-button" onClick={() => run(() => openFile(`${STUD}/submissions/${work.submission_id}`, work.file_name))}>
            <FileText size={14} /> {work.file_name}
          </button>{' '}
          <span className="muted">{fullDate(work.submitted_at)}</span>
        </p>
      )}
      {closed ? (
        <p className="muted">The grades are out, so this assignment is closed.</p>
      ) : (
        <form
          className="form-row"
          style={{ marginTop: 12 }}
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              const body = new FormData();
              body.append('file', file!);
              await apiFetch(`${STUD}/items/${item.item_id}/submission`, { method: 'POST', body });
              setFile(null);
              setFileField((n) => n + 1);
              await reload();
            });
          }}
        >
          <input key={fileField} className="input" style={{ flex: '1 1 260px' }} type="file" accept=".pdf,.pptx,.docx" aria-label={`Your file for ${item.title}`} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <button className="btn btn-primary btn-sm" type="submit" disabled={!file || busy}>
            <Upload size={14} /> {busy ? 'Uploading…' : work ? 'Replace my file' : 'Hand in'}
          </button>
          <span className="muted">PDF, PowerPoint or Word, up to 50 MB</span>
        </form>
      )}
      <ErrorNote text={error} />
    </article>
  );
}

// ---------- dashboard ----------

export function Deadlines({ onOpen }: { onOpen: (courseId: string) => void }) {
  const [list, setList] = useState<(MyItem & { course_code: string })[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    apiFetch(`${STUD}/deadlines`)
      .then(setList)
      .catch((err) => setError(`Your deadlines could not be loaded. ${err.message}`));
  }, []);
  return (
    <section className="analytics" aria-label="Upcoming deadlines">
      <h2 className="section-title">
        <CalendarClock size={18} color="#2563eb" /> Upcoming deadlines
      </h2>
      <div className="card">
        <ErrorNote text={error} />
        {list?.length === 0 && <p className="muted">Nothing is due. New exam dates and assignments appear here.</p>}
        <ul className="plain-list">
          {list?.map((i) => (
            <li key={i.item_id}>
              <span>
                <strong>{i.title}</strong>
                <span className="muted" style={{ display: 'block' }}>
                  {i.course_code}, {i.kind === 'EXAM' ? 'exam on' : 'due'} {fullDate(i.due_at!)}
                </span>
              </span>
              <span className="row">
                {i.submission && <span className="pill pill-success">Handed in</span>}
                <button className="btn btn-outline btn-sm" onClick={() => onOpen(i.course_id)}>
                  Open course
                </button>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
