/** What several student pages need: the courses with their lectures, and the student's own practice results. */
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { apiFetch } from '../../api';
import type { CourseView, Lecture, Progress } from '../data';
import { usePrefs } from '../prefs';
import { href } from '../router';
import { CoursePicture } from '../CoursePicture';
import { Icon, Pencil } from '../ui';

export interface StudentCourse extends CourseView {
  professors: string[];
  lectures: number;
  last_opened_at: string | null;
}

export interface OwnFile {
  lecture_id: string;
  title: string;
  file: {
    material_id: string;
    file_name: string;
    size_bytes: number;
    status: 'UPLOADED' | 'PROCESSING' | 'READY' | 'FAILED';
    failure_reason: string | null;
    uploaded_at: string;
  };
}

interface StudentData {
  courses: StudentCourse[] | null;
  progress: Progress | null;
  error: string;
  reload: () => void;
  /** The lectures of one course, loaded once. */
  lecturesOf: (courseId: string) => Lecture[] | null;
  ownFiles: OwnFile[] | null;
  reloadOwn: () => Promise<void>;
}

const Ctx = createContext<StudentData | null>(null);
export const useStudent = () => useContext(Ctx)!;

export function StudentDataProvider({ children }: { children: ReactNode }) {
  const [courses, setCourses] = useState<StudentCourse[] | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [lectures, setLectures] = useState<Record<string, Lecture[]>>({});
  const [ownFiles, setOwnFiles] = useState<OwnFile[] | null>(null);
  const [error, setError] = useState('');

  const reload = useCallback(() => {
    apiFetch<StudentCourse[]>('/education/student/courses').then(setCourses, (e) => setError(e.message));
    apiFetch<Progress>('/education/student/progress').then(setProgress, () => {});
  }, []);
  const reloadOwn = useCallback(() => apiFetch<OwnFile[]>('/education/student/own-files').then(setOwnFiles), []);
  useEffect(() => {
    reload();
    reloadOwn().catch(() => {});
    const again = () => reload();
    window.addEventListener('nx-progress-changed', again);
    return () => window.removeEventListener('nx-progress-changed', again);
  }, [reload, reloadOwn]);

  const asked = useMemo(() => new Set<string>(), []);
  const lecturesOf = useCallback(
    (courseId: string) => {
      if (!lectures[courseId] && !asked.has(courseId)) {
        asked.add(courseId);
        apiFetch<Lecture[]>(`/education/student/courses/${courseId}/lectures`).then(
          (list) => setLectures((all) => ({ ...all, [courseId]: list })),
          () => asked.delete(courseId),
        );
      }
      return lectures[courseId] ?? null;
    },
    [lectures, asked],
  );

  return <Ctx.Provider value={{ courses, progress, error, reload, lecturesOf, ownFiles, reloadOwn }}>{children}</Ctx.Provider>;
}

/** Tell the dashboard and the course cards that a quiz was handed in. */
export const progressChanged = () => window.dispatchEvent(new Event('nx-progress-changed'));

/** Lectures of the course that have at least one practice quiz. */
export function practised(course: StudentCourse, progress: Progress | null) {
  return (progress?.lectures ?? []).filter((l) => l.course_id === course.course_id && l.quizzes > 0).length;
}

export function CourseCard({ course }: { course: StudentCourse }) {
  const { t, tf } = usePrefs();
  const { progress } = useStudent();
  const done = Math.min(practised(course, progress), course.lectures);
  const name = course.title;
  return (
    <a className="nx-course" href={href('course', course.course_id)}>
      <CoursePicture course={course} />
      <div className="nx-stack" style={{ gap: 8 }}>
        <div>
          <div className="nx-course-name" dir="auto">{name}</div>
          {course.professors.length > 0 && (
            <div className="nx-muted nx-small" dir="auto">
              {course.professors.join(', ')}
            </div>
          )}
        </div>
        {course.lectures > 0 && (
          <Pencil part={done / course.lectures} label={`${name}: ${tf('ofTotal', { n: done, of: course.lectures })}`} />
        )}
        <div className="nx-muted nx-small">
          {course.lectures === 0
            ? t('Nothing published yet')
            : done === 0
              ? t('No practice yet')
              : tf('practised', { n: done, of: course.lectures })}
        </div>
      </div>
    </a>
  );
}

/** A dated line: the day in big numbers, the title, and where it belongs. */
export function DueLine({ to, when, title, sub }: { to: string; when: string | null; title: string; sub: string }) {
  const { date } = usePrefs();
  return (
    <a className="nx-due" href={to}>
      <div className="nx-day">
        {when ? (
          <>
            <b>{date(when, { day: 'numeric' })}</b>
            <span>{date(when, { month: 'short' })}</span>
          </>
        ) : (
          <span>—</span>
        )}
      </div>
      <div style={{ minWidth: 0 }}>
        <div className="t" dir="auto" style={{ fontWeight: 600 }}>{title}</div>
        <div className="nx-muted nx-small" dir="auto">{sub}</div>
      </div>
      <Icon.next />
    </a>
  );
}

export function Back({ to, label }: { to: string; label: string }) {
  return (
    <a className="nx-back" href={to}>
      <Icon.back /> <span dir="auto">{label}</span>
    </a>
  );
}

/** "Today", "Yesterday" or the date. */
export function useDay() {
  const { t, date } = usePrefs();
  return (iso: string) => {
    const d = new Date(iso);
    const today = new Date();
    const yesterday = new Date(Date.now() - 86_400_000);
    if (d.toDateString() === today.toDateString()) return t('Today');
    if (d.toDateString() === yesterday.toDateString()) return t('Yesterday');
    return date(iso);
  };
}
