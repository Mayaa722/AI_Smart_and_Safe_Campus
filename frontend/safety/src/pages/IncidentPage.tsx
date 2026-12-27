import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, apiFetch } from '../api';
import { ActionPanel } from '../components/ActionPanel';
import { AlertDialog } from '../components/AlertDialog';
import { Evidence } from '../components/Evidence';
import { Icon, LevelMark } from '../components/Icon';
import { LiveMirror, type RunningCamera } from '../components/LiveMirror';
import { ErrorNote } from '../components/Shell';
import { StepBar } from '../components/StepBar';
import { VideoStage } from '../components/VideoStage';
import { ACTION, becameFire, inReview, isFinished, isLate, isUrgent, levelOf, NAME, REVIEW_SECONDS, SEVERITY, whyUrgent } from '../lib/rules';
import { go } from '../lib/route';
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
  reload: () => Promise<void>;
  toast: (text: string) => void;
}

export function IncidentPage({ id, start, version, uploads, cameras, live, reload, toast }: Props) {
  const [incident, setIncident] = useState<IncidentItem | null>(null);
  const [error, setError] = useState('');
  const [missing, setMissing] = useState(false);
  const [alertKind, setAlertKind] = useState<'confirm' | 'update' | null>(null);
  const [saved, setSaved] = useState(false); // the saved picture is shown, not the live camera or the video
  const now = useNow();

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
  const moving = Boolean(live || hasVideo);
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
    <main>
      <div className={`incident-title${urgent ? ' is-urgent' : ''}`}>
        <a className="back" href={finished ? '#/log' : '#/'}>
          <Icon name="back" size={22} />
          {finished ? 'Incident log' : 'Alerts'}
        </a>
        <h1>
          {urgent && <LevelMark level="critical" size={44} />}
          {urgent ? `Urgent ${NAME[i.event_type].toLowerCase()}` : NAME[i.event_type]}
          <span>{i.location}</span>
        </h1>
        {i.review_note && inReview(i) && <span className="tag">{i.review_note}</span>}
        {isLate(i) && (
          <p className="waited">
            <time>{duration(since(i.detected_at, now))}</time>
            <span>
              without review.
              <br />
              The limit was {REVIEW_SECONDS} seconds. It counts on until you decide.
            </span>
          </p>
        )}
        {becameFire(i) && <p className="why">{whyUrgent(i)}</p>}
      </div>
      <ErrorNote>{error}</ErrorNote>
      <StepBar incident={i} />
      <div className="incident-grid">
        <section className="evidence" aria-label="Evidence">
          {moving && (
            <div className="filter picture-choice" role="group" aria-label="Picture">
              <div>
                <button type="button" aria-pressed={!saved} onClick={() => setSaved(false)}>
                  {live ? 'Live camera' : 'Video'}
                </button>
                <button type="button" aria-pressed={saved} onClick={() => setSaved(true)}>
                  Saved picture
                </button>
              </div>
            </div>
          )}
          {live && !saved ? (
            <LiveMirror camera={live} />
          ) : hasVideo && upload && !saved ? (
            <VideoStage key={upload.upload_id} upload={upload} jump={jump} loop />
          ) : (
            <div className="evidence-picture">
              <Evidence incident={i} />
              {i.camera_id && !live && !finished && (
                <button type="button" className="button on-picture" onClick={() => go('live')}>
                  <Icon name="camera" />
                  Start the live camera
                </button>
              )}
            </div>
          )}
          {smokePicture && (
            <p className="muted">This is the picture you confirmed. Pictures and scores do not change after confirming.</p>
          )}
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
      </div>
      {i.alerts && i.alerts.length > 0 && (
        <section className="alert-texts">
          <h2>{i.alerts.length > 1 ? 'Alert texts, newest first' : 'Alert text'}</h2>
          {i.alerts.map((a) => (
            <article key={a.alert_id} className={a.replaced_by_alert_id ? 'old' : ''}>
              <h3>{ACTION[a.action_type]}</h3>
              <p className="muted">
                {a.replaced_by_alert_id ? 'Replaced by the newer alert. Sent' : 'Sent'} {clock(a.sent_at)}
              </p>
              <p>{a.instructions}</p>
            </article>
          ))}
        </section>
      )}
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
