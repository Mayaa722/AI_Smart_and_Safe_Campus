/** The student's Education website: every page is an address after the #. One side menu (NAVIGATION-UPDATE):
 * Home, Courses (with the open course's sections), Calendar, Tutor (with My material) and My progress. */
import { useEffect, useState } from 'react';
import type { User } from '../../types';
import { usePrefs } from '../prefs';
import { href, useRoute } from '../router';
import { type InCourse, InCourseContext, type NavItem, type Notice, Shell } from '../Shell';
import { Icon, SideIcon } from '../ui';
import { JoudCorner, type Place, tookABreak } from '../wellbeing/JoudCorner';
import { useJoudReminder } from '../wellbeing/Reminder';
import { WB_PAGES, type WbPage, WellbeingPage, wbPage as toWbPage } from '../wellbeing/WellbeingPages';
import { joudName } from '../texts';
import { StudentAssignment, StudentCourse, StudentCourses, StudentLecture } from './Courses';
import { StudentHome } from './Home';
import { MyMaterial, MyProgress, StudentCalendar } from './Mine';
import { StudentDataProvider, useStudent } from './shared';
import { PracticeSetup, QuizResult, QuizTake, Reading, Tutor } from './Study';
import { MiniTimer, StudyTimer } from './Timer';
import { Stuck } from './Stuck';
import { startTimer, useTimer } from './timerStore';

const linkOf = (n: Notice) => {
  const l = n.link ?? {};
  if (n.kind === 'ANNOUNCEMENT' && l.course_id) return href('course', l.course_id, 'announcements');
  if (n.kind === 'PUBLISHED' && l.lecture_id) return href('lecture', l.lecture_id);
  if (n.kind === 'QUIZ_READY' && l.quiz_id) return href('quiz', l.quiz_id);
  if (n.kind === 'FILE_FAILED') return href('material');
  return href('home');
};

/** The pages that belong to one course: they show its sections in the menu. */
const IN_COURSE = ['course', 'lecture', 'assignment', 'reading', 'timer', 'practice', 'quiz', 'result'];

export function StudentApp({ user, onSignedOut }: { user: User; onSignedOut: () => void }) {
  return (
    <StudentDataProvider>
      <Pages user={user} onSignedOut={onSignedOut} />
    </StudentDataProvider>
  );
}

function Pages({ user, onSignedOut }: { user: User; onSignedOut: () => void }) {
  const { t, lang } = usePrefs();
  const { courses } = useStudent();
  const { parts, query } = useRoute();
  const [page = 'home', id = '', section = ''] = parts;
  const [inCourse, setInCourse] = useState<InCourse | null>(null);
  const reminder = useJoudReminder(true);
  const timer = useTimer();
  useEffect(() => {
    startTimer(user.user_id);
  }, [user.user_id]);

  useEffect(() => {
    if (page === 'course') setInCourse({ courseId: id, section: section || 'lectures' });
    else if (!IN_COURSE.includes(page)) setInCourse(null);
  }, [page, id, section]);

  const course = inCourse && courses?.find((c) => c.course_id === inCourse.courseId);
  // an own file's summary and quiz sit under Tutor > My material
  const ownFile = page === 'material' || (IN_COURSE.includes(page) && inCourse?.section === 'material');
  const sections = ['announcements', 'lectures', 'assignments', 'grades'];
  const names: Record<string, string> = { announcements: t('Announcements'), lectures: t('Lectures'), assignments: t('Assignments'), grades: t('Grades') };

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
    {
      id: 'tutor',
      label: t('Tutor'),
      to: href('tutor'),
      icon: SideIcon.tutor,
      sub: { menuOnly: !ownFile, active: ownFile ? 'material' : undefined, items: [{ id: 'material', label: t('My material'), to: href('material') }] },
    },
    { id: 'progress', label: t('My progress'), to: href('progress'), icon: SideIcon.progress },
  ];
  // Well-being, below the thin line: one item in Education, its three pages open under it on Well-being pages
  const wbPage: WbPage | null = page === 'wellbeing' ? toWbPage(id) : null;
  const wbNames: Record<(typeof WB_PAGES)[number], string> = { talk: `${t('Talk to')} ${joudName(lang)}`, mood: t('My mood'), privacy: t('Privacy and settings') };
  const bottom: NavItem = {
    id: 'wellbeing',
    label: t('Well-being'),
    to: href('wellbeing', 'talk'),
    icon: Icon.petals,
    sub: wbPage ? { active: (WB_PAGES as readonly string[]).includes(wbPage) ? wbPage : 'talk', items: WB_PAGES.map((p) => ({ id: p, label: wbNames[p], to: href('wellbeing', p) })) } : undefined,
  };
  const active =
    wbPage
      ? 'wellbeing'
      : ownFile
      ? 'tutor'
      : page === 'courses' || IN_COURSE.includes(page)
      ? 'courses'
      : page === 'tutor' || page === 'material' || page === 'stuck'
        ? 'tutor'
        : page === 'progress'
          ? 'progress'
          : page === 'calendar'
            ? 'calendar'
            : page === 'home'
              ? 'home'
              : '';

  let body;
  switch (page) {
    case 'courses':
      body = <StudentCourses />;
      break;
    case 'course':
      body = <StudentCourse key={id} courseId={id} section={section || 'lectures'} />;
      break;
    case 'lecture':
      body = <StudentLecture key={id} lectureId={id} />;
      break;
    case 'assignment':
      body = <StudentAssignment key={id} itemId={id} />;
      break;
    case 'reading':
      body = <Reading key={id} lectureId={id} contentId={query.get('content')} />;
      break;
    case 'stuck':
      body = <Stuck key={id} lectureId={id} />;
      break;
    case 'timer':
      body = <StudyTimer key={id} lectureId={id} />;
      break;
    case 'tutor':
      body = <Tutor lectureId={id} />;
      break;
    case 'practice':
      body = <PracticeSetup key={`${id}${query.get('topic') ?? ''}`} lectureId={id} topic={query.get('topic') ?? ''} />;
      break;
    case 'quiz':
      body = <QuizTake key={id} quizId={id} />;
      break;
    case 'result':
      body = <QuizResult key={id} attemptId={id} />;
      break;
    case 'progress':
      body = <MyProgress />;
      break;
    case 'calendar':
      body = <StudentCalendar />;
      break;
    case 'material':
      body = <MyMaterial />;
      break;
    case 'wellbeing':
      body = <WellbeingPage key={`${wbPage}/${section}`} page={wbPage!} sub={section} />;
      break;
    default:
      body = <StudentHome />;
  }

  // Joud in the corner (update spec part B): where the student is, so the server can keep quiet where it must
  const place: Place = page === 'course' ? (section === 'grades' ? 'grades' : 'course')
    : page === 'lecture' || page === 'timer' ? 'lecture'
    : page === 'assignment' || page === 'calendar' || page === 'progress' || page === 'home' ? page
    : page === 'reading' ? 'read'
    : page === 'tutor' || page === 'material' || page === 'stuck' ? 'tutor'
    : page === 'practice' || page === 'quiz' ? 'quiz'
    : page === 'result' ? 'quiz' // no Joud on quiz results
    : 'other';
  useEffect(() => {
    if (wbPage) tookABreak(); // a visit to Well-being is a break from study
  }, [wbPage]);

  return (
    <InCourseContext.Provider value={setInCourse}>
      <Shell user={user} onSignedOut={onSignedOut} nav={nav} active={active} linkOf={linkOf} phoneMenu={page === 'home' || page === ''}
        module={wbPage ? 'wellbeing' : 'education'} bottom={bottom} bellTop={reminder}
        topStart={page !== 'timer' && !wbPage ? <MiniTimer /> : undefined}>
        {body}
        {!wbPage && <JoudCorner key={`${page}/${id}/${section}`} place={place} courseId={page === 'course' ? id : undefined} itemId={page === 'assignment' ? id : undefined} timer={timer.roundActive || page === 'timer'} />}
      </Shell>
    </InCourseContext.Provider>
  );
}
