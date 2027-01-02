import { useEffect, useRef, useState } from 'react';
import { apiFetch } from '../api';
import type { IncidentItem } from '../types';
import { alarmsIn, drawBoxes, frameAt, peopleNameAt, PREPARING, type Boxes } from '../lib/boxes';
import { ClipPlayer } from './ClipPlayer';
import { Evidence } from './Evidence';
import { Icon } from './Icon';
import { LiveMirror, type RunningCamera } from './LiveMirror';

const BEFORE = 1; // seconds shown before the detection
const AFTER = 5; // seconds shown after it, then again from the start

/** The video around the moment of the detection, again and again. When this browser cannot play it, it waits for the
 *  playable copy. The saved picture is shown only when there is no copy either. */
function VideoMoment({ incident, uploadId }: { incident: IncidentItem; uploadId: string }) {
  const [url, setUrl] = useState('');
  const [failed, setFailed] = useState(false);
  const [copy, setCopy] = useState<'no need' | 'waiting' | 'loaded'>('no need');
  const waiting = copy === 'waiting';
  const video = useRef<HTMLVideoElement | null>(null);
  const [from] = useState(Math.max(0, (incident.video_offset_seconds ?? 0) - BEFORE));

  useEffect(() => {
    let cancelled = false;
    apiFetch<{ ticket: string }>(`/safety/uploads/${uploadId}/ticket`)
      .then(({ ticket }) => !cancelled && setUrl(`/api/safety/uploads/${uploadId}/stream?ticket=${encodeURIComponent(ticket)}`))
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
      setUrl('');
    };
  }, [uploadId, waiting]);

  // The boxes of this moment. The danger can arrive a little before them, so they are asked for until they are there.
  const boxes = useRef<Boxes | null>(null);
  useEffect(() => {
    let cancelled = false;
    let timer = 0;
    let tries = 0;
    const load = () =>
      apiFetch<Boxes>(`/safety/uploads/${uploadId}/boxes`)
        .then((next) => {
          if (cancelled) return;
          boxes.current = next;
          if (waiting && (next.copy_ready || !next.checking)) setCopy('loaded');
        })
        .catch(() => {})
        .finally(() => {
          const last = boxes.current?.frames[boxes.current.frames.length - 1]?.t ?? 0;
          if (!cancelled && (waiting || (last < from + BEFORE + AFTER && ++tries < 60))) timer = window.setTimeout(load, 1000);
        });
    load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [uploadId, from, waiting]);

  const canvas = useRef<HTMLCanvasElement | null>(null);
  useEffect(() => {
    let handle = 0;
    const draw = () => {
      handle = requestAnimationFrame(draw);
      const playing = video.current;
      const seen = boxes.current;
      if (!playing || !seen) return;
      const t = playing.currentTime;
      const name = peopleNameAt(alarmsIn(seen).VIOLENCE, t);
      drawBoxes(canvas.current, { width: playing.videoWidth, height: playing.videoHeight }, frameAt(seen.frames, t)?.boxes ?? [], name);
    };
    draw();
    return () => cancelAnimationFrame(handle);
  }, []);

  const again = () => {
    if (!video.current) return;
    video.current.currentTime = from;
    video.current.play().catch(() => {});
  };

  if (failed) return <Evidence incident={incident} />;
  return (
    <div className="screen">
      {waiting && (
        <div className="screen-message">
          <Icon name="video" size={34} />
          <p>{PREPARING}</p>
        </div>
      )}
      {url && !waiting && (
        <video
          ref={video}
          src={url}
          className="fill"
          muted
          playsInline
          disablePictureInPicture
          aria-label="The video at the moment of the detection"
          onLoadedMetadata={again}
          onTimeUpdate={(e) => e.currentTarget.currentTime > from + BEFORE + AFTER && again()}
          onEnded={again}
          onError={() => (copy === 'no need' ? setCopy('waiting') : setFailed(true))}
        />
      )}
      <canvas ref={canvas} />
    </div>
  );
}

interface Props {
  incident: IncidentItem;
  /** The camera of this incident, when it is running */
  live: RunningCamera | null;
  hasVideo: boolean;
}

/** What the pop-up window shows: the live camera or the video. With the camera off,
 *  its recording. The saved picture only when there is nothing else. */
export function Footage({ incident, live, hasVideo }: Props) {
  if (live) return <LiveMirror camera={live} />;
  if (hasVideo && incident.upload_id) return <VideoMoment key={incident.upload_id} incident={incident} uploadId={incident.upload_id} />;
  const clip = incident.clips?.[incident.clips.length - 1];
  if (clip) return <ClipPlayer key={clip.clip_id} clip={clip} possible={Boolean(incident.review_note)} small />;
  return <Evidence incident={incident} />;
}
