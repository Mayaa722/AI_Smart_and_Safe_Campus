import { FormEvent, useState } from 'react';
import { BookOpen, HeartHandshake, Lock, ShieldCheck } from 'lucide-react';
import { loginCampus } from '../api';
import { ComingSoonBadge } from '../components/ComingSoonBadge';
import type { User } from '../types';

interface Props {
  onSignedIn: (user: User) => void;
}

export function CampusSignIn({ onSignedIn }: Props) {
  const [email, setEmail] = useState('student@campus.test');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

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
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(340px, 44%) 1fr', minHeight: '100vh' }}>
      {/* Left panel — Nile University introduction (Figma 4:210) */}
      <div
        style={{
          background: 'linear-gradient(160deg, #1e3a8a 0%, #172554 100%)',
          color: '#fff',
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
                background: 'rgba(255,255,255,0.14)',
                display: 'grid',
                placeItems: 'center',
                fontWeight: 700,
                fontSize: 16,
              }}
            >
              NU
            </div>
            <div>
              <div style={{ fontSize: 16, fontWeight: 700, letterSpacing: '-0.01em' }}>
                Nile University
              </div>
              <div style={{ fontSize: 12, color: '#bfdbfe' }}>AI Smart &amp; Safe Campus</div>
            </div>
          </div>

          <h1 style={{ fontSize: 32, fontWeight: 700, lineHeight: 1.2, marginBottom: 16 }}>
            Connected learning, well-being, and campus safety.
          </h1>
          <p style={{ fontSize: 15, color: '#cbd8f5', maxWidth: 420, marginBottom: 36 }}>
            One unified campus portal for Students, Professors, and Therapists — built with
            privacy-first consent controls and real-time emergency awareness.
          </p>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {[
              {
                icon: <BookOpen size={18} color="#93c5fd" />,
                title: 'AI-Assisted Education',
                desc: 'Professor-approved summaries, topic explanations, AI tutor, and practice quizzes.',
              },
              {
                icon: <HeartHandshake size={18} color="#5eead4" />,
                title: 'Confidential Well-being (Bloom)',
                desc: 'Support chat, check-ins, and 5 granular student consent switches.',
              },
              {
                icon: <ShieldCheck size={18} color="#93c5fd" />,
                title: 'Real-Time Safety Alerts',
                desc: 'Instant campus emergency instructions verified by Campus Security.',
              },
            ].map((item) => (
              <div
                key={item.title}
                style={{
                  display: 'flex',
                  gap: 12,
                  padding: 14,
                  borderRadius: 12,
                  background: 'rgba(255,255,255,0.07)',
                  border: '1px solid rgba(255,255,255,0.12)',
                }}
              >
                <div style={{ marginTop: 2 }}>{item.icon}</div>
                <div>
                  <div style={{ fontSize: 13.5, fontWeight: 600 }}>{item.title}</div>
                  <div style={{ fontSize: 12.5, color: '#cbd8f5' }}>{item.desc}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div style={{ fontSize: 12, color: '#93c5fd', display: 'flex', alignItems: 'center', gap: 8 }}>
          <Lock size={14} />
          <span>Role-based sessions · Encrypted well-being records · Campus Portal</span>
        </div>
      </div>

      {/* Right panel — Authentication (Figma 4:245) */}
      <div
        style={{
          background: '#f8fafc',
          padding: '32px 48px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <div style={{ position: 'relative', paddingRight: 88 }}>
            <ComingSoonBadge label="AR · Coming soon" />
            <span className="pill pill-blue">English</span>
          </div>
        </div>

        <div style={{ maxWidth: 420, width: '100%', margin: '0 auto' }}>
          <div className="card" style={{ padding: 32, boxShadow: 'var(--shadow-md)' }}>
            <h2 style={{ fontSize: 22, fontWeight: 700, marginBottom: 6 }}>Sign in to Campus</h2>
            <p style={{ fontSize: 13.5, color: 'var(--text-muted)', marginBottom: 24 }}>
              Use your university account. You will be routed automatically to your role workspace.
            </p>

            {error && (
              <div
                style={{
                  background: 'var(--danger-soft)',
                  color: 'var(--danger)',
                  border: '1px solid #fecdd3',
                  borderRadius: 8,
                  padding: '10px 12px',
                  fontSize: 13,
                  marginBottom: 16,
                }}
              >
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              <div className="field">
                <label htmlFor="email">University Email</label>
                <input
                  id="email"
                  className="input"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@campus.test"
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="password">Password</label>
                <input
                  id="password"
                  className="input"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  required
                />
              </div>

              <button className="btn btn-primary" type="submit" disabled={loading} style={{ marginTop: 4 }}>
                {loading ? 'Signing in…' : 'Sign in'}
              </button>
            </form>

            <div
              style={{
                marginTop: 22,
                paddingTop: 18,
                borderTop: '1px solid var(--border)',
              }}
            >
              <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 8 }}>
                Quick-fill demo email (password from your local .env):
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {[
                  { label: 'Student', mail: 'student@campus.test' },
                  { label: 'Professor', mail: 'professor@campus.test' },
                  { label: 'Therapist', mail: 'therapist@campus.test' },
                ].map((r) => (
                  <button
                    key={r.label}
                    type="button"
                    className="btn btn-outline btn-sm"
                    onClick={() => setEmail(r.mail)}
                  >
                    {r.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>

        <div style={{ textAlign: 'center', fontSize: 12, color: 'var(--text-muted)' }}>
          Nile University · AI Smart &amp; Safe Campus (Website 1: Education &amp; Well-being)
        </div>
      </div>
    </div>
  );
}
