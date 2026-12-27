import { useState } from 'react';
import { Found } from '../components/Found';
import { LiveCameraPanel } from '../components/LiveCameraPanel';
import { ComingSoon } from '../components/Shell';
import { isFinished } from '../lib/rules';
import type { CameraItem, IncidentItem } from '../types';

export function LivePage({ cameras, incidents, onExpired }: { cameras: CameraItem[]; incidents: IncidentItem[]; onExpired: () => void }) {
  const [running, setRunning] = useState('');
  const open = running ? incidents.filter((i) => i.camera_id === running && !isFinished(i)) : [];
  return (
    <main>
      <LiveCameraPanel cameras={cameras} onExpired={onExpired} onRunning={setRunning} />
      {open.map((i) => (
        <Found key={i.incident_id} incident={i} />
      ))}
      <div className="below two">
        <section>
          <h2>Good to know</h2>
          <p className="muted">
            This uses the camera of this computer. It stops when you leave this page, and one person can use a camera at a time.
          </p>
        </section>
        <ComingSoon title="Campus cameras">Cameras around the campus are planned for GRAD II.</ComingSoon>
      </div>
    </main>
  );
}
