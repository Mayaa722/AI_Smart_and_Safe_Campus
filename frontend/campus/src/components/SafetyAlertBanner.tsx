import { AlertTriangle, CheckCircle2, ShieldCheck } from 'lucide-react';
import { apiFetch } from '../api';
import type { CampusAlert } from '../types';

interface Props {
  alerts: CampusAlert[];
  onAcknowledged: (alertId: string) => void;
}

export function SafetyAlertBanner({ alerts, onAcknowledged }: Props) {
  if (alerts.length === 0) {
    return (
      <div
        className="card"
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          background: '#f0fdfa',
          borderColor: '#99f6e4',
          padding: '14px 18px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <ShieldCheck size={20} color="#0f766e" />
          <div>
            <div style={{ fontSize: 13.5, fontWeight: 600, color: '#0f766e' }}>
              Campus Safety Status: All Clear
            </div>
            <div style={{ fontSize: 12, color: '#475569' }}>
              No active emergency alerts. Live updates connected via WebSocket.
            </div>
          </div>
        </div>
        <span className="pill pill-teal">Live</span>
      </div>
    );
  }

  const handleAck = async (alertId: string) => {
    try {
      await apiFetch(`/campus/alerts/${alertId}/acknowledge`, { method: 'POST' });
      onAcknowledged(alertId);
    } catch {
      // ignore if already acknowledged
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {alerts.map((a) => (
        <div
          key={a.alert_id}
          className="card"
          style={{
            background: '#fff0f1',
            borderColor: '#fecdd3',
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'space-between',
            gap: 16,
            padding: '16px 20px',
          }}
        >
          <div style={{ display: 'flex', gap: 12 }}>
            <AlertTriangle size={22} color="#dc434a" style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                <span className="pill pill-danger">{a.action_type}</span>
                {a.location && (
                  <span style={{ fontSize: 12.5, fontWeight: 600, color: '#0f172a' }}>
                    {a.location}
                  </span>
                )}
                <span className="mono" style={{ fontSize: 11.5, color: '#64748b' }}>
                  {new Date(a.sent_at).toLocaleTimeString()}
                </span>
              </div>
              <p style={{ fontSize: 14, color: '#0f172a', fontWeight: 500 }}>{a.instructions}</p>
            </div>
          </div>
          {a.acknowledged ? (
            <span className="pill pill-success" style={{ flexShrink: 0 }}>
              <CheckCircle2 size={13} /> Acknowledged
            </span>
          ) : (
            <button
              className="btn btn-danger btn-sm"
              style={{ flexShrink: 0 }}
              onClick={() => handleAck(a.alert_id)}
            >
              Acknowledge
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
