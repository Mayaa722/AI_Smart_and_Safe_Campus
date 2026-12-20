import { Send } from 'lucide-react';
import { FormEvent, useEffect, useRef, useState } from 'react';
import { apiFetch } from '../api';
import { type Job, JobBar } from '../components/JobBar';
import { ErrorNote, Notes, SourcePicker } from './parts';
import { canStudy, slideList, type Study, waitForJob } from './study';

// The four modes of the backend.
const MODES = [
  { value: 'DIRECT', label: 'Explain it to me' },
  { value: 'HINT', label: 'Give me hints only' },
  { value: 'SOCRATIC', label: 'Guide me with questions' },
  { value: 'PRACTICE', label: 'Practise with me' },
];

interface Message {
  message_id: string;
  sender: 'STUDENT' | 'TUTOR';
  text: string;
  slides: number[];
}

interface Props {
  study: Study;
  lectureId: string;
  onSelect: (id: string) => void;
}

export function Tutor({ study, lectureId, onSelect }: Props) {
  return (
    <>
      <SourcePicker study={study} value={lectureId} onSelect={onSelect} />
      {canStudy(study, lectureId) ? (
        <Chat key={lectureId} lectureId={lectureId} />
      ) : (
        <div className="card">
          <h3 className="card-title">AI Lecture Tutor</h3>
          <p className="muted">Choose a lecture or one of your uploads above. The tutor answers from its slides.</p>
        </div>
      )}
    </>
  );
}

function Chat({ lectureId }: { lectureId: string }) {
  const [mode, setMode] = useState('DIRECT');
  const [sessionId, setSessionId] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [asked, setAsked] = useState('');
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [job, setJob] = useState<Job | null>(null);
  const box = useRef<HTMLDivElement>(null);

  const open = async (id: string) => {
    const chat = await apiFetch<{ mode: string; messages: Message[] }>(`/education/student/tutor/${id}`);
    setSessionId(id);
    setMode(chat.mode);
    setMessages(chat.messages);
  };

  // Continue the last chat about this lecture.
  useEffect(() => {
    apiFetch<{ session_id: string }[]>(`/education/student/lectures/${lectureId}/tutor`)
      .then((list) => (list.length > 0 ? open(list[0].session_id) : undefined))
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [lectureId]);

  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight });
  }, [messages, asked]);

  const newChat = (nextMode = mode) => {
    setMode(nextMode);
    setSessionId('');
    setMessages([]);
    setError('');
  };

  const send = async (e: FormEvent) => {
    e.preventDefault();
    const question = text.trim();
    if (!question || asked) return;
    setAsked(question);
    setText('');
    setError('');
    try {
      let id = sessionId;
      if (!id) {
        const session = await apiFetch<{ session_id: string }>(`/education/student/lectures/${lectureId}/tutor`, {
          method: 'POST',
          body: JSON.stringify({ mode }),
        });
        id = session.session_id;
        setSessionId(id);
      }
      const started = await apiFetch<Job>(`/education/student/tutor/${id}/messages`, {
        method: 'POST',
        body: JSON.stringify({ text: question }),
      });
      setJob(started);
      await waitForJob(started.job_id, setJob);
      await open(id);
    } catch (err: any) {
      setError(err.message);
      setText(question); // nothing was saved, so the question can be sent again
    } finally {
      setJob(null);
      setAsked('');
    }
  };

  return (
    <div className="card">
      <div className="card-head">
        <h3 className="card-title">AI Lecture Tutor</h3>
        <div className="row">
          <label className="muted" htmlFor="tutor-mode">
            How should it help?
          </label>
          <select
            id="tutor-mode"
            className="select"
            style={{ width: 210 }}
            value={mode}
            disabled={Boolean(asked)}
            onChange={(e) => newChat(e.target.value)}
          >
            {MODES.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
          <button className="btn btn-outline btn-sm" onClick={() => newChat()} disabled={Boolean(asked) || messages.length === 0}>
            New chat
          </button>
        </div>
      </div>

      <div className="chat-box" ref={box} aria-live="polite">
        {messages.length === 0 && !asked && (
          <span className="muted">{loading ? 'Loading…' : 'Ask anything about this material. The answers come from its slides.'}</span>
        )}
        {messages.map((m) =>
          m.sender === 'STUDENT' ? (
            <div key={m.message_id} className="bubble mine">
              {m.text}
            </div>
          ) : (
            <div key={m.message_id} className="bubble">
              <Notes text={m.text} />
              {!m.text.includes('[slide') && <div className="muted">{slideList(m.slides)}</div>}
            </div>
          ),
        )}
        {asked && (
          <>
            <div className="bubble mine">{asked}</div>
            {job ? <JobBar job={job} /> : <div className="muted">Sending…</div>}
          </>
        )}
      </div>

      <ErrorNote text={error} />
      <form onSubmit={send} style={{ display: 'flex', gap: 8 }}>
        <input
          className="input"
          aria-label="Your question"
          placeholder="Ask a question…"
          maxLength={2000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={loading}
        />
        <button className="btn btn-primary" type="submit" disabled={loading || Boolean(asked) || !text.trim()}>
          <Send size={15} /> Send
        </button>
      </form>
    </div>
  );
}
