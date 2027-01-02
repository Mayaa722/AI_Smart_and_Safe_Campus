import { Found } from '../components/Found';
import { LiveCameraPanel } from '../components/LiveCameraPanel';
import type { RunningCamera } from '../components/LiveMirror';
import { ComingSoon } from '../components/Shell';
import { isFinished } from '../lib/rules';
import type { CameraItem, IncidentItem } from '../types';

interface Props {
  cameras: CameraItem[];
  incidents: IncidentItem[];
  /** Another page is open. A running camera then goes on as a small picture in the corner. */
  away: boolean;
  /** The page that is open shows the live picture itself, so there is no small one */
  mirrored: boolean;
  running: RunningCamera | null;
  wanted: { cameraId: string } | null;
  onProblem: (text: string) => void;
  onRunning: (camera: RunningCamera | null) => void;
  onExpired: () => void;
}

/** Stays loaded while Security uses other pages, so the camera does not stop during a review. */
export function LivePage({ cameras, incidents, away, mirrored, running, wanted, onProblem, onRunning, onExpired }: Props) {
  const open = running ? incidents.filter((i) => i.camera_id === running.cameraId && !isFinished(i)) : [];
  return (
    <div className={`live-page${away ? (running ? ` in-corner${mirrored ? ' mirrored' : ''}` : ' closed') : ''}`} role={away ? undefined : 'main'}>
      <LiveCameraPanel
        cameras={cameras}
        away={away}
        wanted={wanted}
        onProblem={onProblem}
        onExpired={onExpired}
        onRunning={onRunning}
      />
      {open.map((i) => (
        <Found key={i.incident_id} incident={i} />
      ))}
      <div className="note two">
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
