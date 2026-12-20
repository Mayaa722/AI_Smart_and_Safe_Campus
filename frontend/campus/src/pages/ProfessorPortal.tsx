import { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  BarChart3,
  BookOpen,
  CheckCircle2,
  FileUp,
  LayoutDashboard,
  LogOut,
  Plus,
  RefreshCw,
  ScanFace,
  Sparkles,
  Users,
  XCircle,
} from 'lucide-react';
import { apiFetch, connectCampusSocket, logoutCampus } from '../api';
import { ComingSoonBadge } from '../components/ComingSoonBadge';
import { type Job, JobBar } from '../components/JobBar';
import { SafetyBar } from '../components/SafetyBar';
import { ProfessorCourses } from '../courses/ProfessorCourses';
import { Notes } from '../student/parts';
import { currentJob, waitForJob } from '../student/study';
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

type Tab = 'dashboard' | 'courses' | 'lectures' | 'review';

/** Shown only, nothing behind them yet: planned for GRAD II. */
const STUDENT_FEATURES = [
  { title: 'Student Analytics', text: 'Follow the progress of your students and the topics they find difficult.', Icon: BarChart3 },
  { title: 'Face Attendance', text: 'See who attended each class, recorded by face recognition.', Icon: ScanFace },
];

interface LectureDetail extends LectureSummary {
  materials: LectureMaterial[];
  concepts: { concept_id: string; name: string; definition: string; slides: number[] }[];
  content: GeneratedContent[];
}

export function ProfessorPortal({ user, onSignedOut }: Props) {
  const [tab, setTab] = useState<Tab>('dashboard');
  const [alerts, setAlerts] = useState<CampusAlert[] | null>(null); // null = not known
  const [wsConnected, setWsConnected] = useState(false);

  const [courses, setCourses] = useState<Course[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState<string>('');
  const [lectures, setLectures] = useState<LectureSummary[]>([]);
  const [selectedLectureId, setSelectedLectureId] = useState<string>('');
  const [lectureDetail, setLectureDetail] = useState<LectureDetail | null>(null);

  const [newLectureTitle, setNewLectureTitle] = useState('');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [fileField, setFileField] = useState(0); // a new number empties the file field
  const [topic, setTopic] = useState('');
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState<Job | null>(null); // the AI request that is running now
  const [finished, setFinished] = useState(0); // a new number loads the lecture again

  const loadAlerts = useCallback(async () => {
    try {
      const data = await apiFetch<CampusAlert[]>('/campus/alerts');
      setAlerts(data);
    } catch {
      setAlerts(null); // unknown, so the bar must not say "All Clear"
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
      const all = await apiFetch<LectureSummary[]>(`/education/professor/courses/${courseId}/lectures`);
      const data = all.filter((l) => !l.hidden);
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
    loadCourses();
    const disconnect = connectCampusSocket((msg) => {
      // READY comes after every (re)connection: catch up on what was missed
      if (msg.type === 'READY' || msg.type === 'ALERT' || msg.type === 'ALL_CLEAR') {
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
  }, [selectedLectureId, loadLectureDetail, finished]);

  // A message belongs to the page it was written on.
  useEffect(() => {
    setStatusMsg('');
    setErrorMsg('');
  }, [tab]);

  /** Shows the request in the place it belongs to, until it ends. */
  const follow = useCallback(async (started: Job) => {
    setJob(started);
    try {
      await waitForJob(started.job_id, setJob);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setJob(null);
      setFinished((n) => n + 1);
    }
  }, []);
  useEffect(() => {
    currentJob('PROCESS_MATERIAL', 'GENERATE_SUMMARY', 'GENERATE_EXPLANATION').then((open) => open && follow(open), () => {});
  }, [follow]);

  const handleProcess = async (materialId: string) => {
    setErrorMsg('');
    setStatusMsg('');
    try {
      void follow(await apiFetch<Job>(`/education/professor/materials/${materialId}/process`, { method: 'POST' }));
    } catch (err: any) {
      setErrorMsg(err.message);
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
    setStatusMsg('');
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', uploadFile);
      const res = await apiFetch<{ material: LectureMaterial; job: Job | null }>(
        `/education/professor/lectures/${selectedLectureId}/materials`,
        { method: 'POST', body: fd },
      );
      setUploadFile(null);
      setFileField((n) => n + 1);
      await loadLectureDetail(selectedLectureId);
      if (res.job) void follow(res.job);
      else setStatusMsg('Uploaded. Another AI request is still running. Click "Process" next to the file when it has finished.');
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
    setStatusMsg('');
    setBusy(true);
    try {
      const started = await apiFetch<Job>(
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
      void follow(started);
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
      setStatusMsg({ approve: 'Approved. Publish it to show it to students.', publish: 'Published. Students can read it now.', reject: 'Rejected. Students cannot see it.' }[action]);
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
            className={`nav-item ${tab === 'courses' ? 'active' : ''}`}
            onClick={() => setTab('courses')}
          >
            <BookOpen size={17} /> My Courses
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
          <div style={{ fontSize: 11.5, fontWeight: 600, color: 'var(--text-muted)', marginTop: 20 }}>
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
                : tab === 'courses'
                  ? 'My Courses'
                  : tab === 'lectures'
                  ? 'Lecture Uploads'
                  : 'AI Review Studio'}
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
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
          <SafetyBar
            alerts={alerts}
            connected={wsConnected}
            onAcknowledged={(id) =>
              setAlerts((prev) => prev && prev.map((a) => (a.alert_id === id ? { ...a, acknowledged: true } : a)))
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

          {tab === 'courses' && (
            <ProfessorCourses
              courses={courses}
              courseId={selectedCourseId}
              onSelect={setSelectedCourseId}
              onChanged={async () => {
                await Promise.all([loadCourses(), loadLectures(selectedCourseId)]);
              }}
              onOpenLecture={(lectureId, page) => {
                setSelectedLectureId(lectureId);
                setTab(page);
              }}
            />
          )}

          {/* Lecture selector bar */}
          {tab !== 'courses' && <div className="card" style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', justifyContent: 'space-between' }}>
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
          </div>}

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
                  Live Class Quizzes
                </h3>
                <p style={{ fontSize: 13.5, color: 'var(--text-muted)', marginBottom: 0 }}>
                  Ask your class questions during the lecture. Planned for GRAD II.
                </p>
              </div>
            </div>
          )}

          {tab === 'dashboard' && (
            <section className="analytics" aria-label="My students">
              <h2 className="section-title">
                <Users size={18} color="#2563eb" /> My students
              </h2>
              <div className="grid-3">
                <div className="card">
                  <Users size={22} color="#2563eb" />
                  <h3 className="card-title" style={{ margin: '10px 0 6px' }}>
                    Students and grades
                  </h3>
                  <p className="muted">Student lists, exams, assignments and grades of each course.</p>
                  <button className="btn btn-primary btn-sm" style={{ marginTop: 12 }} onClick={() => setTab('courses')}>
                    Open my courses
                  </button>
                </div>
                {STUDENT_FEATURES.map(({ title, text, Icon }) => (
                  <div key={title} className="card-static">
                    <ComingSoonBadge label="Coming soon · GRAD II" />
                    <Icon size={22} color="#2563eb" />
                    <h3 className="card-title" style={{ margin: '10px 0 6px' }}>
                      {title}
                    </h3>
                    <p className="muted">{text}</p>
                  </div>
                ))}
              </div>
            </section>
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
                  key={fileField}
                  type="file"
                  accept=".pdf,.pptx,.docx"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                />
                <button
                  className="btn btn-primary btn-sm"
                  type="submit"
                  disabled={busy || !uploadFile || !selectedLectureId}
                >
                  <FileUp size={14} /> {busy ? 'Uploading…' : 'Upload & Process'}
                </button>
              </form>

              {lectureDetail?.materials.length ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {lectureDetail.materials.map((m) => (
                    <div
                      key={m.material_id}
                      style={{ padding: '10px 14px', border: '1px solid var(--border)', borderRadius: 8 }}
                    >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
                      <div>
                        <div style={{ fontSize: 13.5, fontWeight: 600 }}>{m.file_name}</div>
                        {m.failure_reason && <div style={{ fontSize: 12, color: 'var(--danger)' }}>{m.failure_reason}</div>}
                      </div>
                      <span className="row">
                      {(m.status === 'FAILED' || m.status === 'UPLOADED') && !job && (
                        <button className="btn btn-outline btn-sm" onClick={() => handleProcess(m.material_id)}>
                          {m.status === 'FAILED' ? 'Try again' : 'Process'}
                        </button>
                      )}
                      <span
                        className={`pill ${
                          job?.about === m.material_id
                            ? 'pill-blue'
                            : m.status === 'READY'
                            ? 'pill-success'
                            : m.status === 'FAILED'
                              ? 'pill-danger'
                              : 'pill-blue'
                        }`}
                      >
                        {job?.about === m.material_id ? 'PROCESSING' : m.status}
                      </span>
                      </span>
                    </div>
                    {job?.about === m.material_id && <JobBar job={job} />}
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
                  disabled={busy || job !== null || !selectedLectureId}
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
                  disabled={busy || job !== null || !selectedLectureId}
                  onClick={() => handleGenerate('EXPLANATION')}
                >
                  Generate Topic Explanation
                </button>
              </div>
              {job && job.about === selectedLectureId && (
                <div style={{ marginBottom: 20 }}>
                  <strong style={{ fontSize: 13.5 }}>{job.kind === 'GENERATE_SUMMARY' ? 'Writing a summary' : 'Writing an explanation'}</strong>
                  <JobBar job={job} />
                </div>
              )}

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
                      {c.title && <h3 className="reading-title">{c.title}</h3>}
                      <Notes text={c.text || '(No text content)'} />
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
