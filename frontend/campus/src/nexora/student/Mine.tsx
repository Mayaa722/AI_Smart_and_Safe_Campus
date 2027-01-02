/** My progress, my calendar and my material: the student's own, private pages. */
import { useEffect } from 'react';
import { apiFetch } from '../../api';
import { Calendar } from '../Calendar';
import { Dalil } from '../Dalil';
import { kb, type StudentItem, useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { href, withQuery } from '../router';
import { Empty, ErrorLine, Icon, Loading } from '../ui';
import { useStudent } from './shared';
import { StudyStrokes } from './Timer';
import { StudyDays } from './StudyDays';

export function MyProgress() {
  const { t, tf, date } = usePrefs();
  const { progress, courses } = useStudent();
  if (!progress) return <div className="nx-main"><Loading /></div>;
  const review = progress.review.filter((r) => r.can_open);
  const courseOf = (lectureId: string) => {
    const l = progress.lectures.find((x) => x.lecture_id === lectureId);
    return l?.own ? t('My material') : courses?.find((c) => c.course_id === l?.course_id)?.title ?? '';
  };

  return (
    <div className="nx-main">
      <div className="nx-st-head">
        <Dalil holds="practised" size={96} />
        <div>
        <h1>{review.length ? `${t('Concepts to go back to')}: ${review.length}` : t('Nothing to go back to yet')}</h1>
        <p className="nx-muted">
          {progress.totals.quizzes
            ? `${t('From your practice quizzes')} (${progress.totals.quizzes}). ${t('Only you can see this page.')}`
            : t('Take a practice quiz. Then this page shows what to read again. Only you can see it.')}
        </p>
        </div>
      </div>

      {review.length > 0 && (
        <ol className="nx-list" style={{ listStyle: 'none' }}>
          {review.map((r) => (
            <li key={`${r.lecture_id}${r.topic}`} className="nx-split">
              <div style={{ minWidth: 0 }}>
                <div dir="auto" style={{ fontWeight: 600, fontSize: 18 }}>{r.topic}</div>
                <div className="nx-muted nx-small" dir="auto">
                  {courseOf(r.lecture_id)}
                  {courseOf(r.lecture_id) && ', '}
                  {r.lecture}
                </div>
              </div>
              <div className="nx-actions">
                <span aria-hidden="true" style={{ display: 'inline-flex', gap: 4 }}>
                  {Array.from({ length: r.answered }, (_, i) => (
                    <span key={i} style={{ width: 10, height: 10, borderRadius: '50%', background: i < r.correct ? 'var(--bar)' : 'var(--line)' }} />
                  ))}
                </span>
                <span className="nx-small">{tf('ofTotal', { n: r.correct, of: r.answered })} {t('right')}</span>
                <a className="nx-link" href={href('reading', r.lecture_id)}>{t('Read the section')}</a>
                <a className="nx-link" href={withQuery(href('practice', r.lecture_id), { topic: r.topic })}>{t('Practise again')}</a>
              </div>
            </li>
          ))}
        </ol>
      )}

      <section className="nx-stack">
        <h2>{t('Quizzes you took')}</h2>
        {progress.quizzes.length === 0 ? (
          <Empty title={t('No practice yet')}>
            <a className="nx-btn main" href={href('practice')}>
              {t('Practice quiz')}
            </a>
          </Empty>
        ) : (
          <div className="nx-table-wrap">
            <table className="nx-table">
              <thead>
                <tr>
                  <th scope="col">{t('Quiz')}</th>
                  <th scope="col">{t('Date')}</th>
                  <th scope="col" className="num">{t('Score')}</th>
                  <th scope="col"><span className="sr">{t('Result')}</span></th>
                </tr>
              </thead>
              <tbody>
                {[...progress.quizzes].reverse().map((q) => (
                  <tr key={q.attempt_id}>
                    <td dir="auto">{q.lecture}</td>
                    <td>{date(q.submitted_at)}</td>
                    <td className="num">{q.percent}%</td>
                    <td><a href={href('result', q.attempt_id)}>{t('See my result')}</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <StudyDays />

      <StudyStrokes />
    </div>
  );
}

export function StudentCalendar() {
  const { t, date } = usePrefs();
  const items = useLoad<StudentItem[]>('/education/student/items');
  if (!items.data) return <div className="nx-main">{items.error ? <ErrorLine text={items.error} /> : <Loading />}</div>;
  const entries = items.data
    .filter((i) => i.due_at)
    .map((i) => ({
      id: i.item_id,
      when: i.due_at!,
      title: i.title,
      sub: `${i.course_title ?? ''}, ${date(i.due_at!, { hour: '2-digit', minute: '2-digit' })}`,
      to: i.kind === 'EXAM' ? href('course', i.course_id, 'assignments') : href('assignment', i.item_id),
      note: i.kind === 'EXAM' ? t('exam') : i.submission ? t('handed in') : t('to hand in'),
      kind: i.kind,
      courseId: i.course_id,
      course: i.course_title ?? i.course_code ?? '',
    }));
  return <Calendar entries={entries} title={t('Calendar')} />;
}

export function MyMaterial() {
  const { t, date, count } = usePrefs();
  const { ownFiles, reloadOwn } = useStudent();
  const { busy, error, run } = useAction();
  const waiting = (ownFiles ?? []).some((f) => f.file.status === 'PROCESSING' || f.file.status === 'UPLOADED');

  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => void reloadOwn().catch(() => {}), 3000);
    return () => clearInterval(timer);
  }, [waiting, reloadOwn]);

  const add = (files: FileList | null) =>
    files &&
    run('add', async () => {
      for (const file of Array.from(files)) {
        const body = new FormData();
        body.append('file', file);
        await apiFetch('/education/student/own-files', { method: 'POST', body });
      }
      await reloadOwn();
    });

  const remove = (id: string, title: string) => {
    if (!window.confirm(`${t('Delete it for good?')}\n${title}`)) return;
    void run('remove', async () => {
      await apiFetch(`/education/student/own-files/${id}`, { method: 'DELETE' });
      await reloadOwn();
    });
  };

  return (
    <div className="nx-main narrow">
      <div className="nx-st-head">
        <Dalil holds="own-file" size={96} />
        <div>
          <h1>{t('My material')}</h1>
          <p className="nx-muted">{t('Your own files, also from outside your courses. Only you can see them.')}</p>
        </div>
      </div>
      <section aria-label={t('Add material')}>
        <label className="nx-choice" style={{ alignItems: 'center', borderStyle: 'dashed', padding: '22px 20px' }}>
          <Icon.upload />
          <span style={{ flex: 1 }}>
            <strong style={{ display: 'block' }}>{t('Add a lecture, an article or your notes')}</strong>
            <span className="nx-help">{t('PDF, PowerPoint or Word, up to 50 MB.')}</span>
          </span>
          <span className="nx-btn">{busy === 'add' ? t('Loading…') : t('Choose files')}</span>
          <input type="file" multiple accept=".pdf,.pptx,.docx" className="sr" disabled={busy !== ''} onChange={(e) => { add(e.target.files); e.target.value = ''; }} />
        </label>
      </section>
      <ErrorLine text={error} />
      <section className="nx-stack">
        <h2>{t('Your files')}</h2>
        {!ownFiles && <Loading />}
        {ownFiles?.length === 0 && <p className="nx-muted">{t('Nothing here yet. Add your first file above.')}</p>}
        <ul className="nx-list" style={{ listStyle: 'none' }}>
          {ownFiles?.map((f) => {
            const ok = f.file.status === 'READY';
            return (
              <li key={f.lecture_id} className="nx-split">
                <div style={{ minWidth: 0 }}>
                  <div dir="auto" style={{ fontWeight: 600 }}>{f.title}</div>
                  <div role="status" className="nx-muted nx-small">
                    {f.file.status === 'FAILED'
                      ? f.file.failure_reason || t('This file could not be read.')
                      : ok
                        ? `${kb(f.file.size_bytes)}, ${date(f.file.uploaded_at)}`
                        : t('Reading the file')}
                  </div>
                </div>
                <div className="nx-actions" style={{ gap: 4 }}>
                  {ok && (
                    <a className="nx-btn quiet" href={href('reading', f.lecture_id)}>{t('Open')}</a>
                  )}
                  {f.file.status === 'FAILED' && (
                    <button type="button" className="nx-btn quiet" onClick={() => run('read', async () => { await apiFetch(`/education/student/own-files/${f.lecture_id}/process`, { method: 'POST' }); await reloadOwn(); })}>
                      {t('Try again')}
                    </button>
                  )}
                  <button type="button" className="nx-btn quiet" aria-label={`${t('Delete')} ${f.title}`} onClick={() => remove(f.lecture_id, f.title)}>
                    {t('Delete')}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
        {ownFiles && ownFiles.length > 0 && <p className="nx-faint">{count(ownFiles.length, 'file')}</p>}
      </section>
      <p className="nx-ai-line">{t('Nexora uses only the file you choose, and no professor checks the result. Add only files that you are allowed to use.')}</p>
    </div>
  );
}
