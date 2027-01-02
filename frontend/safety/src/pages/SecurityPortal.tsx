import { useCallback, useRef, useState } from 'react';
import { DangerWindow } from '../components/DangerWindow';
import { ErrorNote, OfflineBar, Taskbar, UrgentBar } from '../components/Shell';
import type { RunningCamera } from '../components/LiveMirror';
import { useToast } from '../components/Toast';
import { useDanger } from '../lib/met';
import { inReview, isFinished } from '../lib/rules';
import { go, incidentPath, useRoute, videoPath } from '../lib/route';
import { useSecurityData } from '../lib/useSecurityData';
import { useUploader } from '../lib/useUploader';
import type { User } from '../types';
import { AlertsPage } from './AlertsPage';
import { AnalyticsPage } from './AnalyticsPage';
import { IncidentPage } from './IncidentPage';
import { LivePage } from './LivePage';
import { LogPage } from './LogPage';
import { VideoPage } from './VideoPage';

interface Props {
  user: User;
  onSignOut: () => void;
  onExpired: () => void;
}

export function SecurityPortal({ user, onSignOut, onExpired }: Props) {
  const [page = '', id, extra] = useRoute();
  const [toastArea, toast] = useToast();
  const [hidden, setHidden] = useState<string[]>([]); // videos hidden from the list, only in this browser tab
  const data = useSecurityData(onExpired);
  const { incidents, uploads, connected, ready, reload } = data;
  const uploader = useUploader((created, first) => {
    data.setUploads((old) => [created, ...old.filter((u) => u.upload_id !== created.upload_id)]);
    if (first && window.location.hash.startsWith('#/video')) go(videoPath(created.upload_id));
  }, toast);

  const [camera, setCamera] = useState<RunningCamera | null>(null);
  const [wanted, setWanted] = useState<{ cameraId: string } | null>(null); // a camera the Incident page asked to start
  const opened = page === 'incidents' ? incidents.find((i) => i.incident_id === id) : undefined;
  const mirrored = Boolean(camera && opened && opened.camera_id === camera.cameraId && !isFinished(opened));
  const [writing, setWriting] = useState(false); // the alert window is open: nothing covers it
  const [danger, meet] = useDanger(incidents, page === 'incidents' ? id : undefined);
  // Closing the alert window is an answer too, sent or not: the danger asks again a minute later, not at once.
  const atHand = useRef({ opened, writing });
  atHand.current = { opened, writing };
  const onWriting = useCallback(
    (open: boolean) => {
      const before = atHand.current;
      if (before.writing && !open && before.opened) meet([before.opened]);
      setWriting(open);
    },
    [meet],
  );
  const dangerVideo = uploads.find((u) => u.upload_id === danger?.upload_id);
  const others = danger ? incidents.filter((i) => inReview(i) && i !== danger) : [];
  const fromLog = Boolean(opened && isFinished(opened));
  const links = [
    { path: '', label: 'Alerts', current: !['live', 'video', 'log', 'analytics'].includes(page) && !fromLog },
    { path: 'live', label: 'Live cameras', current: page === 'live' },
    { path: 'video', label: 'Video analysis', current: page === 'video' },
    { path: 'log', label: 'Incident log', current: page === 'log' || fromLog },
    { path: 'analytics', label: 'Analytics', current: page === 'analytics' },
  ];

  return (
    <div className="app">
      <Taskbar area="Security" userName={user.name} connected={connected} links={links} onRefresh={reload} onSignOut={onSignOut} />
      <OfflineBar connected={connected} what="incidents" />
      {['incidents', 'live', 'video', 'log', 'analytics'].includes(page) && (
        <UrgentBar incidents={incidents} except={id ? [id] : undefined} another={page === 'incidents'} />
      )}
      {data.error && (
        <div className="top-error">
          <ErrorNote>{data.error}</ErrorNote>
        </div>
      )}
      <LivePage
        cameras={data.cameras}
        incidents={incidents}
        away={page !== 'live'}
        mirrored={mirrored}
        running={camera}
        wanted={wanted}
        onProblem={(text) => {
          setWanted(null);
          if (page !== 'live') toast(text);
        }}
        onRunning={(next) => {
          if (camera && !next) toast('The live camera stopped.');
          setCamera(next);
          if (next) setWanted(null);
        }}
        onExpired={onExpired}
      />
      {page === 'live' ? null : page === 'video' ? (
        <VideoPage
          id={id}
          seconds={extra}
          uploads={uploads}
          incidents={incidents}
          ready={ready}
          hidden={hidden}
          onHide={(u) => setHidden((old) => [...old, u])}
          uploader={uploader}
          reload={reload}
          toast={toast}
        />
      ) : page === 'log' ? (
        <LogPage incidents={incidents} ready={ready} />
      ) : page === 'analytics' ? (
        <AnalyticsPage incidents={incidents} ready={ready} version={data.version} />
      ) : page === 'incidents' && id ? (
        <IncidentPage
          key={id}
          id={id}
          start={extra}
          version={data.version}
          uploads={uploads}
          cameras={data.cameras}
          live={mirrored ? camera : null}
          starting={wanted !== null}
          onStartCamera={(cameraId) => setWanted({ cameraId })}
          reload={reload}
          toast={toast}
          onWriting={onWriting}
        />
      ) : (
        <AlertsPage incidents={incidents} ready={ready} />
      )}
      {danger && !writing && (
        <DangerWindow
          key={`${danger.incident_id} ${danger.priority}`}
          incident={danger}
          live={camera && camera.cameraId === danger.camera_id ? camera : null}
          hasVideo={Boolean(dangerVideo && dangerVideo.video_available !== false)}
          more={others.length}
          onOpen={() => {
            // The window named the others too, so they do not cover this review one after another.
            meet([danger, ...others]);
            go(incidentPath(danger.incident_id));
          }}
        />
      )}
      {toastArea}
    </div>
  );
}
