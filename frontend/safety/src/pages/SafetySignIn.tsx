import { FormEvent, useState } from 'react';
import { Activity, Lock, ShieldAlert, Video } from 'lucide-react';
import { loginSafety } from '../api';
import type { User } from '../types';

export function SafetySignIn({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [email, setEmail] = useState('security@campus.test');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await loginSafety(email.trim(), password);
      onSignedIn(res.user);
    } catch (err: any) {
      setError(err.message || 'Invalid email or password');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(340px, 44%) 1fr', minHeight: '100vh' }}>
      <div
        style={{
          background: 'linear-gradient(160deg, #0b1324 0%, #111c30 100%)',
          borderRight: '1px solid var(--ops-border)',
          padding: '48px 44px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
        }}
      >
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 42 }}>
            <div
              style={{
                width: 40,
                height: 40,
                borderRadius: 10,
                background: 'rgba(239, 84, 93, 0.18)',
                color: '#ef545d',
                display: 'grid',
                placeItems: 'center',
                fontWeight: 700,
              }}
            >
              NU
            </div>
            <div>
              <div style={{ fontSize: 16, fontWeight: 700 }}>Nile University</div>
              <div style={{ fontSize: 12, color: 'var(--ops-muted)' }}>
                Safety &amp; Medical Operations Portal
              </div>
            </div>
          </div>

          <h1 style={{ fontSize: 30, fontWeight: 700, lineHeight: 1.25, marginBottom: 14 }}>
            Campus Incident Triage &amp; Medical Dispatch.
          </h1>
          <p style={{ fontSize: 14.5, color: 'var(--ops-muted)', maxWidth: 420, marginBottom: 34 }}>
            Dedicated operational portal for Campus Security and Campus Clinic staff. Nothing is
            broadcast to students until Security verifies and confirms.
          </p>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            {[
              {
                icon: <Video size={17} color="#43d5a0" />,
                title: 'Fire, Smoke & Experimental S3D Violence',
                desc: 'Uploaded video analysis plus live browser camera fire/smoke inference.',
              },
              {
                icon: <ShieldAlert size={17} color="#ef545d" />,
                title: 'Human-in-the-Loop Confirmation',
                desc: 'Review evidence, adjust severity, dismiss false alarms, or broadcast campus alerts.',
              },
              {
                icon: <Activity size={17} color="#f6b85a" />,
                title: 'Live Clinic Medical Dispatch',
                desc: 'Real-time medical assistance handoff over WebSockets.',
              },
            ].map((item) => (
              <div key={item.title} className="ops-card" style={{ padding: 14, display: 'flex', gap: 12 }}>
                <div style={{ marginTop: 2 }}>{item.icon}</div>
                <div>
                  <div style={{ fontSize: 13.5, fontWeight: 600 }}>{item.title}</div>
                  <div style={{ fontSize: 12.5, color: 'var(--ops-muted)' }}>{item.desc}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div style={{ fontSize: 12, color: 'var(--ops-muted)', display: 'flex', alignItems: 'center', gap: 8 }}>
          <Lock size={14} />
          <span>Authorized Security &amp; Clinic Staff Only · Website 2</span>
        </div>
      </div>

      <div
        style={{
          background: 'var(--ops-bg)',
          padding: '32px 48px',
          display: 'grid',
          placeItems: 'center',
        }}
      >
        <div className="ops-card" style={{ maxWidth: 420, width: '100%', padding: 30 }}>
          <h2 style={{ fontSize: 21, fontWeight: 700, marginBottom: 6 }}>Safety Portal Sign In</h2>
          <p style={{ fontSize: 13, color: 'var(--ops-muted)', marginBottom: 22 }}>
            Authenticates against <span className="mono">/auth/safety/login</span>.
          </p>

          {error && (
            <div
              style={{
                background: 'rgba(239,84,93,0.16)',
                color: '#fda4af',
                border: '1px solid rgba(239,84,93,0.4)',
                borderRadius: 8,
                padding: '10px 12px',
                fontSize: 13,
                marginBottom: 16,
              }}
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div>
              <label style={{ display: 'block', fontSize: 12.5, color: 'var(--ops-muted)', marginBottom: 6 }}>
                Operations Email
              </label>
              <input
                className="ops-input"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: 12.5, color: 'var(--ops-muted)', marginBottom: 6 }}>
                Password
              </label>
              <input
                className="ops-input"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>

            <button className="btn btn-blue" type="submit" disabled={loading} style={{ marginTop: 4 }}>
              {loading ? 'Signing in…' : 'Sign in to Operations'}
            </button>
          </form>

          <div style={{ marginTop: 20, paddingTop: 16, borderTop: '1px solid var(--ops-border)' }}>
            <div style={{ fontSize: 12, color: 'var(--ops-muted)', marginBottom: 8 }}>
              Quick-fill demo email:
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="btn btn-ops-outline btn-sm"
                onClick={() => setEmail('security@campus.test')}
              >
                Security
              </button>
              <button
                type="button"
                className="btn btn-ops-outline btn-sm"
                onClick={() => setEmail('clinic@campus.test')}
              >
                Clinic
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
