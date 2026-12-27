import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  Bot,
  GraduationCap,
  HeartHandshake,
  HelpCircle,
  LayoutDashboard,
  LogOut,
  Send,
  Shield,
  Sliders,
  Upload,
} from 'lucide-react';
import { apiFetch, connectCampusSocket, logoutCampus } from '../api';
import { ComingSoonBadge } from '../components/ComingSoonBadge';
import { SafetyBar } from '../components/SafetyBar';
import { Deadlines, StudentCourses } from '../courses/StudentCourses';
import { Lectures } from '../student/Lectures';
import { Notes } from '../student/parts';
import { LearningProgress, WellbeingProgress } from '../student/Progress';
import { Quizzes } from '../student/Quizzes';
import { SavedChats } from '../student/SavedChats';
import { useStudy } from '../student/study';
import { Tutor } from '../student/Tutor';
import type { CampusAlert, CheckIn, ConsentState, User } from '../types';

interface Props {
  user: User;
  onSignedOut: () => void;
}

type Tab = 'dashboard' | 'my-courses' | 'courses' | 'tutor' | 'quizzes' | 'wellbeing' | 'consent';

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
    desc: 'On: your dashboard shows a chart of your own check-ins. Only you can see it. Automatic trend analysis comes in GRAD II.',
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
  const [alerts, setAlerts] = useState<CampusAlert[] | null>(null); // null = not known
  const [wsConnected, setWsConnected] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [statusMsg, setStatusMsg] = useState('');

  // A message belongs to the page it appeared on
  useEffect(() => {
    setErrorMsg('');
    setStatusMsg('');
  }, [tab]);

  // What the student studies: shared by Lectures, Tutor and Quizzes
  const study = useStudy();
  const [lectureId, setLectureId] = useState('');
  const [quizTopic, setQuizTopic] = useState('');
  const [addingFile, setAddingFile] = useState(false);
  const [openCourse, setOpenCourse] = useState(''); // '' = the list of courses
  const selectLecture = (id: string) => {
    setLectureId(id);
    setQuizTopic('');
  };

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
  const bloomBox = useRef<HTMLDivElement>(null);
  const [activities, setActivities] = useState<any[]>([]);

  const loadAlerts = useCallback(async () => {
    try {
      setAlerts(await apiFetch<CampusAlert[]>('/campus/alerts'));
    } catch {
      setAlerts(null); // unknown, so the bar must not say "All Clear"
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
    loadWellbeing();
    const disconnect = connectCampusSocket((msg) => {
      // READY comes after every (re)connection: catch up on what was missed
      if (msg.type === 'READY' || msg.type === 'ALERT' || msg.type === 'ALL_CLEAR') {
        loadAlerts();
      } else if (msg.type === 'SESSION_EXPIRED') {
        onSignedOut();
      }
    }, setWsConnected);
    return disconnect;
  }, [loadAlerts, loadWellbeing, onSignedOut]);

  useEffect(() => {
    bloomBox.current?.scrollTo({ top: bloomBox.current.scrollHeight });
  }, [bloomMessages, bloomBusy]);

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

  const openBloom = async (chatId: string) => {
    const chat = await apiFetch<any>(`/wellbeing/student/chats/${chatId}`);
    setBloomChatId(chatId);
    setBloomMessages(
      chat.messages.map((m: any) => ({
        ...m,
        // Bloom's own answers are formatted text, like right after sending
        kind: m.sender === 'BLOOM' && m.kind === 'MESSAGE' ? 'REPLY' : m.kind,
      })),
    );
  };

  const bloomDeleted = (chatId?: string) => {
    if (chatId && chatId !== bloomChatId) return;
    setBloomChatId('');
    setBloomMessages([]);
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
      if (res.kind === 'NO_REPLY') setBloomInput(text); // nothing was saved, so it can be sent again
    } catch (err: any) {
      setErrorMsg(err.message);
      setBloomMessages((m) => m.slice(0, -1));
      setBloomInput(text);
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
            { id: 'my-courses', label: 'My Courses', icon: <GraduationCap size={17} /> },
            { id: 'courses', label: 'Lectures & Notes', icon: <BookOpen size={17} /> },
            { id: 'tutor', label: 'AI Tutor', icon: <Bot size={17} /> },
            { id: 'quizzes', label: 'Practice Quizzes', icon: <HelpCircle size={17} /> },
            { id: 'wellbeing', label: 'Bloom Well-being', icon: <HeartHandshake size={17} /> },
            { id: 'consent', label: 'Privacy & Consent', icon: <Sliders size={17} /> },
          ].map((item) => (
            <button
              key={item.id}
              className={`nav-item ${tab === item.id ? 'active' : ''}`}
              onClick={() => {
                if (item.id === 'my-courses') setOpenCourse('');
                setTab(item.id as Tab);
              }}
            >
              {item.icon} {item.label}
            </button>
          ))}
        </nav>

        <div className="card-static" style={{ padding: 14, marginTop: 4 }}>
          <ComingSoonBadge />
          <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-muted)', marginTop: 20 }}>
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
        </header>

        <main className="content-wrap">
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
                    Study your professors&apos; lectures or your own files: read the notes, ask the AI
                    Tutor, or test yourself with practice quizzes.
                  </p>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <button className="btn btn-primary btn-sm" onClick={() => setTab('courses')}>
                      Lectures &amp; notes
                    </button>
                    <button
                      className="btn btn-outline btn-sm"
                      onClick={() => {
                        setAddingFile(true);
                        setTab('courses');
                      }}
                    >
                      <Upload size={14} /> Add my own file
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

              <Deadlines
                onOpen={(courseId) => {
                  setOpenCourse(courseId);
                  setTab('my-courses');
                }}
              />
              <LearningProgress
                onPractise={(id, topic) => {
                  setLectureId(id);
                  setQuizTopic(topic);
                  setTab('quizzes');
                }}
              />
              <WellbeingProgress
                checkIns={checkIns}
                allowed={consent.trends}
                onAllow={() => toggleConsent('trends', true)}
                onCheckIn={() => setTab('wellbeing')}
              />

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
                    Private Journal
                  </h4>
                  <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                    Encrypted journal entries arrive in GRAD II.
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

          {tab === 'my-courses' && (
            <StudentCourses
              study={study}
              courseId={openCourse}
              onSelect={setOpenCourse}
              onOpenLecture={(id) => {
                selectLecture(id);
                setTab('courses');
              }}
            />
          )}
          {tab === 'courses' && (
            <Lectures
              study={study}
              lectureId={lectureId}
              onSelect={selectLecture}
              adding={addingFile}
              setAdding={setAddingFile}
              onTutor={() => setTab('tutor')}
              onQuiz={() => setTab('quizzes')}
            />
          )}
          {/* Hidden, not removed: an answer or a quiz on its way is not lost when the student opens another page. */}
          <div className="stack" hidden={tab !== 'tutor'}>
            <Tutor study={study} lectureId={lectureId} onSelect={selectLecture} />
          </div>
          <div className="stack" hidden={tab !== 'quizzes'}>
            <Quizzes study={study} lectureId={lectureId} topic={quizTopic} onSelect={selectLecture} />
          </div>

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
                  ref={bloomBox}
                  aria-live="polite"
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
                          whiteSpace: m.kind === 'REPLY' ? undefined : 'pre-wrap',
                        }}
                      >
                        {m.kind === 'REPLY' ? <Notes text={m.text} /> : m.text}
                      </div>
                    ))
                  )}
                  {bloomBusy && (
                    <div className="job" role="status" style={{ width: 'min(320px, 100%)' }}>
                      <div className="job-track">
                        <div className="job-now" style={{ width: '100%' }} />
                      </div>
                      <div className="job-text">Bloom is reading and answering…</div>
                    </div>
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

                <SavedChats
                  saving={consent.chat}
                  openId={bloomChatId}
                  changed={bloomMessages.length}
                  busy={bloomBusy}
                  onOpen={openBloom}
                  onDeleted={bloomDeleted}
                />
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
