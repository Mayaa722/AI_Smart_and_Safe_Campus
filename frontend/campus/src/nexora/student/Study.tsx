/** Reading, the tutor and practice quizzes (student side). Everything comes from the server; AI text that no
 * person checked always says so. */
import { FormEvent, ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { apiFetch } from '../../api';
import type { Job } from '../../components/JobBar';
import { currentJob, openFile, waitForJob } from '../../student/study';
import { useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { go, href, withQuery } from '../router';
import { markQuote, Quotable, type Quote, QuoteBox, ReadMode, type SavedQuote, sendToTutor, takePending } from '../readmode';
import { Dalil, LevelBook } from '../Dalil';
import { sketchFor } from '../sketches';
import { useLectureMenu } from '../Shell';
import { AdditionalTeaching, AiText, Empty, MathLine, ErrorLine, Failed, Loading, PencilJob, PencilN } from '../ui';
import { Back, progressChanged, useStudent } from './shared';
import { AR_UPDATE } from '../ar-update';
import { PageError, usePageWriter, WriterSwitch, WriterTag } from '../WriterSwitch';

/** Arabic when at least a third of the words are Arabic (as language_of in smartcampus/text.py). */
export function isArabic(text: string | undefined): boolean {
  const words = (text ?? '').match(/\p{L}+/gu) ?? [];
  const arabic = words.filter((w) => /[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]/.test(w));
  return words.length > 0 && arabic.length * 3 >= words.length;
}

interface LectureData {
  lecture_id: string;
  title: string;
  sequence: number;
  course_id: string | null;
  files: { file_id: string; file_name: string }[];
  content: {
    content_id: string;
    content_type: 'SUMMARY' | 'EXPLANATION';
    title: string | null;
    text: string;
    slides: number[];
    file_id: string;
    uncertainties: string[];
    published_at: string;
    approved_by?: string | null;
    writer?: string | null;
  }[];
  /** where its files open: the student's route, or the professor's for their own files */
  file_base?: string;
}

const useLecture = (id: string | null) => useLoad<LectureData>(id ? `/education/student/lectures/${id}` : null);

interface ProfessorLectureData {
  lecture_id: string;
  title: string;
  sequence: number;
  course_id: string | null;
  materials: { material_id: string; file_name: string; status: string }[];
  content: { content_id: string; content_type: 'SUMMARY' | 'EXPLANATION'; title: string | null; text: string; slides: number[]; material_id: string; uncertainties: string[]; published_at: string | null }[];
}

/** The lecture as the chat needs it. A professor's tutor reads drafts and hidden lectures of their own course. */
function useChatLecture(id: string, professor: boolean) {
  const student = useLoad<LectureData>(professor ? null : `/education/student/lectures/${id}`);
  const own = useLoad<ProfessorLectureData>(professor ? `/education/professor/lectures/${id}` : null);
  const data = useMemo<LectureData | null>(() => {
    if (!professor) return student.data;
    const d = own.data;
    if (!d) return null;
    const ready = d.materials.filter((m) => m.status === 'READY');
    return {
      lecture_id: d.lecture_id,
      title: d.title,
      sequence: d.sequence,
      course_id: d.course_id,
      file_base: '/education/professor/materials/',
      files: ready.slice(-1).map((m) => ({ file_id: `${m.material_id}/file`, file_name: m.file_name })),
      content: d.content.map((c) => ({ ...c, file_id: c.material_id, published_at: c.published_at ?? '' })),
    };
  }, [professor, student.data, own.data]);
  return { data, error: professor ? own.error : student.error };
}

/** The cited slide. Slides stay light; the full file opens from here. */
function SlideAside({ n, lecture, onClose }: { n: number; lecture: LectureData; onClose: () => void }) {
  const { t, tf } = usePrefs();
  const file = lecture.files[0];
  return (
    <aside className="nx-card nx-stack" aria-label={t(lecture.course_id ? 'Cited slide' : 'Cited page')} style={{ position: 'sticky', top: 16 }}>
      <div className="nx-split">
        <h2>{lecture.course_id ? tf('slide', { n }) : `${t('Page from your file')} ${n}`}</h2>
        <button type="button" className="nx-btn quiet" onClick={onClose}>
          {t('Close')}
        </button>
      </div>
      <div className="nx-slide">
        <div style={{ fontSize: 14, color: '#475569' }} dir="auto">
          {lecture.sequence ? `${lecture.sequence}. ` : ''}
          {lecture.title}
        </div>
        <div style={{ fontFamily: 'Cairo', fontWeight: 700, fontSize: 56, textAlign: 'center', padding: '18px 0' }}>{n}</div>
      </div>
      {file && (
        <button type="button" className="nx-btn" onClick={() => openFile(`${lecture.file_base ?? '/education/student/files/'}${file.file_id}`, file.file_name).catch(() => {})}>
          {t(lecture.course_id ? 'Open the full lecture' : 'Open the file')}
        </button>
      )}
    </aside>
  );
}

/** The text a selected part came from, beside the chat, with that part marked and a link back to it. */
function DocAside({ quote, lecture, onSlide, current, onClose }: { quote: SavedQuote; lecture: LectureData; onSlide: (n: number) => void; current: number | null; onClose: () => void }) {
  const { t, tf } = usePrefs();
  const box = useRef<HTMLDivElement>(null);
  const doc = lecture.content.find((c) => c.content_id === quote.content_id);
  const summary = quote.kind !== 'EXPLANATION';
  useEffect(() => {
    markQuote(box.current, quote.text);
  }, [quote.text, doc?.content_id]);
  const own = !lecture.course_id;
  return (
    <aside className="nx-card nx-stack" aria-label={t('Cited part of the text')} style={{ position: 'sticky', top: 16, maxHeight: 'calc(100vh - 32px)', overflow: 'auto' }}>
      <div className="nx-split">
        <h2>{t(summary ? 'From the summary' : 'From the explanation')}</h2>
        <button type="button" className="nx-btn quiet" onClick={onClose}>
          {t('Close')}
        </button>
      </div>
      <div ref={box} style={{ fontSize: 15 }}>{doc ? <AiText text={doc.text} /> : <p dir="auto"><mark className="nx-cite">{quote.text}</mark></p>}</div>
      {quote.slides.length > 0 && (
        <div className="nx-actions" style={{ gap: 6 }}>
          <span className="nx-small nx-muted">{t(own ? 'Pages for this part' : 'Slides for this part')}:</span>
          {quote.slides.map((n) => (
            <button key={n} type="button" className={`nx-chip${current === n ? ' on' : ''}`} onClick={() => onSlide(n)}>
              [{own ? `${t('Page')} ${n}` : tf('slide', { n })}]
            </button>
          ))}
        </div>
      )}
      {doc && (
        <a className="nx-link" href={withQuery(href('reading', lecture.lecture_id), { content: doc.content_id })}>
          {t(summary ? 'Open the summary' : 'Open the explanation')}
        </a>
      )}
    </aside>
  );
}

function WithSlide({ slide, doc, lecture, onClose, onSlide, children }: {
  slide: number | null;
  doc?: SavedQuote | null;
  lecture: LectureData | null;
  onClose: () => void;
  onSlide?: (n: number) => void;
  children: ReactNode;
}) {
  const side = lecture && (slide || doc);
  return (
    <div style={{ display: 'grid', gridTemplateColumns: side ? 'minmax(0, 1fr) minmax(260px, 360px)' : 'minmax(0, 1fr)', gap: 28, alignItems: 'start' }}>
      <div className="nx-stack" style={{ gap: 24, minWidth: 0 }}>{children}</div>
      {lecture && slide ? (
        <SlideAside n={slide} lecture={lecture} onClose={onClose} />
      ) : lecture && doc ? (
        <DocAside quote={doc} lecture={lecture} onSlide={(n) => onSlide?.(n)} current={slide} onClose={onClose} />
      ) : null}
    </div>
  );
}

// ---------- reading ----------

// ---------- Summary as a notebook page (update spec D1, edu-note) ----------

/** Only from the published text a professor approved: the first sentence of the overview is highlighted, and the
 * first three key points become the three ideas, each with its cited slides and a drawing only if the checked list
 * has one. Nothing is written by code or AI here: every word is the approved summary's own. */
function SummaryNote({ text, onSlide }: { text: string; onSlide: (n: number) => void }) {
  const { t, tf } = usePrefs();
  const cite = /\[slides?\s*([\d,\s]+)\]/gi;
  const clean = (s: string) => s.replace(cite, '').replace(/\*\*/g, '').trim();
  const slidesOf = (s: string) => [...s.matchAll(cite)].flatMap((m) => m[1].split(',').map((n) => Number(n.trim()))).filter(Boolean);
  const lines = text.split('\n');
  const body = lines.filter((l) => l.trim() && !l.trim().startsWith('#') && !/^\s*[-*•]/.test(l)).join(' ');
  // the first sentence, never cut inside a formula ($...$ or \\(...\\))
  const first = clean(body).match(/^(?:\$[^$]*\$|\\\([\s\S]*?\\\)|[^.!?؟$\\])+[.!?؟]/)?.[0] ?? '';
  const points = lines.filter((l) => /^\s*[-*•]\s+/.test(l)).slice(0, 3).map((l) => {
    const raw = l.replace(/^\s*[-*•]\s+/, '');
    const words = clean(raw);
    const [head, ...rest] = words.split(/:\s+/);
    return { head: rest.length ? head : '', said: rest.length ? rest.join(': ') : words, slides: slidesOf(raw) };
  });
  if (!first && points.length < 3) return null;
  return (
    <section className="nx-note">
      {first && <p className="nx-note-hi" dir="auto"><mark><MathLine text={first} /></mark></p>}
      {points.map((p, i) => {
        const sketch = sketchFor(p.head || p.said);
        return (
          <div key={i} className="nx-note-idea">
            <span className="nx-note-pic" aria-hidden="true" dangerouslySetInnerHTML={sketch ? { __html: sketch } : undefined} />
            <div>
              {p.head && <h2 dir="auto"><MathLine text={p.head} /></h2>}
              <p dir="auto"><MathLine text={p.said} /></p>
              {p.slides.map((n) => (
                <button key={n} type="button" className="nx-link" onClick={() => onSlide(n)}>{tf('slide', { n })}</button>
              ))}
            </div>
          </div>
        );
      })}
      <p className="nx-small nx-muted">{t('The highlighted sentence and the three ideas are taken word for word from the approved summary below.')}</p>
    </section>
  );
}

export function Reading({ lectureId, contentId }: { lectureId: string; contentId: string | null }) {
  const { t, tf, date } = usePrefs();
  const { ownFiles, reloadOwn } = useStudent();
  const lecture = useLecture(lectureId);
  useLectureMenu(lecture.data);
  const [slide, setSlide] = useState<number | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const { busy, error, run } = useAction();
  const own = ownFiles?.find((f) => f.lecture_id === lectureId);
  const w = usePageWriter('/education/student');

  const follow = (started: Job) =>
    run('summary', async () => {
      setJob(started);
      try {
        await waitForJob(started.job_id, setJob);
        await lecture.reload();
      } finally {
        setJob(null);
      }
    });
  useEffect(() => {
    if (!own) return;
    currentJob('SUMMARIZE_OWN_FILE').then((open) => open?.about === lectureId && void follow(open), () => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [own?.lecture_id]);

  if (lecture.error) return <div className="nx-main"><Failed text={lecture.error} onRetry={lecture.reload} /></div>;
  if (!lecture.data) return <div className="nx-main"><Loading /></div>;
  const data = lecture.data;
  const note = data.content.find((c) => c.content_id === contentId) ?? data.content[0];
  const name = (c: LectureData['content'][number]) => (c.content_type === 'SUMMARY' ? t('Summary') : c.title || t('Explanation'));

  return (
    <div className="nx-main wide">
      {data.course_id ? <Back to={href('lecture', lectureId)} label={`${data.sequence}. ${data.title}`} /> : <Back to={href('material')} label={t('My material')} />}
      <WithSlide slide={slide} lecture={data} onClose={() => setSlide(null)}>
        <article className="nx-stack" style={{ gap: 18, maxWidth: 760 }}>
          {data.course_id && note?.content_type === 'SUMMARY' && note.approved_by ? (
            // the approved summary as a notebook: the lecture is the heading, and who approved it is said above it
            <div>
              <p className="nx-muted nx-note-over" dir="auto">
                {t('Lecture')} {data.sequence}. {tf('reviewedBy', { name: note.approved_by })}.
              </p>
              <h1 dir="auto">{data.title}</h1>
            </div>
          ) : (
          <div className={data.course_id ? undefined : 'nx-st-head'}>
            {!data.course_id && <Dalil holds="summary" size={96} />}
            <div>
              <h1 dir="auto">{note ? name(note) : data.title}</h1>
              <p className="nx-muted" dir="auto">
                {data.course_id ? `${t('Lecture')} ${data.sequence}. ` : ''}
                {data.title}
                {!data.course_id && note && <WriterTag writer={note.writer} />}
              </p>
            </div>
          </div>
          )}
          {data.content.length > 1 && (
            <nav className="nx-seg" aria-label={t('Published for this lecture')}>
              {data.content.map((c) => (
                <button key={c.content_id} type="button" aria-pressed={c === note} onClick={() => (window.location.hash = withQuery(href('reading', lectureId), { content: c.content_id }))}>
                  <span dir="auto">{name(c)}</span>
                </button>
              ))}
            </nav>
          )}

          {!note && own && (
            <section className="nx-card nx-stack">
              {own.file.status !== 'READY' ? (
                <p className="nx-muted">{own.file.status === 'FAILED' ? own.file.failure_reason : t('This file is being read. Look again in a few minutes.')}</p>
              ) : job ? (
                <PencilJob job={job} title={t('Writing your summary')} note={t('This can take several minutes. You can leave this page, and we’ll tell you when it is ready.')} />
              ) : (
                <>
                  <p>{t('Made from your file. No professor checked it.')}</p>
                  <div className="nx-actions">
                    <button type="button" className="nx-btn main" disabled={busy !== ''} onClick={() => run('summary', async () => { await follow(await apiFetch<Job>(`/education/student/own-files/${lectureId}/summary`, { method: 'POST', body: JSON.stringify(w.body()) })); await reloadOwn(); })}>
                      {t('Write the summary')}
                    </button>
                    <WriterSwitch w={w} />
                  </div>
                  <p className="nx-help">{t('This can take several minutes.')}</p>
                </>
              )}
              <PageError w={w} error={error} />
            </section>
          )}
          {!note && !own && <Empty title={t('Nothing published yet')} />}

          {note && (
            <>
              {note.content_type === 'SUMMARY' && note.approved_by && data.course_id && <SummaryNote text={note.text} onSlide={setSlide} />}
              <ReadMode onAsk={(q) => sendToTutor(lectureId, q, href('tutor', lectureId))}>
                <Quotable from={note.content_type === 'SUMMARY' ? `${t('Summary')}: ${data.title}` : `${t('Explanation')}: ${note.title ?? ''}`} contentId={note.content_id}>
                  <AiText text={note.text} onSlide={setSlide} current={slide ?? undefined} />
                </Quotable>
              </ReadMode>
              {note.uncertainties.length > 0 && (
                <div className="nx-msg note">
                  <strong>{t('Check these points against the slides:')}</strong>
                  <ul style={{ margin: '4px 0 0', paddingInlineStart: 20 }}>
                    {note.uncertainties.map((u) => (
                      <li key={u} dir="auto">{u}</li>
                    ))}
                  </ul>
                </div>
              )}
              <footer className="nx-stack" style={{ borderTop: '1px solid var(--hair)', paddingTop: 16, gap: 12 }}>
                <p className="nx-ai-line">
                  {note.approved_by ? `${tf('reviewedBy', { name: note.approved_by })}.` : t('Made from your file. No professor checked it.')}
                  {note.published_at && data.course_id && <> {t('Published')} {date(note.published_at)}.</>}
                </p>
                <div className="nx-actions">
                  <a className="nx-btn main" href={href('practice', lectureId)}>
                    {t('Practise this')}
                  </a>
                  <a className="nx-btn" href={href('tutor', lectureId)}>
                    {t('Ask the tutor')}
                  </a>
                </div>
              </footer>
            </>
          )}
        </article>
      </WithSlide>
    </div>
  );
}

// ---------- choosing what to study ----------

function Picker({ value, onPick }: { value: string; onPick: (id: string) => void }) {
  const { t } = usePrefs();
  const { courses, ownFiles, lecturesOf } = useStudent();
  const ownReady = (ownFiles ?? []).filter((f) => f.file.status === 'READY');
  const isOwn = ownFiles?.some((f) => f.lecture_id === value) ?? false;
  const [kind, setKind] = useState<'course' | 'own'>(isOwn ? 'own' : 'course');
  useEffect(() => {
    setKind(isOwn ? 'own' : 'course');
  }, [isOwn]);

  const courseOfValue = courses?.find((c) => lecturesOf(c.course_id)?.some((l) => l.lecture_id === value));
  const [courseId, setCourseId] = useState('');
  const shownCourse = courseOfValue?.course_id ?? (courseId || courses?.[0]?.course_id || '');
  const lectures = shownCourse ? lecturesOf(shownCourse) : null;
  // every course's list is needed to find which course a lecture belongs to
  courses?.forEach((c) => lecturesOf(c.course_id));

  return (
    <div className="nx-stack" style={{ gap: 12 }}>
      <div className="nx-seg" role="group" aria-label={t('What do you want to ask about?')}>
        <button type="button" aria-pressed={kind === 'course'} onClick={() => setKind('course')}>
          {t('My courses')}
        </button>
        <button type="button" aria-pressed={kind === 'own'} onClick={() => setKind('own')}>
          {t('My material')}
        </button>
      </div>
      {kind === 'course' && (
        <div className="nx-actions" style={{ alignItems: 'flex-end' }}>
          <div className="nx-field" style={{ minWidth: 220 }}>
            <label htmlFor="nx-pick-course">{t('Course')}</label>
            <select id="nx-pick-course" className="nx-input" value={shownCourse} onChange={(e) => { setCourseId(e.target.value); onPick(''); }}>
              {courses?.map((c) => (
                <option key={c.course_id} value={c.course_id}>
                  {c.title}
                </option>
              ))}
            </select>
          </div>
          <div className="nx-field" style={{ minWidth: 260 }}>
            <label htmlFor="nx-pick-lecture">{t('Lecture')}</label>
            <select id="nx-pick-lecture" className="nx-input" value={kind === 'course' ? value : ''} onChange={(e) => onPick(e.target.value)}>
              <option value="">{lectures?.length === 0 ? t('Nothing published yet') : '—'}</option>
              {[...(lectures ?? [])].reverse().map((l) => (
                <option key={l.lecture_id} value={l.lecture_id}>
                  {l.sequence}. {l.title}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}
      {kind === 'own' && (
        <div className="nx-actions">
          {ownReady.length === 0 && <span className="nx-muted">{t('Add material first.')}</span>}
          <div className="nx-seg" role="group" aria-label={t('My material')}>
            {ownReady.map((f) => (
              <button key={f.lecture_id} type="button" aria-pressed={f.lecture_id === value} onClick={() => onPick(f.lecture_id)}>
                <span dir="auto">{f.title}</span>
              </button>
            ))}
          </div>
          <a className="nx-link" href={href('material')}>
            {t('Add material')}
          </a>
        </div>
      )}
    </div>
  );
}

// ---------- tutor ----------

const MODES = [
  { id: 'DIRECT', name: 'Direct', sub: 'A clear answer' },
  { id: 'HINT', name: 'Hint', sub: 'A nudge' },
  { id: 'SOCRATIC', name: 'Socratic', sub: 'Questions first' },
  { id: 'PRACTICE', name: 'Practice', sub: 'Quiz me' },
];

interface Message {
  message_id: string;
  sender: 'STUDENT' | 'PROFESSOR' | 'TUTOR';
  text: string;
  slides: number[];
  quote?: SavedQuote | null;
  writer?: string | null;
}

// ---------- Dalil, the Tutor (update spec D4) ----------

interface DalilState {
  seen: boolean;
  levels: boolean;
  lit_line: boolean;
}

interface BookPage {
  found: boolean;
  page: number | null;
  title: string | null;
  text: string | null;
  lit: string | null;
}

interface ChatSession {
  session_id: string;
  mode: string;
  level: number | null;
  started_at: string;
}

const LEVEL_NAMES = ['New to me', 'A little', 'Halfway', 'Almost', 'I can teach it'];

export function Tutor({ lectureId }: { lectureId: string }) {
  const { t } = usePrefs();
  const dalil = useLoad<DalilState>('/education/student/dalil');
  const [hello, setHello] = useState(false);
  const pick = (id: string) => (window.location.hash = id ? href('tutor', id) : href('tutor'));
  if (!dalil.data) return <div className="nx-main">{dalil.error ? <Failed text={dalil.error} onRetry={dalil.reload} /> : <Loading />}</div>;
  // the first visit: once, saved with the account. The text and the button are there from the first moment.
  if (!dalil.data.seen || hello) {
    const choose = () => {
      void apiFetch('/education/student/dalil/seen', { method: 'POST' }).catch(() => {});
      dalil.data && (dalil.data.seen = true);
      setHello(false);
      dalil.reload();
    };
    return (
      <div className="nx-main">
        <div className="nx-dl-hello">
          <Dalil holds="first-visit" size={220} className="dalil-hi-wrap" />
          <h1>{t('Hi, I’m Dalil.')}</h1>
          <p>
            {t('My name is {ar} in Arabic. It means guide, and evidence. Ask me about your lecture, and I’ll show you where the answer is.')
              .split('{ar}')
              .flatMap((part, i) => (i ? [<span key={i} lang="ar">دليل</span>, part] : [part]))}
          </p>
          <button type="button" className="nx-btn main" onClick={choose}>{t('Choose a lecture')}</button>
          <p className="nx-dl-ai">{t('Dalil is AI and can make mistakes. Check the line it shows you.')}</p>
        </div>
      </div>
    );
  }
  return (
    <div className="nx-main">
      {lectureId ? (
        <DalilTutor key={lectureId} lectureId={lectureId} state={dalil.data} onChange={() => pick('')} />
      ) : (
        <div className="nx-dl-room">
          <div className="nx-dl-arch"><Dalil holds="star" size={170} /></div>
          <h1>{t('Tutor')}</h1>
          <p className="nx-dl-sub">{t('Choose a lecture or one of your files. The tutor answers from its slides.')}</p>
          <div style={{ width: '100%', maxWidth: 700, textAlign: 'start' }}>
            <Picker value={lectureId} onPick={pick} />
          </div>
        </div>
      )}
    </div>
  );
}

/** The room (no question yet) and the open book (the answer, with the lecture page beside it). */
function DalilTutor({ lectureId, state, onChange }: { lectureId: string; state: DalilState; onChange: () => void }) {
  const { t, tf, date } = usePrefs();
  const lecture = useChatLecture(lectureId, false);
  const api = '/education/student';
  const w = usePageWriter(api);
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [session, setSession] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [turn, setTurn] = useState(-1); // which answer of the chat is open; -1: the newest
  const [mode, setMode] = useState('DIRECT');
  const [level, setLevel] = useState<number | null>(null);
  const [modesOpen, setModesOpen] = useState(false);
  const [earlier, setEarlier] = useState(false);
  const [asked, setAsked] = useState('');
  // a question from "What is in the way?" waits in the box: the student still presses send
  const [text, setText] = useState(() => new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('ask') ?? '');
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState('');
  const [quote, setQuote] = useState<Quote | null>(() => takePending(lectureId));
  const [quoted, setQuoted] = useState(false); // the question being answered is about a selected part
  const [drawn, setDrawn] = useState(false); // "Draw it for me" in the room
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState<BookPage | null>(null);
  const [slide, setSlide] = useState<number | null>(null);
  const [doc, setDoc] = useState<SavedQuote | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const own = lecture.data ? !lecture.data.course_id : false;

  const open = async (id: string) => {
    const chat = await apiFetch<ChatSession & { messages: Message[] }>(`${api}/tutor/${id}`);
    setSession(chat);
    setMode(chat.mode);
    setLevel(chat.level);
    setMessages(chat.messages);
    setTurn(-1);
  };
  const loadSessions = () =>
    apiFetch<ChatSession[]>(`${api}/lectures/${lectureId}/tutor`).then((list) => {
      setSessions(list);
      return list;
    });
  useEffect(() => {
    loadSessions()
      .then((list) => (list.length ? open(list[0].session_id) : undefined))
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lectureId]);
  useEffect(() => {
    if (quote && !loading) input.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loading]);

  const answers = messages.filter((m) => m.sender === 'TUTOR');
  const shown = answers.length ? answers[turn < 0 ? answers.length - 1 : turn] : null;
  const question = shown ? messages[messages.indexOf(shown) - 1] : null;

  // the lecture side of the book: the page the server picked, and the lit line only if the server found it
  useEffect(() => {
    setPage(null);
    if (!session || !shown) return;
    apiFetch<BookPage>(`${api}/tutor/${session.session_id}/answers/${shown.message_id}/page`).then(setPage, () =>
      setPage({ found: true, page: null, title: null, text: null, lit: null }),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.session_id, shown?.message_id]);

  const newChat = (nextMode: string, nextLevel: number | null) => {
    setMode(nextMode);
    setLevel(nextLevel);
    setSession(null); // a new chat with the new mode or level
    setMessages([]);
  };

  const ask = async (words: string) => {
    const q = words.trim();
    if (!q || asked) return;
    setAsked(q);
    setText('');
    setError('');
    setEarlier(false);
    try {
      let id = session?.session_id ?? '';
      if (!id) {
        const made = await apiFetch<ChatSession>(`${api}/lectures/${lectureId}/tutor`, {
          method: 'POST',
          body: JSON.stringify(state.levels && level ? { mode, level } : { mode }),
        });
        id = made.session_id;
        setSession(made);
      }
      const about = quote && { text: quote.text, content_id: quote.content_id, message_id: quote.message_id };
      setQuoted(Boolean(quote));
      const started = await apiFetch<Job>(`${api}/tutor/${id}/messages`, { method: 'POST', body: JSON.stringify({ text: q, quote: about, ...w.body() }) });
      setQuote(null);
      setJob(started);
      await waitForJob(started.job_id, setJob);
      await open(id);
      void loadSessions();
    } catch (err: any) {
      setError(err.message);
      setText(q); // nothing was saved, so it can be sent again
    } finally {
      setJob(null);
      setAsked('');
    }
  };
  const send = (e: FormEvent) => {
    e.preventDefault();
    void ask(text);
  };
  const remove = async (id: string) => {
    await apiFetch(`${api}/tutor/${id}`, { method: 'DELETE' });
    const list = await loadSessions();
    if (session?.session_id === id) {
      if (list.length) await open(list[0].session_id);
      else newChat(mode, level);
    }
  };

  const title = lecture.data ? `${lecture.data.course_id ? `${t('Lecture')} ${lecture.data.sequence}, ` : ''}${lecture.data.title}` : '';
  const box = (placeholder: string) => (
    <>
      {quote && <QuoteBox quote={quote} onRemove={() => setQuote(null)} />}
      <form className="nx-dl-box" onSubmit={send}>
        <input
          ref={input}
          dir="auto"
          aria-label={t('Your question')}
          placeholder={placeholder}
          maxLength={2000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={loading || Boolean(asked)}
        />
        <button type="submit" aria-label={t('Ask')} disabled={loading || Boolean(asked) || !text.trim()}>
          <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M4 10h12M11 5l5 5-5 5" /></svg>
        </button>
      </form>
      <WriterSwitch w={w} />
    </>
  );
  const earlierList = (
    <div className="nx-dl-earlier">
      <button type="button" className="nx-link" aria-expanded={earlier} onClick={() => setEarlier(!earlier)}>{t('Earlier pages')}</button>
      {earlier && (
        <div className="nx-card nx-stack" style={{ gap: 6 }}>
          {answers.length > 1 && (
            <ol className="nx-dl-turns">
              {answers.map((a, i) => (
                <li key={a.message_id}>
                  <button type="button" className="nx-link" aria-current={a === shown} onClick={() => { setTurn(i); setEarlier(false); }}>
                    <bdi>{messages[messages.indexOf(a) - 1]?.text ?? ''}</bdi>
                  </button>
                </li>
              ))}
            </ol>
          )}
          {sessions.length === 0 && <p className="nx-muted">{t('No earlier chats yet.')}</p>}
          <ul className="nx-dl-turns">
            {sessions.map((s) => (
              <li key={s.session_id} className="nx-split">
                <button type="button" className="nx-link" aria-current={s.session_id === session?.session_id} onClick={() => { void open(s.session_id); setEarlier(false); }}>
                  {t('Chat from {date}').replace('{date}', date(s.started_at))}
                </button>
                <button type="button" className="nx-btn quiet" onClick={() => void remove(s.session_id)}>{t('Delete')}</button>
              </li>
            ))}
          </ul>
          <button type="button" className="nx-link" onClick={() => { newChat(mode, level); setEarlier(false); }}>{t('New chat')}</button>
        </div>
      )}
    </div>
  );
  const helpLink = (
    <div className="nx-dl-modes">
      <button type="button" className="nx-link" aria-expanded={modesOpen} onClick={() => setModesOpen(!modesOpen)}>{t('How should Dalil help?')}</button>
      {modesOpen && (
        <div className="nx-modes" role="group" aria-label={t('How should Dalil help?')}>
          {MODES.map((m) => (
            <button key={m.id} type="button" aria-pressed={mode === m.id} disabled={Boolean(asked)} onClick={() => m.id !== mode && newChat(m.id, level)}>
              <span>{t(m.name)}</span>
              <span className="nx-tiny nx-muted" style={{ fontWeight: 400 }}>{t(m.sub)}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );

  if (loading) return <Loading />;

  // waiting: the real steps from the backend, with Dalil and the open book
  if (asked) {
    return (
      <div className="nx-dl-wait" aria-live="polite">
        <Dalil holds={quoted ? 'selected-part' : 'find'} size={150} />
        <p className="nx-dl-asked" dir="auto">{asked}</p>
        {job ? <PencilJob job={job} title={t('Dalil is looking in the lecture')} /> : <Loading />}
      </div>
    );
  }

  // the room: no answer yet in this chat
  if (!shown) {
    // "Draw it for me" only when the checked list has a drawing for this lecture (matched by its title, as the timer
    // and "What is in the way?" do). No drawing: no button.
    const drawing = !own && lecture.data ? sketchFor(lecture.data.title) : null;
    return (
      <div className="nx-dl-room">
        <div className="nx-dl-arch"><Dalil holds={drawn && drawing ? 'draw' : quote ? 'selected-part' : 'star'} size={170} /></div>
        <h1>{t(state.levels ? 'How well do you know this lecture?' : 'Ask about this lecture')}</h1>
        <p className="nx-dl-sub">
          <bdi>{t('I’m Dalil.')} {title}.</bdi>{' '}
          <button type="button" className="nx-link" onClick={onChange}>{t('Change')}</button>
        </p>
        {state.levels && (
          <>
            <div className="nx-dl-levels" role="group" aria-label={t('How well do you know this lecture?')}>
              {LEVEL_NAMES.map((name, i) => (
                <button key={name} type="button" aria-pressed={level === i + 1} onClick={() => newChat(mode, level === i + 1 ? null : i + 1)}>
                  <LevelBook level={i + 1} />
                  {t(name)}
                </button>
              ))}
            </div>
            <p className="nx-dl-sub nx-small">{t('Dalil explains at your level. Only you can see this.')}</p>
          </>
        )}
        <PageError w={w} error={error} />
        {box(t(own ? 'Ask about this file' : 'Ask about this lecture'))}
        {helpLink}
        <div className="nx-dl-chips">
          <button type="button" onClick={() => void ask(text.trim() ? `${text.trim()}\n\n${t('Explain it simply.')}` : t('Explain the main idea of this lecture simply.'))}>
            {t('Explain it simply')}
          </button>
          {drawing && (
            <button type="button" aria-expanded={drawn} onClick={() => setDrawn(!drawn)}>{t('Draw it for me')}</button>
          )}
          <a href={href('practice', lectureId)}>{t('Test me')}</a>
          <a href={href('material')}>{t('Summarise my file')}</a>
        </div>
        {drawn && drawing && lecture.data && (
          <figure className="nx-st-drawing nx-dl-drawing">
            <div aria-hidden="true" dangerouslySetInnerHTML={{ __html: drawing.replace(/#0F172A/gi, 'currentColor') }} />
            <figcaption dir="auto">{lecture.data.title}. {t('A drawing from the checked set.')}</figcaption>
          </figure>
        )}
        {!own && <a className="nx-link" href={href('stuck', lectureId)}>{t('What is in the way?')}</a>}
        {sessions.length > 0 && earlierList}
        <p className="nx-dl-ai">{t('Dalil is AI and can make mistakes. Check the line it shows you.')}</p>
      </div>
    );
  }

  // the open book
  const lit = page?.lit && page.text?.includes(page.lit) ? page.lit : null;
  const [before, after] = lit && page?.text ? [page.text.slice(0, page.text.indexOf(lit)), page.text.slice(page.text.indexOf(lit) + lit.length)] : [page?.text ?? '', ''];
  return (
    <WithSlide slide={slide} doc={doc} lecture={lecture.data} onSlide={setSlide} onClose={() => { setSlide(null); setDoc(null); }}>
      <div className="nx-dl-book">
        {/* "I can't find it": Dalil is shown once, inside the book with the closed book */}
        {page?.found !== false && <><div className="nx-dl-peek"><Dalil holds="behind-book" size={196} /></div><span className="nx-dl-paw" aria-hidden="true" /><span className="nx-dl-paw nx-dl-paw2" aria-hidden="true" /></>}
        <div className="nx-dl-cover">
          <div className="nx-dl-pages">
            <section className="nx-dl-left">
              <p className="nx-dl-label">{t('You asked')}</p>
              {question?.quote && (
                <div className="nx-dl-quoted">
                  <Dalil holds="selected-part" size={56} />
                  <p className="nx-faint"><bdi>“{question.quote.text.length > 160 ? `${question.quote.text.slice(0, 160)}…` : question.quote.text}”</bdi></p>
                </div>
              )}
              <h1 dir="auto">{question?.text}</h1>
              {page?.found === false ? (
                // nothing from the lecture answers it: one plain sentence, no general teaching and no guessed topic
                // in the language of the question, whatever the page language is (Maya, 2 January 2027)
                <p className="nx-dl-nf">
                  <strong dir="auto">
                    {(() => {
                      const key = own || !lecture.data ? 'I can’t find this in your file, so I won’t guess.' : 'I can’t find this in lecture {n}, so I won’t guess.';
                      const said = isArabic(question?.text) ? (AR_UPDATE[key] ?? key) : key;
                      return said.replace('{n}', String(lecture.data?.sequence ?? ''));
                    })()}
                  </strong>
                  <WriterTag writer={shown.writer} />
                </p>
              ) : (
              <ReadMode line={false} onAsk={(q) => { setQuote(q); input.current?.focus(); }}>
                <Quotable from={t('Tutor answer')} messageId={shown.message_id}>
                  <div dir="auto"><Answer text={shown.text} onSlide={(n) => { setDoc(null); setSlide(n); }} current={slide} /></div>
                  <WriterTag writer={shown.writer} />
                </Quotable>
              </ReadMode>
              )}
              <Sources quote={shown.quote} own={own} slide={slide} doc={doc} onDoc={(q) => { setSlide(null); setDoc(q); }} onSlide={(n) => { setDoc(null); setSlide(n); }} />
              {page?.found !== false ? (
                <p>
                  <button type="button" className="nx-link" onClick={() => void ask(t('Say it simpler.'))}>{t('Say it simpler')}</button>{' '}
                  {t('or')}{' '}
                  <a href={href('practice', lectureId)}>{t('test me on it')}</a>
                </p>
              ) : (
                <div className="nx-actions">
                  <button type="button" className="nx-btn" onClick={onChange}>{t('Another lecture')}</button>
                </div>
              )}
              <p className="nx-dl-unchecked">{t('No person has checked this answer.')}</p>
            </section>
            <section className="nx-dl-right">
              {!page ? (
                <Loading />
              ) : !page.found ? (
                <div className="nx-dl-none">
                  <Dalil holds="not-found" size={170} />
                  <p>{t('No line in this lecture answers it.')}</p>
                </div>
              ) : page.page === null ? (
                <p className="nx-muted">{t('This answer cites no page of the lecture.')}</p>
              ) : (
                <>
                  <p className="nx-dl-label">
                    {(own ? t('Your file, page {page}') : t('Your lecture, page {page}')).replace('{page}', String(page.page))}
                    {!lit && <> · {t('From this page')}</>}
                  </p>
                  {page.title && <h2 dir="auto">{page.title}</h2>}
                  <p className="nx-dl-text" dir="auto">
                    {before}
                    {lit && <mark>{lit}</mark>}
                    {after}
                  </p>
                  <button type="button" className="nx-link" onClick={() => { setDoc(null); setSlide(page.page); }}>{tf('slide', { n: page.page })}</button>
                </>
              )}
            </section>
          </div>
        </div>
        <PageError w={w} error={error} />
        <div className="nx-dl-under">
          {box(t('Turn the page with a new question'))}
          {helpLink}
          {earlierList}
          <p className="nx-dl-ai">{t(own ? 'No person checks these answers, so open the page to be sure. Only you can see this chat.' : 'No person checks these answers, so open the slide to be sure. Only you can see this chat.')} {t('Select any part of an answer to ask about it.')}</p>
        </div>
      </div>
    </WithSlide>
  );
}

/** What the tutor itself labels "Additional teaching:" (the prompt asks for that label) is shown under
 * "Not from your lecture" (Maya, 2 January 2027). An addition without the label is only reported, never guessed. */
export const EXTRA_LABEL = /^\s*(?:\*\*)?\s*(?:Additional teaching|شرح إضافي|تعليم إضافي)\s*:\s*(?:\*\*)?\s*/i;

// the label can also come after a sentence in the middle of a paragraph (gemini, 2 January 2027)
const INLINE_LABEL = /([.!?\u061f\]])[ \t]+(?=(?:\*\*)?\s*(?:Additional teaching|شرح إضافي|تعليم إضافي)\s*:)/gi;

export function answerGroups(text: string): { cited: boolean; text: string }[] {
  const groups: { cited: boolean; text: string }[] = [];
  text.replace(INLINE_LABEL, '$1\n\n').split(/\n{2,}/).forEach((p) => {
    const cited = !EXTRA_LABEL.test(p);
    const shown = cited ? p : p.replace(EXTRA_LABEL, '');
    const last = groups[groups.length - 1];
    if (last && last.cited === cited) last.text += `\n\n${shown}`;
    else groups.push({ cited, text: shown });
  });
  return groups;
}

function Answer({ text, onSlide, current }: { text: string; onSlide: (n: number) => void; current: number | null }) {
  const groups = answerGroups(text);
  return (
    <div className="nx-stack" style={{ gap: 10, minWidth: 0, flex: 1 }}>
      {groups.map((g, i) =>
        g.cited ? (
          <AiText key={i} text={g.text} onSlide={onSlide} current={current ?? undefined} />
        ) : (
          <AdditionalTeaching key={i}>
            <AiText text={g.text} />
          </AdditionalTeaching>
        ),
      )}
    </div>
  );
}

/** The tutor's chat about one lecture. For a professor (their own course): no study modes, same rules. */
export function Chat({ lectureId, professor = false }: { lectureId: string; professor?: boolean }) {
  const { t, tf } = usePrefs();
  const lecture = useChatLecture(lectureId, professor);
  const api = professor ? '/education/professor' : '/education/student';
  const w = usePageWriter(api);
  const [mode, setMode] = useState('DIRECT');
  const [sessionId, setSessionId] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [asked, setAsked] = useState('');
  const [text, setText] = useState('');
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState('');
  const [slide, setSlide] = useState<number | null>(null);
  const [doc, setDoc] = useState<SavedQuote | null>(null);
  const [quote, setQuote] = useState<Quote | null>(() => takePending(lectureId));
  const [loading, setLoading] = useState(true);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const own = lecture.data ? !lecture.data.course_id : false;
  const pick = (q: Quote) => {
    setQuote(q);
    input.current?.focus();
  };
  useEffect(() => {
    if (quote && !loading) input.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loading]);

  const open = async (id: string) => {
    const chat = await apiFetch<{ mode: string; messages: Message[] }>(`${api}/tutor/${id}`);
    setSessionId(id);
    setMode(chat.mode);
    setMessages(chat.messages);
  };
  useEffect(() => {
    apiFetch<{ session_id: string }[]>(`${api}/lectures/${lectureId}/tutor`)
      .then((list) => (list.length ? open(list[0].session_id) : undefined))
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lectureId]);
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' });
  }, [messages, asked]);

  const changeMode = (next: string) => {
    if (next === mode) return;
    setMode(next);
    setSessionId(''); // a new chat in the new mode
    setMessages([]);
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
        id = (await apiFetch<{ session_id: string }>(`${api}/lectures/${lectureId}/tutor`, { method: 'POST', body: JSON.stringify({ mode }) })).session_id;
        setSessionId(id);
      }
      const about = quote && { text: quote.text, content_id: quote.content_id, message_id: quote.message_id };
      const started = await apiFetch<Job>(`${api}/tutor/${id}/messages`, { method: 'POST', body: JSON.stringify({ text: question, quote: about, ...w.body() }) });
      setQuote(null);
      setJob(started);
      await waitForJob(started.job_id, setJob);
      await open(id);
    } catch (err: any) {
      setError(err.message);
      setText(question); // nothing was saved, so it can be sent again
    } finally {
      setJob(null);
      setAsked('');
    }
  };

  const cited = [...new Set(messages.flatMap((m) => m.slides))].sort((a, b) => a - b);

  return (
    <WithSlide slide={slide} doc={doc} lecture={lecture.data} onSlide={setSlide} onClose={() => { setSlide(null); setDoc(null); }}>
      {!professor && (
      <div className="nx-stack" style={{ gap: 8 }}>
        <span className="nx-label">{t('How should the tutor answer?')}</span>
        <div className="nx-modes" role="group" aria-label={t('How should the tutor answer?')}>
          {MODES.map((m) => (
            <button key={m.id} type="button" aria-pressed={mode === m.id} disabled={Boolean(asked)} onClick={() => changeMode(m.id)} style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', padding: '6px 16px', lineHeight: 1.3 }}>
              <span>{t(m.name)}</span>
              <span className="nx-tiny nx-muted" style={{ fontWeight: 400 }}>{t(m.sub)}</span>
            </button>
          ))}
        </div>
      </div>
      )}

      <section className="nx-card nx-chat" aria-live="polite" style={{ minHeight: 260 }}>
        {loading && <Loading />}
        {!loading && messages.length === 0 && !asked && (
          <p className="nx-muted">{t(own ? 'Ask about this file' : 'Ask about this lecture')}</p>
        )}
        <ReadMode line={false} onAsk={pick}>
          {messages.map((m) =>
            m.sender !== 'TUTOR' ? (
              <div key={m.message_id} className="nx-bubble-me" dir="auto">
                {m.quote && <div className="nx-faint" style={{ marginBottom: 4 }}><bdi>“{m.quote.text.length > 160 ? `${m.quote.text.slice(0, 160)}…` : m.quote.text}”</bdi></div>}
                {m.text}
              </div>
            ) : (
              <div key={m.message_id} className="nx-bubble-ai">
                <PencilN size={26} />
                <div className="nx-stack" style={{ gap: 8, minWidth: 0, flex: 1 }}>
                  <Quotable from={t('Tutor answer')} messageId={m.message_id}>
                    <Answer text={m.text} onSlide={(n) => { setDoc(null); setSlide(n); }} current={slide} />
                  </Quotable>
                  <WriterTag writer={m.writer} />
                  <Sources quote={m.quote} own={own} slide={slide} doc={doc} onDoc={(q) => { setSlide(null); setDoc(q); }} onSlide={(n) => { setDoc(null); setSlide(n); }} />
                </div>
              </div>
            ),
          )}
        </ReadMode>
        {asked && (
          <>
            <div className="nx-bubble-me" dir="auto">{asked}</div>
            {job ? <PencilJob job={job} title={t('Writing')} /> : <Loading />}
          </>
        )}
        <div ref={end} />
      </section>

      {cited.length > 0 && (
        <div className="nx-actions" aria-label={t('Slides in this chat')} style={{ gap: 6 }}>
          <span className="nx-small nx-muted">{t('Slides in this chat')}:</span>
          {cited.map((n) => (
            <button key={n} type="button" className={`nx-chip${slide === n ? ' on' : ''}`} onClick={() => setSlide(n)}>
              [{tf('slide', { n })}]
            </button>
          ))}
        </div>
      )}

      <PageError w={w} error={error} />
      {quote && <QuoteBox quote={quote} onRemove={() => setQuote(null)} />}
      <form onSubmit={send} style={{ display: 'flex', gap: 10 }}>
        <input
          ref={input}
          className="nx-input"
          dir="auto"
          aria-label={t('Your question')}
          placeholder={t(messages.length ? 'Ask' : 'Ask your first question')}
          maxLength={2000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={loading}
        />
        <button type="submit" className="nx-btn main" disabled={loading || Boolean(asked) || !text.trim()}>
          {t('Ask')}
        </button>
      </form>
      <WriterSwitch w={w} />
      <p className="nx-ai-line">
        {t(own ? 'No person checks these answers, so open the page to be sure. Only you can see this chat.' : 'No person checks these answers, so open the slide to be sure. Only you can see this chat.')}{' '}
        {t('Select any part of an answer to ask about it.')}
      </p>
    </WithSlide>
  );
}

/** Under an answer about a selected part: the text it came from, [Summary] or [Explanation], and its slides. A part of
 * a tutor answer has only the slide chips. */
function Sources({ quote, own, slide, doc, onDoc, onSlide }: {
  quote?: SavedQuote | null;
  own: boolean;
  slide: number | null;
  doc: SavedQuote | null;
  onDoc: (q: SavedQuote) => void;
  onSlide: (n: number) => void;
}) {
  const { t, tf } = usePrefs();
  if (!quote) return null;
  const fromText = quote.kind !== 'ANSWER' && quote.content_id;
  return (
    <div className="nx-actions" style={{ gap: 6 }}>
      {fromText && (
        <button type="button" className={`nx-chip${doc?.content_id === quote.content_id && doc?.text === quote.text ? ' on' : ''}`} onClick={() => onDoc(quote)}>
          {t(quote.kind === 'EXPLANATION' ? '[Explanation]' : '[Summary]')}
        </button>
      )}
      {quote.slides.map((n) => (
        <button key={n} type="button" className={`nx-chip${slide === n ? ' on' : ''}`} onClick={() => onSlide(n)}>
          [{own ? `${t('Page')} ${n}` : tf('slide', { n })}]
        </button>
      ))}
    </div>
  );
}

// ---------- practice quiz: choosing ----------

export function PracticeSetup({ lectureId, topic: startTopic }: { lectureId: string; topic: string }) {
  const { t, count } = usePrefs();
  const { progress } = useStudent();
  const [cover, setCover] = useState<'all' | 'topic'>(startTopic ? 'topic' : 'all');
  const [topic, setTopic] = useState(startTopic);
  const [n, setN] = useState(5);
  const [job, setJob] = useState<Job | null>(null);
  const { busy, error, run } = useAction();
  const w = usePageWriter('/education/student');
  const lecture = useLecture(lectureId || null);
  useLectureMenu(lecture.data);
  const own = lecture.data ? !lecture.data.course_id : false;
  const weak = (progress?.review ?? []).filter((r) => r.lecture_id === lectureId).map((r) => r.topic);

  useEffect(() => {
    currentJob('MAKE_QUIZ', 'PRACTICE_QUIZ').then((open) => {
      if (!open) return;
      setJob(open);
      void run('make', async () => {
        const made = await waitForJob(open.job_id, setJob).finally(() => setJob(null));
        go('quiz', made.quiz_id);
      });
    }, () => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const make = () =>
    run('make', async () => {
      const started = await apiFetch<Job>(`/education/student/lectures/${lectureId}/quizzes`, {
        method: 'POST',
        body: JSON.stringify({ questions: n, topic: cover === 'topic' && topic.trim() ? topic.trim() : null, ...w.body() }),
      });
      setJob(started);
      const made = await waitForJob(started.job_id, setJob).finally(() => setJob(null));
      go('quiz', made.quiz_id);
    });

  if (job) {
    return (
      <div className="nx-main narrow">
        <PencilJob job={job} title={t('Writing your questions')} note={t('3 questions take about a minute, and more take longer. You can leave this page.')} />
      </div>
    );
  }

  return (
    <div className="nx-main narrow">
      <div>
        <h1>{t('Practice quiz')}</h1>
        <p className="nx-muted">{t('Only you can see your answers and your result.')}</p>
      </div>
      <section className="nx-card nx-stack">
        <h2>{t('What do you want to practise?')}</h2>
        <Picker value={lectureId} onPick={(id) => (window.location.hash = id ? href('practice', id) : href('practice'))} />
      </section>
      <section className="nx-card nx-stack">
        <h2>{t('What should it cover?')}</h2>
        <div className="nx-seg" role="group" aria-label={t('What should it cover?')}>
          <button type="button" aria-pressed={cover === 'all'} onClick={() => setCover('all')}>
            {t(own ? 'The whole file' : 'The whole lecture')}
          </button>
          <button type="button" aria-pressed={cover === 'topic'} onClick={() => setCover('topic')}>
            {t('One topic')}
          </button>
        </div>
        {cover === 'topic' && (
          <div className="nx-field">
            <label htmlFor="nx-topic">{t('Topic')}</label>
            <input id="nx-topic" className="nx-input" dir="auto" maxLength={200} placeholder={t('For example: recall')} value={topic} onChange={(e) => setTopic(e.target.value)} />
            <span className="nx-help">{t(own ? 'It must be in your file.' : 'It must be in this lecture’s slides.')}</span>
            {weak.length > 0 && (
              <div className="nx-actions" style={{ gap: 6 }}>
                {weak.map((w) => (
                  <button key={w} type="button" className="nx-chip" onClick={() => setTopic(w)}>
                    <bdi>{w}</bdi>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </section>
      <section className="nx-card nx-stack">
        <h2>{t('How many questions?')}</h2>
        <div className="nx-actions">
          <button type="button" className="nx-btn" aria-label={t('One question less')} disabled={n <= 3} onClick={() => setN(n - 1)}>
            −
          </button>
          <output aria-live="polite" style={{ fontFamily: 'Cairo', fontWeight: 700, fontSize: 26, minWidth: 40, textAlign: 'center' }}>
            {n}
          </output>
          <button type="button" className="nx-btn" aria-label={t('One question more')} disabled={n >= 15} onClick={() => setN(n + 1)}>
            +
          </button>
          <span className="nx-muted nx-small">{t('From 3 to 15')}</span>
        </div>
      </section>
      <PageError w={w} error={error} />
      <div className="nx-actions">
        <button type="button" className="nx-btn main" disabled={!lectureId || busy !== '' || (cover === 'topic' && !topic.trim())} onClick={make}>
          {t('Make my quiz')}
        </button>
        <span className="nx-muted nx-small">{count(n, 'question')}</span>
        <WriterSwitch w={w} />
      </div>
      <p className="nx-ai-line">
        {t(own ? '3 questions take about a minute, and more take longer. AI writes them from your file, and no person checks them.' : '3 questions take about a minute, and more take longer. AI writes them from the slides, and no person checks them.')}
      </p>
    </div>
  );
}

// ---------- practice quiz: answering ----------

interface QuizData {
  quiz_id: string;
  lecture_id: string;
  writer?: string | null;
  questions: { question_id: string; position: number; prompt: string; options: { option_id: string; text: string }[] }[];
}

/** A saved choice. Before Finish the server says nothing about whether it is right (step 4, Maya 2027-01-02). */
interface Saved {
  question_id: string;
  selected_option_id: string;
}

/** In the results list: the pencil's ring alone, stretched around the answer's text, so it never covers another
 * option. Decoration only: "Right answer" is said in words for screen readers. */
function RingAround() {
  return (
    <svg className="nx-qz-circle fit" viewBox="4 2 146 70" preserveAspectRatio="none" aria-hidden="true">
      <path className="ring" d="M104 9C50 2 8 18 10 40C14 66 130 70 142 40C148 20 110 10 70 12" pathLength={1} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** The score as pencil strokes, five to a bundle, with the number in words beside it. */
function Strokes({ n }: { n: number }) {
  if (n === 0) return null;
  const marks = Array.from({ length: n }, (_, i) => i);
  return (
    <svg viewBox={`0 0 ${n * 11 + 14} 40`} width={n * 11 + 14} height={36} aria-hidden="true" fill="none" stroke="currentColor" strokeWidth={5} strokeLinecap="round">
      <path d={marks.map((i) => (i % 5 === 4 ? `M${(i - 4) * 11 + 2} 28L${(i - 1) * 11 + 14} 12` : `M${i * 11 + 8 - (i % 2)} 6L${i * 11 + 6} 35`)).join('')} />
    </svg>
  );
}

export function QuizTake({ quizId }: { quizId: string }) {
  const { t, tf } = usePrefs();
  const quiz = useLoad<QuizData>(`/education/student/quizzes/${quizId}`);
  const [attemptId, setAttemptId] = useState('');
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const [at, setAt] = useState(0);
  const [empty, setEmpty] = useState<number[]>([]);
  // the choices saved before the page was closed; used once, to open the first question without an answer
  const [restored, setRestored] = useState<Record<string, string> | null>(null);
  const { busy, error, run } = useAction();
  const lecture = useLecture(quiz.data?.lecture_id ?? null);
  useLectureMenu(lecture.data);
  const moved = useRef(false);

  useEffect(() => {
    apiFetch<{ attempt_id: string }>(`/education/student/quizzes/${quizId}/attempts`, { method: 'POST' }).then(
      (a) => {
        setAttemptId(a.attempt_id);
        // the choices saved before the page was closed are still there, and can still change
        apiFetch<Saved[]>(`/education/student/attempts/${a.attempt_id}/checked`).then(
          (list) => {
            const saved = Object.fromEntries(list.map((c) => [c.question_id, c.selected_option_id]));
            setChosen((now) => ({ ...saved, ...now }));
            setRestored(saved);
          },
          () => {},
        );
      },
      () => {},
    );
  }, [quizId]);

  // coming back: open the first question that had no answer yet (only once, and only with saved choices)
  useEffect(() => {
    if (moved.current || !quiz.data || !restored) return;
    moved.current = true;
    if (!Object.keys(restored).length) return;
    const next = quiz.data.questions.findIndex((x) => !restored[x.question_id]);
    setAt(next < 0 ? quiz.data.questions.length - 1 : next);
  }, [quiz.data, restored]);

  if (quiz.error) return <div className="nx-main"><Failed text={quiz.error} onRetry={quiz.reload} /></div>;
  if (!quiz.data) return <div className="nx-main"><Loading /></div>;
  const questions = quiz.data.questions;
  const q = questions[at];
  const last = at === questions.length - 1;
  const own = lecture.data ? !lecture.data.course_id : false;
  const mine = chosen[q.question_id];

  // the server only saves the choice; whether it is right is shown after Finish
  const choose = (optionId: string) =>
    run('save', async () => {
      const c = await apiFetch<Saved>(`/education/student/attempts/${attemptId}/check`, {
        method: 'POST',
        body: JSON.stringify({ question_id: q.question_id, option_id: optionId }),
      });
      setChosen((was) => ({ ...was, [c.question_id]: c.selected_option_id }));
      setEmpty((was) => was.filter((n) => n !== q.position));
    });

  const finish = () => {
    const missing = questions.filter((x) => !chosen[x.question_id]).map((x) => x.position);
    setEmpty(missing);
    if (missing.length) return; // Finish refuses and names the empty questions
    run('submit', async () => {
      await apiFetch(`/education/student/attempts/${attemptId}/submit`, {
        method: 'POST',
        body: JSON.stringify({ answers: Object.entries(chosen).map(([question_id, option_id]) => ({ question_id, option_id })) }),
      });
      progressChanged();
      go('result', attemptId);
    });
  };

  return (
    <div className="nx-main">
      <div className="nx-split">
        <div>
          <h1>{tf('question', { n: at + 1, of: questions.length })}</h1>
          <p className="nx-muted" dir="auto">{lecture.data?.title} <WriterTag writer={quiz.data?.writer} /></p>
        </div>
        <span className="nx-muted nx-small" aria-live="polite">
          {tf('ofTotal', { n: Object.keys(chosen).length, of: questions.length })} {t('answered')}
        </span>
      </div>
      <section className="nx-qz-sheet">
        <fieldset className="nx-qz-q">
          <legend>
            <AiInline text={q.prompt} />
          </legend>
          {q.options.map((o) => (
            <button
              key={o.option_id}
              type="button"
              className={`nx-qz-o${mine === o.option_id ? ' mine' : ''}`}
              aria-pressed={mine === o.option_id}
              disabled={!attemptId || busy !== ''}
              onClick={() => choose(o.option_id)}
            >
              <AiInline text={o.text} />
            </button>
          ))}
        </fieldset>
        <p className="nx-muted nx-small nx-qz-note">{t('You can change your answer until you press Finish. The answers come after Finish.')}</p>
      </section>
      {empty.length > 0 && (
        <div className="nx-msg" role="alert">
          <p>{tf('notAnswered', { list: empty.join(', ') })}</p>
          <div className="nx-actions">
            {empty.map((n) => (
              <button key={n} type="button" className="nx-btn" onClick={() => setAt(n - 1)}>
                {tf('question', { n, of: questions.length })}
              </button>
            ))}
          </div>
        </div>
      )}
      <ErrorLine text={error} />
      <div className="nx-split">
        <span className="nx-muted nx-small">{t(own ? 'AI wrote these questions from your file, and no person checked them.' : 'AI wrote these questions and no person checked them. Only you can see your answers.')}</span>
        <div className="nx-actions">
          {at > 0 && (
            <button type="button" className="nx-btn" onClick={() => setAt(at - 1)}>
              {t('Back')}
            </button>
          )}
          {!last && (
            <button type="button" className="nx-btn main" onClick={() => setAt(at + 1)}>
              {t('Next question')}
            </button>
          )}
          {last && (
            <button type="button" className="nx-btn main" disabled={!attemptId || busy !== ''} onClick={finish}>
              {t('Finish and see results')}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

/** One line of AI text with a formula in it, kept in its own direction. */
function AiInline({ text }: { text: string }) {
  return (
    <span dir="auto" style={{ display: 'block' }}>
      <AiText text={text} />
    </span>
  );
}

// ---------- practice quiz: result ----------

interface Result {
  attempt_id: string;
  quiz_id: string;
  score: number;
  max_score: number;
  items: {
    question_id: string;
    position: number;
    prompt: string;
    options: { option_id: string; text: string; why_wrong: string | null }[];
    selected_option_id: string;
    correct_option_id: string;
    correct: boolean;
    why_right: string;
    explanation: string;
    slides: number[];
    concept: string | null;
  }[];
  revision: {
    concept: string;
    answered: number;
    correct: number;
    read_again: { content_id: string; content_type: string; title: string | null; section: string | null }[];
    message: string | null;
  }[];
  concepts?: { concept: string; answered: number; correct: number; weak: boolean }[];
}

/** The circles are drawn when the question comes into view; with reduced motion they are simply there. */
function useSeen<T extends Element>() {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || seen) return;
    if (typeof IntersectionObserver === 'undefined') {
      setSeen(true);
      return;
    }
    const watch = new IntersectionObserver((list) => {
      if (list.some((e) => e.isIntersecting)) {
        setSeen(true);
        watch.disconnect();
      }
    }, { threshold: 0.3 });
    watch.observe(el);
    return () => watch.disconnect();
  }, [seen]);
  return { ref, seen };
}

function ResultItem({ q, slide, onSlide }: { q: Result['items'][number]; slide: number | null; onSlide: (n: number) => void }) {
  const { t } = usePrefs();
  const { ref, seen } = useSeen<HTMLLIElement>();
  const others = q.options.filter((o) => o.option_id !== q.correct_option_id && o.why_wrong);
  // a small drawing beside the reason only when the checked set has one for this concept
  const sketch = q.concept ? sketchFor(q.concept) : null;
  return (
    <li ref={ref} className={`nx-qz-item ${seen ? 'nx-qz-seen' : 'nx-qz-wait'}`}>
      <span className="nx-qz-n">{q.position}</span>
      <div className="nx-stack" style={{ gap: 10, minWidth: 0 }}>
        <div className="nx-split" style={{ alignItems: 'flex-start' }}>
          <h3 style={{ margin: 0, flex: '1 1 320px' }}><AiInline text={q.prompt} /></h3>
          <strong className={q.correct ? 'nx-right' : 'nx-wrong'}>
            {q.correct && (
              <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" style={{ marginInlineEnd: 6, verticalAlign: '-2px' }}>
                <path d="M3 8.5L6.5 12L13 4.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            )}
            {t(q.correct ? 'Right' : 'Not quite')}
          </strong>
        </div>
        <ul className="nx-qz-all">
          {q.options.map((o) => {
            const right = o.option_id === q.correct_option_id;
            const mine = o.option_id === q.selected_option_id;
            return (
              <li key={o.option_id} className={`nx-qz-o static${right ? ' right' : ''}${mine ? ' mine' : ''}`}>
                <span className="nx-qz-t">
                  <AiInline text={o.text} />
                  {right && <RingAround />}
                </span>
                {right && <span className="sr">{t('Right answer')}</span>}
                {mine && <span className="nx-qz-tag">{t('Your answer')}</span>}
              </li>
            );
          })}
        </ul>
        <div className={`nx-qz-reason${q.correct ? '' : ' warm'}`}>
          {sketch && <span className="nx-qz-pic" aria-hidden="true" dangerouslySetInnerHTML={{ __html: sketch }} />}
          <AiText text={q.why_right || q.explanation} onSlide={onSlide} current={slide ?? undefined} />
        </div>
        {others.length > 0 && (
          <details className="nx-qz-others">
            <summary>{t('Why the other options are wrong')}</summary>
            <ul>
              {others.map((o) => (
                <li key={o.option_id}>
                  <strong><AiInline text={o.text} /></strong>
                  <AiText text={o.why_wrong ?? ''} onSlide={onSlide} current={slide ?? undefined} />
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </li>
  );
}

export function QuizResult({ attemptId }: { attemptId: string }) {
  const { t, tf } = usePrefs();
  const result = useLoad<Result>(`/education/student/attempts/${attemptId}`);
  const quiz = useLoad<QuizData>(result.data ? `/education/student/quizzes/${result.data.quiz_id}` : null);
  const lecture = useLecture(quiz.data?.lecture_id ?? null);
  useLectureMenu(lecture.data);
  const [slide, setSlide] = useState<number | null>(null);

  if (result.error) return <div className="nx-main"><Failed text={result.error} onRetry={result.reload} /></div>;
  if (!result.data) return <div className="nx-main"><Loading /></div>;
  const r = result.data;
  const right = r.items.filter((i) => i.correct).length;
  const weak = r.revision[0];
  const lectureId = quiz.data?.lecture_id ?? '';
  const concepts = r.concepts ?? [];

  return (
    <div className="nx-main wide">
      <WithSlide slide={slide} lecture={lecture.data} onClose={() => setSlide(null)}>
        <div className="nx-split" style={{ alignItems: 'flex-end' }}>
          <div className="nx-stack" style={{ gap: 6 }}>
            <p className="nx-muted" dir="auto" style={{ margin: 0 }}>
              {t('Practice quiz')}
              {lecture.data && <> · {lecture.data.course_id ? `${t('Lecture')} ${lecture.data.sequence}. ` : ''}{lecture.data.title}</>}
            </p>
            <div className="nx-qz-score">
              <Dalil holds="quiz" size={64} />
              <Strokes n={right} />
              <h1 style={{ margin: 0 }}>{tf('score', { n: right, of: r.items.length })}</h1>
            </div>
          </div>
          <div className="nx-actions">
            {weak && (
              <a className="nx-btn" href={withQuery(href('practice', lectureId), { topic: weak.concept })}>
                <span dir="auto">{tf('quizOn', { topic: weak.concept })}</span>
              </a>
            )}
            <a className="nx-btn main" href={href('tutor', lectureId)}>
              {t('Ask the tutor')}
            </a>
          </div>
        </div>
        <div className="nx-qz-result">
          <ol className="nx-qz-list">
            {r.items.map((q) => (
              <ResultItem key={q.question_id} q={q} slide={slide} onSlide={setSlide} />
            ))}
          </ol>
          <aside className="nx-stack" style={{ gap: 20, minWidth: 0 }}>
            {weak && (
              <section className="nx-card nx-stack" style={{ gap: 12 }}>
                <h2>{t('Read this section again')}</h2>
                <p>
                  <strong><bdi>{weak.concept}</bdi></strong>: {tf('ofTotal', { n: weak.correct, of: weak.answered })} {t('right')}
                </p>
                {weak.read_again[0] ? (
                  <a className="nx-btn main" href={withQuery(href('reading', lectureId), { content: weak.read_again[0].content_id })}>
                    <bdi>{weak.read_again[0].section ?? weak.read_again[0].title ?? t('Summary')}</bdi>
                  </a>
                ) : (
                  <p className="nx-muted">{t('No published summary or explanation covers this concept yet.')}</p>
                )}
              </section>
            )}
            {concepts.length > 0 && (
              <section className="nx-card">
                <h2 style={{ marginBottom: 8 }}>{t('Concepts in this quiz')}</h2>
                <table className="nx-qz-concepts">
                  <tbody>
                    {concepts.map((c) => (
                      <tr key={c.concept}>
                        <th scope="row"><bdi>{c.concept}</bdi></th>
                        <td className={c.weak ? 'nx-wrong' : 'nx-right'}>{tf('ofTotal', { n: c.correct, of: c.answered })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}
            <p className="nx-ai-line">{t('Only you can see this result. AI wrote the questions and no person checked them, so trust the slide if they disagree.')}</p>
          </aside>
        </div>
        <div className="nx-actions">
          <a className="nx-btn" href={href('practice', lectureId)}>
            {t('New quiz')}
          </a>
          <a className="nx-btn quiet" href={href('progress')}>
            {t('My progress')}
          </a>
        </div>
      </WithSlide>
    </div>
  );
}
