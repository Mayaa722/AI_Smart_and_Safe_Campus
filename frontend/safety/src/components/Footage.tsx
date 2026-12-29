import { useEffect, useRef, useState } from 'react';
import { apiFetch } from '../api';
import type { IncidentItem } from '../types';
import { Evidence } from './Evidence';
import { LiveMirror, type RunningCamera } from './LiveMirror';

const BEFORE = 1; // seconds shown before the detection
const AFTER = 5; // seconds shown after it, then again from the start

/** The video around the moment of the detection, again and again. When it cannot play, the saved picture is shown. */
function VideoMoment({ incident, uploadId }: { incident: IncidentItem; uploadId: string }) {
  const [url, setUrl] = useState('');
  const [failed, setFailed] = useState(false);
  const video = useRef<HTMLVideoElement | null>(null);
  const [from] = useState(Math.max(0, (incident.video_offset_seconds ?? 0) - BEFORE));

  useEffect(() => {
    let cancelled = false;
    apiFetch<{ ticket: string }>(`/safety/uploads/${uploadId}/ticket`)
      .then(({ ticket }) => !cancelled && setUrl(`/api/safety/uploads/${uploadId}/stream?ticket=${encodeURIComponent(ticket)}`))
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [uploadId]);

  const again = () => {
    if (!video.current) return;
    video.current.currentTime = from;
    video.current.play().catch(() => {});
  };

  if (failed) return <Evidence incident={incident} />;
  return (
    <div className="screen">
      {url && (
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
          onError={() => setFailed(true)}
        />
      )}
    </div>
  );
}

interface Props {
  incident: IncidentItem;
  /** The camera of this incident, when it is running */
  live: RunningCamera | null;
  hasVideo: boolean;
}

/** What the pop-up window shows: the live camera or the video. The saved picture only when there is neither. */
export function Footage({ incident, live, hasVideo }: Props) {
  if (live) return <LiveMirror camera={live} />;
  if (hasVideo && incident.upload_id) return <VideoMoment key={incident.upload_id} incident={incident} uploadId={incident.upload_id} />;
  return <Evidence incident={incident} />;
}
