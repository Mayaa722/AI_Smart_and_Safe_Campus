/** The student's Education website: every page is an address after the #. */
import type { User } from '../../types';
import { usePrefs } from '../prefs';
import { href, useRoute, withQuery } from '../router';
import { type Notice, Shell } from '../Shell';
import { Icon } from '../ui';
import { StudentAssignment, StudentCourse, StudentCourses } from './Courses';
import { StudentHome } from './Home';
import { MyMaterial, MyProgress, StudentCalendar } from './Mine';
import { StudentDataProvider } from './shared';
import { PracticeSetup, QuizResult, QuizTake, Reading, Tutor } from './Study';

const linkOf = (n: Notice) => {
  const l = n.link ?? {};
  if (n.kind === 'ANNOUNCEMENT' && l.course_id) return href('course', l.course_id, 'announcements');
  if (n.kind === 'PUBLISHED' && l.lecture_id) return withQuery(href('reading', l.lecture_id), { content: l.content_id });
  if (n.kind === 'QUIZ_READY' && l.quiz_id) return href('quiz', l.quiz_id);
  if (n.kind === 'FILE_FAILED') return href('material');
  return href('home');
};

export function StudentApp({ user, onSignedOut }: { user: User; onSignedOut: () => void }) {
  const { t } = usePrefs();
  const { parts, query } = useRoute();
  const [page = 'home', id = ''] = parts;

  const nav = [
    { id: 'home', label: t('Home'), to: href('home'), icon: Icon.home },
    { id: 'courses', label: t('Courses'), to: href('courses'), icon: Icon.book },
    { id: 'tutor', label: t('Tutor'), to: href('tutor'), icon: Icon.chat },
    { id: 'progress', label: t('My progress'), to: href('progress'), icon: Icon.chart },
  ];
  const active =
    page === 'course' || page === 'assignment' || page === 'reading' || page === 'courses'
      ? 'courses'
      : page === 'tutor'
        ? 'tutor'
        : page === 'progress' || page === 'practice' || page === 'quiz' || page === 'result'
          ? 'progress'
          : page === 'home'
            ? 'home'
            : '';

  let body;
  switch (page) {
    case 'courses':
      body = <StudentCourses />;
      break;
    case 'course':
      body = <StudentCourse key={id} courseId={id} />;
      break;
    case 'assignment':
      body = <StudentAssignment key={id} itemId={id} />;
      break;
    case 'reading':
      body = <Reading key={id} lectureId={id} contentId={query.get('content')} />;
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
    default:
      body = <StudentHome />;
  }

  return (
    <StudentDataProvider>
      <Shell user={user} onSignedOut={onSignedOut} nav={nav} active={active} linkOf={linkOf}>
        {body}
      </Shell>
    </StudentDataProvider>
  );
}
