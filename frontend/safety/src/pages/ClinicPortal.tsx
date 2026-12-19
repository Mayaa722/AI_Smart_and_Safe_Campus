import { FormEvent, useCallback, useEffect, useState } from 'react';
import { Activity, CheckCircle2, HeartPulse, LogOut, MapPin, RefreshCw } from 'lucide-react';
import { apiFetch, connectSafetySocket, logoutSafety } from '../api';
import { ComingSoonBadge } from '../components/ComingSoonBadge';
import type { MedicalRequestItem, User } from '../types';

interface Props {
  user: User;
  onSignedOut: () => void;
}

export function ClinicPortal({ user, onSignedOut }: Props) {
  const [requests, setRequests] = useState<MedicalRequestItem[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [wsConnected, setWsConnected] = useState(false);
  const [outcome, setOutcome] = useState('');
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  const loadRequests = useCallback(async () => {
    try {
      const data = await apiFetch<MedicalRequestItem[]>('/safety/medical-requests');
      setRequests(data);
      if (data.length > 0) {
        setSelectedId((prev) =>
          data.some((r) => r.request_id === prev) ? prev : data[0].request_id,
        );
      }
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }, []);

  useEffect(() => {
    loadRequests();
    const disconnect = connectSafetySocket((msg) => {
      if (msg.type === 'SESSION_EXPIRED') onSignedOut();
      else loadRequests();
    }, setWsConnected);
    return disconnect;
  }, [loadRequests, onSignedOut]);

  const selected = requests.find((r) => r.request_id === selectedId) || null;

  const updateStatus = async (status: 'ACKNOWLEDGED' | 'DISPATCHED' | 'HANDLED', clinicalOutcome?: string) => {
    if (!selected) return;
    setErrorMsg('');
    try {
      await apiFetch(`/safety/medical-requests/${selected.request_id}/status`, {
        method: 'POST',
        body: JSON.stringify({
          status,
          clinical_outcome: clinicalOutcome || null,
        }),
      });
      setOutcome('');
      setStatusMsg(`Request updated to ${status}.`);
      await loadRequests();
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleOutcomeSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!outcome.trim()) return;
    updateStatus('HANDLED', outcome.trim());
  };

  const handleSignOut = async () => {
    await logoutSafety();
    onSignedOut();
  };

  return (
    <div style={{ minHeight: '100vh', background: 'var(--clinic-bg)', color: 'var(--clinic-text)', display: 'flex', flexDirection: 'column' }}>
      {/* Top Clinic Navigation — matches Figma 16:6501 */}
      <header
        style={{
          height: 68,
          background: '#fff',
          borderBottom: '1px solid var(--clinic-border)',
          padding: '0 28px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div
            style={{
              width: 34,
              height: 34,
              borderRadius: 9,
              background: '#ecfdf5',
              color: '#06734f',
              display: 'grid',
              placeItems: 'center',
            }}
          >
            <HeartPulse size={18} />
          </div>
          <div>
            <div style={{ fontSize: 15, fontWeight: 700 }}>Campus Clinic — Medical Response</div>
            <div style={{ fontSize: 12, color: 'var(--clinic-muted)' }}>
              Live dispatch requests from Campus Security
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span className={`pill ${wsConnected ? 'pill-clinic-emerald' : 'pill-clinic-violet'}`}>
            <Activity size={12} /> {wsConnected ? 'Live Dispatch Connected' : 'Connecting…'}
          </span>
          <button className="btn btn-clinic-outline btn-sm" onClick={loadRequests}>
            <RefreshCw size={13} /> Refresh
          </button>
          <span style={{ fontSize: 13, fontWeight: 600 }}>{user.name}</span>
          <button className="btn btn-clinic-outline btn-sm" onClick={handleSignOut}>
            <LogOut size={13} /> Sign out
          </button>
        </div>
      </header>

      <main style={{ padding: '22px 28px', flex: 1, display: 'flex', flexDirection: 'column', gap: 16 }}>
        {errorMsg && (
          <div className="clinic-card" style={{ borderColor: '#b91c32', background: '#fff1f2', color: '#b91c32' }}>
            {errorMsg}
          </div>
        )}
        {statusMsg && (
          <div className="clinic-card" style={{ borderColor: '#10b981', background: '#ecfdf5', color: '#06734f' }}>
            {statusMsg}
          </div>
        )}

        {/* 3-Column Medical Response Workspace — matches Figma 16:6531 */}
        <div style={{ display: 'grid', gridTemplateColumns: '320px 1fr 340px', gap: 18, alignItems: 'start' }}>
          {/* Column 1: Incoming Medical Queue + Responder Availability */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <section className="clinic-card">
              <h3 style={{ fontSize: 15, fontWeight: 700, marginBottom: 12 }}>
                Incoming Medical Queue ({requests.length})
              </h3>
              {requests.length === 0 ? (
                <div style={{ fontSize: 13, color: 'var(--clinic-muted)', padding: '16px 0' }}>
                  No medical assistance requests right now.
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {requests.map((r) => (
                    <button
                      key={r.request_id}
                      onClick={() => setSelectedId(r.request_id)}
                      style={{
                        textAlign: 'left',
                        padding: 12,
                        borderRadius: 10,
                        border:
                          selectedId === r.request_id
                            ? '2px solid var(--clinic-violet)'
                            : '1px solid var(--clinic-border)',
                        background: selectedId === r.request_id ? 'var(--clinic-violet-soft)' : '#fff',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                        <span className="pill pill-clinic-red">{r.incident_type || 'EMERGENCY'}</span>
                        <span className="pill pill-clinic-emerald">{r.status}</span>
                      </div>
                      <div style={{ fontSize: 13.5, fontWeight: 600 }}>{r.location}</div>
                      <div className="mono" style={{ fontSize: 11, color: 'var(--clinic-muted)', marginTop: 4 }}>
                        {new Date(r.created_at).toLocaleString()}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </section>

            <section className="clinic-card-static">
              <ComingSoonBadge theme="light" />
              <h4 style={{ fontSize: 14, fontWeight: 700, marginBottom: 6 }}>Responder Availability</h4>
              <p style={{ fontSize: 12.5, color: 'var(--clinic-muted)' }}>
                Live shift roster and on-duty EMT availability tracking arrives in GRAD II.
              </p>
            </section>
          </div>

          {/* Column 2: Incident Coordination */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <section className="clinic-card">
              <h3 style={{ fontSize: 15.5, fontWeight: 700, marginBottom: 12 }}>
                Selected Incident Clinical Brief
              </h3>
              {selected ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <span className="pill pill-clinic-red">{selected.incident_type || 'INCIDENT'}</span>
                    {selected.severity && <span className="pill pill-clinic-violet">Severity: {selected.severity}</span>}
                    <span className="pill pill-clinic-emerald">Status: {selected.status}</span>
                  </div>
                  <div style={{ fontSize: 14.5, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6 }}>
                    <MapPin size={15} color="#06734f" /> Location: {selected.location}
                  </div>
                  <div className="mono" style={{ fontSize: 12, color: 'var(--clinic-muted)' }}>
                    Request ID: {selected.request_id} · Created: {new Date(selected.created_at).toLocaleString()}
                  </div>
                  {selected.clinical_outcome && (
                    <div style={{ padding: 12, borderRadius: 8, background: '#ecfdf5', color: '#06734f' }}>
                      <strong>Recorded Outcome:</strong> {selected.clinical_outcome}
                    </div>
                  )}
                </div>
              ) : (
                <p style={{ fontSize: 13.5, color: 'var(--clinic-muted)' }}>
                  Select a request from the queue to coordinate medical dispatch.
                </p>
              )}
            </section>

            <section className="clinic-card-static" style={{ minHeight: 200 }}>
              <ComingSoonBadge theme="light" />
              <h4 style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>Campus Responder Map</h4>
              <p style={{ fontSize: 13, color: 'var(--clinic-muted)' }}>
                Live GPS campus responder map and shortest medical routing arrive in GRAD II.
              </p>
            </section>
          </div>

          {/* Column 3: Status Panel */}
          <section className="clinic-card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <h3 style={{ fontSize: 15, fontWeight: 700 }}>Dispatch Status &amp; Outcome</h3>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <button
                className="btn btn-violet"
                disabled={!selected || selected.status !== 'PENDING'}
                onClick={() => updateStatus('ACKNOWLEDGED')}
              >
                1. Acknowledge Request
              </button>
              <button
                className="btn btn-blue"
                disabled={!selected || selected.status !== 'ACKNOWLEDGED'}
                onClick={() => updateStatus('DISPATCHED')}
              >
                2. Mark Team Dispatched
              </button>
            </div>

            <form onSubmit={handleOutcomeSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 12, borderTop: '1px solid var(--clinic-border)' }}>
              <label style={{ fontSize: 13, fontWeight: 600 }}>3. Log Clinical Outcome &amp; Close</label>
              <textarea
                className="clinic-textarea"
                rows={4}
                placeholder="Summarize triage, treatment, or hospital transfer…"
                value={outcome}
                onChange={(e) => setOutcome(e.target.value)}
                disabled={!selected || selected.status === 'HANDLED'}
              />
              <button
                className="btn btn-emerald"
                type="submit"
                disabled={!selected || selected.status !== 'DISPATCHED' || !outcome.trim()}
              >
                <CheckCircle2 size={15} /> Mark Handled
              </button>
            </form>
          </section>
        </div>
      </main>
    </div>
  );
}
