import { useCallback, useEffect, useRef, useState } from 'react';
import { Flame, Maximize, ShieldCheck, Swords, Users, X } from 'lucide-react';
import { apiFetch } from '../api';
import type { VideoUploadItem } from '../types';

interface Box {
  label: 'FIRE' | 'SMOKE' | 'PERSON';
  confidence: number | null;
  x1: number; // 0 to 1, part of the picture
  y1: number;
  x2: number;
  y2: number;
  group: boolean;
}

interface Boxes {
  available: boolean;
  frames: { t: number; boxes: Box[] }[];
  windows: {
    start: number;
    end: number;
    score: number;
    people: number;
    alarm: 'VIOLENCE' | 'POSSIBLE_VIOLENCE' | null;
    off_by_fire: boolean;
  }[];
  fire_from: number | null;
  crowd_threshold: number;
}

type Kind = 'FIRE' | 'SMOKE' | 'VIOLENCE' | 'CROWD';

interface Span {
  start: number;
  end: number;
  possible?: boolean;
}

interface Props {
  upload: VideoUploadItem;
  /** Jump to this second. A new object jumps again, also to the same second. */
  jump: { seconds: number } | null;
  onClose: () => void;
}

const KINDS: { kind: Kind; name: string; color: string }[] = [
  { kind: 'FIRE', name: 'Fire', color: '#ef545d' },
  { kind: 'SMOKE', name: 'Smoke', color: '#60a5fa' },
  { kind: 'VIOLENCE', name: 'Violence', color: '#e879f9' },
  { kind: 'CROWD', name: 'Crowd', color: '#f6b85a' },
];
const COLOR = Object.fromEntries(KINDS.map((k) => [k.kind, k.color])) as Record<Kind, string>;
const PERSON = '#43d5a0';
const HOLD = 0.6; // seconds a box or an alarm stays, so it does not flicker between two checked frames

function alarmsIn(data: Boxes): Record<Kind, Span[]> {
  const spans: Record<Kind, Span[]> = { FIRE: [], SMOKE: [], VIOLENCE: [], CROWD: [] };
  const add = (kind: Kind, start: number, end: number, possible = false) => {
    const last = spans[kind][spans[kind].length - 1];
    if (last && start <= last.end + 0.4 && Boolean(last.possible) === possible) last.end = Math.max(last.end, end);
    else spans[kind].push({ start, end, possible });
  };
  for (const f of data.frames) {
    if (f.boxes.some((b) => b.label === 'FIRE')) add('FIRE', f.t, f.t + HOLD);
    if (f.boxes.some((b) => b.label === 'SMOKE')) add('SMOKE', f.t, f.t + HOLD);
    if (f.boxes.filter((b) => b.label === 'PERSON').length >= data.crowd_threshold) add('CROWD', f.t, f.t + HOLD);
  }
  for (const w of data.windows) {
    if (w.alarm) add('VIOLENCE', w.start, w.end, w.alarm === 'POSSIBLE_VIOLENCE');
  }
  return spans;
}

/** The newest checked frame at this time, or null when the models have not reached it yet. */
function frameAt(frames: Boxes['frames'], t: number) {
  let low = 0;
  let high = frames.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (frames[middle].t <= t + 0.02) low = middle + 1;
    else high = middle;
  }
  const frame = frames[low - 1];
  return frame && t - frame.t < HOLD ? frame : null;
}

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

/** Plays an uploaded video with the boxes and alarms of all models on it. */
export function VideoStage({ upload, jump, onClose }: Props) {
  const [url, setUrl] = useState('');
  const [problem, setProblem] = useState('');
  const [data, setData] = useState<Boxes | null>(null);
  const [duration, setDuration] = useState(0);
  const [time, setTime] = useState(0);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const touched = useRef(false); // the user played or searched: stop following the models
  const wasRunning = useRef(false);

  const id = upload.upload_id;
  const running = upload.status === 'UPLOADED' || upload.status === 'PROCESSING';

  // The video. When this browser cannot play it, it is loaded again once the playable copy is ready.
  const [needsCopy, setNeedsCopy] = useState(false);
  const reload = needsCopy && !running;
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setProblem('');
    // The browser loads the video in parts. The ticket opens only this video; the token stays out of the address.
    apiFetch<{ ticket: string }>(`/safety/uploads/${id}/ticket`)
      .then(({ ticket }) => !cancelled && setUrl(`/api/safety/uploads/${id}/stream?ticket=${encodeURIComponent(ticket)}`))
      .catch((err) => !cancelled && setProblem(`The video could not be loaded. ${err.message}`));
    return () => {
      cancelled = true;
      setUrl('');
    };
  }, [id, reload, attempt]);

  // The boxes: again at every step of the analysis.
  useEffect(() => {
    let cancelled = false;
    apiFetch<Boxes>(`/safety/uploads/${id}/boxes`)
      .then((next) => !cancelled && setData(next))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [id, upload.status, upload.progress_percent]);

  // While the models work, the picture follows them. When they are done the video plays from the start.
  useEffect(() => {
    const video = videoRef.current;
    if (!video || !url || !data || touched.current) return;
    if (running) {
      wasRunning.current = true;
      const last = data.frames[data.frames.length - 1];
      if (last) video.currentTime = last.t;
    } else if (wasRunning.current && upload.status === 'DONE') {
      wasRunning.current = false;
      video.currentTime = 0;
      video.play().catch(() => {});
    }
  }, [data, running, upload.status, url]);

  const goTo = useCallback((seconds: number) => {
    const video = videoRef.current;
    if (!video) return;
    touched.current = true;
    video.currentTime = Math.max(0, seconds);
    video.play().catch(() => {});
  }, []);

  const ready = duration > 0;
  useEffect(() => {
    if (jump && ready) goTo(jump.seconds - 1);
  }, [jump, ready, goTo]);

  const spans = data ? alarmsIn(data) : null;
  const spansRef = useRef(spans);
  spansRef.current = spans;
  const dataRef = useRef(data);
  dataRef.current = data;

  // Draw the boxes of the moment that is on the screen.
  useEffect(() => {
    let handle = 0;
    let shown = -1;
    const draw = () => {
      handle = requestAnimationFrame(draw);
      const video = videoRef.current;
      const canvas = canvasRef.current;
      const ctx = canvas?.getContext('2d');
      if (!video || !canvas || !ctx) return;
      const ratio = window.devicePixelRatio || 1;
      const width = video.clientWidth;
      const height = video.clientHeight;
      if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
      }
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const t = video.currentTime;
      if (Math.abs(t - shown) > 0.1) {
        shown = t;
        setTime(t);
      }
      const seen = dataRef.current;
      const frame = seen && frameAt(seen.frames, t);
      if (!frame || !video.videoWidth) return;
      // The picture inside the player, without the black bars.
      const scale = Math.min(width / video.videoWidth, height / video.videoHeight);
      const w = video.videoWidth * scale;
      const h = video.videoHeight * scale;
      const left = (width - w) / 2;
      const top = (height - h) / 2;
      const violent = spansRef.current?.VIOLENCE.some((s) => t >= s.start && t <= s.end);
      const people = frame.boxes.filter((b) => b.label === 'PERSON');
      const anyGroup = people.some((b) => b.group);
      const crowded = people.length >= (seen?.crowd_threshold ?? Infinity);
      ctx.font = '600 12px Inter, sans-serif';
      ctx.textBaseline = 'middle';
      for (const b of [...people, ...frame.boxes.filter((x) => x.label !== 'PERSON')]) {
        let color = PERSON;
        if (b.label !== 'PERSON') color = COLOR[b.label];
        else if (violent && (b.group || !anyGroup)) color = COLOR.VIOLENCE;
        else if (crowded || b.group) color = COLOR.CROWD;
        const x = left + b.x1 * w;
        const y = top + b.y1 * h;
        ctx.strokeStyle = color;
        ctx.lineWidth = b.label === 'PERSON' ? 2 : 3;
        ctx.strokeRect(x, y, (b.x2 - b.x1) * w, (b.y2 - b.y1) * h);
        if (b.label === 'PERSON') continue;
        const text = `${b.label === 'FIRE' ? 'Fire' : 'Smoke'} ${Math.round((b.confidence ?? 0) * 100)}%`;
        const labelTop = Math.max(top, y - 20);
        ctx.fillStyle = color;
        ctx.fillRect(x - 1.5, labelTop, ctx.measureText(text).width + 12, 20);
        ctx.fillStyle = '#0f172a';
        ctx.fillText(text, x + 4.5, labelTop + 10);
      }
    };
    handle = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(handle);
  }, []);

  const now = (kind: Kind) => spans?.[kind].find((s) => time >= s.start && time <= s.end);
  const checked = data ? frameAt(data.frames, time) : null;
  const people = checked?.boxes.filter((b) => b.label === 'PERSON').length ?? 0;
  const fireOff = data?.fire_from != null && time >= data.fire_from;
  const violence = now('VIOLENCE');
  const alarms = [
    now('FIRE') && { kind: 'FIRE' as Kind, text: 'Fire', Icon: Flame },
    now('SMOKE') && { kind: 'SMOKE' as Kind, text: 'Smoke', Icon: Flame },
    violence && { kind: 'VIOLENCE' as Kind, text: violence.possible ? 'Possible violence' : 'Violence', Icon: Swords },
    now('CROWD') && { kind: 'CROWD' as Kind, text: `Crowded, ${people} people`, Icon: Users },
  ].filter((a): a is { kind: Kind; text: string; Icon: typeof Flame } => Boolean(a));
  const length = duration || (data?.frames.length ? data.frames[data.frames.length - 1].t : 0);

  return (
    <div className="stage">
      <div className="stage-head">
        <div style={{ minWidth: 0 }}>
          <div className="stage-name">{upload.file_name}</div>
          <div style={{ fontSize: 12, color: 'var(--ops-muted)' }}>{upload.location}</div>
        </div>
        <button className="btn btn-ops-outline btn-sm" onClick={onClose} aria-label="Close the video">
          <X size={13} />
        </button>
      </div>

      <div
        className={`stage-alarm${alarms.length ? ' on' : ''}`}
        style={alarms.length ? { borderColor: COLOR[alarms[0].kind] } : undefined}
        role="status"
      >
        {alarms.map(({ kind, text, Icon }) => (
          <span key={kind} style={{ color: COLOR[kind] }}>
            <Icon size={17} /> {text}
          </span>
        ))}
        {alarms.length === 0 && checked && (
          <span style={{ color: PERSON }}>
            <ShieldCheck size={17} /> Nothing detected here
          </span>
        )}
        {alarms.length === 0 && !checked && (
          <span style={{ color: 'var(--ops-muted)' }}>
            {data && !data.available && !running
              ? 'This video was analysed before boxes were saved. Upload it again to see them.'
              : running
                ? 'The models are starting…'
                : 'Not analysed at this moment'}
          </span>
        )}
        <small>{fireOff ? 'Violence and crowd are off: there is a fire' : checked ? `People: ${people}` : ''}</small>
      </div>

      <div className="stage-picture" ref={stageRef}>
        {url && (
          <video
            ref={videoRef}
            src={url}
            controls
            muted
            playsInline
            controlsList="nofullscreen nodownload"
            disablePictureInPicture
            onLoadedMetadata={(e) => setDuration(Number.isFinite(e.currentTarget.duration) ? e.currentTarget.duration : 0)}
            onPlay={() => running && (touched.current = true)}
            onError={() => {
              if (running) setNeedsCopy(true);
              setProblem(
                running
                  ? 'This browser cannot play this format. A copy it can play will appear when the analysis ends.'
                  : 'The video stopped loading, or this browser cannot play it.',
              );
            }}
          />
        )}
        <canvas ref={canvasRef} />
        {problem && (
          <div className="stage-problem">
            <div>
              <p>{problem}</p>
              {!running && (
                <button className="btn btn-ops-outline btn-sm" style={{ marginTop: 12 }} onClick={() => setAttempt((n) => n + 1)}>
                  Try again
                </button>
              )}
            </div>
          </div>
        )}
        {url && !problem && (
          <button className="stage-full" onClick={() => stageRef.current?.requestFullscreen()} aria-label="Full screen">
            <Maximize size={15} />
          </button>
        )}
      </div>

      {running && (
        <div className="stage-progress">
          <span>Analysing… {upload.progress_percent ?? 0}%</span>
          <div>
            <i style={{ width: `${Math.max(4, upload.progress_percent ?? 0)}%` }} />
          </div>
        </div>
      )}

      {spans && data?.available && length > 0 && (
        <div className="stage-lines">
          {KINDS.map(({ kind, name, color }) => (
            <div key={kind} className="stage-line">
              <span>
                <i style={{ background: color }} /> {name}
              </span>
              <div>
                {spans[kind].map((s) => (
                  <button
                    key={s.start}
                    title={`${s.possible ? 'Possible ' + name.toLowerCase() : name} at ${clock(s.start)}`}
                    aria-label={`Go to ${s.possible ? 'possible ' : ''}${name.toLowerCase()} at ${clock(s.start)}`}
                    onClick={() => goTo(s.start)}
                    style={{
                      left: `${(100 * s.start) / length}%`,
                      width: `${(100 * (Math.min(s.end, length) - s.start)) / length}%`,
                      background: color,
                      opacity: s.possible ? 0.5 : 1,
                    }}
                  />
                ))}
                <b style={{ left: `${Math.min(100, (100 * time) / length)}%` }} />
              </div>
              <em>{spans[kind].length ? clock(spans[kind][0].start) : 'none'}</em>
            </div>
          ))}
          <p>
            Click a coloured part to go there. Green boxes are people. Violence detection is experimental and can be
            wrong.
          </p>
        </div>
      )}
    </div>
  );
}
