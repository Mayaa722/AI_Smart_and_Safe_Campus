/** The professor's Education website: every page is an address after the #. */
import type { User } from '../../types';
import { usePrefs } from '../prefs';
import { href, useRoute } from '../router';
import { type Notice, Shell } from '../Shell';
import { Icon } from '../ui';
import { ProfessorCourse } from './Course';
import { ChangePicture, NewCourse, ProfessorCourses, ProfessorHome } from './Home';
import { HandedIn, ItemEditor, ProfessorCalendar, StudentWork } from './Items';
import { LectureUpload, NewDraft, ProfessorLecture, ReviewList, ReviewStudio } from './Lectures';

const linkOf = (n: Notice) => {
  const l = n.link ?? {};
  if (n.kind === 'HANDED_IN' && l.item_id) return href('work', l.item_id);
  if (n.kind === 'DRAFT_READY' && l.content_id) return href('review', l.content_id);
  if (n.kind === 'FILE_FAILED' && l.lecture_id) return href('lecture', l.lecture_id);
  return href('home');
};

export function ProfessorApp({ user, onSignedOut }: { user: User; onSignedOut: () => void }) {
  const { t } = usePrefs();
  const { parts } = useRoute();
  const [page = 'home', id = '', more = ''] = parts;

  const nav = [
    { id: 'home', label: t('Home'), to: href('home'), icon: Icon.home },
    { id: 'courses', label: t('Courses'), to: href('courses'), icon: Icon.book },
    { id: 'review', label: t('Review Studio'), to: href('review'), icon: Icon.chat },
    { id: 'gradebook', label: t('Gradebook'), to: href('gradebook'), icon: Icon.chart },
  ];
  const active =
    {
      home: 'home',
      courses: 'courses',
      course: 'courses',
      'new-course': 'courses',
      picture: 'courses',
      lecture: 'courses',
      upload: 'courses',
      'item-new': 'courses',
      'item-edit': 'courses',
      work: 'gradebook',
      gradebook: 'gradebook',
      review: 'review',
      draft: 'review',
    }[page] ?? '';

  let body;
  switch (page) {
    case 'courses':
      body = <ProfessorCourses />;
      break;
    case 'gradebook':
      body = <ProfessorCourses title="Gradebook" toTab="grades" />;
      break;
    case 'new-course':
      body = <NewCourse />;
      break;
    case 'picture':
      body = <ChangePicture key={id} courseId={id} />;
      break;
    case 'course':
      body = <ProfessorCourse key={id} courseId={id} />;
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
      body = id ? <ReviewStudio key={id} contentId={id} /> : <ReviewList />;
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
    default:
      body = <ProfessorHome />;
  }

  const timetable = (
    <div style={{ padding: 12 }} aria-disabled="true">
      <span className="nx-muted">{t('Timetable integration')}</span>
      <small>{t('Live schedule sync in GRAD II')}</small>
    </div>
  );

  return (
    <Shell user={user} onSignedOut={onSignedOut} nav={nav} active={active} linkOf={linkOf} menuExtra={timetable}>
      {body}
    </Shell>
  );
}
