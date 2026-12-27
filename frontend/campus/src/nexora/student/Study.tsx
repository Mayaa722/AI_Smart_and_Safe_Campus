/** Reading, the tutor and practice quizzes (student side). Everything comes from the server; AI text that no
 * person checked always says so. */
import { FormEvent, ReactNode, useEffect, useRef, useState } from 'react';
import { apiFetch } from '../../api';
import type { Job } from '../../components/JobBar';
import { currentJob, openFile, waitForJob } from '../../student/study';
import { useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { go, href, withQuery } from '../router';
import { AdditionalTeaching, AiText, Empty, ErrorLine, Failed, Loading, PencilJob, PencilN } from '../ui';
import { Back, progressChanged, useStudent } from './shared';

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
  }[];
}

const useLecture = (id: string | null) => useLoad<LectureData>(id ? `/education/student/lectures/${id}` : null);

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
        <button type="button" className="nx-btn" onClick={() => openFile(`/education/student/files/${file.file_id}`, file.file_name).catch(() => {})}>
          {t(lecture.course_id ? 'Open the full lecture' : 'Open the file')}
        </button>
      )}
    </aside>
  );
}

function WithSlide({ slide, lecture, onClose, children }: { slide: number | null; lecture: LectureData | null; onClose: () => void; children: ReactNode }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: slide && lecture ? 'minmax(0, 1fr) minmax(260px, 340px)' : 'minmax(0, 1fr)', gap: 28, alignItems: 'start' }}>
      <div className="nx-stack" style={{ gap: 24, minWidth: 0 }}>{children}</div>
      {slide && lecture && <SlideAside n={slide} lecture={lecture} onClose={onClose} />}
    </div>
  );
}

// ---------- reading ----------

export function Reading({ lectureId, contentId }: { lectureId: string; contentId: string | null }) {
  const { t, tf, date } = usePrefs();
  const { courses, ownFiles, reloadOwn } = useStudent();
  const lecture = useLecture(lectureId);
  const [slide, setSlide] = useState<number | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const { busy, error, run } = useAction();
  const own = ownFiles?.find((f) => f.lecture_id === lectureId);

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
  const course = courses?.find((c) => c.course_id === data.course_id);
  const note = data.content.find((c) => c.content_id === contentId) ?? data.content[0];
  const name = (c: LectureData['content'][number]) => (c.content_type === 'SUMMARY' ? t('Summary') : c.title || t('Explanation'));

  return (
    <div className="nx-main wide">
      {course ? <Back to={href('course', course.course_id)} label={course.title} /> : <Back to={href('material')} label={t('My material')} />}
      <WithSlide slide={slide} lecture={data} onClose={() => setSlide(null)}>
        <article className="nx-stack" style={{ gap: 18, maxWidth: 760 }}>
          <div>
            <h1 dir="auto">{note ? name(note) : data.title}</h1>
            <p className="nx-muted" dir="auto">
              {data.course_id ? `${t('Lecture')} ${data.sequence}. ` : ''}
              {data.title}
            </p>
          </div>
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
                  <p>{t('Written by AI from your file. No professor checked it.')}</p>
                  <div>
                    <button type="button" className="nx-btn main" disabled={busy !== ''} onClick={() => run('summary', async () => { await follow(await apiFetch<Job>(`/education/student/own-files/${lectureId}/summary`, { method: 'POST' })); await reloadOwn(); })}>
                      {t('Write the summary')}
                    </button>
                  </div>
                  <p className="nx-help">{t('This can take several minutes.')}</p>
                </>
              )}
              <ErrorLine text={error} />
            </section>
          )}
          {!note && !own && <Empty title={t('Nothing published yet')} />}

          {note && (
            <>
              <AiText text={note.text} onSlide={setSlide} current={slide ?? undefined} />
              {note.uncertainties.length > 0 && (
                <div className="nx-msg note">
                  <strong>{t('The AI was not sure about:')}</strong>
                  <ul style={{ margin: '4px 0 0', paddingInlineStart: 20 }}>
                    {note.uncertainties.map((u) => (
                      <li key={u} dir="auto">{u}</li>
                    ))}
                  </ul>
                </div>
              )}
              <footer className="nx-stack" style={{ borderTop: '1px solid var(--hair)', paddingTop: 16, gap: 12 }}>
                <p className="nx-ai-line">
                  {note.approved_by ? tf('writtenBy', { name: note.approved_by }) : t('Written by AI from your file. No professor checked it.')}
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
  useEffect(() => setKind(isOwn ? 'own' : 'course'), [isOwn]);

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
  sender: 'STUDENT' | 'TUTOR';
  text: string;
  slides: number[];
}

export function Tutor({ lectureId }: { lectureId: string }) {
  const { t } = usePrefs();
  const pick = (id: string) => (window.location.hash = id ? href('tutor', id) : href('tutor'));
  return (
    <div className="nx-main wide">
      <h1>{t('Tutor')}</h1>
      <Picker value={lectureId} onPick={pick} />
      {lectureId ? <Chat key={lectureId} lectureId={lectureId} /> : <p className="nx-muted">{t('Choose a lecture or one of your files. The tutor answers from its slides.')}</p>}
    </div>
  );
}

/** Paragraphs that cite no slide go into an "Additional teaching" block. */
function Answer({ text, onSlide, current }: { text: string; onSlide: (n: number) => void; current: number | null }) {
  const cites = /\[(?:slides?|Slides?)\s*[\d,\s]+\]/;
  const parts = text.split(/\n{2,}/);
  const groups: { cited: boolean; text: string }[] = [];
  parts.forEach((p) => {
    const cited = cites.test(p) || /^\s*#/.test(p);
    const last = groups[groups.length - 1];
    if (last && last.cited === cited) last.text += `\n\n${p}`;
    else groups.push({ cited, text: p });
  });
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

function Chat({ lectureId }: { lectureId: string }) {
  const { t, tf } = usePrefs();
  const lecture = useLecture(lectureId);
  const [mode, setMode] = useState('DIRECT');
  const [sessionId, setSessionId] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [asked, setAsked] = useState('');
  const [text, setText] = useState('');
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState('');
  const [slide, setSlide] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const end = useRef<HTMLDivElement>(null);
  const own = lecture.data ? !lecture.data.course_id : false;

  const open = async (id: string) => {
    const chat = await apiFetch<{ mode: string; messages: Message[] }>(`/education/student/tutor/${id}`);
    setSessionId(id);
    setMode(chat.mode);
    setMessages(chat.messages);
  };
  useEffect(() => {
    apiFetch<{ session_id: string }[]>(`/education/student/lectures/${lectureId}/tutor`)
      .then((list) => (list.length ? open(list[0].session_id) : undefined))
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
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
        id = (await apiFetch<{ session_id: string }>(`/education/student/lectures/${lectureId}/tutor`, { method: 'POST', body: JSON.stringify({ mode }) })).session_id;
        setSessionId(id);
      }
      const started = await apiFetch<Job>(`/education/student/tutor/${id}/messages`, { method: 'POST', body: JSON.stringify({ text: question }) });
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
    <WithSlide slide={slide} lecture={lecture.data} onClose={() => setSlide(null)}>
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

      <section className="nx-card nx-chat" aria-live="polite" style={{ minHeight: 260 }}>
        {loading && <Loading />}
        {!loading && messages.length === 0 && !asked && (
          <p className="nx-muted">{t(own ? 'Ask about this file' : 'Ask about this lecture')}</p>
        )}
        {messages.map((m) =>
          m.sender === 'STUDENT' ? (
            <div key={m.message_id} className="nx-bubble-me" dir="auto">
              {m.text}
            </div>
          ) : (
            <div key={m.message_id} className="nx-bubble-ai">
              <PencilN size={26} />
              <Answer text={m.text} onSlide={setSlide} current={slide} />
            </div>
          ),
        )}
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

      <ErrorLine text={error} />
      <form onSubmit={send} style={{ display: 'flex', gap: 10 }}>
        <input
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
      <p className="nx-ai-line">
        {t(own ? 'No person checks these answers, so open the page to be sure. Only you can see this chat.' : 'No person checks these answers, so open the slide to be sure. Only you can see this chat.')}
      </p>
    </WithSlide>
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
  const lecture = useLecture(lectureId || null);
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
        body: JSON.stringify({ questions: n, topic: cover === 'topic' && topic.trim() ? topic.trim() : null }),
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
      <ErrorLine text={error} />
      <div className="nx-actions">
        <button type="button" className="nx-btn main" disabled={!lectureId || busy !== '' || (cover === 'topic' && !topic.trim())} onClick={make}>
          {t('Make my quiz')}
        </button>
        <span className="nx-muted nx-small">{count(n, 'question')}</span>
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
  questions: { question_id: string; position: number; prompt: string; options: { option_id: string; text: string }[] }[];
}

export function QuizTake({ quizId }: { quizId: string }) {
  const { t, tf } = usePrefs();
  const quiz = useLoad<QuizData>(`/education/student/quizzes/${quizId}`);
  const [attemptId, setAttemptId] = useState('');
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [at, setAt] = useState(0);
  const { busy, error, run } = useAction();
  const lecture = useLecture(quiz.data?.lecture_id ?? null);

  useEffect(() => {
    apiFetch<{ attempt_id: string }>(`/education/student/quizzes/${quizId}/attempts`, { method: 'POST' }).then((a) => setAttemptId(a.attempt_id), () => {});
  }, [quizId]);

  if (quiz.error) return <div className="nx-main"><Failed text={quiz.error} onRetry={quiz.reload} /></div>;
  if (!quiz.data) return <div className="nx-main"><Loading /></div>;
  const questions = quiz.data.questions;
  const q = questions[at];
  const last = at === questions.length - 1;
  const own = lecture.data ? !lecture.data.course_id : false;

  const finish = () =>
    run('submit', async () => {
      await apiFetch(`/education/student/attempts/${attemptId}/submit`, {
        method: 'POST',
        body: JSON.stringify({ answers: Object.entries(answers).map(([question_id, option_id]) => ({ question_id, option_id })) }),
      });
      progressChanged();
      go('result', attemptId);
    });

  return (
    <div className="nx-main narrow">
      <div className="nx-split">
        <span className="nx-muted" dir="auto">{lecture.data?.title}</span>
        <span className="nx-muted">{tf('question', { n: at + 1, of: questions.length })}</span>
      </div>
      <div role="progressbar" aria-label={t('Quiz progress')} aria-valuemin={0} aria-valuemax={questions.length} aria-valuenow={at + 1} style={{ display: 'flex', gap: 4 }}>
        {questions.map((x, i) => (
          <span key={x.question_id} style={{ flex: 1, height: 6, borderRadius: 3, background: i <= at ? 'var(--bar)' : 'var(--line)' }} />
        ))}
      </div>
      <fieldset className="nx-stack" style={{ border: 0, padding: 0, margin: 0, gap: 12 }}>
        <legend style={{ fontFamily: 'Cairo', fontWeight: 700, fontSize: 24, marginBottom: 12 }}>
          <AiInline text={q.prompt} />
        </legend>
        {q.options.map((o) => (
          <button key={o.option_id} type="button" className="nx-option" aria-pressed={answers[q.question_id] === o.option_id} onClick={() => setAnswers({ ...answers, [q.question_id]: o.option_id })}>
            <AiInline text={o.text} />
          </button>
        ))}
      </fieldset>
      <ErrorLine text={error} />
      <div className="nx-actions">
        <button type="button" className="nx-btn" disabled={at === 0} onClick={() => setAt(at - 1)}>
          {t('Back')}
        </button>
        {!last && (
          <button type="button" className="nx-btn main" disabled={!answers[q.question_id]} onClick={() => setAt(at + 1)}>
            {t('Next question')}
          </button>
        )}
        {last && (
          <button type="button" className="nx-btn main" disabled={Object.keys(answers).length < questions.length || !attemptId || busy !== ''} onClick={finish}>
            {t('Finish and see results')}
          </button>
        )}
      </div>
      <p className="nx-ai-line">{t(own ? 'AI wrote these questions from your file, and no person checked them.' : 'AI wrote these questions and no person checked them. Only you can see your answers.')}</p>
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
    options: { option_id: string; text: string }[];
    selected_option_id: string;
    correct_option_id: string;
    correct: boolean;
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
}

export function QuizResult({ attemptId }: { attemptId: string }) {
  const { t, tf } = usePrefs();
  const result = useLoad<Result>(`/education/student/attempts/${attemptId}`);
  const quiz = useLoad<QuizData>(result.data ? `/education/student/quizzes/${result.data.quiz_id}` : null);
  const lecture = useLecture(quiz.data?.lecture_id ?? null);
  const [slide, setSlide] = useState<number | null>(null);

  if (result.error) return <div className="nx-main"><Failed text={result.error} onRetry={result.reload} /></div>;
  if (!result.data) return <div className="nx-main"><Loading /></div>;
  const r = result.data;
  const right = r.items.filter((i) => i.correct).length;
  const weak = r.revision[0];
  const lectureId = quiz.data?.lecture_id ?? '';
  const textOf = (q: Result['items'][number], id: string) => q.options.find((o) => o.option_id === id)?.text ?? '';

  return (
    <div className="nx-main wide">
      <WithSlide slide={slide} lecture={lecture.data} onClose={() => setSlide(null)}>
        <div>
          <p className="nx-muted" dir="auto">
            {t('Practice quiz')}
            {lecture.data && <> · {lecture.data.course_id ? `${t('Lecture')} ${lecture.data.sequence}. ` : ''}{lecture.data.title}</>}
          </p>
          <h1>{tf('score', { n: right, of: r.items.length })}</h1>
        </div>
        {weak && (
          <section className="nx-card nx-stack" style={{ borderColor: 'var(--warnline)' }}>
            <h2>{t('Read this section again')}</h2>
            <p>
              <strong><bdi>{weak.concept}</bdi></strong>: {tf('ofTotal', { n: weak.correct, of: weak.answered })} {t('right')}
            </p>
            {weak.read_again[0] ? (
              <a className="nx-link" href={withQuery(href('reading', lectureId), { content: weak.read_again[0].content_id })}>
                <bdi>{weak.read_again[0].section ?? weak.read_again[0].title ?? t('Summary')}</bdi>
              </a>
            ) : (
              <p className="nx-muted">{t('No published summary or explanation covers this concept yet.')}</p>
            )}
            <div className="nx-actions">
              <a className="nx-btn main" href={withQuery(href('practice', lectureId), { topic: weak.concept })}>
                <span dir="auto">{tf('quizOn', { topic: weak.concept })}</span>
              </a>
              <a className="nx-btn" href={href('tutor', lectureId)}>
                {t('Ask the tutor')}
              </a>
            </div>
          </section>
        )}
        <ol className="nx-stack" style={{ listStyle: 'none', padding: 0, margin: 0, gap: 16 }}>
          {r.items.map((q) => (
            <li key={q.question_id} className="nx-card nx-stack" style={{ gap: 8 }}>
              <div className="nx-split">
                <span className="nx-muted">{q.position}</span>
                <strong className={q.correct ? 'nx-right' : 'nx-wrong'}>{t(q.correct ? 'Right' : 'Not quite')}</strong>
              </div>
              <h3><AiInline text={q.prompt} /></h3>
              <div className="nx-small">
                {t('Your answer')}: <AiInline text={textOf(q, q.selected_option_id)} />
              </div>
              {!q.correct && (
                <div className="nx-small nx-right">
                  {t('Right answer')}: <AiInline text={textOf(q, q.correct_option_id)} />
                </div>
              )}
              <AiText text={q.explanation} onSlide={setSlide} current={slide ?? undefined} />
            </li>
          ))}
        </ol>
        <div className="nx-actions">
          <a className="nx-btn" href={href('practice', lectureId)}>
            {t('New quiz')}
          </a>
          <a className="nx-btn quiet" href={href('progress')}>
            {t('My progress')}
          </a>
        </div>
        <p className="nx-ai-line">{t('Only you can see this result. AI wrote the questions and no person checked them, so trust the slide if they disagree.')}</p>
      </WithSlide>
    </div>
  );
}
