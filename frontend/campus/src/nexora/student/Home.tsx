/** The student dashboard (student-home): what to study next, what is due, and the three courses opened last. */
import { useSession } from '../Shell';
import { useLoad, type StudentItem } from '../data';
import { usePrefs } from '../prefs';
import { href, withQuery } from '../router';
import { ErrorLine, Loading } from '../ui';
import { CourseCard, DueLine, useStudent } from './shared';

export function StudentHome() {
  const { user } = useSession();
  const { t, tf } = usePrefs();
  const { courses, progress, error } = useStudent();
  const due = useLoad<StudentItem[]>('/education/student/deadlines');

  const next = progress?.review.find((r) => r.can_open);
  const recent = [...(courses ?? [])]
    .sort((a, b) => (b.last_opened_at ?? '').localeCompare(a.last_opened_at ?? '') || a.title.localeCompare(b.title))
    .slice(0, 3);
  const open = (due.data ?? []).filter((i) => !i.submission).slice(0, 4);

  return (
    <div className="nx-main">
      <p className="nx-hello">{user.name ? tf('hello', { name: user.name }) : t('Hello')}</p>
      <ErrorLine text={error} />

      <div className="nx-row">
        {next ? (
          <section className="nx-hero">
            <h1 dir="auto">{tf('reviewNext', { topic: next.topic })}</h1>
            <p dir="auto">{tf('missedTopic', { lecture: next.lecture, topic: next.topic })}</p>
            <div className="nx-actions">
              <a className="nx-btn light" href={href('reading', next.lecture_id)}>
                {t('Read the section')}
              </a>
            </div>
          </section>
        ) : (
          <section className="nx-hero">
            <h1>{t('Start with one lecture')}</h1>
            <p>{t('Take a short practice quiz. It shows you what to read again, and only you can see the result.')}</p>
            <a className="nx-btn light" href={href('courses')}>
              {t('Choose a lecture')}
            </a>
          </section>
        )}

        <section className="nx-card" style={{ flex: '1 1 320px' }}>
          <h2 style={{ marginBottom: 8 }}>{t('Due soon')}</h2>
          {due.error && <ErrorLine text={due.error} />}
          {due.loading && !due.data && <Loading />}
          {due.data && open.length === 0 && <p className="nx-muted">{t('Nothing is due this week.')}</p>}
          <ol className="nx-list open" style={{ listStyle: 'none' }}>
            {open.map((i) => (
              <li key={i.item_id} style={{ padding: 0, border: 0 }}>
                <DueLine to={withQuery(href('course', i.course_id, 'assignments'), { item: i.item_id })} when={i.due_at} title={i.title} sub={i.course_title ?? ''} />
              </li>
            ))}
          </ol>
        </section>
      </div>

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
