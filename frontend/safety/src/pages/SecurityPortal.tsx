import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Eye,
  HeartPulse,
  LogOut,
  Map,
  Maximize2,
  Minimize2,
  RefreshCw,
  ShieldAlert,
  Trash2,
  Upload,
  X,
  XCircle,
} from 'lucide-react';
import { apiFetch, connectSafetySocket, getToken, logoutSafety } from '../api';
import { ComingSoonBadge } from '../components/ComingSoonBadge';
import { LiveCameraPanel } from '../components/LiveCameraPanel';
import { VideoStage } from '../components/VideoStage';
import type { CameraItem, IncidentItem, User, VideoUploadItem } from '../types';

interface Props {
  user: User;
  onSignedOut: () => void;
}

const FINAL_STATUSES = new Set(['CLOSED', 'DISMISSED', 'LOGGED']);

export function SecurityPortal({ user, onSignedOut }: Props) {
  const [wsConnected, setWsConnected] = useState(false);
  const [cameras, setCameras] = useState<CameraItem[]>([]);
  const [uploads, setUploads] = useState<VideoUploadItem[]>([]);
  const [hiddenUploadIds, setHiddenUploadIds] = useState<string[]>([]);
  const [allIncidents, setAllIncidents] = useState<IncidentItem[]>([]);

  const [selectedId, setSelectedId] = useState('');
  const [detail, setDetail] = useState<IncidentItem | null>(null);
  const [detailMinimized, setDetailMinimized] = useState(false);
  const [closedExpanded, setClosedExpanded] = useState(false);
  const [evidenceUrl, setEvidenceUrl] = useState<string>('');
  // The video on the big player: null = the newest one, '' = closed
  const [stageId, setStageId] = useState<string | null>(null);
  const [jump, setJump] = useState<{ seconds: number } | null>(null);
  // After an upload its own incident is opened when it arrives, not an older one
  const newUploadsRef = useRef<string[]>([]);
  const [deliveries, setDeliveries] = useState<any>(null);

  // Upload form (supports multiple videos at once)
  const [videoFiles, setVideoFiles] = useState<File[]>([]);
  const [videoLocation, setVideoLocation] = useState('Building A — Main Hall');
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Action forms
  const [dismissReason, setDismissReason] = useState('');
  const [actionType, setActionType] = useState('EVACUATE');
  const [instructions, setInstructions] = useState('');
  const [closeOutcome, setCloseOutcome] = useState('');
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  const selectedIdRef = useRef(selectedId);
  selectedIdRef.current = selectedId;

  const activeIncidents = allIncidents.filter((i) => !FINAL_STATUSES.has(i.status));
  const closedIncidents = allIncidents.filter((i) => FINAL_STATUSES.has(i.status));

  const loadAll = useCallback(async () => {
    try {
      const [cams, ups, incs] = await Promise.all([
        apiFetch<CameraItem[]>('/safety/cameras'),
        apiFetch<VideoUploadItem[]>('/safety/uploads'),
        apiFetch<IncidentItem[]>('/safety/incidents?open_only=false'),
      ]);
      setCameras(cams);
      setUploads(ups);
      setAllIncidents(incs);
      const openOnes = incs.filter((i) => !FINAL_STATUSES.has(i.status));
      setSelectedId((prev) => {
        // Keep current selection if it still exists (e.g. viewing a closed item from log)
        if (prev && incs.some((i) => i.incident_id === prev)) return prev;
        if (newUploadsRef.current.length > 0) {
          return openOnes.find((i) => newUploadsRef.current.includes(i.upload_id || ''))?.incident_id || '';
        }
        return openOnes[0]?.incident_id || '';
      });
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }, []);

  const loadIncident = useCallback(async (incidentId: string) => {
    if (!incidentId) {
      setDetail(null);
      setEvidenceUrl('');
      setDeliveries(null);
      return;
    }
    try {
      const data = await apiFetch<IncidentItem>(`/safety/incidents/${incidentId}`);
      if (selectedIdRef.current !== incidentId) return; // another incident was opened meanwhile
      setDetail(data);
      const token = getToken();
      const evRes = await fetch(`/api/safety/incidents/${incidentId}/evidence`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (evRes.ok) {
        const blob = await evRes.blob();
        if (selectedIdRef.current !== incidentId) return;
        setEvidenceUrl(URL.createObjectURL(blob));
      } else {
        setEvidenceUrl('');
      }
      if (data.alerts && data.alerts.length > 0) {
        const del = await apiFetch(`/safety/alerts/${data.alerts[0].alert_id}/deliveries`);
        setDeliveries(del);
      } else {
        setDeliveries(null);
      }
    } catch {
      setEvidenceUrl('');
    }
  }, []);

  const loadAllRef = useRef(loadAll);
  loadAllRef.current = loadAll;
  const loadIncidentRef = useRef(loadIncident);
  loadIncidentRef.current = loadIncident;
  const onSignedOutRef = useRef(onSignedOut);
  onSignedOutRef.current = onSignedOut;

  // Connect WebSocket ONCE per session
  useEffect(() => {
    const disconnect = connectSafetySocket((msg) => {
      if (msg.type === 'SESSION_EXPIRED') {
        onSignedOutRef.current();
      } else {
        loadAllRef.current();
        if (selectedIdRef.current) loadIncidentRef.current(selectedIdRef.current);
      }
    }, setWsConnected);
    return disconnect;
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (selectedId) loadIncident(selectedId);
    else {
      setDetail(null);
      setEvidenceUrl('');
      setDeliveries(null);
    }
  }, [selectedId, loadIncident]);

  // Auto-poll every 1.5s while any upload is UPLOADED or PROCESSING
  const hasActiveUploads = uploads.some(
    (u) => !hiddenUploadIds.includes(u.upload_id) && (u.status === 'UPLOADED' || u.status === 'PROCESSING'),
  );
  useEffect(() => {
    if (!hasActiveUploads) return;
    const id = window.setInterval(() => {
      loadAllRef.current();
    }, 1500);
    return () => window.clearInterval(id);
  }, [hasActiveUploads]);

  // Auto-poll alert delivery acknowledgments every 2s while an incident has active alerts
  const latestAlertId = detail?.alerts?.[0]?.alert_id;
  const incidentOpenWithAlert = Boolean(latestAlertId) && detail != null && !FINAL_STATUSES.has(detail.status);
  useEffect(() => {
    if (!incidentOpenWithAlert || !latestAlertId) return;
    const id = window.setInterval(async () => {
      try {
        const del = await apiFetch(`/safety/alerts/${latestAlertId}/deliveries`);
        setDeliveries(del);
      } catch {
        // ignore
      }
    }, 2000);
    return () => window.clearInterval(id);
  }, [incidentOpenWithAlert, latestAlertId]);

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault();
    if (videoFiles.length === 0 || !videoLocation.trim()) return;
    setUploading(true);
    setErrorMsg('');
    const total = videoFiles.length;
    let succeeded = 0;
    const added: string[] = [];
    try {
      for (let i = 0; i < total; i++) {
        const file = videoFiles[i];
        setStatusMsg(`Uploading video ${i + 1} of ${total}: ${file.name}…`);
        const fd = new FormData();
        fd.append('file', file);
        fd.append('location', videoLocation.trim());
        const created = await apiFetch<VideoUploadItem>('/safety/uploads', { method: 'POST', body: fd });
        succeeded++;
        added.push(created.upload_id);
        if (added.length === 1) {
          // Show the new video and forget the incident of an older one
          setUploads((prev) => [created, ...prev]);
          setStageId(created.upload_id);
          setJump(null);
          setSelectedId('');
        }
        newUploadsRef.current = added;
      }
      setVideoFiles([]);
      if (fileInputRef.current) fileInputRef.current.value = '';
      setStatusMsg(
        succeeded === 1
          ? 'Video uploaded. The models are checking it now.'
          : `${succeeded} videos uploaded. The models check them one after the other.`,
      );
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err.message);
      if (succeeded > 0) await loadAll();
    } finally {
      setUploading(false);
    }
  };

  const retryUpload = async (uploadId: string) => {
    setErrorMsg('');
    try {
      await apiFetch(`/safety/uploads/${uploadId}/process`, { method: 'POST' });
      setStatusMsg('Re-queued video processing.');
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const watchUpload = (uploadId: string, seconds?: number | null) => {
    setStageId(uploadId);
    setJump(seconds == null ? null : { seconds });
  };

  const openIncident = (inc: IncidentItem) => {
    setSelectedId(inc.incident_id);
    setDetailMinimized(false);
    if (inc.upload_id) watchUpload(inc.upload_id, inc.video_offset_seconds);
  };

  const loadDraft = async () => {
    if (!selectedId) return;
    try {
      const d = await apiFetch<any>(`/safety/incidents/${selectedId}/alert-draft`);
      setActionType(d.action_type || 'EVACUATE');
      setInstructions(d.instructions || '');
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const runAction = async (
    fn: () => Promise<any>,
    okText: string,
    clearSelectionAfter = false,
  ) => {
    setErrorMsg('');
    try {
      await fn();
      setStatusMsg(okText);
      if (clearSelectionAfter) {
        setSelectedId('');
        setDetail(null);
        setEvidenceUrl('');
        setDeliveries(null);
        setDismissReason('');
        setCloseOutcome('');
      }
      await loadAll();
      if (!clearSelectionAfter && selectedIdRef.current) {
        await loadIncident(selectedIdRef.current);
      }
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleSignOut = async () => {
    await logoutSafety();
    onSignedOut();
  };

  const visibleUploads = uploads.filter((u) => !hiddenUploadIds.includes(u.upload_id));
  const stageUpload = uploads.find((u) =>
    stageId === null ? u.video_available !== false && !hiddenUploadIds.includes(u.upload_id) : u.upload_id === stageId,
  );
  const incidentVideo = uploads.find((u) => u.upload_id === detail?.upload_id && u.video_available !== false);

  return (
    <div style={{ minHeight: '100vh', background: 'var(--ops-bg)', color: 'var(--ops-text)', display: 'flex', flexDirection: 'column' }}>
      {/* Top Ops Bar */}
      <header
        style={{
          height: 68,
          background: 'var(--ops-surface)',
          borderBottom: '1px solid var(--ops-border)',
          padding: '0 24px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div
            style={{
              width: 34,
              height: 34,
              borderRadius: 8,
              background: 'rgba(239,84,93,0.18)',
              color: '#ef545d',
              display: 'grid',
              placeItems: 'center',
              fontWeight: 700,
            }}
          >
            <ShieldAlert size={18} />
          </div>
          <div>
            <div style={{ fontSize: 15, fontWeight: 700 }}>Security Operations Center</div>
            <div className="mono" style={{ fontSize: 11.5, color: 'var(--ops-muted)' }}>
              Fire/Smoke + S3D Violence (EXPERIMENTAL) · Human Confirmation Required
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span className={`pill ${wsConnected ? 'pill-emerald' : 'pill-slate'}`}>
            {wsConnected ? 'WS /ws/safety LIVE' : 'Connecting…'}
          </span>
          <button className="btn btn-ops-outline btn-sm" onClick={loadAll}>
            <RefreshCw size={13} /> Refresh
          </button>
          <span style={{ fontSize: 13, fontWeight: 600 }}>{user.name}</span>
          <button className="btn btn-ops-outline btn-sm" onClick={handleSignOut}>
            <LogOut size={13} /> Sign out
          </button>
        </div>
      </header>

      <main style={{ padding: '20px 24px', flex: 1, display: 'flex', flexDirection: 'column', gap: 16 }}>
        {errorMsg && (
          <div className="ops-card" style={{ borderColor: '#ef545d', color: '#fda4af', padding: 12 }}>
            {errorMsg}
          </div>
        )}
        {statusMsg && (
          <div className="ops-card" style={{ borderColor: '#43d5a0', color: '#43d5a0', padding: 12 }}>
            {statusMsg}
          </div>
        )}

        {/* 2-Column Operations Workspace */}
        <div style={{ display: 'grid', gridTemplateColumns: '1.1fr 0.9fr', gap: 18, alignItems: 'start' }}>
          {/* LEFT: Situational Awareness */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {/* Clean Video Upload Section */}
            <section className="ops-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                <div>
                  <h3 style={{ fontSize: 15, fontWeight: 700 }}>Video Analysis</h3>
                  <div style={{ fontSize: 12, color: 'var(--ops-muted)' }}>
                    Fire, Smoke, S3D Violence (EXPERIMENTAL) &amp; Crowd · MP4/AVI/MOV/MKV
                  </div>
                </div>
                {visibleUploads.some((u) => u.status === 'DONE' || u.status === 'FAILED') && (
                  <button
                    className="btn btn-ops-outline btn-sm"
                    onClick={() =>
                      setHiddenUploadIds((prev) => [
                        ...prev,
                        ...visibleUploads
                          .filter((u) => u.status === 'DONE' || u.status === 'FAILED')
                          .map((u) => u.upload_id),
                      ])
                    }
                  >
                    Clear completed
                  </button>
                )}
              </div>

              <form
                onSubmit={handleUpload}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '1fr auto auto',
                  gap: 8,
                  alignItems: 'center',
                  padding: 10,
                  borderRadius: 8,
                  background: 'var(--ops-bg)',
                  border: '1px solid var(--ops-border)',
                  marginBottom: visibleUploads.length > 0 ? 12 : 0,
                }}
              >
                <input
                  className="ops-input"
                  placeholder="Location filmed…"
                  value={videoLocation}
                  onChange={(e) => setVideoLocation(e.target.value)}
                />
                <label className="btn btn-ops-outline btn-sm" style={{ cursor: 'pointer' }}>
                  {videoFiles.length === 0
                    ? 'Choose videos'
                    : videoFiles.length === 1
                      ? videoFiles[0].name.slice(0, 20)
                      : `${videoFiles.length} videos selected`}
                  <input
                    ref={fileInputRef}
                    type="file"
                    multiple
                    accept=".mp4,.avi,.mov,.mkv"
                    style={{ display: 'none' }}
                    onChange={(e) => {
                      const picked = Array.from(e.target.files || []);
                      if (picked.length > 0) {
                        setVideoFiles((prev) => [...prev, ...picked]);
                      }
                      e.target.value = '';
                    }}
                  />
                </label>
                <div style={{ display: 'flex', gap: 6 }}>
                  {videoFiles.length > 0 && (
                    <button
                      type="button"
                      className="btn btn-ops-outline btn-sm"
                      title="Clear selected videos"
                      onClick={() => {
                        setVideoFiles([]);
                        if (fileInputRef.current) fileInputRef.current.value = '';
                      }}
                    >
                      <X size={13} />
                    </button>
                  )}
                  <button className="btn btn-blue btn-sm" type="submit" disabled={uploading || videoFiles.length === 0}>
                    <Upload size={14} />{' '}
                    {uploading
                      ? 'Uploading…'
                      : videoFiles.length > 1
                        ? `Analyze (${videoFiles.length})`
                        : 'Analyze'}
                  </button>
                </div>
              </form>

              {videoFiles.length > 0 && (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 12 }}>
                  {videoFiles.map((f, idx) => (
                    <span
                      key={`${f.name}-${idx}`}
                      className="pill pill-slate"
                      style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}
                    >
                      {f.name}
                      <button
                        type="button"
                        onClick={() => setVideoFiles((prev) => prev.filter((_, i) => i !== idx))}
                        style={{ background: 'transparent', border: 'none', color: 'inherit', padding: 0, display: 'inline-flex' }}
                      >
                        <X size={11} />
                      </button>
                    </span>
                  ))}
                </div>
              )}

              {stageUpload && (
                <VideoStage
                  key={stageUpload.upload_id}
                  upload={stageUpload}
                  jump={jump}
                  onClose={() => setStageId('')}
                />
              )}

              {visibleUploads.length > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {visibleUploads.slice(0, 5).map((u) => {
                    const pct = u.status === 'DONE' ? 100 : u.progress_percent ?? 0;
                    const isRunning = u.status === 'UPLOADED' || u.status === 'PROCESSING';
                    return (
                      <div
                        key={u.upload_id}
                        style={{
                          padding: '9px 12px',
                          borderRadius: 8,
                          background: 'var(--ops-bg)',
                          border: '1px solid var(--ops-border)',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 6,
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                          <div style={{ minWidth: 0 }}>
                            <div style={{ fontSize: 12.5, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                              {u.file_name}{' '}
                              <span style={{ color: 'var(--ops-muted)', fontWeight: 400 }}>· {u.location}</span>
                            </div>
                            <div style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 3, flexWrap: 'wrap' }}>
                              <span
                                className={`pill ${
                                  u.status === 'DONE'
                                    ? 'pill-emerald'
                                    : u.status === 'FAILED'
                                      ? 'pill-red'
                                      : 'pill-amber'
                                }`}
                              >
                                {u.status} {pct}%
                              </span>
                              {u.max_people_count != null && (
                                <span className="pill pill-slate">People: {u.max_people_count}</span>
                              )}
                              {u.crowded && <span className="pill pill-amber">CROWDED</span>}
                              {u.failure_reason && (
                                <span style={{ fontSize: 11, color: '#fda4af' }}>{u.failure_reason}</span>
                              )}
                            </div>
                          </div>
                          <div style={{ display: 'flex', gap: 5, flexShrink: 0 }}>
                            {u.video_available !== false && (
                              <button className="btn btn-ops-outline btn-sm" onClick={() => watchUpload(u.upload_id)}>
                                <Eye size={12} /> Watch
                              </button>
                            )}
                            {u.status === 'FAILED' && (
                              <button className="btn btn-ops-outline btn-sm" onClick={() => retryUpload(u.upload_id)}>
                                Retry
                              </button>
                            )}
                            <button
                              className="btn btn-ops-outline btn-sm"
                              onClick={() => setHiddenUploadIds((prev) => [...prev, u.upload_id])}
                            >
                              <Trash2 size={12} />
                            </button>
                          </div>
                        </div>

                        <div style={{ width: '100%', height: 4, borderRadius: 999, background: '#1e293b', overflow: 'hidden' }}>
                          <div
                            style={{
                              width: `${Math.max(isRunning ? 8 : 0, pct)}%`,
                              height: '100%',
                              borderRadius: 999,
                              background: u.status === 'FAILED' ? '#ef545d' : u.status === 'DONE' ? '#43d5a0' : '#2563eb',
                              transition: 'width 0.35s ease',
                            }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {/* Live Camera Grid */}
            <section className="ops-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <h3 style={{ fontSize: 15, fontWeight: 700 }}>Live Browser Camera (Fire &amp; Smoke)</h3>
                <div style={{ position: 'relative', paddingRight: 115 }}>
                  <ComingSoonBadge label="Live Violence · Soon" />
                </div>
              </div>
              <LiveCameraPanel cameras={cameras} />

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 10, marginTop: 12 }}>
                {['Gate 1 CCTV', 'Library Atrium CCTV', 'Engineering Courtyard'].map((cam) => (
                  <div key={cam} className="ops-card-static" style={{ padding: 12, minHeight: 74 }}>
                    <ComingSoonBadge />
                    <div style={{ fontSize: 12, fontWeight: 600, marginTop: 14 }}>{cam}</div>
                    <div className="mono" style={{ fontSize: 11, color: 'var(--ops-muted)' }}>
                      Campus RTSP feed (GRAD II)
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {/* Campus Evacuation Map — GRAD II static */}
            <section className="ops-card-static">
              <ComingSoonBadge />
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                <Map size={16} color="#94a3b8" />
                <h3 style={{ fontSize: 14.5, fontWeight: 700 }}>3D Campus Evacuation Map</h3>
              </div>
              <p style={{ fontSize: 12.5, color: 'var(--ops-muted)' }}>
                Interactive 3D evacuation routing arrives in GRAD II. Written evacuation instructions
                are generated and sent automatically when you confirm an incident.
              </p>
            </section>
          </div>

          {/* RIGHT: Active Queue + Minimizable Inspector + Closed/Dismissed Log Bar */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {/* Active Incidents List */}
            <section className="ops-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                <h3 style={{ fontSize: 15, fontWeight: 700 }}>
                  Active Incidents ({activeIncidents.length})
                </h3>
                <span className="mono" style={{ fontSize: 11.5, color: 'var(--ops-muted)' }}>
                  Total logged: {allIncidents.length}
                </span>
              </div>

              {activeIncidents.length === 0 ? (
                <div style={{ fontSize: 13, color: 'var(--ops-muted)', padding: '10px 0' }}>
                  No active incidents. All clear.
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 220, overflowY: 'auto' }}>
                  {activeIncidents.map((inc) => (
                    <button
                      key={inc.incident_id}
                      onClick={() => openIncident(inc)}
                      style={{
                        textAlign: 'left',
                        padding: 10,
                        borderRadius: 8,
                        background: selectedId === inc.incident_id ? 'var(--ops-card)' : 'var(--ops-bg)',
                        border:
                          selectedId === inc.incident_id
                            ? '1.5px solid #2563eb'
                            : '1px solid var(--ops-border)',
                        color: 'var(--ops-text)',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6, marginBottom: 4 }}>
                        <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
                          <span className={`pill ${inc.severity === 'HIGH' ? 'pill-red' : 'pill-amber'}`}>
                            {inc.event_type}
                          </span>
                          {inc.review_note && <span className="pill pill-amber">{inc.review_note}</span>}
                          {inc.event_type === 'VIOLENCE' && <span className="pill pill-slate">EXPERIMENTAL</span>}
                        </div>
                        <span className="pill pill-slate">{inc.status}</span>
                      </div>
                      <div className="mono" style={{ fontSize: 11.5, color: 'var(--ops-muted)' }}>
                        {inc.location || 'Campus'} · Sev: {inc.severity}
                        {inc.confidence_score != null ? ` · ${(inc.confidence_score * 100).toFixed(1)}%` : ''}
                        {inc.video_offset_seconds != null ? ` · @${inc.video_offset_seconds}s` : ''}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </section>

            {/* Selected Incident Confirmation Panel (with Minimize / Close Panel) */}
            {detail && (
              <section className="ops-card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <h3 style={{ fontSize: 15, fontWeight: 700, display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <AlertTriangle size={16} color="#ef545d" /> {detail.event_type} Incident
                    {detail.confidence_score != null && (
                      <span className="mono" style={{ fontSize: 12.5, color: '#fcd34d' }}>
                        ({(detail.confidence_score * 100).toFixed(1)}%)
                      </span>
                    )}
                  </h3>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                    <span className="pill pill-amber">{detail.status}</span>
                    <button
                      className="btn btn-ops-outline btn-sm"
                      title={detailMinimized ? 'Expand' : 'Minimize'}
                      onClick={() => setDetailMinimized((m) => !m)}
                    >
                      {detailMinimized ? <Maximize2 size={13} /> : <Minimize2 size={13} />}
                    </button>
                    <button
                      className="btn btn-ops-outline btn-sm"
                      title="Close panel"
                      onClick={() => setSelectedId('')}
                    >
                      <X size={13} />
                    </button>
                  </div>
                </div>

                {!detailMinimized && (
                  <>
                    {incidentVideo ? (
                      <button
                        className="btn btn-blue btn-sm"
                        style={{ alignSelf: 'flex-start' }}
                        onClick={() => watchUpload(incidentVideo.upload_id, detail.video_offset_seconds)}
                      >
                        <Eye size={13} /> Watch this moment in the video
                        {detail.video_offset_seconds != null && ` (${detail.video_offset_seconds.toFixed(1)} s)`}
                      </button>
                    ) : (
                      evidenceUrl && (
                        <img
                          src={evidenceUrl}
                          alt={`What the model saw: ${detail.event_type.toLowerCase()}`}
                          style={{ width: '100%', maxHeight: 320, objectFit: 'contain', borderRadius: 8, background: '#020617' }}
                        />
                      )
                    )}

                    {/* Lifecycle progress indicator */}
                    <div className="mono" style={{ fontSize: 11, color: 'var(--ops-muted)', display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                      <span>Flow:</span>
                      {['PENDING_REVIEW', 'CONFIRMED', 'RESPONDING', 'CLOSED'].map((st) => (
                        <span
                          key={st}
                          className={`pill ${detail.status === st ? 'pill-emerald' : 'pill-slate'}`}
                          style={{ fontSize: 10 }}
                        >
                          {st}
                        </span>
                      ))}
                    </div>

                    {/* Severity — editable during review */}
                    {(detail.status === 'PENDING_REVIEW' || detail.status === 'FOOTAGE_REVIEW') && (
                      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                        <span style={{ fontSize: 12, color: 'var(--ops-muted)' }}>Severity:</span>
                        {(['LOW', 'MEDIUM', 'HIGH'] as const).map((sev) => (
                          <button
                            key={sev}
                            className={`btn btn-sm ${detail.severity === sev ? 'btn-blue' : 'btn-ops-outline'}`}
                            onClick={() =>
                              runAction(
                                () =>
                                  apiFetch(`/safety/incidents/${detail.incident_id}/severity`, {
                                    method: 'PATCH',
                                    body: JSON.stringify({ severity: sev }),
                                  }),
                                `Severity set to ${sev}.`,
                              )
                            }
                          >
                            {sev}
                          </button>
                        ))}
                        {detail.status === 'PENDING_REVIEW' ? (
                          <button
                            className="btn btn-ops-outline btn-sm"
                            onClick={() =>
                              runAction(
                                () => apiFetch(`/safety/incidents/${detail.incident_id}/footage-review`, { method: 'POST' }),
                                'Moved to FOOTAGE_REVIEW.',
                              )
                            }
                          >
                            Start Footage Review
                          </button>
                        ) : (
                          <button
                            className="btn btn-blue btn-sm"
                            onClick={() =>
                              runAction(
                                () => apiFetch(`/safety/incidents/${detail.incident_id}/footage-reviewed`, { method: 'POST' }),
                                'Returned to PENDING_REVIEW.',
                              )
                            }
                          >
                            Finish Footage Review
                          </button>
                        )}
                      </div>
                    )}

                    {/* Step 1: PENDING_REVIEW -> Confirm OR Dismiss (False Positive) */}
                    {detail.status === 'PENDING_REVIEW' && (
                      <>
                        <div style={{ padding: 12, borderRadius: 8, background: 'var(--ops-bg)', border: '1px solid var(--ops-border)', display: 'flex', flexDirection: 'column', gap: 8 }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <strong style={{ fontSize: 13 }}>Option A: Confirm &amp; Broadcast Campus Alert</strong>
                            <button className="btn btn-ops-outline btn-sm" onClick={loadDraft}>
                              Load Alert Draft
                            </button>
                          </div>
                          <select className="ops-select" value={actionType} onChange={(e) => setActionType(e.target.value)}>
                            <option value="EVACUATE">EVACUATE</option>
                            <option value="AVOID_AREA">AVOID_AREA</option>
                            <option value="SHELTER_IN_PLACE">SHELTER_IN_PLACE</option>
                          </select>
                          <textarea
                            className="ops-textarea"
                            rows={2}
                            placeholder="Click 'Load Alert Draft' or type emergency instructions…"
                            value={instructions}
                            onChange={(e) => setInstructions(e.target.value)}
                          />
                          <button
                            className="btn btn-danger btn-sm"
                            disabled={!instructions.trim()}
                            onClick={() =>
                              runAction(
                                () =>
                                  apiFetch(`/safety/incidents/${detail.incident_id}/confirm`, {
                                    method: 'POST',
                                    body: JSON.stringify({
                                      action_type: actionType,
                                      instructions: instructions.trim(),
                                    }),
                                  }),
                                'Incident confirmed and campus alert broadcast!',
                              )
                            }
                          >
                            <CheckCircle2 size={14} /> Confirm &amp; Broadcast Alert
                          </button>
                        </div>

                        <div style={{ padding: 12, borderRadius: 8, background: 'var(--ops-bg)', border: '1px solid var(--ops-border)', display: 'flex', flexDirection: 'column', gap: 8 }}>
                          <strong style={{ fontSize: 13 }}>Option B: Remove False Positive (Moves to Closed Log)</strong>
                          <div style={{ display: 'flex', gap: 8 }}>
                            <input
                              className="ops-input"
                              placeholder="Reason (defaults to 'False positive')"
                              value={dismissReason}
                              onChange={(e) => setDismissReason(e.target.value)}
                            />
                            <button
                              className="btn btn-ops-outline btn-sm"
                              style={{ flexShrink: 0 }}
                              onClick={() =>
                                runAction(
                                  () =>
                                    apiFetch(`/safety/incidents/${detail.incident_id}/dismiss`, {
                                      method: 'POST',
                                      body: JSON.stringify({ reason: dismissReason.trim() || 'False positive' }),
                                    }),
                                  'False positive removed from active queue (saved in Closed Log).',
                                  true,
                                )
                              }
                            >
                              <XCircle size={14} /> Dismiss
                            </button>
                          </div>
                        </div>
                      </>
                    )}

                    {/* Step 2: CONFIRMED -> Request Clinic OR Start Response */}
                    {detail.status === 'CONFIRMED' && (
                      <div style={{ padding: 12, borderRadius: 8, background: 'var(--ops-bg)', border: '1px solid var(--ops-border)', display: 'flex', flexDirection: 'column', gap: 8 }}>
                        <strong style={{ fontSize: 13 }}>Next Step: Choose Response</strong>
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                          <button
                            className="btn btn-blue btn-sm"
                            onClick={() =>
                              runAction(
                                () =>
                                  apiFetch(`/safety/incidents/${detail.incident_id}/medical-request`, {
                                    method: 'POST',
                                    body: JSON.stringify({ location: detail.location || 'Campus' }),
                                  }),
                                'Medical assistance requested from Clinic!',
                              )
                            }
                          >
                            <HeartPulse size={14} /> Request Clinic
                          </button>
                          <button
                            className="btn btn-emerald btn-sm"
                            onClick={() =>
                              runAction(
                                () => apiFetch(`/safety/incidents/${detail.incident_id}/respond`, { method: 'POST' }),
                                'Moved to RESPONDING — ready to Close when safe.',
                              )
                            }
                          >
                            Start Response (No Medical Needed)
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Step 2b: MEDICAL_RESPONSE */}
                    {detail.status === 'MEDICAL_RESPONSE' && (
                      <div style={{ padding: 12, borderRadius: 8, background: 'rgba(246,184,90,0.12)', border: '1px solid rgba(246,184,90,0.4)', fontSize: 12.5, color: '#fcd34d' }}>
                        Waiting for Campus Clinic to mark the medical request <strong>HANDLED</strong> (moves incident to RESPONDING automatically).
                      </div>
                    )}

                    {deliveries && (
                      <div className="mono" style={{ fontSize: 11.5, color: '#43d5a0' }}>
                        Alert Deliveries — Delivered: {deliveries.DELIVERED} · Acknowledged:{' '}
                        {deliveries.acknowledged} / {deliveries.total}
                      </div>
                    )}

                    {/* Step 3: RESPONDING -> Close Incident (auto-minimizes & moves to Closed Bar) */}
                    {detail.status === 'RESPONDING' && (
                      <div style={{ padding: 12, borderRadius: 8, background: 'var(--ops-bg)', border: '1px solid var(--ops-border)', display: 'flex', flexDirection: 'column', gap: 8 }}>
                        <strong style={{ fontSize: 13 }}>Final Step: Close Incident &amp; Send All-Clear</strong>
                        <div style={{ display: 'flex', gap: 8 }}>
                          <input
                            className="ops-input"
                            placeholder="Final outcome (defaults to 'Area cleared')"
                            value={closeOutcome}
                            onChange={(e) => setCloseOutcome(e.target.value)}
                          />
                          <button
                            className="btn btn-emerald btn-sm"
                            style={{ flexShrink: 0 }}
                            onClick={() =>
                              runAction(
                                () =>
                                  apiFetch(`/safety/incidents/${detail.incident_id}/close`, {
                                    method: 'POST',
                                    body: JSON.stringify({ final_outcome: closeOutcome.trim() || 'Area cleared' }),
                                  }),
                                'Incident closed and moved to Closed Log!',
                                true,
                              )
                            }
                          >
                            Close Incident
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Read-only summary when viewing a closed/dismissed incident from log */}
                    {FINAL_STATUSES.has(detail.status) && (
                      <div style={{ padding: 12, borderRadius: 8, background: 'var(--ops-bg)', border: '1px solid var(--ops-border)', fontSize: 12.5, color: 'var(--ops-muted)' }}>
                        {detail.dismissal_reason && (
                          <div>
                            <strong>Dismissal reason:</strong> {detail.dismissal_reason}
                          </div>
                        )}
                        {detail.final_outcome && (
                          <div>
                            <strong>Final outcome:</strong> {detail.final_outcome}
                          </div>
                        )}
                      </div>
                    )}
                  </>
                )}
              </section>
            )}

            {/* Dedicated Closed & Dismissed Incidents Bar (Log) */}
            <section className="ops-card" style={{ padding: '14px 18px' }}>
              <button
                type="button"
                onClick={() => setClosedExpanded((e) => !e)}
                style={{
                  width: '100%',
                  background: 'transparent',
                  border: 'none',
                  color: 'var(--ops-text)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <span style={{ fontSize: 14, fontWeight: 700, display: 'flex', alignItems: 'center', gap: 8 }}>
                  <Archive size={15} color="#94a3b8" /> Closed &amp; Dismissed Log ({closedIncidents.length})
                </span>
                {closedExpanded ? <ChevronUp size={16} color="#94a3b8" /> : <ChevronDown size={16} color="#94a3b8" />}
              </button>

              {closedExpanded && (
                <div style={{ marginTop: 12, display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 240, overflowY: 'auto' }}>
                  {closedIncidents.length === 0 ? (
                    <div style={{ fontSize: 12.5, color: 'var(--ops-muted)' }}>
                      No closed or dismissed incidents yet.
                    </div>
                  ) : (
                    closedIncidents.map((inc) => (
                      <button
                        key={inc.incident_id}
                        onClick={() => openIncident(inc)}
                        style={{
                          textAlign: 'left',
                          padding: 10,
                          borderRadius: 8,
                          background: 'var(--ops-bg)',
                          border:
                            selectedId === inc.incident_id
                              ? '1.5px solid #43d5a0'
                              : '1px solid var(--ops-border)',
                          color: 'var(--ops-text)',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6 }}>
                          <span style={{ fontSize: 12.5, fontWeight: 600 }}>
                            {inc.event_type} · {inc.location || 'Campus'}
                          </span>
                          <span className={`pill ${inc.status === 'CLOSED' ? 'pill-emerald' : 'pill-slate'}`}>
                            {inc.status}
                          </span>
                        </div>
                        <div className="mono" style={{ fontSize: 11, color: 'var(--ops-muted)', marginTop: 3 }}>
                          {inc.confidence_score != null ? `${(inc.confidence_score * 100).toFixed(1)}% · ` : ''}
                          {new Date(inc.detected_at).toLocaleTimeString()}
                        </div>
                      </button>
                    ))
                  )}
                </div>
              )}
            </section>
          </div>
        </div>
      </main>
    </div>
  );
}
