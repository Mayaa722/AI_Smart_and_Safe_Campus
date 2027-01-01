/** Well-being inside Nexora (update spec part A): Talk to Joud, My mood, Privacy and settings. Part 1 of the build
 * puts them in the frame; the pages themselves come in part 2. */
import { Joud } from '../Joud';
import { usePrefs } from '../prefs';
import { joudName } from '../texts';

export const WB_PAGES = ['talk', 'mood', 'privacy'] as const;
export type WbPage = (typeof WB_PAGES)[number];

export function WellbeingPage({ page }: { page: WbPage }) {
  const { t, lang } = usePrefs();
  const title = page === 'talk' ? `${t('Talk to')} ${joudName(lang)}` : page === 'mood' ? t('My mood') : t('Privacy and settings');
  return (
    <div className="nx-main narrow" style={{ alignItems: 'center', textAlign: 'center' }}>
      <Joud mood="okay" size={140} />
      <h1>{title}</h1>
      <p className="nx-muted nx-small">
        {t('{name} is AI support, not a therapist.').replace('{name}', joudName(lang))} {t('In danger? Call')}{' '}
        <strong>123456 (DEMO NUMBER, NOT REAL)</strong>
      </p>
    </div>
  );
}
