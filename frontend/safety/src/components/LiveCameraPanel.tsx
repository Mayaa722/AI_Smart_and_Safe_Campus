import { useCallback, useEffect, useRef, useState } from 'react';
import { getToken } from '../api';
import { drawBoxes, peopleText, type Box } from '../lib/boxes';
import type { CameraItem } from '../types';
import { LensPicture } from './Brand';
import { Icon, type IconName } from './Icon';
import type { RunningCamera } from './LiveMirror';
import { ErrorNote } from './Shell';

interface Corners {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

interface LiveBox extends Corners {
  label: string;
  confidence: number;
}

/** Only sent during violence */
interface LivePerson extends Corners {
  group: boolean;
}

/** The model counts in pixels of the smaller picture that was sent; the website counts in parts of the picture. */
function shared(boxes: LiveBox[], people: LivePerson[], width: number, height: number): Box[] {
  const corners = (b: Corners) => ({ x1: b.x1 / width, y1: b.y1 / height, x2: b.x2 / width, y2: b.y2 / height });
  return [
    ...people.map((p): Box => ({ label: 'PERSON', confidence: null, group: p.group, ...corners(p) })),
    ...boxes.map(
      (b): Box => ({ label: b.label.toLowerCase().includes('fire') ? 'FIRE' : 'SMOKE', confidence: b.confidence, ...corners(b) }),
    ),
  ];
}

interface LiveViolence {
  status: 'STARTING' | 'CHECKING' | 'TOO_FEW_FRAMES' | 'FAILED';
  alarm?: 'VIOLENCE' | 'POSSIBLE_VIOLENCE' | null;
  off_by_fire?: boolean;
  score?: number | null;
  people?: number; // the most people at once in the last 2 seconds
}

const NOTHING_SEEN: RunningCamera['seen']['current'] = { width: 0, height: 0, boxes: [], peopleName: null };

type Seen = { score: number; at: number };
type State = 'off' | 'ok' | 'seen' | 'maybe';

const HOLD_MS = 1000; // a detection stays this long, so the text does not flicker between two pictures
const percent = (score: number) => `${Math.round(score * 100)}%`;

function violenceState(v: LiveViolence | null): [State, string] {
  if (!v || v.status === 'STARTING') return ['off', 'Starting, needs 2 seconds of video'];
  if (v.status === 'TOO_FEW_FRAMES') return ['off', 'Not checked: the camera sends too few pictures per second'];
  if (v.status === 'FAILED') return ['off', 'The last check failed. Trying again'];
  const score = v.score == null ? '' : `, score ${percent(v.score)}`;
  if (v.off_by_fire) return ['maybe', 'Possible violence, only logged because of the open fire incident'];
  if (v.alarm === 'VIOLENCE') return ['seen', `Violence${score}`];
  if (v.alarm === 'POSSIBLE_VIOLENCE') return ['maybe', `Possible violence${score}`];
  return ['ok', 'Not seen'];
}

function cameraProblem(err: unknown): string {
  const name = err instanceof DOMException ? err.name : '';
  if (name === 'NotAllowedError') return 'The browser may not use the camera. Allow it in the address bar, then try again.';
  if (name === 'NotFoundError') return 'No camera was found on this computer.';
  if (name === 'NotReadableError') return 'The camera is used by another program. Close it, then try again.';
  return err instanceof Error && err.message ? err.message : 'The camera could not be started.';
}

interface Props {
  cameras: CameraItem[];
  /** Another page is open: only the small picture is shown */
  away: boolean;
  onExpired: () => void;
  /** Another page asks to start this camera. A new object asks again. */
  wanted: { cameraId: string } | null;
  /** The camera could not start, or it stopped by itself */
  onProblem: (text: string) => void;
  /** The camera that is running, or null */
  onRunning: (camera: RunningCamera | null) => void;
}

const KEY = 'safety_camera'; // the running camera: a page refresh starts it again
const RETRIES = 3; // after a refresh the backend may need a moment to free the camera

/** Sends the picture of this computer's camera to the models and draws what they see. Stops at sign-out. */
export function LiveCameraPanel({ cameras, away, wanted, onExpired, onProblem, onRunning }: Props) {
  const [before] = useState(() => sessionStorage.getItem(KEY)); // it ran before a page refresh
  const [chosen, setChosen] = useState(before ?? '');
  const [phase, setPhase] = useState<'off' | 'starting' | 'on'>('off');
  const [error, setError] = useState('');
  const [violence, setViolence] = useState<LiveViolence | null>(null);
  const [seen, setSeen] = useState<{ fire: Seen | null; smoke: Seen | null }>({ fire: null, smoke: null });
  const cameraId = chosen || cameras[0]?.camera_id || '';

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const overlayRef = useRef<HTMLCanvasElement | null>(null);
  const lastSeen = useRef<RunningCamera['seen']['current']>(NOTHING_SEEN);
  const wsRef = useRef<WebSocket | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const attempt = useRef(0); // grows at every start and stop, so an old start cannot turn the camera on again

  const stop = useCallback(() => {
    attempt.current++;
    sessionStorage.removeItem(KEY);
    if (timerRef.current) window.clearInterval(timerRef.current);
    timerRef.current = null;
    if (wsRef.current) {
      wsRef.current.onclose = null;
      wsRef.current.close();
    }
    wsRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    lastSeen.current = NOTHING_SEEN;
    drawBoxes(overlayRef.current, lastSeen.current, [], null);
    setPhase('off');
    setViolence(null);
    setSeen({ fire: null, smoke: null });
  }, []);

  useEffect(() => stop, [stop]);

  const reportRunning = useRef(onRunning);
  reportRunning.current = onRunning;
  useEffect(() => {
    const stream = streamRef.current;
    reportRunning.current(phase === 'on' && stream ? { cameraId, stream, seen: lastSeen } : null);
  }, [phase, cameraId]);

  // The boxes are drawn all the time, because the picture also changes its size: here, in the corner and on full screen.
  useEffect(() => {
    if (phase !== 'on') return;
    let handle = 0;
    const draw = () => {
      handle = requestAnimationFrame(draw);
      drawBoxes(overlayRef.current, lastSeen.current, lastSeen.current.boxes, lastSeen.current.peopleName);
    };
    draw();
    return () => cancelAnimationFrame(handle);
  }, [phase]);

  const remember = (boxes: LiveBox[]) => {
    const now = Date.now();
    const best = (fire: boolean) =>
      boxes.filter((b) => b.label.toLowerCase().includes('fire') === fire).reduce((m, b) => Math.max(m, b.confidence), 0);
    const next = (old: Seen | null, score: number) =>
      score > 0 ? { score, at: now } : old && now - old.at < HOLD_MS ? old : null;
    setSeen((s) => ({ fire: next(s.fire, best(true)), smoke: next(s.smoke, best(false)) }));
  };

  const problem = useRef(onProblem);
  problem.current = onProblem;
  const fail = (text: string) => {
    setError(text);
    problem.current(text);
  };

  const start = async (cameraId: string, retries = 0) => {
    if (!cameraId) return;
    stop();
    const mine = attempt.current;
    let worked = false;
    setChosen(cameraId);
    setError('');
    setPhase('starting');
    try {
      if (!navigator.mediaDevices) throw new Error('This browser gives no access to the camera on this address.');
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      if (mine !== attempt.current) {
        stream.getTracks().forEach((t) => t.stop()); // the page was left while the browser asked
        return;
      }
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      if (mine !== attempt.current) return;
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/safety/camera`);
      wsRef.current = ws;

      // The token is sent in the first message, never in the address
      ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: getToken(), camera_id: cameraId }));

      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'READY') {
          worked = true;
          sessionStorage.setItem(KEY, cameraId);
          setPhase('on');
          const fps = msg.max_fps || 8;
          const capture = document.createElement('canvas');
          timerRef.current = window.setInterval(
            () => {
              const v = videoRef.current;
              if (!v || ws.readyState !== WebSocket.OPEN || !v.videoWidth) return;
              capture.width = Math.min(640, v.videoWidth);
              capture.height = Math.round((capture.width / v.videoWidth) * v.videoHeight);
              const c = capture.getContext('2d');
              if (!c) return;
              c.drawImage(v, 0, 0, capture.width, capture.height);
              capture.toBlob(
                (blob) => {
                  if (blob && ws.readyState === WebSocket.OPEN) {
                    blob.arrayBuffer().then((buf) => ws.readyState === WebSocket.OPEN && ws.send(buf));
                  }
                },
                'image/jpeg',
                0.75,
              );
            },
            Math.round(1000 / fps),
          );
        } else if (msg.type === 'BOXES') {
          lastSeen.current = {
            width: msg.width,
            height: msg.height,
            boxes: shared(msg.boxes || [], msg.people || [], msg.width, msg.height),
            peopleName: msg.violence?.alarm === 'POSSIBLE_VIOLENCE' ? 'Possible violence' : 'Violence',
          };
          remember(msg.boxes || []);
          setViolence(msg.violence || null);
          setError('');
        } else if (msg.type === 'ERROR') {
          setError(msg.detail || 'The live camera had a problem.');
        } else if (msg.type === 'SESSION_EXPIRED') {
          onExpired();
        }
      };

      ws.onclose = (ev) => {
        stop();
        if (!worked && retries > 0) {
          setPhase('starting');
          const next = attempt.current;
          window.setTimeout(() => next === attempt.current && start(cameraId, retries - 1), 1000);
          return;
        }
        fail(ev.reason || 'The connection of the camera ended. Start it again.');
      };
    } catch (err) {
      if (mine !== attempt.current) return;
      stop();
      fail(cameraProblem(err));
    }
  };

  const startRef = useRef(start);
  startRef.current = start;
  useEffect(() => {
    if (before) startRef.current(before, RETRIES);
  }, [before]);
  useEffect(() => {
    if (wanted) startRef.current(wanted.cameraId);
  }, [wanted]);

  const on = phase === 'on';
  const simple = (s: Seen | null, name: string): [State, string] =>
    s ? ['seen', `${name}, score ${percent(s.score)}`] : ['ok', 'Not seen'];
  const every = 'Checked on every picture';
  const checks: { name: string; icon: IconName; note: string; state: State; text: string }[] = (
    [
      ['Fire', 'fire', every, simple(seen.fire, 'Fire')],
      ['Smoke', 'smoke', every, simple(seen.smoke, 'Smoke')],
      ['Violence', 'violence', 'Checked every 2 seconds', violenceState(violence)],
    ] as [string, IconName, string, [State, string]][]
  ).map(([name, icon, note, [state, text]]) => ({
    name,
    icon,
    note,
    state: on ? state : 'off',
    text: on ? text : 'Not checking',
  }));

  return (
    <>
      <div className="page-title">
        <div>
          <h1>Live camera</h1>
          <p>Fire, smoke and violence are checked on the same picture.</p>
        </div>
        <div className="camera-choice">
          <label>
            <span>Camera</span>
            <select value={cameraId} onChange={(e) => setChosen(e.target.value)} disabled={phase !== 'off'}>
              {cameras.map((c) => (
                <option key={c.camera_id} value={c.camera_id}>
                  {c.location}
                </option>
              ))}
            </select>
          </label>
          {phase !== 'off' && (
            <button type="button" className="button" onClick={stop}>
              <Icon name="stop" />
              Stop camera
            </button>
          )}
        </div>
      </div>
      <ErrorNote>{error}</ErrorNote>
      <div className="live-grid">
        <section className="screen" aria-label="Camera picture">
          <video ref={videoRef} muted playsInline className="fill" />
          <canvas ref={overlayRef} className="fill" />
          {on && (
            <span className="live-badge">
              <i />
              Live{violence?.people ? `, ${peopleText(violence.people)}` : ''}
            </span>
          )}
          {on && away && (
            <>
              <a className="cover" href="#/live" aria-label="Open the live camera" />
              <button type="button" className="corner-stop" onClick={stop}>
                Stop
              </button>
            </>
          )}
          {!on && (
            <div className="screen-message opaque">
              <LensPicture size={110} />
              <h2>{phase === 'starting' ? 'Starting the camera' : 'The camera is off'}</h2>
              {phase === 'off' && (
                <button type="button" className="button on-dark big" onClick={() => start(cameraId)} disabled={!cameraId}>
                  <Icon name="camera" />
                  Start camera
                </button>
              )}
              <p>{cameraId ? 'Your browser asks for permission the first time.' : 'No camera is set up yet.'}</p>
            </div>
          )}
        </section>
        <section className="checks">
          <h2>{on ? 'Checking now' : 'What it checks'}</h2>
          <ol>
            {checks.map((c) => (
              <li key={c.name} className={c.state}>
                <i>
                  {(c.state === 'seen' || c.state === 'maybe') && <Icon name={c.icon} size={17} />}
                  {c.state === 'ok' && <Icon name="check" size={15} />}
                </i>
                <div>
                  <b>{c.name}</b>
                  <p>{c.text}</p>
                  <small>{c.note}</small>
                </div>
              </li>
            ))}
          </ol>
          <p className="muted">A detection opens an incident by itself. The campus is told only after you confirm.</p>
        </section>
      </div>
    </>
  );
}
