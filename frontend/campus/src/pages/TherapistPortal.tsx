import { FormEvent, useCallback, useEffect, useState } from 'react';
import { Bell, CalendarPlus, CheckCircle2, CircleSlash, ClipboardList, Lock, LogOut, RefreshCw, ShieldAlert } from 'lucide-react';
import { apiFetch, connectCampusSocket, logoutCampus } from '../api';
import { ComingSoonBadge } from '../components/ComingSoonBadge';
import type { TherapistAlert, User } from '../types';

interface Props {
  user: User;
  onSignedOut: () => void;
}

const DECISIONS = [
  { type: 'FOLLOW_UP', title: 'Schedule session', text: 'This student needs a follow-up session.', Icon: CalendarPlus },
  { type: 'NO_ACTION', title: 'No action', text: 'No session is needed right now.', Icon: CircleSlash },
] as const;

export function TherapistPortal({ user, onSignedOut }: Props) {
  const [alerts, setAlerts] = useState<TherapistAlert[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [detail, setDetail] = useState<TherapistAlert | null>(null);
  const [wsConnected, setWsConnected] = useState(false);

  const [decisionType, setDecisionType] = useState<'FOLLOW_UP' | 'NO_ACTION'>('FOLLOW_UP');
  const [note, setNote] = useState('');
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  const loadAlerts = useCallback(async () => {
    try {
      const data = await apiFetch<TherapistAlert[]>('/wellbeing/therapist/alerts');
      setAlerts(data);
      if (data.length > 0) {
        setSelectedId((prev) => (data.some((a) => a.alert_id === prev) ? prev : data[0].alert_id));
      }
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }, []);

  const loadAlertDetail = useCallback(async (alertId: string) => {
    if (!alertId) return;
    setErrorMsg('');
    try {
      const data = await apiFetch<TherapistAlert>(`/wellbeing/therapist/alerts/${alertId}`);
      setDetail(data);
    } catch (err: any) {
      setErrorMsg(err.message);
      setDetail(null);
    }
  }, []);

  useEffect(() => {
    loadAlerts();
    const disconnect = connectCampusSocket((msg) => {
      // READY comes after every (re)connection: catch up on what was missed
      if (msg.type === 'READY' || msg.type === 'WELLBEING_ALERT') {
        loadAlerts();
      } else if (msg.type === 'SESSION_EXPIRED') {
        onSignedOut();
      }
    }, setWsConnected);
    return disconnect;
  }, [loadAlerts, onSignedOut]);

  useEffect(() => {
    if (selectedId) loadAlertDetail(selectedId);
  }, [selectedId, loadAlertDetail]);

  const handleTake = async () => {
    if (!selectedId) return;
    setErrorMsg('');
    try {
      await apiFetch(`/wellbeing/therapist/alerts/${selectedId}/take`, { method: 'POST' });
      setStatusMsg('Case moved to IN_REVIEW.');
      await loadAlerts();
      await loadAlertDetail(selectedId);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleDecision = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    setErrorMsg('');
    try {
      await apiFetch(`/wellbeing/therapist/alerts/${selectedId}/decision`, {
        method: 'POST',
        body: JSON.stringify({ type: decisionType, note: note.trim() || null }),
      });
      setNote('');
      setStatusMsg('Clinical decision recorded and alert closed.');
      await loadAlerts();
      await loadAlertDetail(selectedId);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleSignOut = async () => {
    await logoutCampus();
    onSignedOut();
  };

  return (
    <div style={{ minHeight: '100vh', background: 'var(--clinical-bg)', color: 'var(--clinical-ink)', display: 'flex', flexDirection: 'column' }}>
      {/* Top Clinical Bar — matches Figma 16:3723 */}
      <header
        style={{
          height: 68,
          background: '#fff',
          borderBottom: '1px solid var(--clinical-border)',
          padding: '0 28px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div
            style={{
              width: 34,
              height: 34,
              borderRadius: 9,
              background: 'var(--violet-soft)',
              color: 'var(--violet)',
              display: 'grid',
              placeItems: 'center',
              fontWeight: 700,
            }}
          >
            NU
          </div>
          <div>
            <div style={{ fontSize: 15, fontWeight: 700 }}>Therapist Clinical Workspace</div>
            <div style={{ fontSize: 12, color: 'var(--clinical-muted)' }}>
              Consent-gated student crisis alerts · Raw chat text is never exposed
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span className={`pill ${wsConnected ? 'pill-violet' : 'pill-muted'}`}>
            <Bell size={12} /> {wsConnected ? 'Live Alerts Connected' : 'Connecting…'}
          </span>
          <span style={{ fontSize: 13, fontWeight: 600 }}>{user.name}</span>
          <button className="btn btn-outline btn-sm" onClick={handleSignOut}>
            <LogOut size={14} /> Sign out
          </button>
        </div>
      </header>

      <main style={{ padding: '22px 28px', flex: 1, display: 'flex', flexDirection: 'column', gap: 16 }}>
        {errorMsg && (
          <div className="card" style={{ background: 'var(--danger-soft)', borderColor: '#fecdd3', color: 'var(--danger)' }}>
            {errorMsg}
          </div>
        )}
        {statusMsg && (
          <div className="card" style={{ background: 'var(--violet-soft)', borderColor: '#ddd6fe', color: 'var(--violet)' }}>
            {statusMsg}
          </div>
        )}

        {/* 3-Column Clinical Workspace — matches Figma 16:3752 */}
        <div style={{ display: 'grid', gridTemplateColumns: '320px 1fr 340px', gap: 18, alignItems: 'start' }}>
          {/* Column 1: Alert Queue */}
          <section className="card" style={{ borderColor: 'var(--clinical-border)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
              <h3 style={{ fontSize: 15, fontWeight: 700 }}>Alert Queue ({alerts.length})</h3>
              <button className="btn btn-outline btn-sm" onClick={loadAlerts}>
                <RefreshCw size={13} />
              </button>
            </div>

            {alerts.length === 0 ? (
              <div style={{ fontSize: 13, color: 'var(--clinical-muted)', padding: '20px 0' }}>
                No consented student crisis alerts at this time.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {alerts.map((a) => (
                  <button
                    key={a.alert_id}
                    onClick={() => setSelectedId(a.alert_id)}
                    style={{
                      textAlign: 'left',
                      padding: 12,
                      borderRadius: 10,
                      border:
                        selectedId === a.alert_id
                          ? '2px solid var(--violet)'
                          : '1px solid var(--clinical-border)',
                      background: selectedId === a.alert_id ? 'var(--violet-soft)' : '#fff',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                      <span className="pill pill-danger">{a.alert_type}</span>
                      <span className="pill pill-muted">{a.status}</span>
                    </div>
                    <div style={{ fontSize: 13.5, fontWeight: 600 }}>
                      {a.student.name} ({a.student.student_id})
                    </div>
                    <div className="mono" style={{ fontSize: 11.5, color: 'var(--clinical-muted)', marginTop: 4 }}>
                      Risk L{a.risk_level} · {new Date(a.created_at).toLocaleString()}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>

          {/* Column 2: Student Case View */}
          <section style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div className="card" style={{ borderColor: 'var(--clinical-border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <h3 style={{ fontSize: 15.5, fontWeight: 700 }}>Student Case View</h3>
                <span className="pill pill-violet">
                  <Lock size={12} /> Therapist Consent Active
                </span>
              </div>

              {detail ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                  <strong style={{ fontSize: 15 }}>
                    {detail.student.name} ({detail.student.student_id})
                  </strong>
                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                    <span className="pill pill-danger">
                      <ShieldAlert size={12} /> {detail.alert_type} (Level {detail.risk_level})
                    </span>
                    <span className="pill pill-blue">Status: {detail.status}</span>
                  </div>
                  <div
                    style={{
                      padding: 14,
                      borderRadius: 10,
                      background: 'var(--clinical-bg)',
                      border: '1px solid var(--clinical-border)',
                    }}
                  >
                    <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--clinical-muted)', marginBottom: 6 }}>
                      FIXED ALERT SUMMARY (ENCRYPTED AT REST)
                    </div>
                    <p style={{ fontSize: 14 }}>{detail.summary || 'Crisis threshold reached during Bloom check.'}</p>
                  </div>
                  {detail.decision && (
                    <div style={{ padding: 12, borderRadius: 8, background: 'var(--success-soft)', color: 'var(--success)' }}>
                      <strong>Decision:</strong> {DECISIONS.find((d) => d.type === detail.decision?.type)?.title ?? detail.decision.type}
                      {detail.decision.note && <div>Note: {detail.decision.note}</div>}
                    </div>
                  )}
                </div>
              ) : (
                <p style={{ fontSize: 13.5, color: 'var(--clinical-muted)' }}>
                  Select an alert from the queue to inspect the case summary.
                </p>
              )}
            </div>

            {/* GRAD II Static Panels matching Figma 16:3752 */}
            <div className="card-static">
              <ComingSoonBadge />
              <h4 style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>
                Well-being &amp; Academic Trends
              </h4>
              <p style={{ fontSize: 13, color: 'var(--clinical-muted)' }}>
                Longitudinal mood/stress baselines and academic correlation trends are scheduled for
                GRAD II.
              </p>
            </div>

            <div className="card-static">
              <ComingSoonBadge />
              <h4 style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>
                Pre-Meeting AI Summary
              </h4>
              <p style={{ fontSize: 13, color: 'var(--clinical-muted)' }}>
                Automated clinician brief synthesis (with student consent) is scheduled for GRAD II.
              </p>
            </div>
          </section>

          {/* Column 3: Action Panel */}
          <section style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div className="card" style={{ borderColor: 'var(--clinical-border)' }}>
              <h3 style={{ fontSize: 15, fontWeight: 700, marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
                <ClipboardList size={16} color="#7c3aed" /> Clinical Actions
              </h3>

              {detail && detail.status === 'OPEN' && (
                <button
                  className="btn btn-violet"
                  style={{ width: '100%', marginBottom: 14 }}
                  onClick={handleTake}
                >
                  Take Case (Start Review)
                </button>
              )}

              <form onSubmit={handleDecision} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div role="radiogroup" aria-label="Your decision" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <span style={{ fontSize: 13, fontWeight: 600 }}>Your decision</span>
                  {DECISIONS.map(({ type, title, text, Icon }) => (
                    <button
                      key={type}
                      type="button"
                      role="radio"
                      aria-checked={decisionType === type}
                      className={`decision${decisionType === type ? ' chosen' : ''}`}
                      onClick={() => setDecisionType(type)}
                    >
                      <Icon size={20} />
                      <span>
                        <strong>{title}</strong>
                        <small>{text}</small>
                      </span>
                    </button>
                  ))}
                </div>

                <div className="field">
                  <label>Clinical Notes (Encrypted)</label>
                  <textarea
                    className="textarea"
                    rows={4}
                    placeholder="Record confidential clinical notes…"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                  />
                </div>

                <button
                  className="btn btn-violet"
                  type="submit"
                  disabled={detail?.status !== 'IN_REVIEW'}
                >
                  <CheckCircle2 size={15} /> Submit Decision &amp; Close
                </button>
              </form>
            </div>

            <div className="card-static">
              <ComingSoonBadge />
              <h4 style={{ fontSize: 14, fontWeight: 700, marginBottom: 4 }}>
                Arrange Session Scheduler
              </h4>
              <p style={{ fontSize: 12.5, color: 'var(--clinical-muted)' }}>
                Direct appointment booking with students arrives in GRAD II.
              </p>
            </div>

            <div className="card-static">
              <ComingSoonBadge />
              <h4 style={{ fontSize: 14, fontWeight: 700, marginBottom: 4 }}>Read-Only Audit Log</h4>
              <p style={{ fontSize: 12.5, color: 'var(--clinical-muted)' }}>
                Clinician audit timeline viewer arrives in GRAD II.
              </p>
            </div>
          </section>
        </div>
      </main>

      <footer
        style={{
          padding: '10px 28px',
          borderTop: '1px solid var(--clinical-border)',
          background: '#fff',
          fontSize: 12,
          color: 'var(--clinical-muted)',
          display: 'flex',
          justifyContent: 'space-between',
        }}
      >
        <span>Privacy notice: Therapist access is strictly controlled by student consent switches.</span>
        <span>Demo helpline 123456 — DEMO NUMBER, NOT REAL</span>
      </footer>
    </div>
  );
}
