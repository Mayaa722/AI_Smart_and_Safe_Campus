/** Sign in (spec: login): one page for students, professors, therapists, Security and Clinic. */
import { FormEvent, useEffect, useRef, useState } from 'react';
import { login, loginDemo } from '../api';
import { MovingLogo, useMovingLogo } from './MovingLogo';
import type { User } from '../types';
import { usePrefs } from './prefs';
import { LanguageSwitch, ModeSwitch } from './Shell';

const DEMO = ['Student', 'Professor', 'Therapist', 'Security', 'Clinic'];

const EMAIL_KEY = 'nx-email';
export const SESSION_ENDED_KEY = 'nx-session-ended';

export function SignIn({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const { t, theme } = usePrefs();
  const [email, setEmail] = useState(() => localStorage.getItem(EMAIL_KEY) ?? '');
  const [remember, setRemember] = useState(() => Boolean(localStorage.getItem(EMAIL_KEY)));
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [problem, setProblem] = useState<'' | 'wrong' | 'many' | 'ended' | 'other'>(() => (sessionStorage.getItem(SESSION_ENDED_KEY) ? 'ended' : ''));
  const [other, setOther] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    document.title = 'Nexora';
    sessionStorage.removeItem(SESSION_ENDED_KEY);
  }, []);

  const signIn = async (address: string, secret: string) => {
    setBusy(true);
    setProblem('');
    try {
      const res = await login(address.trim(), secret);
      onSignedIn(res.user);
    } catch (err: any) {
      if (err.status === 429) setProblem('many');
      else if (err.status === 401 || err.status === 403) setProblem('wrong');
      else {
        setOther(err.message);
        setProblem('other');
      }
      setBusy(false);
    }
  };

  const passwordBox = useRef<HTMLInputElement>(null);
  const demo = async (name: string) => {
    setBusy(true);
    setProblem('');
    const session = await loginDemo(name);
    if (session) return onSignedIn(session.user);
    setBusy(false);
    setEmail(`${name.toLowerCase()}@campus.test`); // not the demo laptop: only the password is missing
    passwordBox.current?.focus();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (remember) localStorage.setItem(EMAIL_KEY, email.trim());
    else localStorage.removeItem(EMAIL_KEY);
    void signIn(email, password);
  };

  const logo = useRef<HTMLDivElement>(null);
  useMovingLogo(logo);
  return (
    <div className="nx" data-theme={theme}>
      <div className="nx-login">
        <div className="nx-login-top">
          <LanguageSwitch />
          <ModeSwitch />
        </div>
        <main className="nx-login-box">
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10, maxWidth: '100%' }}>
            <div ref={logo} role="img" aria-label="Nexora" className="nx-login-logo">
              <MovingLogo height={82} kind="signIn" />
            </div>
            <p className="nx-muted">{t('Learning, well-being and safety in one place.')}</p>
          </div>
          <form className="nx-card nx-stack" style={{ gap: 16 }} onSubmit={submit}>
            <h1 style={{ fontSize: 28 }}>{t('Sign in')}</h1>
            {problem === 'wrong' && (
              <div className="nx-msg bad" role="alert">
                <strong>{t('Wrong email or password.')}</strong>
              </div>
            )}
            {problem === 'many' && (
              <div className="nx-msg bad" role="alert">
                <strong>{t('Too many failed attempts.')}</strong> {t('Please try again later.')}
              </div>
            )}
            {problem === 'ended' && (
              <div className="nx-msg note" role="alert">
                <strong>{t('Your session ended.')}</strong> {t('Please sign in again.')}
              </div>
            )}
            {problem === 'other' && <div className="nx-msg bad" role="alert">{other}</div>}
            <div className="nx-field">
              <label htmlFor="nx-email">{t('University email')}</label>
              <input id="nx-email" className="nx-input" type="email" dir="ltr" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="nx-field">
              <label htmlFor="nx-pw">{t('Password')}</label>
              <div style={{ display: 'flex', gap: 8 }}>
                <input id="nx-pw" ref={passwordBox} className="nx-input" type={show ? 'text' : 'password'} dir="ltr" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
                <button type="button" className="nx-btn" aria-label={t(show ? 'Hide password' : 'Show password')} aria-pressed={show} onClick={() => setShow(!show)}>
                  {t(show ? 'Hide' : 'Show')}
                </button>
              </div>
            </div>
            <label className="nx-check">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
              {t('Remember my email')}
            </label>
            <button type="submit" className="nx-btn main" disabled={busy}>
              {busy ? t('Signing in…') : t('Sign in')}
            </button>
            <p className="nx-muted nx-small">{t('You go straight to your own page.')}</p>
          </form>
          <section className="nx-demo" aria-label={t('Demo accounts')}>
            <h2>{t('Demo accounts')}</h2>
            <div>
              {DEMO.map((name) => (
                <button key={name} type="button" className="nx-btn" disabled={busy} onClick={() => void demo(name)}>
                  {t(name)}
                </button>
              ))}
            </div>
          </section>
        </main>
      </div>
    </div>
  );
}
