/** Joud's evening reminder in the Nexora bell (update spec A3): at most one a day, about 7 PM when the light gets dim
 * and about 8 PM on the last evening. The server decides if there is one (the reminder switch, the streak, no open
 * alert). The day after a very low check-in it only says "How are you today? I'm here.", never a word about the streak. */
import { useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import { Joud } from '../Joud';
import { usePrefs } from '../prefs';
import { href } from '../router';
import { useDays, useJoudName, useNamed } from './Talk';
import { DIM_LINES, ENDS_LINES, type Streak, WB, cairoToday, pick } from './wbData';

export function useJoudReminder(on: boolean) {
  const [streak, setStreak] = useState<Streak | null>(null);
  const load = useCallback(() => apiFetch<Streak>(`${WB}/streak`).then(setStreak, () => setStreak(null)), []);
  useEffect(() => {
    if (!on) return;
    void load();
    const timer = setInterval(load, 5 * 60_000); // the evening comes while the page is open
    return () => clearInterval(timer);
  }, [on, load]);
  const close = () => {
    setStreak(null);
    void apiFetch(`${WB}/streak/reminder/close`, { method: 'POST' }).catch(() => {});
  };
  return streak?.shown && streak.reminder ? <ReminderItem streak={streak} onClose={close} /> : null;
}

function ReminderItem({ streak, onClose }: { streak: Extract<Streak, { shown: true }>; onClose: () => void }) {
  const { t, lang } = usePrefs();
  const days = useDays();
  const named = useNamed();
  const name = useJoudName();
  const kind = streak.reminder!.kind;
  const day = cairoToday();
  const title = kind === 'care' ? t('How are you today? I’m here.') : kind === 'ends' ? days(ENDS_LINES[0], streak.days) : t(pick(DIM_LINES, day));
  const hour = Number(streak.reminder!.at.slice(0, 2));
  const at = new Date(Date.UTC(2000, 0, 1, hour)).toLocaleTimeString(lang === 'ar' ? 'ar-EG' : 'en-US', {
    hour: 'numeric', minute: '2-digit', timeZone: 'UTC',
  });
  const from = named('From {name}, {time}').replace('{time}', at);
  const talkFirst = kind === 'care';
  return (
    <div className="nx-jr">
      <Joud mood={kind === 'ends' ? 'ends' : kind === 'dim' ? 'dim' : 'okay'} size={56} />
      <div>
        <p className="nx-jr-t">{title}</p>
        <small>{kind === 'ends' ? `${t('Your streak ends at midnight.')} ${from}` : from}</small>
        <div className="nx-jr-b">
          <a className={`nx-btn${talkFirst ? '' : ' main'}`} href={href('wellbeing', 'talk')} style={{ order: talkFirst ? 2 : 1 }}>{t('Check in')}</a>
          <a className={`nx-btn${talkFirst ? ' main' : ''}`} href={href('wellbeing', 'talk')} style={{ order: talkFirst ? 1 : 2 }}>{t('Talk to')} {name}</a>
        </div>
      </div>
      <button type="button" className="nx-jr-x" aria-label={t('Close')} onClick={onClose}>
        ×
      </button>
    </div>
  );
}
