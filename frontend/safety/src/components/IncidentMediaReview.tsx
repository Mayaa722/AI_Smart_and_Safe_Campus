import { useEffect, useRef, useState } from 'react';
import { Camera, ChevronLeft, ChevronRight, Film } from 'lucide-react';
import { getToken } from '../api';

interface FrameItem {
  id: string;
  label: string;
  time?: number;
  src: string;
}

interface Props {
  evidenceUrl?: string;
  uploadId?: string | null;
  detectedOffset?: number | null;
}

export function IncidentMediaReview({ evidenceUrl, uploadId, detectedOffset }: Props) {
  const [videoUrl, setVideoUrl] = useState('');
  const [loadingVideo, setLoadingVideo] = useState(Boolean(uploadId));
  const [error, setError] = useState('');
  const [snapshots, setSnapshots] = useState<FrameItem[]>([]);
  const [extracting, setExtracting] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  // Combine AI Evidence frame (first) + scanned video snapshots
  const frames: FrameItem[] = [
    ...(evidenceUrl
      ? [
          {
            id: 'ai-evidence',
            label:
              detectedOffset != null
                ? `AI Evidence (${detectedOffset}s)`
                : 'AI Evidence Frame',
            time: detectedOffset ?? undefined,
            src: evidenceUrl,
          },
        ]
      : []),
    ...snapshots,
  ];

  // Reset active frame when incident changes
  useEffect(() => {
    setActiveIndex(0);
  }, [uploadId, evidenceUrl]);

  // Fetch full video if this incident came from an upload
  useEffect(() => {
    if (!uploadId) {
      setVideoUrl('');
      setLoadingVideo(false);
      setSnapshots([]);
      return;
    }
    let revokedUrl = '';
    let cancelled = false;
    setLoadingVideo(true);
    setError('');
    setSnapshots([]);

    const token = getToken();
    fetch(`/api/safety/uploads/${uploadId}/video`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then((res) => {
        if (!res.ok) throw new Error('Incident video is no longer available.');
        return res.blob();
      })
      .then((blob) => {
        if (cancelled) return;
        const url = URL.createObjectURL(blob);
        revokedUrl = url;
        setVideoUrl(url);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Could not load video.');
      })
      .finally(() => {
        if (!cancelled) setLoadingVideo(false);
      });

    return () => {
      cancelled = true;
      if (revokedUrl) URL.revokeObjectURL(revokedUrl);
    };
  }, [uploadId]);

  // Extract 5 comparison frames from the video for big-screen browsing
  useEffect(() => {
    if (!videoUrl) return;
    let cancelled = false;
    setExtracting(true);
    setSnapshots([]);

    const offscreen = document.createElement('video');
    offscreen.src = videoUrl;
    offscreen.muted = true;
    offscreen.playsInline = true;
    offscreen.preload = 'auto';

    const seekTo = (t: number) =>
      new Promise<void>((resolve) => {
        const onSeeked = () => {
          offscreen.removeEventListener('seeked', onSeeked);
          resolve();
        };
        offscreen.addEventListener('seeked', onSeeked);
        offscreen.currentTime = t;
      });

    offscreen.onloadedmetadata = async () => {
      const dur = offscreen.duration;
      if (!Number.isFinite(dur) || dur <= 0 || !offscreen.videoWidth) {
        if (!cancelled) setExtracting(false);
        return;
      }

      let times: number[];
      if (detectedOffset != null && dur > 4) {
        const raw = [
          Math.max(0.1, detectedOffset - 4),
          Math.max(0.1, detectedOffset - 2),
          Math.min(dur - 0.1, Math.max(0.1, detectedOffset)),
          Math.min(dur - 0.1, detectedOffset + 2),
          Math.min(dur - 0.1, detectedOffset + 4),
        ];
        times = Array.from(new Set(raw.map((t) => Number(t.toFixed(1)))));
        if (times.length < 4) {
          times = [0.08, 0.28, 0.5, 0.72, 0.92].map((p) => Number((dur * p).toFixed(1)));
        }
      } else {
        times = [0.08, 0.28, 0.5, 0.72, 0.92].map((p) => Number((dur * p).toFixed(1)));
      }

      const canvas = document.createElement('canvas');
      const w = 640;
      const h = Math.round((w / offscreen.videoWidth) * offscreen.videoHeight);
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext('2d');
      const out: FrameItem[] = [];

      for (const t of times) {
        if (cancelled) break;
        try {
          await seekTo(t);
          if (ctx) {
            ctx.drawImage(offscreen, 0, 0, w, h);
            out.push({
              id: `snap-${t}`,
              label: `Frame @ ${t}s`,
              time: t,
              src: canvas.toDataURL('image/jpeg', 0.85),
            });
          }
        } catch {
          // skip
        }
      }

      if (!cancelled) {
        setSnapshots(out);
        setExtracting(false);
      }
    };

    offscreen.onerror = () => {
      if (!cancelled) setExtracting(false);
    };

    return () => {
      cancelled = true;
      offscreen.src = '';
    };
  }, [videoUrl, detectedOffset]);

  const currentFrame = frames[activeIndex] || frames[0] || null;

  const goPrev = () => {
    if (frames.length <= 1) return;
    setActiveIndex((i) => (i - 1 + frames.length) % frames.length);
  };

  const goNext = () => {
    if (frames.length <= 1) return;
    setActiveIndex((i) => (i + 1) % frames.length);
  };

  const jumpVideo = (seconds: number) => {
    if (videoRef.current) {
      videoRef.current.currentTime = seconds;
      videoRef.current.play().catch(() => {});
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {/* Big-Screen Multi-Frame Viewer */}
      {currentFrame && (
        <div
          style={{
            padding: 10,
            borderRadius: 8,
            background: 'var(--ops-bg)',
            border: '1px solid var(--ops-border)',
            display: 'flex',
            flexDirection: 'column',
            gap: 8,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 12, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6 }}>
              <Camera size={13} color="#43d5a0" /> {currentFrame.label}
              <span className="mono" style={{ fontSize: 11, color: 'var(--ops-muted)', fontWeight: 400 }}>
                ({activeIndex + 1} / {frames.length})
              </span>
            </span>
            <div style={{ display: 'flex', gap: 6 }}>
              <button
                type="button"
                className="btn btn-ops-outline btn-sm"
                onClick={goPrev}
                disabled={frames.length <= 1}
              >
                <ChevronLeft size={13} /> Prev
              </button>
              <button
                type="button"
                className="btn btn-ops-outline btn-sm"
                onClick={goNext}
                disabled={frames.length <= 1}
              >
                Next <ChevronRight size={13} />
              </button>
            </div>
          </div>

          <img
            src={currentFrame.src}
            alt={currentFrame.label}
            style={{
              width: '100%',
              maxHeight: 300,
              objectFit: 'contain',
              borderRadius: 6,
              background: '#020617',
              display: 'block',
            }}
          />

          {/* Clickable Thumbnail Strip */}
          {frames.length > 1 && (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: `repeat(${Math.min(6, frames.length)}, 1fr)`,
                gap: 6,
              }}
            >
              {frames.map((f, idx) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setActiveIndex(idx)}
                  style={{
                    padding: 0,
                    border:
                      idx === activeIndex ? '2px solid #43d5a0' : '1px solid var(--ops-border)',
                    borderRadius: 5,
                    overflow: 'hidden',
                    background: '#000',
                    position: 'relative',
                  }}
                >
                  <img
                    src={f.src}
                    alt={f.label}
                    style={{ width: '100%', aspectRatio: '16 / 9', objectFit: 'cover', display: 'block' }}
                  />
                  <span
                    className="mono"
                    style={{
                      position: 'absolute',
                      bottom: 2,
                      right: 2,
                      fontSize: 9,
                      background: 'rgba(0,0,0,0.78)',
                      color: '#f1f5f9',
                      padding: '1px 4px',
                      borderRadius: 3,
                    }}
                  >
                    {idx === 0 && evidenceUrl ? 'AI' : `${f.time}s`}
                  </span>
                </button>
              ))}
            </div>
          )}
          {extracting && (
            <span className="mono" style={{ fontSize: 11, color: 'var(--ops-muted)' }}>
              Scanning additional video frames…
            </span>
          )}
        </div>
      )}

      {/* Full Incident Video Player */}
      {uploadId && (
        <div
          style={{
            padding: 10,
            borderRadius: 8,
            background: 'var(--ops-bg)',
            border: '1px solid var(--ops-border)',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <span style={{ fontSize: 12, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6 }}>
              <Film size={13} color="#60a5fa" /> Full Incident Video
            </span>
            {detectedOffset != null && videoUrl && (
              <button
                type="button"
                className="btn btn-ops-outline btn-sm"
                onClick={() => jumpVideo(Math.max(0, detectedOffset - 1))}
              >
                Jump to detection ({detectedOffset}s)
              </button>
            )}
          </div>
          {loadingVideo ? (
            <div className="mono" style={{ fontSize: 11.5, color: 'var(--ops-muted)' }}>
              Loading full video…
            </div>
          ) : error ? (
            <div style={{ fontSize: 12, color: '#fda4af' }}>{error}</div>
          ) : (
            <video
              ref={videoRef}
              src={videoUrl}
              controls
              style={{ width: '100%', maxHeight: 260, borderRadius: 6, background: '#000', display: 'block' }}
            />
          )}
        </div>
      )}
    </div>
  );
}
