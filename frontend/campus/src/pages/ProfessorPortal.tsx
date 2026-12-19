import { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  CheckCircle2,
  FileUp,
  LayoutDashboard,
  LogOut,
  Plus,
  RefreshCw,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { apiFetch, connectCampusSocket, logoutCampus } from '../api';
import { ComingSoonBadge } from '../components/ComingSoonBadge';
import { SafetyAlertBanner } from '../components/SafetyAlertBanner';
import type {
  CampusAlert,
  Course,
  GeneratedContent,
  LectureMaterial,
  LectureSummary,
  User,
} from '../types';

interface Props {
  user: User;
  onSignedOut: () => void;
}

type Tab = 'dashboard' | 'lectures' | 'review';

interface LectureDetail extends LectureSummary {
  materials: LectureMaterial[];
  concepts: { concept_id: string; name: string; definition: string; slides: number[] }[];
  content: GeneratedContent[];
}

export function ProfessorPortal({ user, onSignedOut }: Props) {
  const [tab, setTab] = useState<Tab>('dashboard');
  const [alerts, setAlerts] = useState<CampusAlert[]>([]);
  const [wsConnected, setWsConnected] = useState(false);

  const [courses, setCourses] = useState<Course[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>('');
  const [lectures, setLectures] = useState<LectureSummary[]>([]);
  const [selectedLectureId, setSelectedLectureId] = useState<string>('');
  const [lectureDetail, setLectureDetail] = useState<LectureDetail | null>(null);

  const [newLectureTitle, setNewLectureTitle] = useState('');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [topic, setTopic] = useState('');
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  const [busy, setBusy] = useState(false);

  const loadAlerts = useCallback(async () => {
    try {
      const data = await apiFetch<CampusAlert[]>('/campus/alerts');
      setAlerts(data);
    } catch {
      // ignore
    }
  }, []);

  const loadCourses = useCallback(async () => {
    try {
      const data = await apiFetch<Course[]>('/education/professor/courses');
      setCourses(data);
      if (data.length > 0) {
        setSelectedCourseId((prev) => prev || data[0].course_id);
      }
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }, []);

  const loadLectures = useCallback(async (courseId: string) => {
    if (!courseId) return;
    try {
      const data = await apiFetch<LectureSummary[]>(
        `/education/professor/courses/${courseId}/lectures`,
      );
      setLectures(data);
      if (data.length > 0) {
        setSelectedLectureId((prev) =>
          data.some((l) => l.lecture_id === prev) ? prev : data[0].lecture_id,
        );
      } else {
        setSelectedLectureId('');
        setLectureDetail(null);
      }
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }, []);

  const loadLectureDetail = useCallback(async (lectureId: string) => {
    if (!lectureId) return;
    try {
      const data = await apiFetch<LectureDetail>(`/education/professor/lectures/${lectureId}`);
      setLectureDetail(data);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }, []);

  useEffect(() => {
    loadAlerts();
    loadCourses();
    const disconnect = connectCampusSocket((msg) => {
      if (msg.type === 'ALERT' || msg.type === 'ALL_CLEAR') {
        loadAlerts();
      } else if (msg.type === 'SESSION_EXPIRED') {
        onSignedOut();
      }
    }, setWsConnected);
    return disconnect;
  }, [loadAlerts, loadCourses, onSignedOut]);

  useEffect(() => {
    if (selectedCourseId) loadLectures(selectedCourseId);
  }, [selectedCourseId, loadLectures]);

  useEffect(() => {
    if (selectedLectureId) loadLectureDetail(selectedLectureId);
  }, [selectedLectureId, loadLectureDetail]);

  const pollJob = async (jobId: string, onDone: () => void) => {
    for (let i = 0; i < 120; i++) {
      await new Promise((r) => setTimeout(r, 2500));
      try {
        const job = await apiFetch<any>(`/education/jobs/${jobId}`);
        if (job.state === 'DONE') {
          setStatusMsg('AI task completed.');
          onDone();
          return;
        }
        if (job.state === 'FAILED') {
          setErrorMsg(job.error || 'AI task failed.');
          onDone();
          return;
        }
      } catch {
        return;
      }
    }
  };

  const handleAddLecture = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedCourseId || !newLectureTitle.trim()) return;
    setErrorMsg('');
    setBusy(true);
    try {
      const created = await apiFetch<LectureSummary>(
        `/education/professor/courses/${selectedCourseId}/lectures`,
        { method: 'POST', body: JSON.stringify({ title: newLectureTitle.trim() }) },
      );
      setNewLectureTitle('');
      await loadLectures(selectedCourseId);
      setSelectedLectureId(created.lecture_id);
      setStatusMsg(`Created lecture "${created.title}".`);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedLectureId || !uploadFile) return;
    setErrorMsg('');
    setStatusMsg('Uploading lecture file…');
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', uploadFile);
      const res = await apiFetch<{ material: LectureMaterial; job?: { job_id: string } }>(
        `/education/professor/lectures/${selectedLectureId}/materials`,
        { method: 'POST', body: fd },
      );
      setUploadFile(null);
      await loadLectureDetail(selectedLectureId);
      if (res.job?.job_id) {
        setStatusMsg('Uploaded! Processing slides in background…');
        pollJob(res.job.job_id, () => loadLectureDetail(selectedLectureId));
      } else {
        setStatusMsg('Uploaded. Click "Process" when ready.');
      }
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleGenerate = async (contentType: 'SUMMARY' | 'EXPLANATION') => {
    if (!selectedLectureId) return;
    if (contentType === 'EXPLANATION' && !topic.trim()) {
      setErrorMsg('Enter a topic name for an explanation.');
      return;
    }
    setErrorMsg('');
    setStatusMsg(`Generating ${contentType.toLowerCase()}…`);
    setBusy(true);
    try {
      const job = await apiFetch<{ job_id: string }>(
        `/education/professor/lectures/${selectedLectureId}/content`,
        {
          method: 'POST',
          body: JSON.stringify({
            content_type: contentType,
            topic: contentType === 'EXPLANATION' ? topic.trim() : null,
          }),
        },
      );
      setTopic('');
      pollJob(job.job_id, () => loadLectureDetail(selectedLectureId));
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleReview = async (contentId: string, action: 'approve' | 'publish' | 'reject') => {
    setErrorMsg('');
    try {
      await apiFetch(`/education/professor/content/${contentId}/${action}`, { method: 'POST' });
      setStatusMsg(`Content ${action}d.`);
      if (selectedLectureId) await loadLectureDetail(selectedLectureId);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleSignOut = async () => {
    await logoutCampus();
    onSignedOut();
  };

  return (
    <div className="sidebar-shell">
      {/* Left Navigation — matches Figma 4:3696 */}
      <aside className="sidebar">
        <div className="sidebar-brand">
          <h2>Nile University</h2>
          <p>Professor Workspace</p>
        </div>

        <nav className="nav-list">
          <button
            className={`nav-item ${tab === 'dashboard' ? 'active' : ''}`}
            onClick={() => setTab('dashboard')}
          >
            <LayoutDashboard size={17} /> Course Overview
          </button>
          <button
            className={`nav-item ${tab === 'lectures' ? 'active' : ''}`}
            onClick={() => setTab('lectures')}
          >
            <FileUp size={17} /> Lecture Uploads
          </button>
          <button
            className={`nav-item ${tab === 'review' ? 'active' : ''}`}
            onClick={() => setTab('review')}
          >
            <Sparkles size={17} /> AI Review Studio
          </button>
        </nav>

        <div className="card-static" style={{ padding: 14, marginTop: 8 }}>
          <ComingSoonBadge />
          <div style={{ fontSize: 11.5, fontWeight: 600, color: 'var(--text-muted)', marginTop: 12 }}>
            NEXT TEACHING SESSION
          </div>
          <div style={{ fontSize: 13.5, fontWeight: 600, marginTop: 4 }}>Timetable Integration</div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Live schedule sync in GRAD II</div>
        </div>

        <div style={{ marginTop: 'auto', borderTop: '1px solid var(--border)', paddingTop: 14 }}>
          <div style={{ fontSize: 13, fontWeight: 600 }}>{user.name}</div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 10 }}>{user.email}</div>
          <button className="btn btn-outline btn-sm" style={{ width: '100%' }} onClick={handleSignOut}>
            <LogOut size={14} /> Sign out
          </button>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Campus / Professor</div>
            <div style={{ fontSize: 16, fontWeight: 700 }}>
              {tab === 'dashboard'
                ? 'Professor Dashboard'
                : tab === 'lectures'
                  ? 'Lecture Uploads'
                  : 'AI Review Studio'}
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className={`pill ${wsConnected ? 'pill-teal' : 'pill-muted'}`}>
              {wsConnected ? 'Alerts Live' : 'Connecting…'}
            </span>
            <select
              className="select"
              style={{ width: 240 }}
              value={selectedCourseId}
              onChange={(e) => setSelectedCourseId(e.target.value)}
            >
              {courses.map((c) => (
                <option key={c.course_id} value={c.course_id}>
                  {c.code} — {c.title}
                </option>
              ))}
            </select>
          </div>
        </header>

        <main className="content-wrap">
          {/* Professors MUST also see live campus safety alerts (Issue #6) */}
          <SafetyAlertBanner
            alerts={alerts}
            onAcknowledged={(id) =>
              setAlerts((prev) =>
                prev.map((a) => (a.alert_id === id ? { ...a, acknowledged: true } : a)),
              )
            }
          />

          {errorMsg && (
            <div className="card" style={{ background: 'var(--danger-soft)', borderColor: '#fecdd3', color: 'var(--danger)' }}>
              {errorMsg}
            </div>
          )}
          {statusMsg && (
            <div className="card" style={{ background: 'var(--primary-soft)', borderColor: 'var(--primary-border)', color: 'var(--primary-dark)' }}>
              {statusMsg}
            </div>
          )}

          {/* Lecture selector bar */}
          <div className="card" style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <BookOpen size={18} color="#2563eb" />
              <span style={{ fontSize: 13.5, fontWeight: 600 }}>Active Lecture:</span>
              <select
                className="select"
                style={{ width: 280 }}
                value={selectedLectureId}
                onChange={(e) => setSelectedLectureId(e.target.value)}
              >
                {lectures.length === 0 && <option value="">No lectures yet</option>}
                {lectures.map((l) => (
                  <option key={l.lecture_id} value={l.lecture_id}>
                    {l.sequence ? `#${l.sequence} ` : ''}
                    {l.title}
                  </option>
                ))}
              </select>
              {selectedLectureId && (
                <button
                  className="btn btn-outline btn-sm"
                  onClick={() => loadLectureDetail(selectedLectureId)}
                >
                  <RefreshCw size={14} /> Refresh
                </button>
              )}
            </div>

            <form onSubmit={handleAddLecture} style={{ display: 'flex', gap: 8 }}>
              <input
                className="input"
                style={{ width: 220 }}
                placeholder="New lecture title…"
                value={newLectureTitle}
                onChange={(e) => setNewLectureTitle(e.target.value)}
              />
              <button className="btn btn-primary btn-sm" type="submit" disabled={busy}>
                <Plus size={14} /> Add Lecture
              </button>
            </form>
          </div>

          {tab === 'dashboard' && (
            <div className="grid-2">
              <div className="card">
                <h3 style={{ fontSize: 15.5, fontWeight: 700, marginBottom: 12 }}>Course Overview</h3>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 12 }}>
                  <div style={{ padding: 14, background: 'var(--surface-soft)', borderRadius: 10 }}>
                    <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Courses</div>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>{courses.length}</div>
                  </div>
                  <div style={{ padding: 14, background: 'var(--surface-soft)', borderRadius: 10 }}>
                    <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Lectures</div>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>{lectures.length}</div>
                  </div>
                  <div style={{ padding: 14, background: 'var(--surface-soft)', borderRadius: 10 }}>
                    <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>AI Drafts</div>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>
                      {lectureDetail?.content.length ?? 0}
                    </div>
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
                  <button className="btn btn-primary btn-sm" onClick={() => setTab('lectures')}>
                    Upload Lecture Files
                  </button>
                  <button className="btn btn-outline btn-sm" onClick={() => setTab('review')}>
                    Open AI Review Studio
                  </button>
                </div>
              </div>

              <div className="card-static">
                <ComingSoonBadge />
                <h3 style={{ fontSize: 15.5, fontWeight: 700, marginBottom: 8 }}>
                  Classroom Insights &amp; Live Quizzes
                </h3>
                <p style={{ fontSize: 13.5, color: 'var(--text-muted)', marginBottom: 14 }}>
                  Live class quizzes, attendance heatmaps, and class-wide concept mastery analytics
                  are planned for GRAD II.
                </p>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <span className="pill pill-muted">Live Class Quizzes</span>
                  <span className="pill pill-muted">Cohort Analytics</span>
                </div>
              </div>
            </div>
          )}

          {(tab === 'lectures' || tab === 'dashboard') && (
            <div className="card">
              <h3 style={{ fontSize: 15.5, fontWeight: 700, marginBottom: 6 }}>
                Lecture File Uploads (PDF, PPTX, DOCX — up to 50 MB)
              </h3>
              <p style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 16 }}>
                Speaker notes and hidden slides are automatically stripped before students can open
                any lecture file.
              </p>

              <form onSubmit={handleUpload} style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', marginBottom: 18 }}>
                <input
                  type="file"
                  accept=".pdf,.pptx,.docx"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                />
                <button
                  className="btn btn-primary btn-sm"
                  type="submit"
                  disabled={busy || !uploadFile || !selectedLectureId}
                >
                  <FileUp size={14} /> Upload &amp; Process
                </button>
              </form>

              {lectureDetail?.materials.length ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {lectureDetail.materials.map((m) => (
                    <div
                      key={m.material_id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        padding: '10px 14px',
                        border: '1px solid var(--border)',
                        borderRadius: 8,
                      }}
                    >
                      <div>
                        <div style={{ fontSize: 13.5, fontWeight: 600 }}>{m.file_name}</div>
                        {m.error && <div style={{ fontSize: 12, color: 'var(--danger)' }}>{m.error}</div>}
                      </div>
                      <span
                        className={`pill ${
                          m.status === 'READY'
                            ? 'pill-success'
                            : m.status === 'FAILED'
                              ? 'pill-danger'
                              : 'pill-blue'
                        }`}
                      >
                        {m.status}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                  No files uploaded to this lecture yet.
                </div>
              )}
            </div>
          )}

          {(tab === 'review' || tab === 'dashboard') && (
            <div className="card">
              <h3 style={{ fontSize: 15.5, fontWeight: 700, marginBottom: 6 }}>AI Review Studio</h3>
              <p style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 16 }}>
                Generate a summary or topic explanation. Students never see AI content until you
                approve and publish it.
              </p>

              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 20 }}>
                <button
                  className="btn btn-primary btn-sm"
                  disabled={busy || !selectedLectureId}
                  onClick={() => handleGenerate('SUMMARY')}
                >
                  <Sparkles size={14} /> Generate Summary
                </button>
                <input
                  className="input"
                  style={{ width: 240 }}
                  placeholder="Topic for explanation…"
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                />
                <button
                  className="btn btn-outline btn-sm"
                  disabled={busy || !selectedLectureId}
                  onClick={() => handleGenerate('EXPLANATION')}
                >
                  Generate Topic Explanation
                </button>
              </div>

              {lectureDetail?.content.length ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                  {lectureDetail.content.map((c) => (
                    <div
                      key={c.content_id}
                      style={{
                        border: '1px solid var(--border)',
                        borderRadius: 10,
                        padding: 16,
                        background: '#fcfdff',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                          <span className="pill pill-blue">{c.content_type}</span>
                          {c.topic && <strong style={{ fontSize: 14 }}>{c.topic}</strong>}
                          <span
                            className={`pill ${
                              c.status === 'PUBLISHED'
                                ? 'pill-success'
                                : c.status === 'REJECTED'
                                  ? 'pill-danger'
                                  : 'pill-warning'
                            }`}
                          >
                            {c.status}
                          </span>
                        </div>
                        <div style={{ display: 'flex', gap: 8 }}>
                          {c.status === 'VALIDATED' && (
                            <button
                              className="btn btn-outline btn-sm"
                              onClick={() => handleReview(c.content_id, 'approve')}
                            >
                              <CheckCircle2 size={14} /> Approve
                            </button>
                          )}
                          {c.status === 'APPROVED' && (
                            <button
                              className="btn btn-teal btn-sm"
                              onClick={() => handleReview(c.content_id, 'publish')}
                            >
                              Publish to Students
                            </button>
                          )}
                          {c.status !== 'REJECTED' && (
                            <button
                              className="btn btn-danger btn-sm"
                              onClick={() => handleReview(c.content_id, 'reject')}
                            >
                              <XCircle size={14} /> Reject
                            </button>
                          )}
                        </div>
                      </div>
                      <pre
                        style={{
                          whiteSpace: 'pre-wrap',
                          fontFamily: 'inherit',
                          fontSize: 13.5,
                          color: 'var(--text-secondary)',
                          margin: 0,
                        }}
                      >
                        {c.body || c.text || '(No text content)'}
                      </pre>
                    </div>
                  ))}
                </div>
              ) : (
                <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                  No AI-generated summaries or explanations for this lecture yet.
                </div>
              )}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
