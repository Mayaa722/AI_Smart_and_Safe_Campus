import { useEffect, useRef, useState } from 'react';
import { Camera, Square } from 'lucide-react';
import { getToken } from '../api';
import type { CameraItem } from '../types';

interface Box {
  label: string;
  confidence: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export function LiveCameraPanel({ cameras }: { cameras: CameraItem[] }) {
  const [cameraId, setCameraId] = useState(cameras[0]?.camera_id || '');
  const [running, setRunning] = useState(false);
  const [status, setStatus] = useState('Idle');
  const [error, setError] = useState('');

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const overlayRef = useRef<HTMLCanvasElement | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    if (!cameraId && cameras.length > 0) setCameraId(cameras[0].camera_id);
  }, [cameras, cameraId]);

  const stop = () => {
    if (timerRef.current) window.clearInterval(timerRef.current);
    timerRef.current = null;
    wsRef.current?.close();
    wsRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setRunning(false);
    setStatus('Stopped');
  };

  useEffect(() => () => stop(), []);

  const drawBoxes = (boxes: Box[], width: number, height: number) => {
    const canvas = overlayRef.current;
    if (!canvas) return;
    // The boxes belong to the smaller picture that was sent, not to the camera's own size.
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (const b of boxes) {
      const { x1, y1, x2, y2 } = b;
      ctx.strokeStyle = b.label.toLowerCase().includes('fire') ? '#ef545d' : '#60a5fa';
      ctx.lineWidth = 3;
      ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
      ctx.fillStyle = ctx.strokeStyle;
      ctx.font = '600 14px Inter, sans-serif';
      ctx.fillText(`${b.label} ${(b.confidence * 100).toFixed(0)}%`, x1 + 4, Math.max(18, y1 - 6));
    }
  };

  const start = async () => {
    if (!cameraId) {
      setError('Select a camera first.');
      return;
    }
    setError('');
    setStatus('Requesting browser camera…');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      const token = getToken();
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/safety/camera`);
      wsRef.current = ws;

      ws.onopen = () => {
        ws.send(JSON.stringify({ type: 'auth', token, camera_id: cameraId }));
      };

      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'READY') {
          setRunning(true);
          const fps = Math.min(5, msg.max_fps || 5);
          setStatus(`Streaming live (${fps} FPS) — Fire & Smoke`);
          const capture = document.createElement('canvas');
          timerRef.current = window.setInterval(() => {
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
                  blob.arrayBuffer().then((buf) => ws.send(buf));
                }
              },
              'image/jpeg',
              0.75,
            );
          }, Math.round(1000 / fps));
        } else if (msg.type === 'BOXES') {
          drawBoxes(msg.boxes || [], msg.width, msg.height);
        } else if (msg.type === 'ERROR') {
          setError(msg.detail || 'Live camera error');
        }
      };

      ws.onclose = () => stop();
    } catch (err: any) {
      setError(err.message || 'Could not start browser camera');
      stop();
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <select
          className="ops-select"
          style={{ width: 220 }}
          value={cameraId}
          onChange={(e) => setCameraId(e.target.value)}
          disabled={running}
        >
          {cameras.map((c) => (
            <option key={c.camera_id} value={c.camera_id}>
              {c.location}
            </option>
          ))}
        </select>
        {!running ? (
          <button className="btn btn-blue btn-sm" onClick={start} disabled={!cameraId}>
            <Camera size={14} /> Start Live Camera
          </button>
        ) : (
          <button className="btn btn-danger btn-sm" onClick={stop}>
            <Square size={14} /> Stop Camera
          </button>
        )}
        <span className="mono" style={{ fontSize: 11.5, color: 'var(--ops-muted)' }}>
          {status}
        </span>
      </div>

      {error && <div style={{ fontSize: 12.5, color: '#fda4af' }}>{error}</div>}

      <div
        style={{
          position: 'relative',
          width: '100%',
          aspectRatio: '16 / 9',
          background: '#020617',
          borderRadius: 10,
          overflow: 'hidden',
          border: '1px solid var(--ops-border)',
        }}
      >
        <video
          ref={videoRef}
          muted
          playsInline
          style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
        />
        <canvas
          ref={overlayRef}
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', pointerEvents: 'none' }}
        />
        {!running && (
          <div
            style={{
              position: 'absolute',
              inset: 0,
              display: 'grid',
              placeItems: 'center',
              color: 'var(--ops-muted)',
              fontSize: 13,
            }}
          >
            Browser Camera Ready — Fire &amp; Smoke live inference (/ws/safety/camera)
          </div>
        )}
      </div>
    </div>
  );
}
