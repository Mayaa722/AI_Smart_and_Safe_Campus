/** The professor's Tutor (professor-tutor): the same chat as the students', for the professor's own courses only. It
 * can use drafts and hidden lectures, has no study modes and no "My material", and only that professor sees it. */
import { useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import { type CourseView, type Lecture, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { href } from '../router';
import { Chat } from '../student/Study';
import { ErrorLine, Loading } from '../ui';

export function ProfessorTutor({ lectureId }: { lectureId: string }) {
  const { t } = usePrefs();
  const courses = useLoad<CourseView[]>('/education/professor/courses');
  const [courseId, setCourseId] = useState('');
  const shownCourse = courseId || courses.data?.[0]?.course_id || '';
  const lectures = useLoad<Lecture[]>(shownCourse ? `/education/professor/courses/${shownCourse}/lectures` : null);
  const [found, setFound] = useState(false);

  // a lecture opened from a draft or a lecture page: find its course
  useEffect(() => {
    if (!lectureId || found || !courses.data) return;
    let stopped = false;
    apiFetch<{ course_id: string | null }>(`/education/professor/lectures/${lectureId}`).then(
      (l) => {
        if (stopped) return;
        if (l.course_id) setCourseId(l.course_id);
        setFound(true);
      },
      () => setFound(true),
    );
    return () => {
      stopped = true;
    };
  }, [lectureId, found, courses.data]);

  const pick = (id: string) => (window.location.hash = id ? href('tutor', id) : href('tutor'));

  return (
    <div className="nx-main wide">
      <h1>{t('Tutor')}</h1>
      <ErrorLine text={courses.error} />
      {!courses.data && !courses.error && <Loading />}
      {courses.data && (
        <div className="nx-actions" style={{ alignItems: 'flex-end' }}>
          <div className="nx-field" style={{ minWidth: 220 }}>
            <label htmlFor="nx-pt-course">{t('Course')}</label>
            <select id="nx-pt-course" className="nx-input" value={shownCourse} onChange={(e) => { setCourseId(e.target.value); pick(''); }}>
              {courses.data.map((c) => (
                <option key={c.course_id} value={c.course_id}>
                  {c.title}
                </option>
              ))}
            </select>
          </div>
          <div className="nx-field" style={{ minWidth: 260 }}>
            <label htmlFor="nx-pt-lecture">{t('Lecture')}</label>
            <select id="nx-pt-lecture" className="nx-input" value={lectureId} onChange={(e) => pick(e.target.value)}>
              <option value="">{lectures.data?.length === 0 ? t('No lectures yet') : '—'}</option>
              {[...(lectures.data ?? [])].reverse().map((l) => (
                <option key={l.lecture_id} value={l.lecture_id}>
                  {l.sequence}. {l.title}
                  {l.hidden ? ` (${t('Hidden')})` : ''}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}
      {lectureId ? (
        <Chat key={lectureId} lectureId={lectureId} professor />
      ) : (
        <p className="nx-muted">{t('Choose a lecture. The tutor answers from its slides.')}</p>
      )}
    </div>
  );
}
