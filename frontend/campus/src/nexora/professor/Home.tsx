/** Professor dashboard, course list, new course and course picture. */
import { useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import type { Job } from '../../components/JobBar';
import { currentJob, waitForJob } from '../../student/study';
import { CoursePicture, DRAWING_NAMES, DRAWINGS, type Drawing, DrawingSvg, drawingFor } from '../CoursePicture';
import { type CourseView, type Item, useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { go, href, withQuery } from '../router';
import { useSession } from '../Shell';
import { ErrorLine, Failed, GradTwo, Icon, Line, Loading } from '../ui';

export interface OverviewCourse extends CourseView {
  lectures: number;
  with_summary: number;
  students: number;
  last_opened_at: string | null;
}

export interface Draft {
  content_id: string;
  content_type: 'SUMMARY' | 'EXPLANATION';
  status: string;
  title: string | null;
  warnings: number;
  lecture_id: string;
  lecture: string;
  sequence: number;
  course_id: string;
  course: string;
  created_at: string;
  review_note: string | null;
}

export interface ProfessorItem extends Item {
  handed_in: number;
  graded: number;
  to_grade: number;
  students: number;
  course_code: string;
  course_title: string;
}

export interface Overview {
  courses: OverviewCourse[];
  drafts: Draft[];
  to_grade: ProfessorItem[];
}

export const useOverview = () => useLoad<Overview>('/education/professor/overview');

/** The AI request running now, followed until it ends. */
export function useRunningJob(onDone?: () => void) {
  const [job, setJob] = useState<Job | null>(null);
  useEffect(() => {
    let stopped = false;
    currentJob('GENERATE_SUMMARY', 'GENERATE_EXPLANATION', 'PROCESS_MATERIAL').then((open) => {
      if (!open || stopped) return;
      setJob(open);
      waitForJob(open.job_id, (j) => !stopped && setJob(j))
        .catch(() => {})
        .finally(() => {
          if (stopped) return;
          setJob(null);
          onDone?.();
        });
    }, () => {});
    return () => {
      stopped = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return job;
}

export const draftName = (d: { content_type: string; title: string | null; lecture: string }, t: (s: string) => string) =>
  d.content_type === 'SUMMARY' ? `${t('Summary of')} ${d.lecture}` : `${t('Explanation of')} ${d.title ?? d.lecture}`;

export function ProfessorHome() {
  const { user } = useSession();
  const { t, tf, count } = usePrefs();
  const overview = useOverview();

  if (overview.error) return <div className="nx-main"><Failed text={overview.error} onRetry={overview.reload} /></div>;
  if (!overview.data) return <div className="nx-main"><Loading /></div>;
  const { courses, drafts, to_grade } = overview.data;
  const firstDay = courses.every((c) => c.lectures === 0);
  const recent = [...courses]
    .sort((a, b) => (b.last_opened_at ?? '').localeCompare(a.last_opened_at ?? '') || a.title.localeCompare(b.title))
    .slice(0, 3);
  const grading = to_grade.reduce((n, i) => n + i.to_grade, 0);
  const hello = user.name ? tf('hello', { name: user.name }) : t('Hello');

  if (firstDay) {
    return (
      <div className="nx-main">
        <p className="nx-hello">{hello}</p>
        <section className="nx-hero">
          <h1>{t('Upload your first lecture')}</h1>
          <p>{t('Students see nothing until you approve and publish it.')}</p>
          <a className="nx-btn light" href={href('upload')}>
            <Icon.upload /> {t('Choose a lecture file')}
          </a>
          <ol style={{ margin: '8px 0 0', paddingInlineStart: 20, color: '#cbd5e1' }}>
            <li>{t('Nexora reads it: every slide, and the pictures in a PDF.')}</li>
            <li>{t('Each sentence is checked against your slides.')}</li>
            <li>{t('You decide: read the draft, then publish it or reject it.')}</li>
          </ol>
        </section>
      </div>
    );
  }

  return (
    <div className="nx-main">
      <div className="nx-split" style={{ alignItems: 'flex-end' }}>
        <div>
          <h1 dir="auto">{hello}</h1>
          {(drafts.length > 0 || grading > 0) && (
            <p className="nx-muted">
              {[drafts.length ? `${count(drafts.length, 'draft')} ${t('to review')}` : '', grading ? `${count(grading, 'student')} ${t('to grade')}` : ''].filter(Boolean).join(', ')}
            </p>
          )}
        </div>
        <a className="nx-btn main" href={href('upload')}>{t('Upload a lecture')}</a>
      </div>

      <div className="nx-row">
        <section className="nx-stack" style={{ flex: '1 1 380px', gap: 14 }}>
          <h2>{t('To review')}</h2>
          {drafts.length === 0 ? (
            <p className="nx-muted">{t('No drafts are waiting')}</p>
          ) : (
            <ul className="nx-lines">
              {drafts.map((d) => (
                <li key={d.content_id}>
                  <Line to={href('review', d.content_id)} title={d.content_type === 'SUMMARY' ? d.lecture : d.title ?? d.lecture}
                    sub={`${d.course}, ${t(d.content_type === 'SUMMARY' ? 'summary' : 'explanation')}`}
                    status={d.warnings ? count(d.warnings, 'warning') : t('No warnings')} tone={d.warnings ? 'warn' : undefined} />
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="nx-stack" style={{ flex: '1 1 380px', gap: 14 }}>
          <h2>{t('To grade')}</h2>
          {to_grade.length === 0 ? (
            <p className="nx-muted">{t('Nothing to grade right now.')}</p>
          ) : (
            <ul className="nx-lines">
              {to_grade.map((i) => (
                <li key={i.item_id}>
                  <Line to={href('work', i.item_id)} title={i.title} sub={i.course_title} status={count(i.to_grade, 'student')} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="nx-stack" style={{ gap: 14 }}>
        <h2>{t('Your courses')}</h2>
        {courses.length === 0 ? (
          <p className="nx-muted">{t('You have no course yet')}</p>
        ) : (
          <ul className="nx-lines">
            {recent.map((c) => (
              <li key={c.course_id}>
                <Line to={href('course', c.course_id)} title={c.title}
                  sub={`${c.lectures ? count(c.lectures, 'lecture') : t('No lectures yet')}, ${c.students ? count(c.students, 'student') : t('no students yet')}`} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

// ---------- all courses ----------

export function ProfessorCourses({ title = 'Your courses', toTab }: { title?: string; toTab?: string }) {
  const { t, count } = usePrefs();
  const overview = useOverview();
  if (overview.error) return <div className="nx-main"><Failed text={overview.error} onRetry={overview.reload} /></div>;
  if (!overview.data) return <div className="nx-main"><Loading /></div>;
  const { courses, drafts, to_grade } = overview.data;
  return (
    <div className="nx-main">
      <div>
        <h1>{t(title)}</h1>
        <p className="nx-muted">{t('This semester')}, {count(courses.length, 'course')}</p>
      </div>
      <ul className="nx-grid3" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        {courses.map((c) => {
          const waiting = drafts.filter((d) => d.course_id === c.course_id).length;
          const grading = to_grade.filter((i) => i.course_id === c.course_id).reduce((s, i) => s + i.to_grade, 0);
          return (
            <li key={c.course_id} className="nx-stack" style={{ gap: 6 }}>
              <a className="nx-course" href={href('course', c.course_id, toTab)}>
                <CoursePicture course={c} />
                <div>
                  <div className="nx-course-name" dir="auto">{c.title}</div>
                  <div className="nx-muted nx-small">
                    {c.lectures ? count(c.lectures, 'lecture') : t('No lectures yet')}, {c.students ? count(c.students, 'student') : t('no students yet')}
                  </div>
                  <div className="nx-small">
                    {waiting || grading
                      ? [waiting && `${t('Drafts to review')}: ${waiting}`, grading && `${t('To grade')}: ${grading}`].filter(Boolean).join(', ')
                      : t('Nothing waiting')}
                  </div>
                </div>
              </a>
              {!toTab && (
                <a className="nx-link" href={href('picture', c.course_id)} aria-label={`${t('Change picture')}: ${c.title}`}>
                  {t('Change picture')}
                </a>
              )}
            </li>
          );
        })}
        {!toTab && (
          <li>
            <a className="nx-course" href={href('new-course')}>
              <div className="nx-cover" style={{ background: 'transparent', border: '1.5px dashed var(--strong)' }}>
                <Icon.plus />
              </div>
              <div className="nx-course-name">{t('New course')}</div>
            </a>
          </li>
        )}
      </ul>
      <section className="nx-stack" style={{ gap: 14 }}>
        <h2>{t('Planned for later')}</h2>
        <div className="nx-grid3">
          <GradTwo title="Live class quizzes" text="Ask your class questions during the lecture." />
          <GradTwo title="Student analytics" text="Follow the progress of your students and the topics they find difficult." />
          <GradTwo title="Face attendance" text="See who attended each class, recorded by face recognition." />
        </div>
      </section>
    </div>
  );
}

// ---------- choosing a picture (new course and change picture) ----------

function PicturePicker({ title, value, onDrawing, file, onFile }: {
  title: string;
  value: Drawing | null;
  onDrawing: (d: Drawing | null) => void;
  file: File | null;
  onFile: (f: File | null) => void;
}) {
  const { t } = usePrefs();
  const [way, setWay] = useState<'drawing' | 'own'>(file ? 'own' : 'drawing');
  const auto = drawingFor(title || '?');
  return (
    <section className="nx-stack">
      <h2 id="nx-cover">{t('Course picture')}</h2>
      <div className="nx-seg" role="group" aria-labelledby="nx-cover">
        <button type="button" aria-pressed={way === 'drawing'} onClick={() => { setWay('drawing'); onFile(null); }}>
          {t('A drawing from Nexora')}
        </button>
        <button type="button" aria-pressed={way === 'own'} onClick={() => setWay('own')}>
          {t('Use your own picture')}
        </button>
      </div>
      {way === 'drawing' && (
        <div role="group" aria-label={t('Choose a drawing')} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: 10 }}>
          <button type="button" className="nx-option" aria-pressed={value === null} onClick={() => onDrawing(null)} style={{ flexDirection: 'column', alignItems: 'center', gap: 4, padding: 10 }}>
            <DrawingSvg drawing={auto} title={title || '?'} height={54} />
            <span className="nx-tiny">{t('Chosen from the course name')}</span>
          </button>
          {DRAWINGS.map((d) => (
            <button key={d} type="button" className="nx-option" aria-pressed={value === d} aria-label={t(DRAWING_NAMES[d])} onClick={() => onDrawing(d)} style={{ flexDirection: 'column', alignItems: 'center', gap: 4, padding: 10 }}>
              <DrawingSvg drawing={d} title={title || '?'} height={54} />
              <span className="nx-tiny">{t(DRAWING_NAMES[d])}</span>
            </button>
          ))}
        </div>
      )}
      {way === 'own' && (
        <div className="nx-field">
          <label htmlFor="nx-pic">{t('Choose a course picture')}</label>
          <input id="nx-pic" type="file" accept="image/png,image/jpeg" onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
          <span className="nx-help">{t('JPG or PNG, up to 2 MB. It fills the frame and is cut at the edges, never stretched.')}</span>
        </div>
      )}
    </section>
  );
}

function Preview({ title, drawing, file, by }: { title: string; drawing: Drawing | null; file: File | null; by: string }) {
  const { t } = usePrefs();
  const [url, setUrl] = useState('');
  useEffect(() => {
    if (!file) return setUrl('');
    const made = URL.createObjectURL(file);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);
  return (
    <section className="nx-card nx-stack" style={{ maxWidth: 380 }}>
      <h2>{t('How students will see it')}</h2>
      <div className="nx-cover">{url ? <img src={url} alt={t('Your course picture')} /> : <DrawingSvg drawing={drawing ?? drawingFor(title || '?')} title={title || '?'} height={86} />}</div>
      <div>
        <div className="nx-course-name" dir="auto">{title || t('Course name')}</div>
        <div className="nx-muted nx-small"><bdi>{by}</bdi></div>
      </div>
    </section>
  );
}

const savePicture = async (courseId: string, drawing: Drawing | null, file: File | null) => {
  if (file) {
    const body = new FormData();
    body.append('file', file);
    return apiFetch<CourseView>(`/education/professor/courses/${courseId}/picture`, { method: 'POST', body });
  }
  return apiFetch<CourseView>(`/education/professor/courses/${courseId}/picture`, { method: 'PUT', body: JSON.stringify({ picture: drawing }) });
};

export function NewCourse() {
  const { t } = usePrefs();
  const { user } = useSession();
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [made, setMade] = useState<CourseView | null>(null);
  const { busy, error, run } = useAction();

  const create = () =>
    run('create', async () => {
      const course = await apiFetch<CourseView>('/education/professor/courses', { method: 'POST', body: JSON.stringify({ code, title: name }) });
      setMade(drawing || file ? await savePicture(course.course_id, drawing, file) : course);
    });

  if (made) {
    return (
      <div className="nx-main narrow">
        <section className="nx-card nx-stack" role="status">
          <h1 dir="auto">{made.title}</h1>
          <p>{t('The course is ready. No lectures and no students yet.')}</p>
          <div className="nx-actions">
            <a className="nx-btn main" href={withQuery(href('upload'), { course: made.course_id })}>{t('Upload the first lecture')}</a>
            <a className="nx-btn" href={href('course', made.course_id, 'students')}>{t('Add students')}</a>
            <a className="nx-btn quiet" href={href('course', made.course_id)}>{t('Open the course')}</a>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="nx-main">
      <div>
        <h1>{t('New course')}</h1>
        <p className="nx-muted">{t('You can add lectures and students after you create it.')}</p>
      </div>
      <div className="nx-row" style={{ alignItems: 'flex-start' }}>
        <div className="nx-stack" style={{ flex: '2 1 480px', gap: 22 }}>
          <div className="nx-field">
            <label htmlFor="nx-cname">{t('Course name')}</label>
            <input id="nx-cname" className="nx-input" dir="auto" maxLength={200} placeholder={t('For example: Deep Learning')} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="nx-field">
            <label htmlFor="nx-ccode">{t('Course code')}</label>
            <input id="nx-ccode" className="nx-input" dir="auto" maxLength={30} placeholder="CS 401" value={code} onChange={(e) => setCode(e.target.value)} />
          </div>
          <PicturePicker title={name} value={drawing} onDrawing={setDrawing} file={file} onFile={setFile} />
        </div>
        <div style={{ flex: '1 1 300px' }}>
          <Preview title={name} drawing={drawing} file={file} by={user.name} />
        </div>
      </div>
      <ErrorLine text={error} />
      <div className="nx-actions">
        <button type="button" className="nx-btn main" disabled={!name.trim() || !code.trim() || busy !== ''} onClick={create}>
          {t('Create course')}
        </button>
        <a className="nx-btn quiet" href={href('courses')}>{t('Cancel')}</a>
      </div>
      <p className="nx-muted nx-small">{t('Only the students you add will see this course. They see a summary only after you publish it.')}</p>
    </div>
  );
}

export function ChangePicture({ courseId }: { courseId: string }) {
  const { t } = usePrefs();
  const { user } = useSession();
  const courses = useLoad<CourseView[]>('/education/professor/courses');
  const course = courses.data?.find((c) => c.course_id === courseId);
  const [drawing, setDrawing] = useState<Drawing | null | undefined>(undefined);
  const [file, setFile] = useState<File | null>(null);
  const { busy, error, run } = useAction();
  if (!courses.data) return <div className="nx-main"><Loading /></div>;
  if (!course) return <div className="nx-main"><Failed text={t('This course is not one of yours.')} /></div>;
  const current = drawing === undefined ? (course.picture && course.picture !== 'UPLOAD' ? (course.picture as Drawing) : null) : drawing;

  return (
    <div className="nx-main">
      <h1>
        {t('Change picture')}: <bdi>{course.title}</bdi>
      </h1>
      <div className="nx-row" style={{ alignItems: 'flex-start' }}>
        <div style={{ flex: '2 1 480px' }}>
          <PicturePicker title={course.title} value={current} onDrawing={setDrawing} file={file} onFile={setFile} />
        </div>
        <div style={{ flex: '1 1 300px' }}>
          {file || drawing !== undefined ? <Preview title={course.title} drawing={current} file={file} by={user.name} /> : (
            <section className="nx-card nx-stack" style={{ maxWidth: 380 }}>
              <h2>{t('How students will see it')}</h2>
              <CoursePicture course={course} />
              <div className="nx-course-name" dir="auto">{course.title}</div>
            </section>
          )}
        </div>
      </div>
      <ErrorLine text={error} />
      <div className="nx-actions">
        <button type="button" className="nx-btn main" disabled={busy !== '' || (drawing === undefined && !file)} onClick={() => run('save', async () => { await savePicture(courseId, current, file); go('courses'); })}>
          {t('Save changes')}
        </button>
        <a className="nx-btn quiet" href={href('courses')}>{t('Cancel')}</a>
      </div>
    </div>
  );
}
