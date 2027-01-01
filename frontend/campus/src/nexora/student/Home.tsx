/** The student dashboard (student-home): what to study next, what is due, and the three courses opened last. */
import { useSession } from '../Shell';
import { useLoad, type StudentItem } from '../data';
import { usePrefs } from '../prefs';
import { href } from '../router';
import { ErrorLine, Loading } from '../ui';
import { PencilPath } from './PencilPath';
import { CourseCard, useStudent } from './shared';

export function StudentHome() {
  const { user } = useSession();
  const { t, tf } = usePrefs();
  const { courses, progress, error } = useStudent();
  const due = useLoad<StudentItem[]>('/education/student/deadlines');

  const next = progress?.review.find((r) => r.can_open);
  const recent = [...(courses ?? [])]
    .sort((a, b) => (b.last_opened_at ?? '').localeCompare(a.last_opened_at ?? '') || a.title.localeCompare(b.title))
    .slice(0, 3);
  const firstLecture = recent[0] ? href('course', recent[0].course_id) : href('courses');

  return (
    <div className="nx-main">
      <p className="nx-hello">{user.name ? tf('hello', { name: user.name }) : t('Hello')}</p>
      <ErrorLine text={error} />

      <PencilPath next={next ? { title: tf('reviewNext', { topic: next.topic }), to: href('reading', next.lecture_id), button: t('Read the section') } : null} due={due.data} loading={due.loading} error={due.error} courses={(courses ?? []).map((c) => c.course_id)} firstDay={!next && (progress?.review.length ?? 0) === 0} firstLecture={firstLecture} />

      <section className="nx-stack" style={{ gap: 18 }}>
        <h2>{t('Your courses')}</h2>
        {!courses && <Loading />}
        {courses?.length === 0 && <p className="nx-muted">{t('You are not in a course yet. Your professor adds you.')}</p>}
        <div className="nx-grid3">
          {recent.map((c) => (
            <CourseCard key={c.course_id} course={c} />
          ))}
        </div>
      </section>

    </div>
  );
}
