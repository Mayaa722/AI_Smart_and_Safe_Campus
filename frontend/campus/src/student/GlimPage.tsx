import {
  ArrowLeft,
  ArrowUp,
  CalendarDays,
  CalendarHeart,
  GraduationCap,
  HeartPulse,
  Maximize2,
  Menu,
  MessageCircle,
  Minimize2,
  Settings,
  PanelLeftClose,
  SquarePen,
  Sprout,
  Trash2,
  Waves,
  Wind,
  X,
} from 'lucide-react';
import { FormEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { apiFetch, getSavedUser } from '../api';
import type { ConsentState } from '../types';
import { useColour } from './colour';
import { GlimSettings } from './GlimSettings';
import { GlimMoodLog } from './GlimMoodLog';
import { GlimCharacter, GlimGreeting, GlimMood, type GlimPose } from './GlimCharacter';
import { GlimSchedule, type ScheduleItem } from './GlimSchedule';
import { GlimActivity, GlimToday, type ActivityKey } from './GlimToday';
import { ErrorNote, Notes } from './parts';
import butterfly from './nexora-butterfly.svg';
import wordmark from './nexora-wellbeing.svg';
import './glim.css';

const API = '/wellbeing/student';
const GREETED = 'glim_greeted'; // sessionStorage: the user Dafi already said hi to
const LISTED = 15; // how many recent chats are listed

/** On a narrow screen the Today panel lies over the chat. */
const panelCovers = () => window.innerWidth < 1200;

/** Ways to begin. "Time management" opens the schedule; the others send their title as a message. */
const STARTERS = [
  { title: 'I need to talk', desc: 'At your own pace, without judgment.', icon: MessageCircle },
  { title: 'Feeling overwhelmed', desc: 'Slow down with one grounding step.', icon: Waves },
  { title: 'Finding motivation', desc: 'Pick one tiny first step.', icon: Sprout },
  { title: 'Time management', desc: 'Sort lectures, quizzes and deadlines.', icon: CalendarDays },
];

/** The width of the page above which the chat list stays beside the chat. Matches glim.css. */
const SIDE_BY_SIDE = 900;

const GROUPS = ['Today', 'Yesterday', 'Earlier'] as const;
const groupOf = (when: string) => (when === 'Today' || when === 'Yesterday' ? when : 'Earlier');

/** HELP is a fixed safety reply. NO_REPLY means nothing was saved. */
interface GlimMessage {
  sender: 'STUDENT' | 'BLOOM';
  kind: 'MESSAGE' | 'HELP' | 'ACTIVITY' | 'NO_REPLY';
  text: string;
}

interface RecentChat {
  id: string;
  title: string;
  when: string;
}

interface HelpOption {
  number: string;
  note: string | null;
}

const currentUser = () => getSavedUser()?.user_id ?? 'student';

/** The server's own notices still use old names. */
const renamed = (text: string) => text.replace(/\b(Bloom|Dafi)\b/g, 'Dafi');

/** The student's local time with its offset, as the schedule tools expect: 2026-12-20T17:05:00+02:00 */
function localNow(): string {
  const d = new Date();
  const offset = -d.getTimezoneOffset();
  const two = (n: number) => String(Math.floor(Math.abs(n))).padStart(2, '0');
  const local = new Date(d.getTime() + offset * 60000).toISOString().slice(0, 19);
  return `${local}${offset < 0 ? '-' : '+'}${two(offset / 60)}:${two(offset % 60)}`;
}

function dayName(iso: string): string {
  const d = new Date(iso);
  const midnight = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((midnight(new Date()) - midnight(d)) / 86400000);
  if (days <= 0) return 'Today';
  if (days === 1) return 'Yesterday';
  if (days < 7) return d.toLocaleDateString('en', { weekday: 'long' });
  return d.toLocaleDateString('en', { day: 'numeric', month: 'short' });
}

interface Props {
  /** True while the student is on this page. The page stays in memory on other tabs, so a chat is not lost. */
  active: boolean;
  /** The browser's own full screen. The portal hides its bars on this page either way. */
  full: boolean;
  setFull: (on: boolean) => void;
  onCheckInsChanged: () => void;
  onOpenConsent: () => void;
  /** Back to the rest of the portal. */
  onLeave: () => void;
  /** True when the chat is a window over another page of the portal. */
  panel?: boolean;
  /** Tells the portal how Dafi looks now. */
  onPose: (pose: GlimPose) => void;
}

export function GlimPage({ active, full, setFull, onCheckInsChanged, onOpenConsent, onLeave, panel, onPose }: Props) {
  const [consent, setConsent] = useState<ConsentState | null>(null); // null = not known
  const [help, setHelp] = useState<HelpOption | null>(null);
  const [recent, setRecent] = useState<RecentChat[]>([]);
  const [chatId, setChatId] = useState('');
  const [messages, setMessages] = useState<GlimMessage[]>([]);
  const [opening, setOpening] = useState(false); // a saved chat is on its way
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [schedule, setSchedule] = useState<ScheduleItem[]>([]);
  const [planStarters, setPlanStarters] = useState<{ label: string; message: string }[]>([]);
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [activity, setActivity] = useState<ActivityKey | ''>('');
  const [greeting, setGreeting] = useState(false);
  const [todayOpen, setTodayOpen] = useState(false);
  const [moodLogOpen, setMoodLogOpen] = useState(false); // takes the place of the Today panel
  const [settingsOpen, setSettingsOpen] = useState(false);
  const colour = useColour();
  const [chatsOpen, setChatsOpen] = useState(false); // the list lies over the page

  const [mood, setMood] = useState(0); // 1 to 5, 0 = not chosen. The sky follows it.

  const [sideHidden, setSideHidden] = useState(false);
  const [query, setQuery] = useState(''); // searches the titles of the listed chats
  const root = useRef<HTMLDivElement>(null);

  const turn = useRef(0); // goes up when another chat is opened, so a late answer is not shown in it
  const titles = useRef<Record<string, string>>({});
  const box = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const chatsButton = useRef<HTMLButtonElement>(null);
  const chatsClose = useRef<HTMLButtonElement>(null);

  // No animation and no playful tone after a safety reply
  const last = messages[messages.length - 1];
  const safety = last?.kind === 'HELP';
  const pose: GlimPose = safety ? 'listen' : mood >= 4 ? 'happy' : mood === 1 ? 'sad' : 'listen';
  const covers = () => panel || panelCovers();
  const found = recent.filter((c) => c.title.toLowerCase().includes(query.trim().toLowerCase()));
  // The message box grows with what is typed
  useLayoutEffect(() => {
    const area = field.current;
    if (!area) return;
    area.style.height = 'auto';
    area.style.height = `${Math.min(area.scrollHeight, 160) || 28}px`;
  }, [input, active]);
  useEffect(() => onPose(pose), [pose, onPose]);
  // The browser tab shows the butterfly while this is the page the student is on
  useEffect(() => {
    if (!active || panel) return;
    const icon = document.createElement('link');
    icon.rel = 'icon';
    icon.type = 'image/svg+xml';
    icon.href = butterfly;
    const before = document.title;
    document.head.append(icon);
    document.title = 'Nexora Well-being';
    return () => {
      icon.remove();
      document.title = before;
    };
  }, [active, panel]);
  // Before the first message the question and the message box stand together in the middle
  const empty = !opening && messages.length === 0 && !activity;

  useEffect(() => {
    if (chatsOpen) chatsClose.current?.focus();
  }, [chatsOpen]);

  const closeChats = () => {
    setChatsOpen(false);
    chatsButton.current?.focus();
  };

  // ---------- loading ----------

  const loadRecent = useCallback(async () => {
    try {
      const chats = await apiFetch<{ conversation_id: string; started_at: string; messages: number }[]>(`${API}/chats`);
      const shown = chats.filter((c) => c.messages > 0).slice(0, LISTED);
      // The server has no titles: a chat is named after the student's first message
      await Promise.all(
        shown
          .filter((c) => !titles.current[c.conversation_id])
          .map(async (c) => {
            try {
              const chat = await apiFetch<{ messages: GlimMessage[] }>(`${API}/chats/${c.conversation_id}`);
              const first = chat.messages.find((m) => m.sender === 'STUDENT');
              if (first) titles.current[c.conversation_id] = first.text.replace(/\s+/g, ' ').slice(0, 60);
            } catch {
              // listed as "Conversation"
            }
          }),
      );
      setRecent(
        shown.map((c) => ({
          id: c.conversation_id,
          title: titles.current[c.conversation_id] || 'Conversation',
          when: dayName(c.started_at),
        })),
      );
    } catch {
      setRecent([]);
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    let stopped = false;
    apiFetch<{ help_options: HelpOption[] }>(`${API}/help`)
      .then((h) => !stopped && setHelp(h.help_options[0] ?? null))
      .catch(() => {}); // the line under the chat then says "your local emergency number"
    apiFetch<ConsentState>(`${API}/consent`)
      .then((c) => {
        if (stopped) return;
        setConsent(c);
        if (c.chat) loadRecent();
        else setRecent([]);
      })
      .catch(() => !stopped && setConsent(null)); // never show a wrong On or Off
    return () => {
      stopped = true;
    };
  }, [active, loadRecent]);

  // ---------- greeting: once per session, and any click stops it ----------

  const endGreeting = useCallback(() => {
    sessionStorage.setItem(GREETED, currentUser());
    setGreeting(false);
  }, []);

  useLayoutEffect(() => {
    if (!active || sessionStorage.getItem(GREETED) === currentUser()) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    setGreeting(true);
    const timer = setTimeout(endGreeting, 3200);
    document.addEventListener('pointerdown', endGreeting);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('pointerdown', endGreeting);
    };
  }, [active, endGreeting]);

  useEffect(() => {
    box.current?.scrollTo({ top: messages.length || busy ? box.current.scrollHeight : 0 });
  }, [messages, busy]);

  // ---------- chats ----------

  /** Leaves the chat that is open now and shows another one, or an empty one. */
  const show = (id: string, list: GlimMessage[]) => {
    turn.current += 1;
    setChatId(id);
    setMessages(list);
    setSchedule([]);
    setPlanStarters([]);
    setOpening(false);
    setBusy(false);
    setError('');
    setActivity('');
    setChatsOpen(false);
  };

  const endChat = (id: string) => apiFetch(`${API}/chats/${id}/end`, { method: 'POST' }).catch(() => {});

  const newChat = async () => {
    const old = chatId;
    show('', []);
    setInput('');
    field.current?.focus();
    if (old) await endChat(old);
    if (consent?.chat) loadRecent();
  };

  const openChat = async (id: string) => {
    if (id === chatId) return setChatsOpen(false);
    const old = chatId;
    show(id, []);
    setOpening(true);
    const mine = turn.current;
    if (old) endChat(old);
    try {
      const chat = await apiFetch<{ messages: GlimMessage[] }>(`${API}/chats/${id}`);
      if (turn.current !== mine) return;
      setMessages(chat.messages);
      setOpening(false);
    } catch (err: any) {
      if (turn.current !== mine) return;
      show('', []);
      setError(renamed(err.message));
    }
  };

  /** The id of the open chat. The first message, or a schedule, starts one. '' when the student moved on. */
  const readyChat = async (mine: number): Promise<string> => {
    if (chatId) return chatId;
    const { conversation_id: id } = await apiFetch<{ conversation_id: string }>(`${API}/chats`, { method: 'POST' });
    if (turn.current !== mine) {
      endChat(id);
      return '';
    }
    setChatId(id);
    return id;
  };

  /** The text to show for an error. An unsaved chat is forgotten after 30 quiet minutes. */
  const explain = (err: any): string => {
    if (err.message !== 'Unknown chat') return renamed(err.message);
    setChatId('');
    setSchedule([]);
    setPlanStarters([]);
    return 'This chat was closed because it was quiet for a while. Please try again to start a new one.';
  };

  const send = async (raw: string) => {
    const text = raw.trim();
    if (!text || busy || opening) return;
    const mine = turn.current;
    const before = messages.filter((m) => m.kind !== 'NO_REPLY');
    const asked: GlimMessage[] = [...before, { sender: 'STUDENT', kind: 'MESSAGE', text }];
    setInput('');
    setError('');
    setActivity('');
    setMessages(asked);
    setBusy(true);
    try {
      const id = await readyChat(mine);
      if (!id) return;
      const res = await apiFetch<{ kind: string; reply: string }>(`${API}/chats/${id}/messages`, {
        method: 'POST',
        body: JSON.stringify({ text, client_now: localNow() }),
      });
      if (turn.current !== mine) return;
      if (res.kind === 'NO_REPLY') {
        // Nothing was saved, so the text goes back and can be sent again
        setMessages([...before, { sender: 'BLOOM', kind: 'NO_REPLY', text: res.reply }]);
        setInput(text);
      } else {
        setMessages([...asked, { sender: 'BLOOM', kind: res.kind === 'HELP' ? 'HELP' : 'MESSAGE', text: res.reply }]);
        if (consent?.chat) loadRecent();
      }
    } catch (err: any) {
      if (turn.current !== mine) return;
      setMessages(before);
      setInput(text);
      setError(explain(err));
    } finally {
      if (turn.current === mine) {
        setBusy(false);
        field.current?.focus();
      }
    }
  };

  // ---------- schedule and data ----------

  const readSchedule = async (text: string) => {
    try {
      const id = await readyChat(turn.current);
      if (!id) return null;
      const res = await apiFetch<{
        items: ScheduleItem[];
        dropped: number;
        starters: { label: string; message: string }[];
        help: { reply: string } | null;
      }>(`${API}/chats/${id}/schedule`, { method: 'PUT', body: JSON.stringify({ text, client_now: localNow() }) });
      if (res.help) {
        const reply = res.help.reply;
        setActivity('');
        setMessages((m) => [...m, { sender: 'BLOOM', kind: 'HELP', text: reply }]);
        return null;
      }
      setSchedule(res.items);
      setPlanStarters(res.starters);
      return res;
    } catch (err: any) {
      throw new Error(explain(err));
    }
  };

  const removeSchedule = async () => {
    if (chatId) {
      try {
        await apiFetch(`${API}/chats/${chatId}/schedule`, { method: 'DELETE' });
      } catch (err: any) {
        if (err.message !== 'Unknown chat') throw err; // a forgotten chat has no schedule either
      }
    }
    setSchedule([]);
    setPlanStarters([]);
  };

  const deleteData = async () => {
    setMoodLogOpen(false);
    await apiFetch(`${API}/chats`, { method: 'DELETE' });
    show('', []);
    setInput('');
    setRecent([]);
    titles.current = {};
    await apiFetch(`${API}/check-ins`, { method: 'DELETE' });
    onCheckInsChanged();
  };

  // ---------- page ----------

  return (
    <GlimMood.Provider value={pose}>
    <div
      ref={root}
      className={['glim', safety && 'glim-still', sideHidden && 'glim-noside'].filter(Boolean).join(' ')}
      data-sky={safety ? undefined : mood || undefined}
      data-colour={colour.id}
    >
      {chatsOpen && <div className="glim-shade" onClick={closeChats} />}
      {/* Always beside the chat when there is room; otherwise it slides over it */}
      <aside
        id="glim-chats"
        className={chatsOpen ? 'glim-chats open' : 'glim-chats'}
        aria-label="Dafi chats"
        onKeyDown={(e) => {
          if (e.key === 'Escape' && chatsOpen) closeChats();
        }}
      >
        <div className="glim-card-head">
          <button type="button" className="glim-button glim-quiet" onClick={onLeave}>
            {panel ? <X size={18} aria-hidden="true" /> : <ArrowLeft size={18} aria-hidden="true" />}
            {panel ? 'Close' : 'Back to campus'}
          </button>
          <button
            ref={chatsClose}
            type="button"
            className="glim-button glim-quiet glim-icon-button"
            aria-label="Hide the chat list"
            title="Hide the chat list"
            onClick={() => {
              if (chatsOpen) return closeChats();
              setSideHidden(true);
              chatsButton.current?.focus();
            }}
          >
            <PanelLeftClose size={20} aria-hidden="true" />
          </button>
        </div>
        <button type="button" className="glim-button primary" onClick={newChat}>
          <SquarePen size={18} aria-hidden="true" />
          New chat
        </button>
        <input
          type="search"
          className="glim-search"
          aria-label="Search your chats"
          placeholder="Search your chats"
          dir="auto"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="glim-recent">
          {consent && !consent.chat && (
            <p className="glim-small">
              Your chats are not saved.{' '}
              <button type="button" className="glim-link" onClick={onOpenConsent}>
                Turn saving on
              </button>{' '}
              to see them here.
            </p>
          )}
          {consent?.chat && recent.length === 0 && <p className="glim-small">Your saved chats will show here.</p>}
          {query && recent.length > 0 && found.length === 0 && <p className="glim-small">No chat matches that.</p>}
          {GROUPS.map((group) => {
            const list = found.filter((c) => groupOf(c.when) === group);
            if (!list.length) return null;
            return (
              <section key={group} className="glim-group" aria-label={group}>
                <h2>{group}</h2>
                {list.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className="glim-recent-item"
                    aria-current={c.id === chatId || undefined}
                    title={c.title}
                    onClick={() => openChat(c.id)}
                  >
                    <span dir="auto">{c.title}</span>
                  </button>
                ))}
              </section>
            );
          })}
        </div>
        <div className="glim-menu">
          <button
            type="button"
            className="glim-plain"
            disabled={busy || opening}
            onClick={() => {
              setChatsOpen(false);
              send('Academic stress');
            }}
          >
            <GraduationCap size={18} aria-hidden="true" />
            Talk about academic stress
          </button>
          <button
            type="button"
            className="glim-plain"
            onClick={() => {
              setChatsOpen(false);
              setTodayOpen(false);
              setMoodLogOpen(true);
            }}
          >
            <CalendarHeart size={18} aria-hidden="true" />
            My mood over time
          </button>
          <button
            type="button"
            className="glim-plain"
            onClick={() => {
              setChatsOpen(false);
              setSettingsOpen(true);
            }}
          >
            <Settings size={18} aria-hidden="true" />
            Settings
          </button>
          {!panel && (
            <button
              type="button"
              className="glim-plain"
              onClick={() => {
                setChatsOpen(false);
                setFull(!full);
              }}
            >
              {full ? <Minimize2 size={18} aria-hidden="true" /> : <Maximize2 size={18} aria-hidden="true" />}
              {full ? 'Exit full screen' : 'Full screen'}
            </button>
          )}
          <button type="button" className="glim-plain danger" onClick={() => setDeleteOpen(true)}>
            <Trash2 size={18} aria-hidden="true" />
            Delete my data
          </button>
        </div>
      </aside>

      <div className="glim-column">
        <header className="glim-head">
          <button
            ref={chatsButton}
            type="button"
            className="glim-button glim-quiet glim-icon-button glim-menu-button"
            aria-label="Show the chat list"
            title="Show the chat list"
            aria-controls="glim-chats"
            onClick={() => {
              if (!panel && (root.current?.clientWidth ?? 0) > SIDE_BY_SIDE) return setSideHidden(false);
              setChatsOpen(true);
              setTodayOpen(false);
            }}
          >
            <Menu size={20} aria-hidden="true" />
          </button>
          <span className="glim-brand">
            <img className="glim-wordmark" src={wordmark} alt="Nexora" />
            <img className="glim-butterfly" src={butterfly} alt="Nexora" />
            <span>Well-being</span>
          </span>
          <h1 dir="auto">{recent.find((c) => c.id === chatId)?.title ?? (messages.length ? 'Your chat' : 'Dafi')}</h1>
          {panel && (
            <button type="button" className="glim-button glim-quiet glim-icon-button" aria-label="Close" onClick={onLeave}>
              <X size={20} aria-hidden="true" />
            </button>
          )}
        </header>

        <div className="glim-body">
          <section className={empty ? 'glim-main empty' : 'glim-main'} aria-label="Chat with Dafi">
          <div className="glim-stage">
            <div className="glim-scroll" ref={box}>
              {opening ? (
                <p className="glim-small" role="status">
                  Opening your chat…
                </p>
              ) : messages.length === 0 ? (
                <div className="glim-welcome">
                  <div className="glim-float">
                    <GlimCharacter size={240} named />
                  </div>
                  <h2>{pose === 'sad' ? 'I’m sorry today feels sad.' : 'How are you feeling today?'}</h2>
                  <p>You can leave everything else outside. I&apos;m Dafi, and I&apos;m here to listen.</p>
                </div>
              ) : (
                <div className="glim-messages" role="log" aria-live="polite">
                  {messages.map((m, i) => (
                    <Bubble key={i} message={m} help={help} />
                  ))}
                  {busy && (
                    <div className="glim-line">
                      <GlimCharacter size={60} face />
                      <div className="glim-bubble glim-waiting" role="status">
                        <span className="glim-hidden">Dafi is reading and answering…</span>
                        <i />
                        <i />
                        <i />
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
            {activity && (
              <GlimActivity
                key={activity}
                activity={activity}
                help={safety ? last.text : ''}
                onDone={() => setActivity('')}
              />
            )}
          </div>

          <form
            className="glim-composer"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              send(input);
            }}
          >
            <ErrorNote text={error} />
            <div className="glim-field">
              <textarea
                ref={field}
                rows={1}
                dir="auto"
                maxLength={4000}
                aria-label="Message to Dafi"
                placeholder="Share what's on your mind…"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    send(input);
                  }
                }}
              />
              <div className="glim-tools">
                <button
                  type="button"
                  className={todayOpen ? 'glim-tool on' : 'glim-tool'}
                  aria-label="Check in"
                  aria-expanded={todayOpen}
                  aria-controls="glim-today"
                  onClick={() => {
                    setMoodLogOpen(false);
                    setTodayOpen(!todayOpen);
                  }}
                >
                  <HeartPulse size={18} aria-hidden="true" />
                  <span>Check in</span>
                </button>
                <button type="button" className="glim-tool" aria-label="My schedule" onClick={() => setScheduleOpen(true)}>
                  <CalendarDays size={18} aria-hidden="true" />
                  <span>My schedule</span>
                </button>
                <button type="button" className="glim-tool" aria-label="Breathe" onClick={() => setActivity('breathing')}>
                  <Wind size={18} aria-hidden="true" />
                  <span>Breathe</span>
                </button>
                <button type="submit" className="glim-send" aria-label="Send message" disabled={!input.trim() || busy || opening}>
                  <ArrowUp size={20} />
                </button>
              </div>
            </div>
            {empty && (
              <div className="glim-starters">
                {planStarters.map((s) => (
                  <button key={s.label} type="button" className="glim-starter" onClick={() => send(s.message)}>
                    <CalendarDays size={20} aria-hidden="true" />
                    <strong>{s.label}</strong>
                    <span>From your schedule</span>
                  </button>
                ))}
                {STARTERS.map(({ title, desc, icon: Icon }) => (
                  <button key={title} type="button" className="glim-starter" onClick={() => (title === 'Time management' ? setScheduleOpen(true) : send(title))}>
                    <Icon size={20} aria-hidden="true" />
                    <strong>{title}</strong>
                    <span>{desc}</span>
                  </button>
                ))}
              </div>
            )}
            <div className="glim-foot">
              <span>
                Dafi is AI support, not a therapist. In danger? Call{' '}
                <strong className="glim-number">
                  {help ? `${help.number}${help.note ? ` (${help.note})` : ''}` : 'your local emergency number'}
                </strong>
              </span>
              <span>
                Safety alerts to the therapist: <strong>{consent ? (consent.therapist ? 'On' : 'Off') : 'not known'}</strong>.
                Change in{' '}
                <button type="button" className="glim-link" onClick={onOpenConsent}>
                  Privacy &amp; Consent
                </button>
              </span>
            </div>
          </form>
          {greeting && <GlimGreeting onSkip={endGreeting} />}
          </section>

          {moodLogOpen && active && (
            <GlimMoodLog
              allowed={consent ? consent.trends : null}
              onAllow={onOpenConsent}
              onCheckIn={() => {
                setMoodLogOpen(false);
                setTodayOpen(true);
              }}
              onClose={() => setMoodLogOpen(false)}
            />
          )}
          <GlimToday
            active={active}
            open={todayOpen}
            setOpen={setTodayOpen}
            mood={mood}
            setMood={setMood}
            onActivity={(key) => {
              setActivity(key);
              if (covers()) setTodayOpen(false);
            }}
            onSaved={onCheckInsChanged}
            onTalk={() => {
              setTodayOpen(false);
              setActivity('');
              setTimeout(() => field.current?.focus());
            }}
          />
        </div>
      </div>

      {scheduleOpen && (
        <GlimSchedule
          items={schedule}
          onRead={readSchedule}
          onRemove={removeSchedule}
          onClose={() => setScheduleOpen(false)}
        />
      )}
      {settingsOpen && <GlimSettings onClose={() => setSettingsOpen(false)} />}
      {deleteOpen && <DeleteData onDelete={deleteData} onClose={() => setDeleteOpen(false)} />}
    </div>
    </GlimMood.Provider>
  );
}

function Bubble({ message: { sender, kind, text }, help }: { message: GlimMessage; help: HelpOption | null }) {
  const [copied, setCopied] = useState('');
  if (sender === 'STUDENT') {
    return (
      <div className="glim-bubble mine" dir="auto">
        {text}
      </div>
    );
  }
  if (kind === 'HELP') {
    // The words are the server's. Below them, the number is large and easy to find.
    return (
      <div className="glim-safety">
        <div className="glim-bubble help" role="alert">
          {text}
        </div>
        {help && (
          <div className="glim-call">
            Call now
            <strong>{help.number}</strong>
            {help.note && <span>{help.note}</span>}
          </div>
        )}
      </div>
    );
  }
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied('Copied');
    } catch {
      setCopied('Could not copy');
    }
    setTimeout(() => setCopied(''), 2000);
  };
  return (
    <div className="glim-line">
      <GlimCharacter size={60} face />
      <div className="glim-bubble reply">
        <strong className="glim-name">Dafi</strong>
        {kind === 'MESSAGE' ? <Notes text={text} /> : <div className="glim-fixed">{text}</div>}
        {kind !== 'NO_REPLY' && (
          <button type="button" className="glim-copy" onClick={copy}>
            {copied || 'Copy'}
          </button>
        )}
      </div>
    </div>
  );
}

function DeleteData({ onDelete, onClose }: { onDelete: () => Promise<void>; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const box = dialog.current;
    box?.showModal();
    return () => box?.close();
  }, []);

  const confirm = async () => {
    setBusy(true);
    setError('');
    try {
      await onDelete();
      onClose();
    } catch (err: any) {
      setError(`Not everything was deleted. Please try again. (${err.message})`);
      setBusy(false);
    }
  };

  return (
    <dialog
      ref={dialog}
      className="glim-dialog"
      aria-labelledby="glim-delete-title"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onClose();
      }}
    >
      <h2 id="glim-delete-title">Delete my data?</h2>
      <p>This will permanently remove your saved chats and check-ins. The chat that is open now is removed too.</p>
      <ErrorNote text={error} />
      <div className="glim-dialog-actions">
        <button type="button" className="glim-button" disabled={busy} onClick={onClose}>
          Keep my data
        </button>
        <button type="button" className="glim-button danger" disabled={busy} onClick={confirm}>
          {busy ? 'Deleting…' : 'Yes, delete everything'}
        </button>
      </div>
    </dialog>
  );
}
