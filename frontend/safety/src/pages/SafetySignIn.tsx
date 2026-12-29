import { FormEvent, useRef, useState } from 'react';
import { ApiError, loginDemo, loginSafety } from '../api';
import { Logo } from '../components/Brand';
import { ThemeButton } from '../components/Shell';
import type { User } from '../types';

const EMAIL_KEY = 'safety_email'; // only the email is remembered, never the password
const DEMO = [
  ['Security', 'security@campus.test'],
  ['Clinic', 'clinic@campus.test'],
];

interface Notice {
  kind: 'wrong' | 'wait';
  title: string;
  text: string;
}

export function SafetySignIn({ ended, onSignedIn }: { ended: boolean; onSignedIn: (user: User) => void }) {
  const [email, setEmail] = useState(() => localStorage.getItem(EMAIL_KEY) ?? '');
  const [remember, setRemember] = useState(() => localStorage.getItem(EMAIL_KEY) !== null);
  const [password, setPassword] = useState('');
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(
    ended ? { kind: 'wait', title: 'Your session ended.', text: 'Please sign in again.' } : null,
  );
  const passwordBox = useRef<HTMLInputElement | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (!email.trim() || !password) {
      setNotice({ kind: 'wait', title: 'Something is missing.', text: 'Write your email and your password.' });
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      const { user } = await loginSafety(email.trim(), password);
      if (remember) localStorage.setItem(EMAIL_KEY, email.trim());
      else localStorage.removeItem(EMAIL_KEY);
      onSignedIn(user);
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setPassword('');
      setBusy(false);
      setNotice(
        status === 401
          ? {
              kind: 'wrong',
              title: 'Wrong email or password.',
              text: 'Students, professors and therapists sign in on the Campus website.',
            }
          : status === 429
            ? { kind: 'wait', title: 'Too many failed attempts.', text: 'Please try again later.' }
            : { kind: 'wait', title: 'You could not be signed in.', text: (err as Error).message },
      );
      passwordBox.current?.focus();
    }
  };

  const demo = async (name: string, address: string) => {
    setBusy(true);
    setNotice(null);
    const session = await loginDemo(name);
    if (session) return onSignedIn(session.user);
    setBusy(false);
    setEmail(address);
    passwordBox.current?.focus();
  };

  return (
    <div className="sign-in">
      <ThemeButton />
      <main>
        <Logo full />
        <p className="tagline">Learning, well-being and safety in one place.</p>
        <form onSubmit={submit} noValidate>
          <h1>Sign in</h1>
          {notice && (
            <div className={`sign-in-notice ${notice.kind}`} role="alert">
              <b>{notice.title}</b> {notice.text}
            </div>
          )}
          <label className="field">
            <span>University email</span>
            <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <div className="field">
            <label htmlFor="password">Password</label>
            <div className="password">
              <input
                id="password"
                ref={passwordBox}
                type={visible ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button type="button" onClick={() => setVisible((v) => !v)} aria-label={visible ? 'Hide the password' : 'Show the password'}>
                {visible ? 'Hide' : 'Show'}
              </button>
            </div>
          </div>
          <label className="remember">
            <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
            <span>Remember my email</span>
          </label>
          <button className="button primary" disabled={busy}>
            {busy ? 'Signing in' : 'Sign in'}
          </button>
          <p className="muted">You go straight to your own page, as Security or Clinic.</p>
          <p className="demo">
            Demo accounts:
            {DEMO.map(([name, address]) => (
              <button key={name} type="button" disabled={busy} onClick={() => demo(name, address)}>
                {name}
              </button>
            ))}
          </p>
        </form>
      </main>
    </div>
  );
}
