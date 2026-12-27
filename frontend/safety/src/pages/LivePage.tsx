import { useState } from 'react';
import { Found } from '../components/Found';
import { LiveCameraPanel } from '../components/LiveCameraPanel';
import { ComingSoon } from '../components/Shell';
import { isFinished } from '../lib/rules';
import type { CameraItem, IncidentItem } from '../types';

interface Props {
  cameras: CameraItem[];
  incidents: IncidentItem[];
  /** Another page is open. A running camera then goes on as a small picture in the corner. */
  away: boolean;
  onExpired: () => void;
  onStopped: () => void;
}

/** Stays loaded while Security uses other pages, so the camera does not stop during a review. */
export function LivePage({ cameras, incidents, away, onExpired, onStopped }: Props) {
  const [running, setRunning] = useState('');
  const open = running ? incidents.filter((i) => i.camera_id === running && !isFinished(i)) : [];
  return (
    <div className={`live-page${away ? (running ? ' in-corner' : ' closed') : ''}`} role={away ? undefined : 'main'}>
      <LiveCameraPanel
        cameras={cameras}
        away={away}
        onExpired={onExpired}
        onRunning={(id) => {
          if (running && !id) onStopped();
          setRunning(id);
        }}
      />
      {open.map((i) => (
        <Found key={i.incident_id} incident={i} />
      ))}
      <div className="below two">
        <section>
          <h2>Good to know</h2>
          <p className="muted">
            This uses the camera of this computer. It keeps running while you use the other pages, until you stop it or sign out. One person can use a camera at a time.
          </p>
        </section>
        <ComingSoon title="Campus cameras">Cameras around the campus are planned for GRAD II.</ComingSoon>
      </div>
    </div>
  );
}
