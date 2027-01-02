/** The professor's Education website: every page is an address after the #. One side menu (NAVIGATION-UPDATE):
 * Home, Courses (with the open course's sections), Calendar, Drafts to review (with the number waiting) and Tutor. */
import { useEffect, useState } from 'react';
import type { User } from '../../types';
import { usePrefs } from '../prefs';
import { href, useRoute } from '../router';
import { type InCourse, InCourseContext, type NavItem, type Notice, Shell } from '../Shell';
import { SideIcon } from '../ui';
import { AiSettings } from './AiSettings';
import { ProfessorCourse } from './Course';
import { ChangePicture, NewCourse, ProfessorCourses, ProfessorHome, useOverview } from './Home';
import { HandedIn, ItemEditor, ProfessorCalendar, StudentWork } from './Items';
import { DraftsToReview, LectureUpload, NewDraft, ProfessorLecture, ReviewStudio } from './Lectures';
import { ProfessorTutor } from './Tutor';

const linkOf = (n: Notice) => {
  const l = n.link ?? {};
  if (n.kind === 'HANDED_IN' && l.item_id) return href('work', l.item_id);
  if (n.kind === 'DRAFT_READY' && l.content_id) return href('review', l.content_id);
  if (n.kind === 'FILE_FAILED' && l.lecture_id) return href('lecture', l.lecture_id);
  return href('home');
};

/** The pages that belong to one course: they show its sections in the menu. */
const IN_COURSE = ['course', 'lecture', 'item-new', 'item-edit', 'work', 'picture', 'upload'];

export function ProfessorApp({ user, onSignedOut }: { user: User; onSignedOut: () => void }) {
  const { t } = usePrefs();
  const { parts, query } = useRoute();
  const uploadTo = query.get('course');
  const [page = 'home', id = '', more = ''] = parts;
  const overview = useOverview();
  const [inCourse, setInCourse] = useState<InCourse | null>(null);

  // the number of drafts waiting, fresh after each page change
  useEffect(() => {
    const again = () => void overview.reload();
    window.addEventListener('hashchange', again);
    return () => window.removeEventListener('hashchange', again);
  }, [overview.reload]);
  useEffect(() => {
    if (page === 'course') setInCourse({ courseId: id, section: more || 'lectures' });
    else if (page === 'item-new') setInCourse({ courseId: id, section: 'assignments' });
    else if (page === 'upload' && uploadTo) setInCourse({ courseId: uploadTo, section: 'lectures' }); // upload belongs to Courses > Lectures
    else if (!IN_COURSE.includes(page)) setInCourse(null);
  }, [page, id, more, uploadTo]);

  const course = inCourse && overview.data?.courses.find((c) => c.course_id === inCourse.courseId);
  const sections = ['announcements', 'lectures', 'assignments', 'students', 'grades'];
  const names: Record<string, string> = {
    announcements: t('Announcements'),
    lectures: t('Lectures'),
    assignments: t('Assignments'),
    students: t('Students'),
    grades: t('Grades'),
  };
  const nav: NavItem[] = [
    { id: 'home', label: t('Home'), to: href('home'), icon: SideIcon.home },
    {
      id: 'courses',
      label: t('Courses'),
      to: href('courses'),
      icon: SideIcon.courses,
      sub: course
        ? { title: course.title, active: inCourse!.section, items: sections.map((s) => ({ id: s, label: names[s], to: href('course', course.course_id, s) })) }
        : undefined,
    },
    { id: 'calendar', label: t('Calendar'), to: href('calendar'), icon: SideIcon.calendar },
    { id: 'review', label: t('Drafts to review'), to: href('review'), icon: SideIcon.drafts, count: overview.data?.drafts.length },
    { id: 'tutor', label: t('Tutor'), to: href('tutor'), icon: SideIcon.tutor },
  ];
  const active =
    page === 'courses' || page === 'new-course' || IN_COURSE.includes(page)
      ? 'courses'
      : page === 'review' || page === 'draft'
        ? 'review'
        : ['home', 'calendar', 'tutor'].includes(page)
            ? page
            : '';

  let body;
  switch (page) {
    case 'courses':
      body = <ProfessorCourses />;
      break;
    case 'new-course':
      body = <NewCourse />;
      break;
    case 'picture':
      body = <ChangePicture key={id} courseId={id} />;
      break;
    case 'course':
      body = <ProfessorCourse key={id} courseId={id} section={more || 'lectures'} />;
      break;
    case 'lecture':
      body = <ProfessorLecture key={id} lectureId={id} />;
      break;
    case 'upload':
      body = <LectureUpload />;
      break;
    case 'draft':
      body = <NewDraft />;
      break;
    case 'review':
      body = id ? <ReviewStudio key={id} contentId={id} /> : <DraftsToReview />;
      break;
    case 'item-new':
      body = <ItemEditor key={id} courseId={id} />;
      break;
    case 'item-edit':
      body = <ItemEditor key={id} itemId={id} />;
      break;
    case 'work':
      body = more ? <StudentWork key={more} itemId={id} participantId={more} /> : <HandedIn key={id} itemId={id} />;
      break;
    case 'calendar':
      body = <ProfessorCalendar />;
      break;
    case 'tutor':
      body = <ProfessorTutor lectureId={id} />;
      break;
    case 'ai-settings':
      body = <AiSettings />;
      break;
    default:
      body = <ProfessorHome />;
  }

  const timetable = (
    <>
      <a href={href('ai-settings')}>{t('AI settings')}</a>
      <div style={{ padding: 12 }} aria-disabled="true">
        <span className="nx-muted">{t('Timetable integration')}</span>
        <small>{t('Live schedule sync in GRAD II')}</small>
      </div>
    </>
  );

  return (
    <InCourseContext.Provider value={setInCourse}>
      <Shell user={user} onSignedOut={onSignedOut} nav={nav} active={active} linkOf={linkOf} menuExtra={timetable}>
        {body}
      </Shell>
    </InCourseContext.Provider>
  );
}
