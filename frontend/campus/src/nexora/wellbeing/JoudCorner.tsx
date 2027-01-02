/** Joud in the bottom corner of the student's Education pages (update spec part B), on the end side (left in Arabic).
 * The server chooses the pop-up and keeps the limits (two a day, shared with Dalil; quiet after two closes; never during
 * a quiz, read mode, the Tutor, a timer round or an emergency). The words are the approved list, in texts. A pop-up never
 * shows a grade, a course or a mood. With "Joud's pop-ups around Nexora" off, Joud is not here at all. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { apiFetch } from '../../api';
import { Joud } from '../Joud';
import { useDalilOnPage } from '../Dalil';
import { usePrefs } from '../prefs';
import { href, withQuery } from '../router';
import { useEmergency } from '../Shell';
import { useDays, useNamed } from './Talk';
import { DalilNote, type DalilNoteData } from '../student/DalilNote';
import { type CheckIn, type Consent, type JoudState, WB, cairoToday } from './wbData';
import type { StudentItem } from '../data';

const EXAM_WEEK_DAYS = 7; // an exam in the calendar within this many days (as EXAM_CLOSE_DAYS in backend/app/core/limits.py)

export type Place = 'home' | 'course' | 'lecture' | 'grades' | 'assignment' | 'calendar' | 'progress' | 'material' | 'other' | 'quiz' | 'read' | 'tutor';

interface Popup {
  shown_id: string;
  id: string;
  days?: number;
  source?: 'dalil';
}

/** The approved words (texts/joud-popups.json): the first sentence is the title. Buttons: [label, where]. */
const POPUPS: Record<string, { text: string; buttons: [string, string][] }> = {
  emergency_over: { text: 'Security says it’s all clear. That can shake anyone. I’ll stay with you for a minute.', buttons: [['Calm down together', 'calm'], ['I’m okay', '']] },
  very_low_yesterday: { text: 'How are you today? I’m here.', buttons: [['Talk', 'talk'], ['Check in', 'talk']] },
  low_grade: { text: 'One grade doesn’t decide who you are. Practice makes it easier. If it feels heavy, we can talk, or plan your study time.', buttons: [['Talk about it', 'talk'], ['Plan my study', 'schedule']] },
  streak_ends: { text: '{days} of light. Let’s not let it go out tonight.', buttons: [['Check in', 'talk'], ['Talk', 'talk']] },
  missed_check_in: { text: 'One word about your day is enough.', buttons: [['Check in', 'talk'], ['Talk to Joud', 'talk']] },
  deadlines_close: { text: 'Three things are due soon. Let’s make them smaller.', buttons: [['Make a plan', 'schedule'], ['Not now', '']] },
  missed_deadline: { text: 'One late task isn’t the whole term. Let’s find the next step.', buttons: [['Find the next step', 'schedule'], ['Talk', 'talk']] },
  exam_tomorrow: { text: 'Tomorrow is a big day. Want a short review, then a quiet night?', buttons: [['Short review', 'tutor'], ['Help me relax', 'do']] },
  good_news: { text: 'You did that. Enjoy it for a minute.', buttons: [['Tell Joud about it', 'talk']] },
  long_study: { text: 'You’ve worked for 90 minutes. Two minutes off?', buttons: [['Play', 'lamps'], ['Keep going', '']] },
  awake_late: { text: 'Still awake? I have a quiet story.', buttons: [['Story', 'story'], ['Clear my head', 'worry']] },
  back_after_week: { text: 'Good to see you. There is nothing to catch up on here.', buttons: [['Say hi', 'talk']] },
};

const target = (to: string) =>
  to === 'tutor' ? href('tutor') : to === 'schedule' ? withQuery(href('wellbeing', 'talk'), { schedule: '1' }) : to === 'worry' ? href('wellbeing', 'write', 'worry') : href('wellbeing', to);

/** Minutes on Education pages without a break, in this tab. A visit to Well-being is a break. */
function studiedMinutes(): number {
  const since = Number(sessionStorage.getItem('nx_study_since') || 0);
  if (!since) {
    sessionStorage.setItem('nx_study_since', String(Date.now()));
    return 0;
  }
  return Math.floor((Date.now() - since) / 60_000);
}
export const tookABreak = () => sessionStorage.removeItem('nx_study_since');

/** The small words of a normal day (spec B2), chosen from what the page knows; none when nothing fits.
 * "Exam weeks" only with a real exam in the calendar and the grades switch on (examWeek). "Between lectures" is not
 * used: Nexora has no lecture times (missing data). */
function smallWord(place: Place, examWeek: boolean, now = new Date()): string {
  const h = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hourCycle: 'h23', timeZone: 'Africa/Cairo' }).format(now));
  const day = new Intl.DateTimeFormat('en-GB', { weekday: 'short', timeZone: 'Africa/Cairo' }).format(now);
  if (place === 'lecture') return 'Stuck on a part? Take a breath, then ask Dalil.';
  if (examWeek) return 'One topic at a time. Want a small plan?';
  if (day === 'Fri' || day === 'Sat') return 'No lectures today. Tell me something good.'; // the Egyptian weekend
  if (h >= 5 && h < 12) return 'Good morning. What’s one thing you want from today?';
  if (h >= 18) return 'Long day? I have a two-minute story.';
  return '';
}

export function JoudCorner({ place, courseId, itemId, timer = false }: { place: Place; courseId?: string; itemId?: string; timer?: boolean }) {
  const { t } = usePrefs();
  const named = useNamed();
  const days = useDays();
  const emergency = useEmergency();
  const [consent, setConsent] = useState<Consent | null>(null);
  const [state, setState] = useState<JoudState | null>(null);
  const [lowToday, setLowToday] = useState(false);
  const [popup, setPopup] = useState<Popup | null>(null);
  const [word, setWord] = useState('');
  const [examWeek, setExamWeek] = useState(false);
  const [open, setOpen] = useState(true);
  const wasEmergency = useRef(emergency);
  const hidden = place === 'tutor' || place === 'quiz' || place === 'read' || timer;
  const dalilHere = useDalilOnPage();

  useEffect(() => {
    apiFetch<Consent>(`${WB}/consent`).then(setConsent, () => setConsent(null));
    apiFetch<JoudState>(`${WB}/state`).then(setState, () => setState(null));
    apiFetch<CheckIn[]>(`${WB}/check-ins?limit=1`).then((l) => setLowToday(l[0]?.day === cairoToday() && l[0].mood <= 2), () => {});
  }, []);

  const ask = useCallback(() => {
    if (!consent?.popups || hidden || emergency) return;
    const q = new URLSearchParams({ where: place, studied: String(studiedMinutes()) });
    if (courseId) q.set('course', courseId);
    if (itemId) q.set('item', itemId);
    if (timer) q.set('timer', '1');
    apiFetch<{ popup: Popup | null }>(`${WB}/popup?${q}`).then((r) => {
      setPopup(r.popup);
      setOpen(true);
    }, () => setPopup(null));
  }, [consent?.popups, hidden, emergency, place, courseId, itemId, timer]);

  // "Let Joud notice my grades and due dates": only then does Joud look for an exam in the calendar
  useEffect(() => {
    if (!consent?.grades) {
      setExamWeek(false);
      return;
    }
    apiFetch<StudentItem[]>('/education/student/deadlines').then((items) => {
      const soon = Date.now() + EXAM_WEEK_DAYS * 86_400_000;
      setExamWeek(items.some((i) => i.kind === 'EXAM' && i.due_at && Date.parse(i.due_at) >= Date.now() && Date.parse(i.due_at) <= soon));
    }, () => setExamWeek(false));
  }, [consent?.grades]);
  useEffect(() => {
    ask();
  }, [ask]);
  useEffect(() => {
    setWord(smallWord(place, examWeek));
  }, [place, examWeek]);
  // the emergency ended while the page was open: the server knows if it was real and closed by Security
  useEffect(() => {
    if (wasEmergency.current && !emergency) ask();
    wasEmergency.current = emergency;
  }, [emergency, ask]);

  const close = (withX: boolean) => {
    if (popup) void apiFetch(`${WB}/popup/${popup.shown_id}/close`, { method: 'POST', body: JSON.stringify({ with_x: withX }) }).catch(() => {});
    setPopup(null);
    setOpen(false);
  };

  if (!consent || !state || hidden || emergency) return null;

  // Joud asks once, the first time Home opens after meeting Joud (Maya, 2027-01-01)
  const asking = place === 'home' && state.hello && !state.popups && !consent.popups && !lowToday;
  if (asking) {
    const answer = async (yes: boolean) => {
      try {
        if (yes) setConsent(await apiFetch<Consent>(`${WB}/consent`, { method: 'PUT', body: JSON.stringify({ popups: true }) }));
        setState(await apiFetch<JoudState>(`${WB}/state/popups`, { method: 'POST' }));
      } catch {
        setState({ ...state, popups: true });
      }
    };
    return (
      <div className="nx-jc">
        <div className="nx-jc-b" role="dialog" aria-labelledby="nx-jc-t">
          <p id="nx-jc-t" className="nx-jc-h">{t('May I say a small word here sometimes? At most two a day.')}</p>
          <div className="nx-jc-r">
            <button type="button" className="nx-btn vio" onClick={() => void answer(true)}>{t('Yes')}</button>
            <button type="button" className="nx-btn" onClick={() => void answer(false)}>{t('Not now')}</button>
          </div>
        </div>
        <Joud mood="okay" size={88} />
      </div>
    );
  }
  if (!consent.popups) return null;
  // a note from Dalil: Dalil speaks, and Joud waits (only one speaks at a time)
  if (popup?.source === 'dalil' && open) return <DalilNote note={popup as unknown as DalilNoteData} onClose={close} />;
  // Dalil is already on this page: Joud's corner stays away (Joud and Dalil are never on the same page)
  if (dalilHere) return null;

  const p = popup && POPUPS[popup.id];
  const text = p ? (popup!.days ? days(p.text, popup!.days) : named(p.text)) : '';
  const [title, ...rest] = text.split(/(?<=[.?!])\s+/);
  return (
    <div className="nx-jc">
      {open && p && (
        <div className="nx-jc-b" role="dialog" aria-labelledby="nx-jc-t">
          <button type="button" className="nx-jc-x" aria-label={t('Close')} onClick={() => close(true)}>×</button>
          <p id="nx-jc-t" className="nx-jc-h">{title}</p>
          {rest.length > 0 && <p className="nx-jc-p">{rest.join(' ')}</p>}
          <div className="nx-jc-r">
            {p.buttons.map(([label, to], i) =>
              to ? (
                <a key={label} className={`nx-btn${i === 0 ? ' vio' : ''}`} href={target(to)} onClick={() => close(false)}>
                  {named(label.replace('Joud', '{name}'))}
                </a>
              ) : (
                <button key={label} type="button" className={`nx-btn${i === 0 ? ' vio' : ''}`} onClick={() => close(false)}>
                  {t(label)}
                </button>
              ),
            )}
          </div>
        </div>
      )}
      {open && !p && word && (
        <p className="nx-jc-w" role="status">
          {t(word)}
        </p>
      )}
      <a className="nx-jc-j" href={href('wellbeing', 'talk')} aria-label={named('Talk to {name}')}>
        <Joud mood="okay" size={88} />
      </a>
    </div>
  );
}
