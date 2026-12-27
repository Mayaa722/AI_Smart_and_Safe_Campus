import { FormEvent, useState } from 'react';
import { loginCampus } from '../api';
import { NexoraLogo } from '../components/NexoraLogo';
import type { User } from '../types';
import './signin.css';

interface Props {
  onSignedIn: (user: User) => void;
}

const DARK = 'nexora_signin_dark'; // localStorage: the sign-in page was left dark

function readDark() {
  try {
    return localStorage.getItem(DARK) === '1';
  } catch {
    return false;
  }
}

export function CampusSignIn({ onSignedIn }: Props) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [dark, setDark] = useState(readDark);

  const toggleDark = () => {
    setDark(!dark);
    try {
      localStorage.setItem(DARK, dark ? '0' : '1');
    } catch {
      // storage is blocked: the choice lasts until the page is closed
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await loginCampus(email.trim(), password);
      onSignedIn(res.user);
    } catch (err: any) {
      setError(err.message || 'Invalid email or password');
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="signin" data-dark={dark || undefined}>
      <div className="signin-box">
        <div className="signin-brand">
          <NexoraLogo />
          <p>Learning, well-being and safety in one place.</p>
        </div>

        <h1>Sign in</h1>
        {error && (
          <p className="signin-error" role="alert">
            {error}
          </p>
        )}
        <form onSubmit={handleSubmit}>
          <label htmlFor="email">University email</label>
          <input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          <button type="submit" className="signin-go" disabled={loading}>
            {loading ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <p className="signin-note">You go straight to your own dashboard, as a student or a professor.</p>

        <div className="signin-dark">
          <span id="dark-label">Dark mode</span>
          <button type="button" role="switch" aria-checked={dark} aria-labelledby="dark-label" onClick={toggleDark} />
        </div>
      </div>
    </main>
  );
}
