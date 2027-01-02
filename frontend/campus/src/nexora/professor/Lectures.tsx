/** Lecture upload, new draft, one lecture, Drafts to review and reviewing a draft (professor side). Students see nothing until the
 * professor has read every warning, approved and published. */
import { useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import type { Job } from '../../components/JobBar';
import { openFile, waitForJob } from '../../student/study';
import { type Content, type CourseView, type Lecture, type Material, useAction, useLoad } from '../data';
import { usePrefs } from '../prefs';
import { go, href, useRoute, withQuery } from '../router';
import { Quotable, ReadMode, sendToTutor } from '../readmode';
import { useInCourse, useSession } from '../Shell';
import { Back } from '../student/shared';
import { AiText, Empty, ErrorLine, Failed, Icon, Line, Loading, PageTitle, PencilJob } from '../ui';
import { draftName, useOverview, useRunningJob } from './Home';
import { PageError, usePageWriter, WriterSwitch, WriterTag } from '../WriterSwitch';

interface LectureDetail extends Lecture {
  materials: Material[];
  concepts: { concept_id: string; name: string; definition: string; slides: number[] }[];
  content: Content[];
}

const useCourses = () => useLoad<CourseView[]>('/education/professor/courses');

function CoursePick({ courses, value, onPick }: { courses: CourseView[]; value: string; onPick: (id: string) => void }) {
  const { t } = usePrefs();
  return (
    <div className="nx-seg" role="group" aria-label={t('Course')}>
      {courses.map((c) => (
        <button key={c.course_id} type="button" aria-pressed={c.course_id === value} onClick={() => onPick(c.course_id)}>
          <bdi>{c.title}</bdi>
        </button>
      ))}
    </div>
  );
}

// ---------- upload ----------

export function LectureUpload() {
  const { t, count } = usePrefs();
  const { query } = useRoute();
  const courses = useCourses();
  const [courseId, setCourseId] = useState(query.get('course') ?? '');
  const shown = courseId || courses.data?.[0]?.course_id || '';
  const lectures = useLoad<Lecture[]>(shown ? `/education/professor/courses/${shown}/lectures` : null);
  const [lectureId, setLectureId] = useState(query.get('lecture') ?? '');
  const [title, setTitle] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [done, setDone] = useState<{ lecture_id: string; material: Material; result: any } | null>(null);
  const [failed, setFailed] = useState<{ material: Material; error: string } | null>(null);
  const { busy, error, run } = useAction();

  const follow = async (lecture_id: string, material: Material, started: Job | null) => {
    if (!started) {
      setFailed({ material, error: t('Another AI request is running. Try again in a moment.') });
      return;
    }
    setJob(started);
    try {
      const result = await waitForJob(started.job_id, setJob);
      setDone({ lecture_id, material, result });
    } catch (err: any) {
      setFailed({ material, error: err.message });
    } finally {
      setJob(null);
    }
  };

  const upload = () =>
    run('upload', async () => {
      setDone(null);
      setFailed(null);
      let id = lectureId;
      if (!id) {
        id = (await apiFetch<Lecture>(`/education/professor/courses/${shown}/lectures`, { method: 'POST', body: JSON.stringify({ title: title.trim() || file!.name.replace(/\.[^.]+$/, '') }) })).lecture_id;
        setLectureId(id);
      }
      const body = new FormData();
      body.append('file', file!);
      const res = await apiFetch<{ material: Material; job: Job | null }>(`/education/professor/lectures/${id}/materials`, { method: 'POST', body });
      setFile(null);
      await lectures.reload();
      await follow(id, res.material, res.job);
    });

  const again = () =>
    failed &&
    run('again', async () => {
      const started = await apiFetch<Job>(`/education/professor/materials/${failed.material.material_id}/process`, { method: 'POST' });
      const m = failed.material;
      setFailed(null);
      await follow(m.lecture_id, m, started);
    });

  if (!courses.data) return <div className="nx-main">{courses.error ? <Failed text={courses.error} /> : <Loading />}</div>;
  if (!courses.data.length)
    return (
      <div className="nx-main">
        <Empty title={t('You have no course yet')}><a className="nx-btn main" href={href('new-course')}>{t('New course')}</a></Empty>
      </div>
    );

  return (
    <div className="nx-main narrow">
      <h1>{t('Upload a lecture')}</h1>
      <CoursePick courses={courses.data} value={shown} onPick={(id) => { setCourseId(id); setLectureId(''); }} />
      <section className="nx-card nx-stack">
        <div className="nx-field">
          <label htmlFor="nx-ul">{t('Lecture')}</label>
          <select id="nx-ul" className="nx-input" value={lectureId} onChange={(e) => setLectureId(e.target.value)}>
            <option value="">{t('A new lecture')}</option>
            {lectures.data?.filter((l) => !l.hidden).map((l) => (
              <option key={l.lecture_id} value={l.lecture_id}>
                {l.sequence}. {l.title}
              </option>
            ))}
          </select>
        </div>
        {!lectureId && (
          <div className="nx-field">
            <label htmlFor="nx-ult">{t('Title')}</label>
            <input id="nx-ult" className="nx-input" dir="auto" maxLength={200} placeholder={file?.name.replace(/\.[^.]+$/, '') ?? ''} value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
        )}
        <label className="nx-choice" style={{ alignItems: 'center', borderStyle: 'dashed', padding: '22px 20px' }}>
          <Icon.upload />
          <span style={{ flex: 1 }}>
            <strong style={{ display: 'block' }}>{file ? <bdi>{file.name}</bdi> : t('Drop a file here, or choose one')}</strong>
            <span className="nx-help">{t('PDF, PowerPoint or Word. Speaker notes and hidden slides are never read.')}</span>
          </span>
          <input type="file" className="sr" aria-label={t('Choose a lecture file')} accept=".pdf,.pptx,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <ErrorLine text={error} />
        <div>
          <button type="button" className="nx-btn main" disabled={!file || busy !== '' || Boolean(job)} onClick={upload}>{t('Upload')}</button>
        </div>
      </section>

      {job && <PencilJob job={job} title={t('Reading the file')} note={t('This can take several minutes. You can leave this page.')} />}
      {done && (
        <section className="nx-card nx-split" role="status">
          <div>
            <strong><bdi>{done.material.file_name}</bdi></strong>
            <p className="nx-muted nx-small">
              {done.result?.slides ? `${done.result.slides} ${t('slides')}` : t('Ready')}
              {done.result?.warnings?.length ? ` · ${count(done.result.warnings.length, 'warning')}` : ''}
            </p>
            {done.result?.warnings?.map((w: string) => (
              <p key={w} className="nx-small nx-wrong" dir="auto">{w}</p>
            ))}
          </div>
          <a className="nx-btn main" href={withQuery(href('draft'), { course: shown, lecture: done.lecture_id })}>{t('Write a draft')}</a>
        </section>
      )}
      {failed && (
        <section className="nx-msg warn nx-split" role="alert">
          <div>
            <strong><bdi>{failed.material.file_name}</bdi></strong>
            <p>{failed.error}</p>
          </div>
          <button type="button" className="nx-btn" onClick={again}>{t('Try again')}</button>
        </section>
      )}
    </div>
  );
}

// ---------- new draft ----------

export function NewDraft() {
  const { t, tf } = usePrefs();
  const { query } = useRoute();
  const courses = useCourses();
  const [courseId, setCourseId] = useState(query.get('course') ?? '');
  const shown = courseId || courses.data?.[0]?.course_id || '';
  const lectures = useLoad<Lecture[]>(shown ? `/education/professor/courses/${shown}/lectures` : null);
  const visible = (lectures.data ?? []).filter((l) => !l.hidden);
  const [lectureId, setLectureId] = useState(query.get('lecture') ?? '');
  const lecture = lectureId && visible.some((l) => l.lecture_id === lectureId) ? lectureId : visible[visible.length - 1]?.lecture_id ?? '';
  const detail = useLoad<LectureDetail>(lecture ? `/education/professor/lectures/${lecture}` : null);
  const [type, setType] = useState<'SUMMARY' | 'EXPLANATION'>(query.get('type') === 'EXPLANATION' ? 'EXPLANATION' : 'SUMMARY');
  const [topic, setTopic] = useState(query.get('topic') ?? '');
  const [allTopics, setAllTopics] = useState(false); // one explanation draft for every topic
  const [note, setNote] = useState(query.get('note') ?? '');
  const [job, setJob] = useState<Job | null>(null);
  const { busy, error, run } = useAction();
  const w = usePageWriter('/education/professor');
  const ready = detail.data?.materials.some((m) => m.status === 'READY');

  const concepts = detail.data?.concepts ?? [];
  const each = type === 'EXPLANATION' && allTopics && concepts.length > 0;

  const write = () =>
    run('write', async () => {
      if (each) {
        // The server writes the drafts one after another; they show under "Being written"
        for (const c of concepts)
          await apiFetch<Job>(`/education/professor/lectures/${lecture}/content`, {
            method: 'POST',
            body: JSON.stringify({ content_type: 'EXPLANATION', topic: c.name, note: note.trim() || null, ...w.body() }),
          });
        go('review');
        return;
      }
      const started = await apiFetch<Job>(`/education/professor/lectures/${lecture}/content`, {
        method: 'POST',
        body: JSON.stringify({ content_type: type, topic: type === 'EXPLANATION' ? topic.trim() : null, note: note.trim() || null, ...w.body() }),
      });
      setJob(started);
      const result = await waitForJob(started.job_id, setJob).finally(() => setJob(null));
      go('review', result.content_id);
    });

  if (!courses.data) return <div className="nx-main">{courses.error ? <Failed text={courses.error} /> : <Loading />}</div>;
  if (job)
    return (
      <div className="nx-main narrow">
        <PencilJob job={job} title={t(type === 'SUMMARY' ? 'Writing the summary' : 'Writing the explanation')} note={t('This can take several minutes. You can leave this page, and we’ll tell you when the draft is ready.')} />
      </div>
    );

  return (
    <div className="nx-main narrow">
      <div>
        <h1>{t('New draft')}</h1>
        <p className="nx-muted">{t('Students see nothing until you approve and publish it.')}</p>
      </div>
      <section className="nx-stack">
        <h2>{t('Course')}</h2>
        <CoursePick courses={courses.data} value={shown} onPick={(id) => { setCourseId(id); setLectureId(''); }} />
      </section>
      {lectures.data && visible.length === 0 && (
        <Empty title={t('No lectures yet')} text={t('Upload the first lecture of this course. Then you can make a draft from it.')}>
          <a className="nx-btn main" href={withQuery(href('upload'), { course: shown })}>{t('Upload a lecture')}</a>
        </Empty>
      )}
      {visible.length > 0 && (
        <>
          <div className="nx-field">
            <label htmlFor="nx-dl">{t('Lecture')}</label>
            <select id="nx-dl" className="nx-input" value={lecture} onChange={(e) => setLectureId(e.target.value)}>
              {[...visible].reverse().map((l) => (
                <option key={l.lecture_id} value={l.lecture_id}>
                  {l.sequence}. {l.title}
                </option>
              ))}
            </select>
            {detail.data && !ready && <span className="nx-help nx-wrong">{t('This lecture has no file that is read yet. Upload one first.')}</span>}
          </div>
          <section className="nx-stack">
            <h2 id="nx-what">{t('What do you need?')}</h2>
            <div role="radiogroup" aria-labelledby="nx-what" className="nx-stack" style={{ gap: 8 }}>
              <label className="nx-choice">
                <input type="radio" name="nx-what" checked={type === 'SUMMARY'} onChange={() => setType('SUMMARY')} />
                <span><strong style={{ display: 'block' }}>{t('A summary')}</strong><span className="nx-help">{t('The whole lecture')}</span></span>
              </label>
              <label className="nx-choice">
                <input type="radio" name="nx-what" checked={type === 'EXPLANATION'} onChange={() => setType('EXPLANATION')} />
                <span><strong style={{ display: 'block' }}>{t('An explanation')}</strong><span className="nx-help">{t('One topic, step by step')}</span></span>
              </label>
            </div>
          </section>
          {type === 'EXPLANATION' && (
            <section className="nx-stack">
              <h2>{t('Which topic?')}</h2>
              {detail.data && detail.data.concepts.length > 0 && (
                <div className="nx-seg" role="group" aria-label={t('Main concepts in this lecture')}>
                  <button type="button" aria-pressed={allTopics} onClick={() => { setAllTopics(true); setTopic(''); }}>
                    {t('All topics')}
                  </button>
                  {detail.data.concepts.map((c) => (
                    <button key={c.concept_id} type="button" aria-pressed={!allTopics && topic === c.name} onClick={() => { setAllTopics(false); setTopic(c.name); }}>
                      <bdi>{c.name}</bdi>
                    </button>
                  ))}
                </div>
              )}
              <div className="nx-field">
                <label htmlFor="nx-dt">{t('Or type another topic')}</label>
                <input id="nx-dt" className="nx-input" dir="auto" maxLength={200} value={topic} onChange={(e) => { setAllTopics(false); setTopic(e.target.value); }} />
              </div>
              {each && <p className="nx-help">{tf('allTopicsNote', { n: String(concepts.length) })}</p>}
            </section>
          )}
          {(note || query.get('note') !== null) && (
            <div className="nx-field">
              <label htmlFor="nx-dn">{t('What should change?')}</label>
              <textarea id="nx-dn" className="nx-input" dir="auto" maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
              {type === 'SUMMARY' && <span className="nx-help">{t('The summary writer does not take notes. Your note is kept with the draft so you can check it.')}</span>}
            </div>
          )}
          <PageError w={w} error={error} />
          <div className="nx-actions">
            <button type="button" className="nx-btn main" disabled={!ready || busy !== '' || (type === 'EXPLANATION' && !each && !topic.trim())} onClick={write}>{t(each ? 'Write the drafts' : 'Write the draft')}</button>
            <WriterSwitch w={w} />
            <span className="nx-muted nx-small">{t('This can take several minutes. You can leave this page, and we’ll tell you when the draft is ready.')}</span>
          </div>
        </>
      )}
    </div>
  );
}

// ---------- one lecture ----------

export function ProfessorLecture({ lectureId }: { lectureId: string }) {
  const { t, tf } = usePrefs();
  const detail = useLoad<LectureDetail>(`/education/professor/lectures/${lectureId}`);
  const job = useRunningJob(() => void detail.reload());
  const { busy, error, run } = useAction();
  useInCourse(detail.data?.course_id, 'lectures');
  if (detail.error) return <div className="nx-main"><Failed text={detail.error} onRetry={detail.reload} /></div>;
  if (!detail.data) return <div className="nx-main"><Loading /></div>;
  const d = detail.data;
  const summaries = d.content.filter((c) => c.content_type === 'SUMMARY');
  const published = summaries.find((c) => c.status === 'PUBLISHED');
  const waiting = summaries.find((c) => c.status === 'VALIDATED' || c.status === 'APPROVED');
  const explanations = d.content.filter((c) => c.content_type === 'EXPLANATION' && c.status !== 'REJECTED');
  const writing = job && job.about === lectureId && job.kind !== 'PROCESS_MATERIAL' ? job : null;
  const file = [...d.materials].reverse().find((m) => m.status === 'READY') ?? d.materials[d.materials.length - 1];
  const draft = (type: string) => withQuery(href('draft'), { course: d.course_id ?? undefined, lecture: lectureId, type });
  const status = { VALIDATED: t('New draft'), APPROVED: t('Approved, not published yet'), PUBLISHED: t('Published'), REJECTED: t('Rejected') };
  const hide = (action: 'hide' | 'restore') =>
    run(action, async () => {
      await apiFetch(`/education/professor/lectures/${lectureId}/${action}`, { method: 'POST' });
      await detail.reload();
    });

  return (
    <div className="nx-main">
      <PageTitle
        over={tf('lectureNo', { n: d.sequence })}
        title={d.title}
        under={d.hidden ? t('Students can’t see this lecture. Nothing is deleted.') : published ? t('Published') : waiting ? status[waiting.status] : t('No summary yet')}
      />
      {writing ? (
        <PencilJob job={writing} title={t('Writing the draft')} note={t('A summary can take several minutes.')} />
      ) : null}
      <div className="nx-tiles">
        {!writing &&
          (waiting ? (
            <a className="nx-tile main" href={href('review', waiting.content_id)}>
              <b>{t('Review the summary')}</b>
              <span>{t('Then publish it, or reject it')}</span>
            </a>
          ) : published ? (
            <a className="nx-tile main" href={href('review', published.content_id)}>
              <b>{t('Edit the summary')}</b>
              <span>{t('Students can read it now')}</span>
            </a>
          ) : (
            <a className="nx-tile main" href={draft('SUMMARY')}>
              <b>{t('Write a summary')}</b>
              <span>{t('The whole lecture')}</span>
            </a>
          ))}
        <a className="nx-tile" href={draft('EXPLANATION')}>
          <b>{t('Write an explanation')}</b>
          <span>{t('One topic, step by step')}</span>
        </a>
        {file && (
          <button type="button" className="nx-tile" onClick={() => openFile(`/education/professor/materials/${file.material_id}/file`, file.file_name).catch(() => {})}>
            <b>{t('Open the file')}</b>
            <span>{file.status === 'READY' ? t('The slides you uploaded') : file.status === 'FAILED' ? file.failure_reason : t('Reading the file')}</span>
          </button>
        )}
      </div>
      {file?.status === 'FAILED' && (
        <div className="nx-actions">
          <button type="button" className="nx-btn" disabled={busy !== ''} onClick={() => run('again', async () => { await apiFetch(`/education/professor/materials/${file.material_id}/process`, { method: 'POST' }); await detail.reload(); })}>
            {t('Try again')}
          </button>
        </div>
      )}
      <ErrorLine text={error} />
      <section className="nx-stack" style={{ gap: 14 }}>
        <h2>{t('Explanations')}</h2>
        {explanations.length === 0 ? (
          <p className="nx-muted">{t('No explanations yet')}</p>
        ) : (
          <ul className="nx-lines">
            {explanations.map((c) => (
              <li key={c.content_id}>
                <Line to={href('review', c.content_id)} title={c.title || t('Explanation')} sub={status[c.status]}
                  tone={c.status === 'VALIDATED' && c.warnings.length ? 'warn' : undefined}
                  status={c.status === 'VALIDATED' || c.status === 'APPROVED' ? t('To review') : ''} />
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="nx-actions">
        <button type="button" className="nx-btn" disabled={busy !== ''} onClick={() => hide(d.hidden ? 'restore' : 'hide')}>
          {t(d.hidden ? 'Show to students again' : 'Hide from students')}
        </button>
        <span className="nx-muted nx-small">{t(d.hidden ? 'Students can’t see this lecture. Nothing is deleted.' : 'Nothing is deleted. You can show it again.')}</span>
      </section>
    </div>
  );
}

// ---------- Drafts to review ----------

export function DraftsToReview() {
  const { t, count } = usePrefs();
  const overview = useOverview();
  const job = useRunningJob(() => void overview.reload());
  if (overview.error) return <div className="nx-main"><Failed text={overview.error} onRetry={overview.reload} /></div>;
  if (!overview.data) return <div className="nx-main"><Loading /></div>;
  const drafts = overview.data.drafts;
  const writing = job && job.kind !== 'PROCESS_MATERIAL' ? job : null;
  return (
    <div className="nx-main">
      <div className="nx-split" style={{ alignItems: 'flex-end' }}>
        <div>
          <h1>{t('Drafts to review')}</h1>
          <p className="nx-muted">{t('Students see nothing until you approve and publish it.')}</p>
        </div>
        <a className="nx-btn main" href={href('draft')}>{t('New draft')}</a>
      </div>
      {drafts.length === 0 ? (
        <Empty title={t('No drafts are waiting')} />
      ) : (
        <ul className="nx-lines">
          {drafts.map((d) => (
            <li key={d.content_id}>
              <Line to={href('review', d.content_id)} title={d.content_type === 'SUMMARY' ? d.lecture : d.title ?? d.lecture}
                sub={`${d.course}, ${t(d.content_type === 'SUMMARY' ? 'summary' : 'explanation')}${d.status === 'APPROVED' ? `, ${t('Approved, not published yet')}` : ''}`}
                status={d.warnings ? count(d.warnings, 'warning') : t('No warnings')} tone={d.warnings ? 'warn' : undefined} />
            </li>
          ))}
        </ul>
      )}
      {writing && (
        <section className="nx-stack" style={{ gap: 14 }}>
          <h2>{t('Being written')}</h2>
          <PencilJob job={writing} title={t('Writing the draft')} note={t('A summary can take several minutes.')} />
        </section>
      )}
    </div>
  );
}

export function ReviewStudio({ contentId }: { contentId: string }) {
  const { t, tf, count } = usePrefs();
  const { user } = useSession();
  const content = useLoad<Content>(`/education/professor/content/${contentId}`);
  const lecture = useLoad<LectureDetail>(content.data ? `/education/professor/lectures/${content.data.lecture_id}` : null);
  const [read, setRead] = useState<Set<number>>(new Set());
  const [slide, setSlide] = useState<number | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState('');
  const { busy, error, run } = useAction();
  useEffect(() => {
    setRead(new Set());
  }, [contentId]);

  if (content.error) return <div className="nx-main"><Failed text={content.error} onRetry={content.reload} /></div>;
  if (!content.data) return <div className="nx-main"><Loading /></div>;
  const c = content.data;
  const warnings = [...c.warnings, ...c.uncertainties];
  const allRead = warnings.every((_, i) => read.has(i));
  const open = c.status === 'VALIDATED' || c.status === 'APPROVED';
  const lectureName = lecture.data ? `${lecture.data.sequence}. ${lecture.data.title}` : '';

  const act = (action: 'approve' | 'publish' | 'reject') =>
    run(action, async () => {
      content.set(await apiFetch<Content>(`/education/professor/content/${contentId}/${action}`, {
        method: 'POST',
        body: action === 'reject' ? JSON.stringify({ note: note.trim() || null }) : undefined,
      }));
      if (action === 'reject') setRejecting(false);
    });

  const toggle = (i: number) => setRead((s) => {
    const next = new Set(s);
    if (next.has(i)) next.delete(i);
    else next.add(i);
    return next;
  });

  return (
    <div className="nx-main wide">
      {lecture.data && <Back to={href('lecture', c.lecture_id)} label={lectureName} />}
      <div className="nx-split">
        <div>
          <h1 dir="auto">{draftName({ ...c, lecture: lecture.data?.title ?? '' }, t)}</h1>
          <p className="nx-muted" dir="auto">{lectureName} · {t('Version')} {c.version} <WriterTag writer={c.writer} /></p>
        </div>
        <span className={`nx-msg ${c.status === 'PUBLISHED' ? 'good' : c.status === 'REJECTED' ? 'bad' : 'note'}`} style={{ padding: '6px 12px' }}>
          {{ VALIDATED: t('New draft'), APPROVED: t('Approved, not published yet'), PUBLISHED: t('Published'), REJECTED: t('Rejected') }[c.status]}
        </span>
      </div>
      {c.review_note && (
        <p className="nx-msg note">
          <strong>{c.status === 'REJECTED' ? t('Why it was rejected') : t('You asked for this change')}:</strong> <bdi>{c.review_note}</bdi>
        </p>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(260px, 340px)', gap: 28, alignItems: 'start' }}>
        <article className="nx-card nx-stack" style={{ gap: 16 }}>
          <ReadMode onAsk={(q) => sendToTutor(c.lecture_id, q, href('tutor', c.lecture_id))}>
            <Quotable from={draftName({ ...c, lecture: lecture.data?.title ?? '' }, t)} contentId={c.content_id}>
              <AiText text={c.text} onSlide={setSlide} current={slide ?? undefined} />
            </Quotable>
          </ReadMode>
          {warnings.length > 0 && (
            <section className="nx-stack" style={{ gap: 10 }}>
              <h2>{count(warnings.length, 'warning')}</h2>
              {warnings.map((w, i) => (
                <div key={i} className="nx-msg warn nx-split">
                  <span dir="auto"><strong>{t('Warning')} {i + 1}.</strong> {w}</span>
                  <button type="button" className="nx-btn" aria-pressed={read.has(i)} onClick={() => toggle(i)}>
                    {read.has(i) ? <><Icon.check /> {t('Read')}</> : t('I read this')}
                  </button>
                </div>
              ))}
            </section>
          )}
          <p className="nx-ai-line">{t('Every sentence was checked against the slides. The check can be wrong, which is why your reading comes last.')}</p>
        </article>

        <aside className="nx-stack" style={{ position: 'sticky', top: 16 }}>
          <section className="nx-card nx-stack" aria-label={t('Cited slide')}>
            {slide ? (
              <>
                <h2>{tf('slide', { n: slide })}</h2>
                <div className="nx-slide">
                  <div style={{ fontSize: 14, color: '#475569' }} dir="auto">{lectureName}</div>
                  <div style={{ fontFamily: 'Cairo', fontWeight: 700, fontSize: 56, textAlign: 'center', padding: '14px 0' }}>{slide}</div>
                </div>
              </>
            ) : (
              <h2>{t('Slides this summary cites')}</h2>
            )}
            <div className="nx-actions" style={{ gap: 6 }}>
              {c.slides.map((n) => (
                <button key={n} type="button" className={`nx-chip${slide === n ? ' on' : ''}`} onClick={() => setSlide(n)}>[{tf('slide', { n })}]</button>
              ))}
            </div>
            <p className="nx-help">{t('Speaker notes and hidden slides were not read, and students never see them.')}</p>
          </section>

          <section className="nx-card nx-stack">
            {c.status === 'VALIDATED' && (
              <button type="button" className="nx-btn main" disabled={!allRead || busy !== ''} onClick={() => act('approve')}>{t('Approve')}</button>
            )}
            {c.status === 'APPROVED' && (
              <button type="button" className="nx-btn main" disabled={!allRead || busy !== ''} onClick={() => act('publish')}>{t('Publish')}</button>
            )}
            {open && !allRead && <p className="nx-help">{t('Read every warning first.')}</p>}
            {c.status === 'APPROVED' && <p className="nx-ai-line">{t('Students will see')}: “{tf('reviewedBy', { name: user.name })}”</p>}
            {c.status === 'PUBLISHED' && <p className="nx-msg good">{t('Students can read it now.')}</p>}
            {c.status !== 'REJECTED' && !rejecting && (
              <button type="button" className="nx-btn danger" onClick={() => setRejecting(true)}>
                {c.status === 'PUBLISHED' ? t('Take it back') : t('Reject')}
              </button>
            )}
            {rejecting && (
              <div className="nx-stack" style={{ gap: 8 }}>
                <div className="nx-field">
                  <label htmlFor="nx-rn">{t('What should change?')}</label>
                  <textarea id="nx-rn" className="nx-input" dir="auto" maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
                </div>
                <div className="nx-actions">
                  <button type="button" className="nx-btn danger" disabled={busy !== ''} onClick={() => act('reject')}>{t('Reject')}</button>
                  <button type="button" className="nx-btn quiet" onClick={() => setRejecting(false)}>{t('Cancel')}</button>
                </div>
              </div>
            )}
            {c.status === 'REJECTED' && lecture.data && (
              <a
                className="nx-btn main"
                href={withQuery(href('draft'), {
                  course: lecture.data.course_id ?? undefined,
                  lecture: c.lecture_id,
                  type: c.content_type,
                  topic: c.content_type === 'EXPLANATION' ? c.title ?? undefined : undefined,
                  note: c.review_note ?? '',
                })}
              >
                {t('Ask for a new draft')}
              </a>
            )}
            <ErrorLine text={error} />
          </section>
        </aside>
      </div>
    </div>
  );
}
