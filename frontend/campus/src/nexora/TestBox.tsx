/** Development only (loaded by SignIn when import.meta.env.DEV): signs in through the normal login with the existing
 * test accounts. Emails and passwords come from frontend/campus/.env.local, which git ignores; nothing is written
 * here. Without that file the buttons are off. */
import { usePrefs } from './prefs';

const ACCOUNTS = [
  { label: 'Student', email: import.meta.env.VITE_TEST_STUDENT_EMAIL, password: import.meta.env.VITE_TEST_STUDENT_PASSWORD },
  { label: 'Professor', email: import.meta.env.VITE_TEST_PROFESSOR_EMAIL, password: import.meta.env.VITE_TEST_PROFESSOR_PASSWORD },
];

export default function TestBox({ onPick, busy }: { onPick: (email: string, password: string) => void; busy: boolean }) {
  const { t } = usePrefs();
  const ready = ACCOUNTS.every((a) => a.email && a.password);
  return (
    <section className="nx-test" aria-label={t('For testing only')}>
      <h2 style={{ fontSize: 17 }}>{t('For testing only')}</h2>
      <p className="nx-muted nx-small">
        {ready ? t('Open a dashboard with a test account.') : t('Add the test accounts to frontend/campus/.env.local to use these buttons.')}
      </p>
      <div className="nx-actions">
        {ACCOUNTS.map((a) => (
          <button key={a.label} type="button" className="nx-btn" disabled={busy || !a.email || !a.password} onClick={() => onPick(a.email!, a.password!)}>
            {t(a.label)}
          </button>
        ))}
      </div>
    </section>
  );
}
