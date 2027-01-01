/** Talk to Joud (update spec A2): the first visit, the check-in on the page, the chat, saved chats and My schedule.
 * The chat calls are Manar's (Well_being_UI, GlimPage.tsx): the server runs the risk check on every message first. */
import { type FormEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { apiFetch } from '../../api';
import { Joud } from '../Joud';
import { usePrefs } from '../prefs';
import { go, href } from '../router';
import { useEmergency } from '../Shell';
import { joudName } from '../texts';
import { type StudentItem, useLoad } from '../data';
import { docxText } from './readFile';
import { type ChatMessage, type CheckIn, type Consent, Face, MOODS, STRESS, WB, cairoToday, joudOf, localNow } from './wbData';

const STARTERS = ['I need to talk', 'Feeling overwhelmed', 'Finding motivation', 'Time management'];

export function useJoudName() {
  const { lang } = usePrefs();
  return joudName(lang);
}
/** A text with the name put in: the name lives in one place (texts.ts). */
export function useNamed() {
  const { t } = usePrefs();
  const name = useJoudName();
  return (text: string) => t(text).split('{name}').join(name);
}

/** The line under every Well-being page: AI support, the help number, and the therapist switch. */
export function HelpLine({ consent }: { consent: Consent | null }) {
  const { t } = usePrefs();
  const named = useNamed();
  return (
    <p className="hp">
      <span>
        {named('{name} is AI support, not a therapist.')} {t('In danger? Call')} <strong className="n">123456 (DEMO NUMBER, NOT REAL)</strong>
      </span>
      {consent && (
        <span>
          {t('Safety alerts to the therapist:')} <strong>{consent.therapist ? t('On') : t('Off')}</strong>.{' '}
          <a href={href('wellbeing', 'privacy')}>{t('Change')}</a>
        </span>
      )}
    </p>
  );
}

// ---------- the first visit ----------

export function Hello({ onStart }: { onStart: () => void }) {
  const { t } = usePrefs();
  const named = useNamed();
  const [round, setRound] = useState(0); // "Show again" plays it again
  return (
    <div className="hello">
      <span className="hello" key={round} style={{ flex: 'none' }}>
        <Joud mood="first-visit" size={282} />
      </span>
      <h1 className="pt">{named('Hi, I’m {name}.')}</h1>
      <p className="q">{t('My name is جود in Arabic. It means giving.')}</p>
      <button type="button" className="nx-btn main" onClick={onStart}>
        {t('Start')}
      </button>
      <button type="button" className="again" onClick={() => setRound(round + 1)}>
        {t('Show again')}
      </button>
    </div>
  );
}

// ---------- the page ----------

export function Talk({ consent }: { consent: Consent | null }) {
  const { t } = usePrefs();
  const named = useNamed();
  const emergency = useEmergency();
  const [today, setToday] = useState<CheckIn | null | undefined>(undefined); // undefined = not known yet
  const [skipped, setSkipped] = useState(false);
  const [justSaved, setJustSaved] = useState(false);
  const [chatId, setChatId] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [dialog, setDialog] = useState<'' | 'chats' | 'schedule'>('');
  const turn = useRef(0);
  const field = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    apiFetch<CheckIn[]>(`${WB}/check-ins?limit=1`)
      .then((list) => setToday(list[0]?.day === cairoToday() ? list[0] : null))
      .catch(() => setToday(null));
  }, []);
  // the space takes the light of today's mood
  useEffect(() => {
    const root = document.querySelector<HTMLElement>('.nx');
    const mood = today?.mood ?? 0;
    if (root) root.dataset.sky = mood >= 4 ? 'good' : mood === 2 ? 'low' : mood === 1 ? 'verylow' : '';
    return () => {
      if (root) root.dataset.sky = '';
    };
  }, [today]);
  useLayoutEffect(() => {
    const area = field.current;
    if (!area) return;
    area.style.height = 'auto';
    area.style.height = `${Math.min(Math.max(area.scrollHeight, 52), 160)}px`;
  }, [input]);
  useEffect(() => end.current?.scrollIntoView({ block: 'end' }), [messages, busy]);

  const endChat = (id: string) => apiFetch(`${WB}/chats/${id}/end`, { method: 'POST' }).catch(() => {});
  const show = (id: string, list: ChatMessage[]) => {
    turn.current += 1;
    setChatId(id);
    setMessages(list);
    setBusy(false);
    setError('');
    setDialog('');
  };
  const newChat = () => {
    if (chatId) void endChat(chatId);
    show('', []);
    setInput('');
    field.current?.focus();
  };
  const openChat = async (id: string) => {
    if (chatId && chatId !== id) void endChat(chatId);
    show(id, []);
    const mine = turn.current;
    try {
      const chat = await apiFetch<{ messages: ChatMessage[] }>(`${WB}/chats/${id}`);
      if (turn.current === mine) setMessages(chat.messages);
    } catch (e) {
      if (turn.current === mine) setError((e as Error).message);
    }
  };
  /** The open chat, or a new one. '' when the student moved on meanwhile. */
  const readyChat = async (mine: number) => {
    if (chatId) return chatId;
    const { conversation_id: id } = await apiFetch<{ conversation_id: string }>(`${WB}/chats`, { method: 'POST' });
    if (turn.current !== mine) {
      void endChat(id);
      return '';
    }
    setChatId(id);
    return id;
  };
  const explain = (e: Error) => {
    if (e.message !== 'Unknown chat') return e.message;
    setChatId('');
    return t('This chat was closed because it was quiet for a while. Please try again to start a new one.');
  };

  const send = async (raw: string) => {
    const text = raw.trim();
    if (!text || busy) return;
    const mine = turn.current;
    const before = messages.filter((m) => m.kind !== 'NO_REPLY');
    const asked: ChatMessage[] = [...before, { sender: 'STUDENT', kind: 'MESSAGE', text }];
    setInput('');
    setError('');
    setMessages(asked);
    setBusy(true);
    try {
      const id = await readyChat(mine);
      if (!id) return;
      const res = await apiFetch<{ kind: string; reply: string }>(`${WB}/chats/${id}/messages`, {
        method: 'POST',
        body: JSON.stringify({ text, client_now: localNow() }),
      });
      if (turn.current !== mine) return;
      if (res.kind === 'NO_REPLY') {
        setMessages([...before, { sender: 'BLOOM', kind: 'NO_REPLY', text: res.reply }]);
        setInput(text); // nothing was saved: the text comes back
      } else setMessages([...asked, { sender: 'BLOOM', kind: res.kind === 'HELP' ? 'HELP' : 'MESSAGE', text: res.reply }]);
    } catch (e) {
      if (turn.current !== mine) return;
      setMessages(before);
      setInput(text);
      setError(explain(e as Error));
    } finally {
      if (turn.current === mine) {
        setBusy(false);
        field.current?.focus();
      }
    }
  };

  const talking = messages.length > 0 || busy;
  const mood = today?.mood ?? 0;
  // After a safety reply, no playful tone and no check-in: only the help
  const safety = messages[messages.length - 1]?.kind === 'HELP';

  return (
    <>
      <div className="hd">
        {consent?.chat ? (
          <button type="button" className="pl" onClick={() => setDialog('chats')}>
            <ChatIcon />
            {t('Your chats')}
          </button>
        ) : (
          <span />
        )}
        {talking && (
          <button type="button" className="nx-btn" onClick={newChat}>
            {t('New chat')}
          </button>
        )}
      </div>

      {!talking ? (
        <>
          <div className="art">
            <Joud mood={joudOf(mood)} size={158} />
          </div>
          <div className="hi">
            <h1>{t('How are you feeling today?')}</h1>
            {!emergency && <p className="q">{named('I’m {name}, and I’m here to listen.')}</p>}
          </div>
          {today === null && !skipped && !emergency && (
            <CheckInCard
              onSaved={(c) => {
                setToday(c);
                setJustSaved(true);
              }}
              onSkip={() => setSkipped(true)}
            />
          )}
          {today && justSaved && (
            <p className="sv" role="status">
              {t('Saved. Thanks for checking in today.')} <a href={href('wellbeing', 'mood')}>{t('See my mood')}</a>
            </p>
          )}
        </>
      ) : (
        <div className="ms" role="log" aria-live="polite">
          {messages.map((m, i) => (
            <Bubble key={i} message={m} />
          ))}
          {busy && (
            <div className="ra">
              <Joud mood="okay" size={44} />
              <div className="wait" role="status">
                {named('{name} is reading and answering…')}
              </div>
            </div>
          )}
          <div ref={end} />
        </div>
      )}

      <form
        className="cm"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void send(input);
        }}
      >
        <textarea
          ref={field}
          rows={2}
          dir="auto"
          maxLength={4000}
          aria-label={named('Message to {name}')}
          placeholder={t('Share what’s on your mind')}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void send(input);
            }
          }}
        />
        <div className="cr">
          {!safety && (
            <a className="pl" href={href('wellbeing', 'breathe')}>
              <PlayIcon />
              {t('Activities')}
            </a>
          )}
          <button type="button" className="pl" onClick={() => setDialog('schedule')}>
            <CalendarIcon />
            {t('My schedule')}
          </button>
          <button type="submit" className="go" aria-label={t('Send')} disabled={!input.trim() || busy}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 19V5M6 11l6-6 6 6" />
            </svg>
          </button>
        </div>
      </form>
      {error && <p className="err" role="alert">{error}</p>}
      {!talking && (
        <div className="st">
          {STARTERS.map((s) => (
            <button key={s} type="button" onClick={() => (s === 'Time management' ? setDialog('schedule') : void send(t(s)))}>
              {t(s)}
            </button>
          ))}
        </div>
      )}
      <HelpLine consent={consent} />

      {dialog === 'chats' && <Chats onOpen={openChat} onClose={() => setDialog('')} />}
      {dialog === 'schedule' && (
        <Schedule
          readyChat={() => readyChat(turn.current)}
          onHelp={(reply) => setMessages((m) => [...m, { sender: 'BLOOM', kind: 'HELP', text: reply }])}
          onStart={(message) => {
            setDialog('');
            void send(message);
          }}
          onClose={() => setDialog('')}
        />
      )}
    </>
  );
}

function Bubble({ message: { sender, kind, text } }: { message: ChatMessage }) {
  if (sender === 'STUDENT')
    return (
      <div className="me" dir="auto">
        {text}
      </div>
    );
  if (kind === 'HELP')
    // the words are the server's fixed safety reply, with the help line
    return (
      <div className="help" role="alert" dir="auto">
        {text}
      </div>
    );
  return (
    <div className="ra">
      <Joud mood="okay" size={44} />
      <div dir="auto">
        {text.split(/\n{2,}/).map((p, i) => (
          <p key={i} style={{ whiteSpace: 'pre-wrap' }}>
            {p}
          </p>
        ))}
      </div>
    </div>
  );
}

// ---------- the check-in: mood first, then stress ----------

function CheckInCard({ onSaved, onSkip }: { onSaved: (c: CheckIn) => void; onSkip: () => void }) {
  const { t } = usePrefs();
  const [mood, setMood] = useState(0);
  const [stress, setStress] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const save = async () => {
    setBusy(true);
    setError('');
    try {
      onSaved(await apiFetch<CheckIn>(`${WB}/check-ins`, { method: 'POST', body: JSON.stringify({ mood, stress }) }));
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <div className="ck">
      <div className="row5" role="group" aria-label={t('How are you feeling today?')}>
        {MOODS.map((m, i) => (
          <button key={m} type="button" aria-pressed={mood === i + 1} onClick={() => setMood(i + 1)}>
            <Face mood={i + 1} />
            {t(m)}
          </button>
        ))}
      </div>
      <p className="q" style={{ textAlign: 'center', fontSize: 14, marginTop: 8 }}>
        {t('Only you can see your check-in.')}
      </p>
      {mood > 0 && (
        <div style={{ marginTop: 16 }}>
          <p className="lb" id="nx-stress">
            {t('How stressed are you?')}
          </p>
          <div className="row5" role="group" aria-labelledby="nx-stress">
            {STRESS.map((s, i) => (
              <button key={s} type="button" aria-pressed={stress === i + 1} onClick={() => setStress(i + 1)}>
                <span className="bar" style={{ height: 8 + i * 7 }} aria-hidden="true" />
                {t(s)}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="act">
        {mood > 0 && (
          <button type="button" className="nx-btn main" disabled={!stress || busy} onClick={save}>
            {t('Save check-in')}
          </button>
        )}
        <button type="button" className="txt" onClick={onSkip}>
          {t('Not now')}
        </button>
      </div>
      {error && <p className="err" role="alert" style={{ textAlign: 'center' }}>{error}</p>}
    </div>
  );
}

// ---------- dialogs ----------

function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const { t } = usePrefs();
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = box.current;
    d?.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog ref={box} className="nx-dlg" aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className="dh">
        <h2>{title}</h2>
        <button type="button" className="x" aria-label={t('Close')} onClick={onClose}>
          ✕
        </button>
      </div>
      {children}
    </dialog>
  );
}
export { Dialog };

function Chats({ onOpen, onClose }: { onOpen: (id: string) => void; onClose: () => void }) {
  const { t, date } = usePrefs();
  const [list, setList] = useState<{ id: string; title: string; at: string }[] | null>(null);
  const [query, setQuery] = useState('');
  const load = useCallback(async () => {
    const chats = await apiFetch<{ conversation_id: string; started_at: string; messages: number }[]>(`${WB}/chats`);
    const shown = chats.filter((c) => c.messages > 0).slice(0, 15);
    // the server has no titles: a chat is named after the student's first message
    const titled = await Promise.all(
      shown.map(async (c) => {
        try {
          const chat = await apiFetch<{ messages: ChatMessage[] }>(`${WB}/chats/${c.conversation_id}`);
          const first = chat.messages.find((m) => m.sender === 'STUDENT');
          return { id: c.conversation_id, title: first ? first.text.replace(/\s+/g, ' ').slice(0, 60) : t('Conversation'), at: c.started_at };
        } catch {
          return { id: c.conversation_id, title: t('Conversation'), at: c.started_at };
        }
      }),
    );
    setList(titled);
  }, [t]);
  useEffect(() => {
    load().catch(() => setList([]));
  }, [load]);
  const found = (list ?? []).filter((c) => c.title.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <Dialog title={t('Your chats')} onClose={onClose}>
      <input className="nx-input" type="search" dir="auto" placeholder={t('Search your chats')} aria-label={t('Search your chats')}
        value={query} onChange={(e) => setQuery(e.target.value)} style={{ width: '100%', boxSizing: 'border-box' }} />
      <div className="list">
        {list === null && <p className="nx-muted">{t('Loading…')}</p>}
        {list && list.length === 0 && <p className="nx-muted">{t('Your saved chats will show here.')}</p>}
        {list && list.length > 0 && found.length === 0 && <p className="nx-muted">{t('No chat matches that.')}</p>}
        {found.map((c) => (
          <button key={c.id} type="button" onClick={() => onOpen(c.id)}>
            <span dir="auto">{c.title}</span>
            <small>{date(c.at)}</small>
          </button>
        ))}
      </div>
    </Dialog>
  );
}

/** My schedule: from the Nexora calendar (ticked by the student), a file, or typed. Used in this chat only. */
function Schedule({ readyChat, onHelp, onStart, onClose }: {
  readyChat: () => Promise<string>;
  onHelp: (reply: string) => void;
  onStart: (message: string) => void;
  onClose: () => void;
}) {
  const { t, date } = usePrefs();
  const named = useNamed();
  const items = useLoad<StudentItem[]>('/education/student/items');
  const due = (items.data ?? [])
    .filter((i) => i.due_at && new Date(i.due_at).getTime() > Date.now() && !i.submission)
    .sort((a, b) => a.due_at!.localeCompare(b.due_at!))
    .slice(0, 8);
  const [ticked, setTicked] = useState<Set<string> | null>(null);
  const picked = ticked ?? new Set(due.map((i) => i.item_id));
  const [typing, setTyping] = useState(false);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [starters, setStarters] = useState<{ label: string; message: string }[] | null>(null);
  const file = useRef<HTMLInputElement>(null);

  const read = async (schedule: string) => {
    if (!schedule.trim()) return;
    setBusy(true);
    setError('');
    try {
      const id = await readyChat();
      if (!id) return;
      const res = await apiFetch<{ items: unknown[]; starters: { label: string; message: string }[]; help: { reply: string } | null }>(
        `${WB}/chats/${id}/schedule`, { method: 'PUT', body: JSON.stringify({ text: schedule, client_now: localNow() }) });
      if (res.help) {
        onHelp(res.help.reply);
        onClose();
        return;
      }
      setStarters(res.starters);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const fromCalendar = () =>
    read(due.filter((i) => picked.has(i.item_id))
      .map((i) => `${i.title}${i.course_title ? `, ${i.course_title}` : ''}: due ${new Date(i.due_at!).toISOString()}`)
      .join('\n'));
  const fromFile = async (f: File) => {
    try {
      await read(f.name.toLowerCase().endsWith('.docx') ? await docxText(f) : await f.text());
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <Dialog title={t('My schedule')} onClose={onClose}>
      <p className="nx-muted">{named('{name} uses it in this chat only. It is never saved.')}</p>
      {starters ? (
        <>
          <p style={{ marginTop: 12, fontWeight: 600 }}>{t('Your schedule is ready. Where do you want to start?')}</p>
          <div className="row">
            {starters.map((s) => (
              <button key={s.label} type="button" className="nx-btn" onClick={() => onStart(s.message)}>
                {s.label}
              </button>
            ))}
            {starters.length === 0 && <button type="button" className="nx-btn main" onClick={onClose}>{t('Close')}</button>}
          </div>
        </>
      ) : typing ? (
        <>
          <label htmlFor="nx-sch" style={{ display: 'block', marginTop: 12, fontWeight: 600 }}>{t('Type your schedule')}</label>
          <textarea id="nx-sch" className="nx-input" dir="auto" maxLength={8000} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="row">
            <button type="button" className="nx-btn main" disabled={!text.trim() || busy} onClick={() => void read(text)}>{t('Use this')}</button>
            <button type="button" className="nx-btn" onClick={() => setTyping(false)}>{t('Back')}</button>
          </div>
        </>
      ) : (
        <>
          {due.length > 0 && (
            <>
              <p style={{ marginTop: 12, fontWeight: 600 }}>{t('From your Nexora calendar')}</p>
              {due.map((i) => (
                <label key={i.item_id} className="it">
                  <input type="checkbox" checked={picked.has(i.item_id)} onChange={() => {
                    const next = new Set(picked);
                    if (next.has(i.item_id)) next.delete(i.item_id);
                    else next.add(i.item_id);
                    setTicked(next);
                  }} />
                  <span>
                    <bdi>{i.title}</bdi>
                    <small>{i.course_title ? `${i.course_title}, ` : ''}{date(i.due_at!)}</small>
                  </span>
                </label>
              ))}
            </>
          )}
          <div className="row">
            {due.length > 0 && (
              <button type="button" className="nx-btn main" disabled={picked.size === 0 || busy} onClick={() => void fromCalendar()}>{t('Use these')}</button>
            )}
            <button type="button" className="nx-btn" disabled={busy} onClick={() => file.current?.click()}>{t('Upload a file')}</button>
            <button type="button" className="nx-btn" disabled={busy} onClick={() => setTyping(true)}>{t('Type it')}</button>
            <input ref={file} type="file" accept=".txt,.docx,.csv" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void fromFile(f); e.target.value = ''; }} />
          </div>
        </>
      )}
      {busy && <p className="nx-muted" role="status" style={{ marginTop: 8 }}>{t('Reading your schedule…')}</p>}
      {error && <p className="err" role="alert" style={{ marginTop: 8 }}>{error}</p>}
    </Dialog>
  );
}

// ---------- breathing ----------

export function Breathe({ consent }: { consent: Consent | null }) {
  const { t } = usePrefs();
  const named = useNamed();
  const [inhale, setInhale] = useState(true);
  useEffect(() => {
    // 4 seconds in, 6 out: the words follow the light
    let inhaling = true;
    let timer = 0;
    const tick = () => {
      inhaling = !inhaling;
      setInhale(inhaling);
      timer = window.setTimeout(tick, inhaling ? 4000 : 6000);
    };
    timer = window.setTimeout(tick, 4000);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <div className="br">
      <h1 style={{ fontSize: 30 }}>{named('Breathe with {name}')}</h1>
      <span className="b">
        <Joud mood="breathe" size={230} />
      </span>
      <h2 aria-live="polite" style={{ fontSize: 24 }}>{inhale ? t('Breathe in, 4 seconds') : t('Breathe out, 6 seconds')}</h2>
      <p className="q">
        {t('In for 4 seconds, and out for 6. About 3 minutes.')}
        <br />
        {t('Stop if you feel dizzy or uncomfortable.')}
      </p>
      <button type="button" className="nx-btn main" onClick={() => go('wellbeing', 'talk')}>
        {t('I’m done')}
      </button>
      <HelpLine consent={consent} />
    </div>
  );
}

// ---------- icons ----------

const icon = (d: React.ReactNode) => (
  <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" style={{ flex: 'none' }}>
    {d}
  </svg>
);
const ChatIcon = () => icon(<path d="M5 6h14v10H10l-5 4z" />);
const PlayIcon = () => icon(<><circle cx="12" cy="12" r="8.5" /><path d="M10.5 9l4.5 3-4.5 3z" /></>);
const CalendarIcon = () => icon(<><rect x="4" y="5" width="16" height="15" rx="2" /><path d="M4 10h16M9 3v4M15 3v4" /></>);
