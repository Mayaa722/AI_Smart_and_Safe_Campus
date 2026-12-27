import { useCallback, useEffect, useRef, useState } from 'react';
import { apiFetch } from '../api';
import { duration as clock } from '../lib/time';
import type { VideoUploadItem } from '../types';
import { Icon, type IconName } from './Icon';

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
}

const KINDS: { kind: Kind; name: string; icon: IconName }[] = [
  { kind: 'FIRE', name: 'Fire', icon: 'fire' },
  { kind: 'SMOKE', name: 'Smoke', icon: 'smoke' },
  { kind: 'VIOLENCE', name: 'Violence', icon: 'violence' },
  { kind: 'CROWD', name: 'Crowd', icon: 'crowd' },
];
// Boxes are drawn on the video, so these colors are light in both themes.
const COLOR: Record<Kind, string> = { FIRE: '#ff8a6d', SMOKE: '#9cc9ff', VIOLENCE: '#e9a9f2', CROWD: '#f5c86b' };
const PERSON = '#7fe0b5';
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

const at = (seconds: number) => clock(seconds * 1000);

/** Plays an uploaded video with the boxes and alarms of all models on it. */
export function VideoStage({ upload, jump }: Props) {
  const [url, setUrl] = useState('');
  const [problem, setProblem] = useState('');
  const [data, setData] = useState<Boxes | null>(null);
  const [duration, setDuration] = useState(0);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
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
    setPlaying(false);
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

  const toggleFullScreen = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else stageRef.current?.requestFullscreen().catch(() => {});
  };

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
      ctx.font = '600 14px "IBM Plex Sans", sans-serif';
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
        const labelTop = Math.max(top, y - 24);
        ctx.fillStyle = color;
        ctx.fillRect(x - 1.5, labelTop, ctx.measureText(text).width + 12, 24);
        ctx.fillStyle = '#0f172a';
        ctx.fillText(text, x + 4.5, labelTop + 12.5);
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
  const alarms: { kind: Kind; text: string }[] = [];
  if (now('FIRE')) alarms.push({ kind: 'FIRE', text: 'Fire' });
  if (now('SMOKE')) alarms.push({ kind: 'SMOKE', text: 'Smoke' });
  if (violence) alarms.push({ kind: 'VIOLENCE', text: violence.possible ? 'Possible violence' : 'Violence' });
  if (now('CROWD')) alarms.push({ kind: 'CROWD', text: people ? `Crowded, ${people} people` : 'Crowded' });
  const lastChecked = data?.frames.length ? data.frames[data.frames.length - 1].t : 0;
  const length = duration || lastChecked;
  const percent = (seconds: number) => `${length ? Math.min(100, (100 * seconds) / length) : 0}%`;

  const togglePlay = () => {
    const video = videoRef.current;
    if (!video) return;
    touched.current = true;
    if (video.paused) video.play().catch(() => {});
    else video.pause();
  };

  return (
    <div className="stage">
      <div className="screen" ref={stageRef}>
        {url && (
          <video
            ref={videoRef}
            src={url}
            muted
            playsInline
            disablePictureInPicture
            onClick={togglePlay}
            onLoadedMetadata={(e) => setDuration(Number.isFinite(e.currentTarget.duration) ? e.currentTarget.duration : 0)}
            onDurationChange={(e) => Number.isFinite(e.currentTarget.duration) && setDuration(e.currentTarget.duration)}
            onPlay={() => {
              setPlaying(true);
              if (running) touched.current = true;
            }}
            onPause={() => setPlaying(false)}
            onError={() => {
              if (running) setNeedsCopy(true);
              setProblem(
                running
                  ? 'This browser cannot play this format. A copy it can play will appear when the check ends.'
                  : 'The video stopped loading, or this browser cannot play it.',
              );
            }}
          />
        )}
        <canvas ref={canvasRef} />
        {problem && (
          <div className="screen-message">
            <Icon name="video" size={34} />
            <p>{problem}</p>
            {!running && (
              <button type="button" className="button on-dark" onClick={() => setAttempt((n) => n + 1)}>
                Try again
              </button>
            )}
          </div>
        )}
        {url && !problem && (
          <button type="button" className="full-screen" onClick={toggleFullScreen} aria-label="Full screen">
            <Icon name="expand" />
          </button>
        )}
      </div>

      {!problem && (
        <div className="player">
          <button type="button" className="play" onClick={togglePlay} disabled={!ready} aria-label={playing ? 'Pause' : 'Play'}>
            <Icon name={playing ? 'pause' : 'play'} size={24} />
          </button>
          <input
            type="range"
            min={0}
            max={length || 1}
            step={0.1}
            value={Math.min(time, length || 1)}
            disabled={!ready}
            aria-label="Position in the video"
            aria-valuetext={at(time)}
            onChange={(e) => {
              const video = videoRef.current;
              if (!video) return;
              touched.current = true;
              video.currentTime = Number(e.target.value);
            }}
          />
          <time>
            {at(time)} / {at(length)}
          </time>
        </div>
      )}

      <div className="seen-now" role="status">
        {alarms.map(({ kind, text }) => (
          <span key={kind} className={kind.toLowerCase()}>
            <Icon name={KINDS.find((k) => k.kind === kind)!.icon} size={18} />
            {text}
          </span>
        ))}
        {alarms.length === 0 && (
          <span>
            {checked ? (
              <>
                <Icon name="check" size={18} />
                Nothing detected at this moment
              </>
            ) : data && !data.available && !running ? (
              'This video was checked before boxes were saved. Upload it again to see them.'
            ) : running && lastChecked === 0 ? (
              'The models are starting'
            ) : (
              'Not checked at this moment'
            )}
          </span>
        )}
        {fireOff && <small>Violence and crowd are off on the picture: there is a fire.</small>}
      </div>

      {spans && data?.available && length > 0 && (
        <>
          <div className="timeline">
            <div className="playhead">
              <b style={{ left: percent(time) }} />
            </div>
            {KINDS.map(({ kind, name, icon }) => (
              <div key={kind} className={`line ${kind.toLowerCase()}`}>
                <span>
                  <Icon name={icon} size={18} />
                  {name}
                </span>
                <div>
                  <i style={{ width: running ? percent(lastChecked) : '100%' }} />
                  {spans[kind].map((s) => (
                    <button
                      key={`${s.start} ${s.possible}`}
                      type="button"
                      className={s.possible ? 'possible' : ''}
                      aria-label={`Go to ${s.possible ? 'possible ' : ''}${name.toLowerCase()} at ${at(s.start)}`}
                      onClick={() => goTo(s.start)}
                      style={{ left: percent(s.start), width: percent(Math.min(s.end, length) - s.start) }}
                    />
                  ))}
                </div>
                {spans[kind].length ? (
                  <button type="button" className="first" onClick={() => goTo(spans[kind][0].start)} aria-label={`Go to the first ${name.toLowerCase()}`}>
                    {at(spans[kind][0].start)}
                  </button>
                ) : (
                  <em>None</em>
                )}
              </div>
            ))}
          </div>
          <p className="muted">
            Press a colored part to go to that moment.
            {upload.max_people_count != null && ` Most people at once: ${upload.max_people_count}.`}
            {upload.crowded && ' A crowd is only shown, it never opens an incident.'}
          </p>
        </>
      )}
    </div>
  );
}
