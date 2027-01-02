import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, apiFetch } from '../api';
import { ActionPanel } from '../components/ActionPanel';
import { AlertDialog } from '../components/AlertDialog';
import { LensPicture } from '../components/Brand';
import { ClipPlayer } from '../components/ClipPlayer';
import { Deliveries } from '../components/Deliveries';
import { Evidence } from '../components/Evidence';
import { Icon, LevelMark } from '../components/Icon';
import { LiveMirror, type RunningCamera } from '../components/LiveMirror';
import { ErrorNote } from '../components/Shell';
import { StepBar } from '../components/StepBar';
import { VideoStage } from '../components/VideoStage';
import { ACTION, becameFire, inReview, isAlerted, isFinished, isLate, isUrgent, levelOf, NAME, REVIEW_SECONDS, SEVERITY, whyUrgent } from '../lib/rules';
import { ago, clock, duration, since, useNow } from '../lib/time';
import type { CameraItem, IncidentItem, VideoUploadItem } from '../types';

interface Props {
  id: string;
  /** What a button on the first page asked for: update, clinic or close */
  start?: string;
  version: number;
  uploads: VideoUploadItem[];
  cameras: CameraItem[];
  /** The camera of this incident, when it is running */
  live: RunningCamera | null;
  starting: boolean;
  onStartCamera: (cameraId: string) => void;
  reload: () => Promise<void>;
  toast: (text: string) => void;
  /** The alert window is open or closed */
  onWriting: (open: boolean) => void;
}

export function IncidentPage({ id, start, version, uploads, cameras, live, starting, onStartCamera, reload, toast, onWriting }: Props) {
  const [incident, setIncident] = useState<IncidentItem | null>(null);
  const [error, setError] = useState('');
  const [missing, setMissing] = useState(false);
  const [alertKind, setAlertKind] = useState<'confirm' | 'update' | null>(null);
  const [chosen, setChosen] = useState<string | null>(null); // what the person wants to see: 'moving', 'picture' or a recording
  const now = useNow();
  const writing = alertKind !== null;

  useEffect(() => {
    onWriting(writing);
    return () => onWriting(false);
  }, [writing, onWriting]);

  const load = useCallback(async () => {
    try {
      const next = await apiFetch<IncidentItem>(`/safety/incidents/${id}`);
      setIncident(next);
      setError('');
      return next;
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setMissing(status === 404 || status === 422);
      setError((err as Error).message);
      return null;
    }
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    load().then((next) => {
      if (!cancelled && start === 'update' && next && becameFire(next)) {
        setAlertKind('update');
        window.history.replaceState(null, '', `#/incidents/${id}`); // a reload must not open the window again
      }
    });
    return () => {
      cancelled = true;
    };
    // The button on the first page counts once, not at every reload.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  useEffect(() => {
    if (version > 0) load();
  }, [version, load]);

  // The video starts at the moment of the alert. A stronger detection later does not move it during a review.
  const loadedId = incident?.incident_id;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const jump = useMemo(() => ({ seconds: incident?.video_offset_seconds ?? 0 }), [loadedId]);

  if (!incident) {
    return (
      <main>
        <h1>{missing ? 'This incident does not exist' : error ? 'The incident could not be loaded' : 'Loading the incident'}</h1>
        {!missing && <ErrorNote>{error}</ErrorNote>}
        {error && (
          <a className="button" href="#/">
            Back to alerts
          </a>
        )}
      </main>
    );
  }

  const i = incident;
  const upload = uploads.find((u) => u.upload_id === i.upload_id);
  const hasVideo = Boolean(upload && upload.video_available !== false);
  // An open incident of a camera shows that camera, never a picture instead of it without being asked.
  const cameraOff = Boolean(i.camera_id && !live && !isFinished(i));
  const moving = Boolean(live || hasVideo || cameraOff);
  const clips = i.clips ?? [];
  // Live first. With the camera off or the incident finished, the recording opens by itself.
  const view = chosen ?? (live || hasVideo ? 'moving' : clips.length ? clips[clips.length - 1].clip_id : moving ? 'moving' : 'picture');
  const clip = clips.find((c) => c.clip_id === view);
  const urgent = isUrgent(i);
  const finished = isFinished(i);
  const camera = cameras.find((c) => c.camera_id === i.camera_id);
  const smokePicture = i.event_type === 'FIRE' && /^smoke/i.test(i.alerts?.[i.alerts.length - 1]?.instructions ?? '');
  const facts: [string, string][] = [
    ['Model score', `${Math.round(i.confidence_score * 100)}%${smokePicture ? ', for the smoke' : ''}`],
    ['Detected', `${clock(i.detected_at)}, ${ago(i.detected_at, now)}`],
    ['Source', i.upload_id ? `Uploaded video ${upload?.file_name ?? ''}` : `Live camera${camera ? ` ${camera.location}` : ''}`],
    ['Checked for', 'Fire, smoke and violence'],
  ];
  if (i.medical_request?.clinical_outcome) facts.push(['Clinic outcome', i.medical_request.clinical_outcome]);

  return (
    <main className="incident">
      <div className={`incident-title${urgent ? ' is-urgent' : inReview(i) ? ' is-waiting' : ''}`}>
        <a className="back" href={finished ? '#/log' : '#/'}>
          <Icon name="back" size={22} />
          {finished ? 'Incident log' : 'Alerts'}
        </a>
        <h1>
          {urgent && <LevelMark level="critical" size={34} />}
          {urgent ? `Urgent ${NAME[i.event_type].toLowerCase()}` : NAME[i.event_type]}
          <span>{i.location}</span>
        </h1>
        {inReview(i) && (
          <p className="waited">
            <time>{duration(isLate(i) ? since(i.detected_at, now) : REVIEW_SECONDS * 1000 - since(i.detected_at, now))}</time>
            <span>
              {isLate(i) ? 'without review,' : 'left before it'}
              <br />
              {isLate(i) ? `limit ${REVIEW_SECONDS} seconds` : 'becomes urgent'}
            </span>
          </p>
        )}
        {i.review_note && inReview(i) && <span className="tag">{i.review_note}</span>}
        {becameFire(i) && <p className="why">{whyUrgent(i)}</p>}
      </div>
      <ErrorNote>{error}</ErrorNote>
      <StepBar incident={i} />
      <div className="incident-grid">
        <section className="evidence" aria-label="Evidence">
          {(moving || clips.length > 0) && (
            <div className="filter picture-choice" role="group" aria-label="Picture">
              <div>
                {moving && (
                  <button type="button" aria-pressed={view === 'moving'} onClick={() => setChosen('moving')}>
                    {live || cameraOff ? 'Live camera' : 'Video'}
                  </button>
                )}
                {clips.map((c) => (
                  <button key={c.clip_id} type="button" aria-pressed={view === c.clip_id} onClick={() => setChosen(c.clip_id)}>
                    {clips.length > 1 ? `Recorded ${NAME[c.event_type].toLowerCase()}` : 'Recorded moment'}
                  </button>
                ))}
                <button type="button" aria-pressed={view === 'picture'} onClick={() => setChosen('picture')}>
                  Saved picture
                </button>
              </div>
            </div>
          )}
          {clip ? (
            <ClipPlayer key={clip.clip_id} clip={clip} possible={Boolean(i.review_note)} />
          ) : live && view === 'moving' ? (
            <LiveMirror camera={live} />
          ) : hasVideo && upload && view === 'moving' ? (
            <VideoStage key={upload.upload_id} upload={upload} jump={jump} loop />
          ) : cameraOff && view === 'moving' ? (
            <div className="screen">
              <div className="screen-message opaque">
                <LensPicture size={90} />
                <h2>{starting ? 'Starting the camera' : 'The live camera is off'}</h2>
                <button
                  type="button"
                  className="button on-dark big"
                  disabled={starting}
                  onClick={() => {
                    setChosen(null); // the live picture opens when the camera is ready
                    if (i.camera_id) onStartCamera(i.camera_id);
                  }}
                >
                  <Icon name="camera" />
                  Start the live camera
                </button>
              </div>
            </div>
          ) : (
            <div className="evidence-picture">
              <Evidence incident={i} />
              {hasVideo && (
                <button type="button" className="button on-picture" onClick={() => setChosen('moving')}>
                  <Icon name="play" />
                  Watch in video{i.video_offset_seconds != null && ` at ${duration(i.video_offset_seconds * 1000)}`}
                </button>
              )}
            </div>
          )}
          {smokePicture && (
            <p className="muted">This is the picture you confirmed. Pictures and scores do not change after confirming.</p>
          )}
        </section>
        <ActionPanel
          key={`${i.incident_id} ${i.status}`}
          incident={i}
          hasVideo={hasVideo}
          start={start}
          onAlert={setAlertKind}
          onProblem={reload}
          onChanged={async (message) => {
            toast(message);
            await Promise.all([load(), reload()]);
          }}
        />
        <aside className="incident-side" aria-label="Details">
          <dl className="facts">
            <div>
              <dt>Severity</dt>
              <dd>
                <LevelMark level={levelOf(i)} size={18} /> {SEVERITY[i.severity]}
              </dd>
            </div>
            {facts.map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {isAlerted(i) && i.alerts?.[0] && <Deliveries alert={i.alerts[0]} />}
          {i.alerts && i.alerts.length > 0 && (
            <section className="alert-texts">
              <h2>{i.alerts.length > 1 ? 'Alert texts, newest first' : 'Alert text'}</h2>
              {i.alerts.map((a) => (
                <article key={a.alert_id}>
                  <h3>{ACTION[a.action_type]}</h3>
                  <span className="muted">
                    {a.replaced_by_alert_id ? 'Replaced by the newer alert. Sent' : 'Sent'} {clock(a.sent_at)}
                  </span>
                  {a.replaced_by_alert_id ? (
                    <details>
                      <summary>Show the old text</summary>
                      <p>{a.instructions}</p>
                    </details>
                  ) : (
                    <p>{a.instructions}</p>
                  )}
                </article>
              ))}
            </section>
          )}
        </aside>
      </div>
      {alertKind && (
        <AlertDialog
          incident={i}
          kind={alertKind}
          onClose={() => setAlertKind(null)}
          onSent={(message) => {
            setAlertKind(null);
            toast(message);
            load();
            reload();
          }}
        />
      )}
    </main>
  );
}
