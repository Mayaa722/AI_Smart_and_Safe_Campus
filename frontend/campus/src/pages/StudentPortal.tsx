import { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  Bot,
  FileText,
  HeartHandshake,
  HelpCircle,
  LayoutDashboard,
  LogOut,
  Send,
  Shield,
  Sliders,
  Sparkles,
} from 'lucide-react';
import { apiFetch, connectCampusSocket, getToken, logoutCampus } from '../api';
import { ComingSoonBadge } from '../components/ComingSoonBadge';
import { SafetyAlertBanner } from '../components/SafetyAlertBanner';
import type {
  CampusAlert,
  CheckIn,
  ConsentState,
  Course,
  GeneratedContent,
  LectureSummary,
  User,
} from '../types';

interface Props {
  user: User;
  onSignedOut: () => void;
}

type Tab = 'dashboard' | 'courses' | 'tutor' | 'quizzes' | 'wellbeing' | 'consent';

const CONSENT_ITEMS: { key: keyof Omit<ConsentState, 'updated_at'>; title: string; desc: string; grad2?: boolean }[] = [
  {
    key: 'chat',
    title: 'Save Bloom Chat History (Encrypted)',
    desc: 'Off: chats stay in memory only and disappear after 30 minutes of inactivity.',
  },
  {
    key: 'therapist',
    title: 'Share Crisis Alerts with Campus Therapist',
    desc: 'Off: no therapist alert is created and past alerts cannot be opened. Raw chat text is never shared.',
  },
  {
    key: 'analysis',
    title: 'Automated Well-being Pattern Analysis',
    desc: 'Consent is stored now; automated pattern analysis activates in GRAD II.',
    grad2: true,
  },
  {
    key: 'trends',
    title: 'Long-Term Mood & Stress Trends',
    desc: 'Consent is stored now; trend baseline charts activate in GRAD II.',
    grad2: true,
  },
  {
    key: 'academic',
    title: 'Share Well-being Context with Academic Staff',
    desc: 'Consent is stored now; academic staff sharing activates in GRAD II.',
    grad2: true,
  },
];

export function StudentPortal({ user, onSignedOut }: Props) {
  const [tab, setTab] = useState<Tab>('dashboard');
  const [alerts, setAlerts] = useState<CampusAlert[]>([]);
  const [wsConnected, setWsConnected] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [statusMsg, setStatusMsg] = useState('');

  // Education state
  const [courses, setCourses] = useState<Course[]>([]);
  const [courseId, setCourseId] = useState('');
  const [lectures, setLectures] = useState<LectureSummary[]>([]);
  const [lectureId, setLectureId] = useState('');
  const [lectureData, setLectureData] = useState<{
    title: string;
    files: { material_id: string; file_name: string }[];
    content: GeneratedContent[];
  } | null>(null);

  // Tutor state
  const [tutorMode, setTutorMode] = useState('DIRECT');
  const [tutorSessionId, setTutorSessionId] = useState('');
  const [tutorMessages, setTutorMessages] = useState<{ sender: string; text: string }[]>([]);
  const [tutorInput, setTutorInput] = useState('');
  const [tutorBusy, setTutorBusy] = useState(false);

  // Quiz state
  const [quizzes, setQuizzes] = useState<any[]>([]);
  const [activeQuiz, setActiveQuiz] = useState<any>(null);
  const [attemptId, setAttemptId] = useState('');
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [quizResult, setQuizResult] = useState<any>(null);
  const [quizBusy, setQuizBusy] = useState(false);

  // Well-being state
  const [consent, setConsent] = useState<ConsentState>({
    analysis: false,
    trends: false,
    chat: false,
    therapist: false,
    academic: false,
  });
  const [checkIns, setCheckIns] = useState<CheckIn[]>([]);
  const [mood, setMood] = useState(3);
  const [stress, setStress] = useState(3);
  const [bloomChatId, setBloomChatId] = useState('');
  const [bloomMessages, setBloomMessages] = useState<
    { sender: string; text: string; kind?: string; help_options?: any[] }[]
  >([]);
  const [bloomInput, setBloomInput] = useState('');
  const [bloomBusy, setBloomBusy] = useState(false);
  const [activities, setActivities] = useState<any[]>([]);

  const loadAlerts = useCallback(async () => {
    try {
      setAlerts(await apiFetch<CampusAlert[]>('/campus/alerts'));
    } catch {
      // ignore
    }
  }, []);

  const loadCourses = useCallback(async () => {
    try {
      const data = await apiFetch<Course[]>('/education/student/courses');
      setCourses(data);
      if (data.length > 0) setCourseId((prev) => prev || data[0].course_id);
    } catch {
      // ignore
    }
  }, []);

  const loadWellbeing = useCallback(async () => {
    try {
      const [c, ci, acts] = await Promise.all([
        apiFetch<ConsentState>('/wellbeing/student/consent'),
        apiFetch<CheckIn[]>('/wellbeing/student/check-ins'),
        apiFetch<any[]>('/wellbeing/student/activities'),
      ]);
      setConsent(c);
      setCheckIns(ci);
      setActivities(acts);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadAlerts();
    loadCourses();
    loadWellbeing();
    const disconnect = connectCampusSocket((msg) => {
      if (msg.type === 'ALERT' || msg.type === 'ALL_CLEAR') {
        loadAlerts();
      } else if (msg.type === 'SESSION_EXPIRED') {
        onSignedOut();
      }
    }, setWsConnected);
    return disconnect;
  }, [loadAlerts, loadCourses, loadWellbeing, onSignedOut]);

  useEffect(() => {
    if (!courseId) return;
    apiFetch<LectureSummary[]>(`/education/student/courses/${courseId}/lectures`)
      .then((list) => {
        setLectures(list);
        if (list.length > 0) setLectureId(list[0].lecture_id);
        else {
          setLectureId('');
          setLectureData(null);
        }
      })
      .catch(() => {});
  }, [courseId]);

  useEffect(() => {
    if (!lectureId) return;
    apiFetch<any>(`/education/student/lectures/${lectureId}`)
      .then(setLectureData)
      .catch(() => setLectureData(null));
    apiFetch<any[]>(`/education/student/lectures/${lectureId}/quizzes`)
      .then(setQuizzes)
      .catch(() => setQuizzes([]));
  }, [lectureId]);

  const pollJob = async (jobId: string) => {
    for (let i = 0; i < 100; i++) {
      await new Promise((r) => setTimeout(r, 2000));
      const job = await apiFetch<any>(`/education/jobs/${jobId}`);
      if (job.state === 'DONE') return job;
      if (job.state === 'FAILED') throw new Error(job.error || 'AI request failed');
    }
    throw new Error('Timed out waiting for AI job');
  };

  const openFile = async (fileId: string, fileName: string) => {
    const token = getToken();
    const res = await fetch(`/api/education/student/files/${fileId}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      setErrorMsg('Could not open lecture file.');
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.target = '_blank';
    a.download = fileName;
    a.click();
  };

  // Tutor handlers
  const startTutor = async () => {
    if (!lectureId) return;
    setErrorMsg('');
    try {
      const s = await apiFetch<any>(`/education/student/lectures/${lectureId}/tutor`, {
        method: 'POST',
        body: JSON.stringify({ mode: tutorMode }),
      });
      setTutorSessionId(s.session_id);
      setTutorMessages([]);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const sendTutor = async (e: FormEvent) => {
    e.preventDefault();
    if (!tutorSessionId || !tutorInput.trim()) return;
    const text = tutorInput.trim();
    setTutorInput('');
    setTutorMessages((m) => [...m, { sender: 'STUDENT', text }]);
    setTutorBusy(true);
    setErrorMsg('');
    try {
      const job = await apiFetch<{ job_id: string }>(
        `/education/student/tutor/${tutorSessionId}/messages`,
        { method: 'POST', body: JSON.stringify({ text }) },
      );
      await pollJob(job.job_id);
      const history = await apiFetch<any>(`/education/student/tutor/${tutorSessionId}`);
      setTutorMessages(
        (history.messages || []).map((m: any) => ({
          sender: m.sender || m.role || 'TUTOR',
          text: m.text || m.content || '',
        })),
      );
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setTutorBusy(false);
    }
  };

  // Quiz handlers
  const generateQuiz = async () => {
    if (!lectureId) return;
    setQuizBusy(true);
    setErrorMsg('');
    try {
      const job = await apiFetch<{ job_id: string }>(
        `/education/student/lectures/${lectureId}/quizzes`,
        { method: 'POST', body: JSON.stringify({ questions: 5 }) },
      );
      await pollJob(job.job_id);
      const list = await apiFetch<any[]>(`/education/student/lectures/${lectureId}/quizzes`);
      setQuizzes(list);
      setStatusMsg('Practice quiz generated.');
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setQuizBusy(false);
    }
  };

  const openQuiz = async (quizId: string) => {
    setErrorMsg('');
    setQuizResult(null);
    setAnswers({});
    try {
      const [q, att] = await Promise.all([
        apiFetch<any>(`/education/student/quizzes/${quizId}`),
        apiFetch<any>(`/education/student/quizzes/${quizId}/attempts`, { method: 'POST' }),
      ]);
      setActiveQuiz(q);
      setAttemptId(att.attempt_id);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const submitQuiz = async () => {
    if (!attemptId) return;
    const payload = Object.entries(answers).map(([question_id, option_id]) => ({
      question_id,
      option_id,
    }));
    if (payload.length === 0) return;
    setQuizBusy(true);
    try {
      const res = await apiFetch<any>(`/education/student/attempts/${attemptId}/submit`, {
        method: 'POST',
        body: JSON.stringify({ answers: payload }),
      });
      setQuizResult(res);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setQuizBusy(false);
    }
  };

  // Well-being handlers
  const toggleConsent = async (key: keyof Omit<ConsentState, 'updated_at'>, val: boolean) => {
    setErrorMsg('');
    try {
      const updated = await apiFetch<ConsentState>('/wellbeing/student/consent', {
        method: 'PUT',
        body: JSON.stringify({ [key]: val }),
      });
      setConsent(updated);
      setStatusMsg('Consent preference updated.');
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const submitCheckIn = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    try {
      await apiFetch('/wellbeing/student/check-ins', {
        method: 'POST',
        body: JSON.stringify({ mood, stress }),
      });
      setStatusMsg('Mood & stress check-in recorded.');
      setCheckIns(await apiFetch<CheckIn[]>('/wellbeing/student/check-ins'));
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const startBloom = async () => {
    setErrorMsg('');
    try {
      const chat = await apiFetch<any>('/wellbeing/student/chats', { method: 'POST' });
      setBloomChatId(chat.conversation_id);
      setBloomMessages([]);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const sendBloom = async (e: FormEvent) => {
    e.preventDefault();
    if (!bloomChatId || !bloomInput.trim()) return;
    const text = bloomInput.trim();
    setBloomInput('');
    setBloomMessages((m) => [...m, { sender: 'STUDENT', text }]);
    setBloomBusy(true);
    setErrorMsg('');
    try {
      const res = await apiFetch<any>(`/wellbeing/student/chats/${bloomChatId}/messages`, {
        method: 'POST',
        body: JSON.stringify({ text, client_now: new Date().toISOString() }),
      });
      setBloomMessages((m) => [
        ...m,
        {
          sender: 'BLOOM',
          text: res.reply || res.text || 'Bloom could not reply right now. Please try again.',
          kind: res.kind,
          help_options: res.help_options,
        },
      ]);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setBloomBusy(false);
    }
  };

  const handleSignOut = async () => {
    await logoutCampus();
    onSignedOut();
  };

  return (
    <div className="sidebar-shell">
      {/* Left Navigation — matches Figma 4:1630 */}
      <aside className="sidebar">
        <div className="sidebar-brand">
          <h2>Nile University</h2>
          <p>Student Portal</p>
        </div>

        <nav className="nav-list">
          {[
            { id: 'dashboard', label: 'Dashboard', icon: <LayoutDashboard size={17} /> },
            { id: 'courses', label: 'Lectures & Notes', icon: <BookOpen size={17} /> },
            { id: 'tutor', label: 'AI Tutor', icon: <Bot size={17} /> },
            { id: 'quizzes', label: 'Practice Quizzes', icon: <HelpCircle size={17} /> },
            { id: 'wellbeing', label: 'Bloom Well-being', icon: <HeartHandshake size={17} /> },
            { id: 'consent', label: 'Privacy & Consent', icon: <Sliders size={17} /> },
          ].map((item) => (
            <button
              key={item.id}
              className={`nav-item ${tab === item.id ? 'active' : ''}`}
              onClick={() => setTab(item.id as Tab)}
            >
              {item.icon} {item.label}
            </button>
          ))}
        </nav>

        <div className="card-static" style={{ padding: 14, marginTop: 4 }}>
          <ComingSoonBadge />
          <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-muted)', marginTop: 14 }}>
            TODAY ON CAMPUS
          </div>
          <div style={{ fontSize: 13, fontWeight: 600, marginTop: 4 }}>Saved Study Schedule</div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            Automated class &amp; study timetable arrives in GRAD II.
          </div>
        </div>

        <div style={{ marginTop: 'auto', borderTop: '1px solid var(--border)', paddingTop: 14 }}>
          <div style={{ fontSize: 11.5, color: 'var(--teal)', fontWeight: 600, marginBottom: 8 }}>
            Help line: 123456 (DEMO NUMBER, NOT REAL)
          </div>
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
            <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Campus / Student</div>
            <div style={{ fontSize: 16, fontWeight: 700 }}>Welcome back, {user.name}</div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className={`pill ${wsConnected ? 'pill-teal' : 'pill-muted'}`}>
              {wsConnected ? 'Safety Alerts Live' : 'Connecting…'}
            </span>
          </div>
        </header>

        <main className="content-wrap">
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
            <div className="card" style={{ background: 'var(--teal-soft)', borderColor: '#99f6e4', color: 'var(--teal)' }}>
              {statusMsg}
            </div>
          )}

          {tab === 'dashboard' && (
            <>
              <div className="grid-2">
                <div className="card">
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
                    <BookOpen size={18} color="#2563eb" />
                    <h3 style={{ fontSize: 15.5, fontWeight: 700 }}>Learning Hub</h3>
                  </div>
                  <p style={{ fontSize: 13.5, color: 'var(--text-muted)', marginBottom: 16 }}>
                    Access professor-approved lecture summaries, ask the AI Tutor, or test yourself
                    with practice quizzes.
                  </p>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <button className="btn btn-primary btn-sm" onClick={() => setTab('courses')}>
                      Browse Courses ({courses.length})
                    </button>
                    <button className="btn btn-outline btn-sm" onClick={() => setTab('tutor')}>
                      Open AI Tutor
                    </button>
                    <button className="btn btn-outline btn-sm" onClick={() => setTab('quizzes')}>
                      Practice Quiz
                    </button>
                  </div>
                </div>

                <div className="card" style={{ background: '#f0fdfa', borderColor: '#99f6e4' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
                    <HeartHandshake size={18} color="#0f766e" />
                    <h3 style={{ fontSize: 15.5, fontWeight: 700, color: '#0f766e' }}>
                      Bloom Well-being
                    </h3>
                  </div>
                  <p style={{ fontSize: 13.5, color: '#475569', marginBottom: 16 }}>
                    Confidential support chat, daily mood &amp; stress check-ins, and full control
                    over your 5 privacy consent switches.
                  </p>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <button className="btn btn-teal btn-sm" onClick={() => setTab('wellbeing')}>
                      Talk to Bloom
                    </button>
                    <button className="btn btn-outline btn-sm" onClick={() => setTab('consent')}>
                      <Shield size={14} /> Manage Consent
                    </button>
                  </div>
                </div>
              </div>

              {/* GRAD II static cards with small top-right "Coming soon" */}
              <div className="grid-3">
                <div className="card-static">
                  <ComingSoonBadge />
                  <h4 style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>
                    Live Class Quizzes
                  </h4>
                  <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                    Real-time in-lecture polls and participation quizzes arrive in GRAD II.
                  </p>
                </div>
                <div className="card-static">
                  <ComingSoonBadge />
                  <h4 style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>
                    Private Journal &amp; Mood Trends
                  </h4>
                  <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                    Encrypted journal entries and multi-week well-being trend charts arrive in GRAD II.
                  </p>
                </div>
                <div className="card-static">
                  <ComingSoonBadge />
                  <h4 style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 6 }}>
                    Saved Study Schedules
                  </h4>
                  <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                    Persistent weekly study plans synced with course deadlines arrive in GRAD II.
                  </p>
                </div>
              </div>
            </>
          )}

          {(tab === 'courses' || tab === 'tutor' || tab === 'quizzes') && (
            <div className="card" style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
              <span style={{ fontSize: 13, fontWeight: 600 }}>Course:</span>
              <select className="select" style={{ width: 240 }} value={courseId} onChange={(e) => setCourseId(e.target.value)}>
                {courses.map((c) => (
                  <option key={c.course_id} value={c.course_id}>
                    {c.code} — {c.title}
                  </option>
                ))}
              </select>
              <span style={{ fontSize: 13, fontWeight: 600 }}>Published Lecture:</span>
              <select className="select" style={{ width: 260 }} value={lectureId} onChange={(e) => setLectureId(e.target.value)}>
                {lectures.length === 0 && <option value="">No published lectures yet</option>}
                {lectures.map((l) => (
                  <option key={l.lecture_id} value={l.lecture_id}>
                    {l.title}
                  </option>
                ))}
              </select>
            </div>
          )}

          {tab === 'courses' && (
            <div className="card">
              <h3 style={{ fontSize: 16, fontWeight: 700, marginBottom: 12 }}>
                {lectureData?.title || 'Select a published lecture'}
              </h3>
              {lectureData?.files?.length ? (
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 18 }}>
                  {lectureData.files.map((f) => (
                    <button
                      key={f.material_id}
                      className="btn btn-outline btn-sm"
                      onClick={() => openFile(f.material_id, f.file_name)}
                    >
                      <FileText size={14} /> Open {f.file_name}
                    </button>
                  ))}
                </div>
              ) : null}

              {lectureData?.content?.length ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                  {lectureData.content.map((c) => (
                    <div key={c.content_id} style={{ padding: 16, borderRadius: 10, border: '1px solid var(--border)' }}>
                      <div style={{ display: 'flex', gap: 8, marginBottom: 8 }}>
                        <span className="pill pill-blue">{c.content_type}</span>
                        {c.topic && <strong>{c.topic}</strong>}
                      </div>
                      <pre style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit', fontSize: 14 }}>
                        {c.body || c.text}
                      </pre>
                    </div>
                  ))}
                </div>
              ) : (
                <p style={{ fontSize: 13.5, color: 'var(--text-muted)' }}>
                  Only professor-published lecture content appears here.
                </p>
              )}
            </div>
          )}

          {tab === 'tutor' && (
            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flexWrap: 'wrap', gap: 10 }}>
                <h3 style={{ fontSize: 16, fontWeight: 700 }}>AI Lecture Tutor</h3>
                <div style={{ display: 'flex', gap: 8 }}>
                  <select className="select" style={{ width: 170 }} value={tutorMode} onChange={(e) => setTutorMode(e.target.value)}>
                    <option value="DIRECT">Direct</option>
                    <option value="SOCRATIC">Socratic</option>
                    <option value="STEP_BY_STEP">Step-by-step</option>
                    <option value="HINT">Hint only</option>
                  </select>
                  <button className="btn btn-primary btn-sm" onClick={startTutor} disabled={!lectureId}>
                    New Tutor Session
                  </button>
                </div>
              </div>

              <div
                style={{
                  minHeight: 240,
                  maxHeight: 400,
                  overflowY: 'auto',
                  padding: 14,
                  background: 'var(--bg)',
                  borderRadius: 10,
                  border: '1px solid var(--border)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 10,
                  marginBottom: 12,
                }}
              >
                {tutorMessages.length === 0 ? (
                  <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                    Start a tutor session for the selected lecture and ask any question about its slides.
                  </span>
                ) : (
                  tutorMessages.map((m, i) => (
                    <div
                      key={i}
                      style={{
                        alignSelf: m.sender === 'STUDENT' ? 'flex-end' : 'flex-start',
                        background: m.sender === 'STUDENT' ? 'var(--primary)' : '#fff',
                        color: m.sender === 'STUDENT' ? '#fff' : 'var(--text)',
                        border: '1px solid var(--border)',
                        borderRadius: 10,
                        padding: '10px 14px',
                        maxWidth: '80%',
                        fontSize: 13.5,
                        whiteSpace: 'pre-wrap',
                      }}
                    >
                      {m.text}
                    </div>
                  ))
                )}
              </div>

              <form onSubmit={sendTutor} style={{ display: 'flex', gap: 8 }}>
                <input
                  className="input"
                  placeholder="Ask about this lecture…"
                  value={tutorInput}
                  onChange={(e) => setTutorInput(e.target.value)}
                  disabled={!tutorSessionId || tutorBusy}
                />
                <button className="btn btn-primary" type="submit" disabled={!tutorSessionId || tutorBusy}>
                  <Send size={15} /> {tutorBusy ? 'Thinking…' : 'Send'}
                </button>
              </form>
            </div>
          )}

          {tab === 'quizzes' && (
            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
                <h3 style={{ fontSize: 16, fontWeight: 700 }}>Practice Quizzes</h3>
                <button className="btn btn-primary btn-sm" onClick={generateQuiz} disabled={!lectureId || quizBusy}>
                  <Sparkles size={14} /> {quizBusy ? 'Generating…' : 'Generate 5-Question Quiz'}
                </button>
              </div>

              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}>
                {quizzes.map((q, idx) => (
                  <button
                    key={q.quiz_id}
                    className="btn btn-outline btn-sm"
                    onClick={() => openQuiz(q.quiz_id)}
                  >
                    Quiz #{idx + 1} ({q.question_count ?? q.questions?.length ?? '?'} Qs)
                  </button>
                ))}
              </div>

              {activeQuiz?.questions && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                  {activeQuiz.questions.map((q: any, idx: number) => (
                    <div key={q.question_id} style={{ padding: 14, borderRadius: 10, border: '1px solid var(--border)' }}>
                      <div style={{ fontWeight: 600, marginBottom: 8 }}>
                        {idx + 1}. {q.prompt || q.text}
                      </div>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                        {(q.options || []).map((opt: any) => (
                          <label key={opt.option_id} style={{ display: 'flex', gap: 8, fontSize: 13.5, cursor: 'pointer' }}>
                            <input
                              type="radio"
                              name={q.question_id}
                              checked={answers[q.question_id] === opt.option_id}
                              onChange={() => setAnswers((a) => ({ ...a, [q.question_id]: opt.option_id }))}
                            />
                            <span>{opt.text}</span>
                          </label>
                        ))}
                      </div>
                    </div>
                  ))}
                  <button className="btn btn-teal" onClick={submitQuiz} disabled={quizBusy}>
                    Submit Quiz
                  </button>
                </div>
              )}

              {quizResult && (
                <div style={{ marginTop: 16, padding: 14, borderRadius: 10, background: 'var(--teal-soft)', border: '1px solid #99f6e4' }}>
                  <strong>Score:</strong> {quizResult.score ?? quizResult.correct_count} /{' '}
                  {quizResult.total ?? quizResult.question_count}
                </div>
              )}
            </div>
          )}

          {tab === 'wellbeing' && (
            <div className="grid-2">
              <div className="card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <div>
                    <h3 style={{ fontSize: 16, fontWeight: 700, color: 'var(--teal)' }}>Bloom Support Chat</h3>
                    <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                      Emergency demo helpline: <strong>123456 — DEMO NUMBER, NOT REAL</strong>
                    </div>
                  </div>
                  <button className="btn btn-teal btn-sm" onClick={startBloom}>
                    New Chat
                  </button>
                </div>

                <div
                  style={{
                    minHeight: 260,
                    maxHeight: 380,
                    overflowY: 'auto',
                    padding: 14,
                    background: 'var(--bg)',
                    borderRadius: 10,
                    border: '1px solid var(--border)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 10,
                    marginBottom: 12,
                  }}
                >
                  {bloomMessages.length === 0 ? (
                    <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                      Click "New Chat" to speak with Bloom (listener or study planner mode).
                    </span>
                  ) : (
                    bloomMessages.map((m, i) => (
                      <div
                        key={i}
                        style={{
                          alignSelf: m.sender === 'STUDENT' ? 'flex-end' : 'flex-start',
                          background:
                            m.kind === 'HELP'
                              ? 'var(--danger-soft)'
                              : m.sender === 'STUDENT'
                                ? 'var(--teal)'
                                : '#fff',
                          color: m.sender === 'STUDENT' ? '#fff' : 'var(--text)',
                          border: '1px solid var(--border)',
                          borderRadius: 10,
                          padding: '10px 14px',
                          maxWidth: '85%',
                          fontSize: 13.5,
                          whiteSpace: 'pre-wrap',
                        }}
                      >
                        {m.text}
                      </div>
                    ))
                  )}
                </div>

                <form onSubmit={sendBloom} style={{ display: 'flex', gap: 8 }}>
                  <input
                    className="input"
                    placeholder="Share how you are feeling…"
                    value={bloomInput}
                    onChange={(e) => setBloomInput(e.target.value)}
                    disabled={!bloomChatId || bloomBusy}
                  />
                  <button className="btn btn-teal" type="submit" disabled={!bloomChatId || bloomBusy}>
                    <Send size={15} />
                  </button>
                </form>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                <div className="card">
                  <h3 style={{ fontSize: 15.5, fontWeight: 700, marginBottom: 12 }}>
                    Daily Mood &amp; Stress Check-in
                  </h3>
                  <form onSubmit={submitCheckIn} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="field">
                      <label>Mood (1 = Very low, 5 = Very good): {mood}</label>
                      <input type="range" min={1} max={5} value={mood} onChange={(e) => setMood(Number(e.target.value))} />
                    </div>
                    <div className="field">
                      <label>Stress (1 = Very low, 5 = Very high): {stress}</label>
                      <input type="range" min={1} max={5} value={stress} onChange={(e) => setStress(Number(e.target.value))} />
                    </div>
                    <button className="btn btn-teal btn-sm" type="submit">
                      Save Check-in
                    </button>
                  </form>
                  {checkIns.length > 0 && (
                    <div style={{ marginTop: 14, fontSize: 12.5, color: 'var(--text-muted)' }}>
                      Latest check-in: Mood {checkIns[0].mood}/5 · Stress {checkIns[0].stress}/5 (
                      {new Date(checkIns[0].submitted_at).toLocaleString()})
                    </div>
                  )}
                </div>

                {activities.length > 0 && (
                  <div className="card">
                    <h4 style={{ fontSize: 14.5, fontWeight: 700, marginBottom: 8 }}>
                      Calming Activities
                    </h4>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      {activities.map((a) => (
                        <div key={a.activity_id} style={{ padding: 10, borderRadius: 8, background: 'var(--surface-soft)' }}>
                          <div style={{ fontSize: 13.5, fontWeight: 600 }}>
                            {a.title} ({a.duration_minutes} min)
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {tab === 'consent' && (
            <div className="card">
              <h3 style={{ fontSize: 16, fontWeight: 700, marginBottom: 6 }}>
                Well-being Privacy &amp; Consent Switches
              </h3>
              <p style={{ fontSize: 13.5, color: 'var(--text-muted)', marginBottom: 18 }}>
                All 5 switches start OFF by default. You can change them at any time. Crisis safety
                checks still protect you regardless of these settings.
              </p>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {CONSENT_ITEMS.map((item) => (
                  <div
                    key={item.key}
                    style={{
                      position: 'relative',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 16,
                      padding: 16,
                      borderRadius: 10,
                      border: '1px solid var(--border)',
                    }}
                  >
                    {item.grad2 && <ComingSoonBadge label="GRAD II · Stored" />}
                    <div>
                      <div style={{ fontSize: 14, fontWeight: 600 }}>{item.title}</div>
                      <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>{item.desc}</div>
                    </div>
                    <label className="switch">
                      <input
                        type="checkbox"
                        checked={Boolean(consent[item.key])}
                        onChange={(e) => toggleConsent(item.key, e.target.checked)}
                      />
                      <span className="slider" />
                    </label>
                  </div>
                ))}
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
