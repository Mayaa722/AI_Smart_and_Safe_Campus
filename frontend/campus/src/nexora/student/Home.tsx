/** The student dashboard (student-home): what to study next, what is due, the courses, and what was published. */
import { useSession } from '../Shell';
import { useLoad, type StudentItem } from '../data';
import { usePrefs } from '../prefs';
import { href, withQuery } from '../router';
import { ErrorLine, GradTwo, Loading } from '../ui';
import { CourseCard, DueLine, useDay, useStudent } from './shared';

interface Published {
  content_id: string;
  content_type: 'SUMMARY' | 'EXPLANATION';
  title: string | null;
  lecture_id: string;
  lecture: string;
  course_id: string;
  course: string;
  published_at: string;
  approved_by: string | null;
}

export function StudentHome() {
  const { user } = useSession();
  const { t, tf } = usePrefs();
  const day = useDay();
  const { courses, progress, error } = useStudent();
  const due = useLoad<StudentItem[]>('/education/student/deadlines');
  const published = useLoad<Published[]>('/education/student/published');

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
              <a className="nx-btn ghost" href={withQuery(href('practice', next.lecture_id), { topic: next.topic })}>
                <span dir="auto">{tf('quizOn', { topic: next.topic })}</span>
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
          <div className="nx-split" style={{ marginBottom: 8 }}>
            <h2>{t('Due soon')}</h2>
            <a className="nx-link" href={href('calendar')}>
              {t('Calendar')}
            </a>
          </div>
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
        <div className="nx-split">
          <h2>{t('Your courses')}</h2>
          {courses && courses.length > 3 && (
            <a className="nx-link" href={href('courses')}>
              {tf('seeAllCourses', { n: courses.length })}
            </a>
          )}
        </div>
        {!courses && <Loading />}
        {courses?.length === 0 && <p className="nx-muted">{t('You are not in a course yet. Your professor adds you.')}</p>}
        <div className="nx-grid3">
          {recent.map((c) => (
            <CourseCard key={c.course_id} course={c} />
          ))}
        </div>
      </section>

      <section className="nx-card nx-split">
        <div>
          <h2>{t('Study from your own files')}</h2>
          <p className="nx-muted">{t('Add a lecture, an article or your notes. Then summarise it, ask about it, or practise.')}</p>
        </div>
        <a className="nx-btn" href={href('material')}>
          {t('My material')}
        </a>
      </section>

      <section className="nx-card">
        <h2 style={{ marginBottom: 8 }}>{t('Newly published')}</h2>
        {published.error && <ErrorLine text={published.error} />}
        {published.data?.length === 0 && (
          <p className="nx-muted">{t('Summaries and explanations appear here after a professor approves them.')}</p>
        )}
        <ul className="nx-list hair open">
          {published.data?.slice(0, 5).map((p) => (
            <li key={p.content_id} className="nx-split">
              <div style={{ minWidth: 0 }}>
                <a className="nx-link" style={{ minHeight: 0 }} href={withQuery(href('reading', p.lecture_id), { content: p.content_id })}>
                  <span dir="auto">
                    {p.content_type === 'SUMMARY' ? `${t('Summary')}: ${p.lecture}` : `${t('Explanation')}: ${p.title ?? p.lecture}`}
                  </span>
                </a>
                <div className="nx-muted nx-small" dir="auto">
                  {p.approved_by ? tf('approvedBy', { course: p.course, name: p.approved_by }) : p.course}
                </div>
              </div>
              <span className="nx-muted nx-small">{day(p.published_at)}</span>
            </li>
          ))}
        </ul>
        {published.data && published.data.length > 0 && (
          <p className="nx-ai-line" style={{ marginTop: 12 }}>
            {t('Written by AI and checked against the slides before a professor approved it.')}
          </p>
        )}
      </section>

      <GradTwo title="Live class quizzes" text="Real-time in-lecture polls and participation quizzes arrive in GRAD II." />
    </div>
  );
}
