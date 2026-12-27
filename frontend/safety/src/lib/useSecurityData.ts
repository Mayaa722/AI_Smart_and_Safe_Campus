import { useCallback, useEffect, useRef, useState } from 'react';
import { apiFetch, connectSafetySocket } from '../api';
import type { CameraItem, IncidentItem, VideoUploadItem } from '../types';
import { isAlerted } from './rules';

/**
 * Everything the Security pages show. It is loaded again after every live message, and after every connection,
 * because messages sent while the connection was down are lost.
 */
export function useSecurityData(onExpired: () => void, onNew: (incident: IncidentItem) => void) {
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [uploads, setUploads] = useState<VideoUploadItem[]>([]);
  const [cameras, setCameras] = useState<CameraItem[]>([]);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  /** Grows with every load, so an open page can load its own details again. */
  const [version, setVersion] = useState(0);

  const running = useRef<Promise<void> | null>(null);
  const again = useRef(false);

  // Many messages can arrive together: at most one load runs, and one more follows it.
  const reload = useCallback((): Promise<void> => {
    if (running.current) {
      again.current = true;
      return running.current;
    }
    const load = async () => {
      do {
        again.current = false;
        try {
          const [nextIncidents, nextUploads, nextCameras] = await Promise.all([
            apiFetch<IncidentItem[]>('/safety/incidents?open_only=false'),
            apiFetch<VideoUploadItem[]>('/safety/uploads'),
            apiFetch<CameraItem[]>('/safety/cameras'),
          ]);
          // Incidents that are being handled also need their alerts and their medical request.
          const full = await Promise.all(
            nextIncidents.map((i) =>
              isAlerted(i) ? apiFetch<IncidentItem>(`/safety/incidents/${i.incident_id}`).catch(() => i) : i,
            ),
          );
          setIncidents(full);
          setUploads(nextUploads);
          setCameras(nextCameras);
          setError('');
          setReady(true);
        } catch (err) {
          setError((err as Error).message);
        }
        setVersion((v) => v + 1);
      } while (again.current);
    };
    running.current = load().finally(() => {
      running.current = null;
    });
    return running.current;
  }, []);

  const handlers = useRef({ onExpired, onNew });
  handlers.current = { onExpired, onNew };

  useEffect(() => {
    reload();
    return connectSafetySocket((msg) => {
      if (msg.type === 'SESSION_EXPIRED') return handlers.current.onExpired();
      if (msg.type === 'INCIDENT_NEW') handlers.current.onNew(msg.data);
      reload();
    }, setConnected);
  }, [reload]);

  // Without the live connection the page asks by itself.
  useEffect(() => {
    if (connected) return;
    const id = window.setInterval(reload, 5000);
    return () => window.clearInterval(id);
  }, [connected, reload]);

  return { incidents, uploads, setUploads, cameras, connected, ready, error, version, reload };
}
