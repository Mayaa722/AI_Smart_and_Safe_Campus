import { AlertTriangle, CheckCircle2, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { apiFetch } from '../api';
import type { CampusAlert } from '../types';

interface Props {
  /** null = not known yet, or the last request failed. */
  alerts: CampusAlert[] | null;
  connected: boolean;
  onAcknowledged: (alertId: string) => void;
}

/** Green "All Clear", red while an alert is active. It is never green while the website cannot know. */
export function SafetyBar({ alerts, connected, onAcknowledged }: Props) {
  const [failed, setFailed] = useState('');
  const active = (alerts ?? []).filter((a) => !a.replaced);

  const acknowledge = async (id: string) => {
    setFailed('');
    try {
      await apiFetch(`/campus/alerts/${id}/acknowledge`, { method: 'POST' });
      onAcknowledged(id);
    } catch {
      setFailed(id);
    }
  };

  if (active.length > 0) {
    return (
      <div role="alert" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {active.map((a) => (
          <div key={a.alert_id} className="safety-bar danger">
            <AlertTriangle size={22} style={{ flexShrink: 0, marginTop: 2 }} />
            <div style={{ flex: 1 }}>
              <div className="safety-title">
                {words(a.action_type)}
                {a.location && `: ${a.location}`}
              </div>
              <p>{a.instructions}</p>
              {failed === a.alert_id && <p>This could not be sent. Please try again.</p>}
            </div>
            {a.acknowledged ? (
              <span className="safety-done">
                <CheckCircle2 size={15} /> Acknowledged
              </span>
            ) : (
              <button className="btn btn-sm safety-button" onClick={() => acknowledge(a.alert_id)}>
                Acknowledge
              </button>
            )}
          </div>
        ))}
      </div>
    );
  }
  if (alerts === null || !connected) {
    return (
      <div className="safety-bar waiting" role="status">
        Connecting to campus alerts…
      </div>
    );
  }
  return (
    <div className="safety-bar clear" role="status">
      <ShieldCheck size={20} /> All Clear
    </div>
  );
}

/** "AVOID_AREA" -> "Avoid area" */
const words = (code: string) => (code.charAt(0) + code.slice(1).toLowerCase()).replace(/_/g, ' ');
