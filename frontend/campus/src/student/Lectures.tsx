import { Bot, FileText, HelpCircle, Sparkles, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { type Job, JobBar } from '../components/JobBar';
import { AddFile, ErrorNote, Library, Notes } from './parts';
import { currentJob, dateTime, openLectureFile, type OwnFile, slideList, type Study, waitForJob } from './study';

interface Content {
  content_id: string;
  content_type: 'SUMMARY' | 'EXPLANATION';
  title: string | null;
  text: string;
  slides: number[];
  uncertainties: string[];
}

interface LectureData {
  lecture_id: string;
  title: string;
  files: { file_id: string; file_name: string }[];
  content: Content[];
}

interface Props {
  study: Study;
  lectureId: string;
  onSelect: (id: string) => void;
  /** The form for an own file is open. The dashboard can open it too. */
  adding: boolean;
  setAdding: (open: boolean) => void;
  onTutor: () => void;
  onQuiz: () => void;
}

export function Lectures({ study, lectureId, onSelect, adding, setAdding, onTutor, onQuiz }: Props) {
  const own = study.ownFiles.find((f) => f.lecture_id === lectureId);
  const courseOf = study.courses.find((c) => c.lectures.some((l) => l.lecture_id === lectureId))?.course;

  return (
    <div className="library">
      <aside className="library-list" aria-label="Lectures and uploads">
        <ErrorNote text={study.error} />
        <Library study={study} value={lectureId} onSelect={onSelect} onAdd={() => setAdding(true)} />
      </aside>

      <div className="library-main">
        {adding && (
          <AddFile
            study={study}
            onCancel={() => setAdding(false)}
            onAdded={(f) => {
              setAdding(false);
              onSelect(f.lecture_id);
            }}
          />
        )}
        {own || courseOf ? (
          <Reader
            key={lectureId}
            lectureId={lectureId}
            own={own}
            from={courseOf ? `${courseOf.code}: ${courseOf.title}` : 'My upload. Only you can see it.'}
            study={study}
            onTutor={onTutor}
            onQuiz={onQuiz}
            onRemoved={() => onSelect('')}
          />
        ) : (
          !adding && (
            <div className="card">
              <p className="muted">Choose a lecture or one of your uploads to start reading.</p>
            </div>
          )
        )}
      </div>
    </div>
  );
}

interface ReaderProps {
  lectureId: string;
  own?: OwnFile;
  from: string;
  study: Study;
  onTutor: () => void;
  onQuiz: () => void;
  onRemoved: () => void;
}

function Reader({ lectureId, own, from, study, onTutor, onQuiz, onRemoved }: ReaderProps) {
  const [data, setData] = useState<LectureData | null>(null);
  const [shown, setShown] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState<'' | 'summary' | 'remove' | 'read'>('');
  const [confirming, setConfirming] = useState(false);
  const [job, setJob] = useState<Job | null>(null); // writes the summary
  const status = own?.file.status;
  const ready = !own || status === 'READY';

  const load = useCallback(
    () => apiFetch<LectureData>(`/education/student/lectures/${lectureId}`).then(setData),
    [lectureId],
  );
  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [load, status]);

  const run = async (what: typeof busy, work: () => Promise<unknown>) => {
    setBusy(what);
    setError('');
    try {
      await work();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy('');
    }
  };
  const followSummary = (started: Job) =>
    run('summary', async () => {
      setJob(started);
      try {
        await waitForJob(started.job_id, setJob);
        await load();
      } finally {
        setJob(null);
      }
    });
  const writeSummary = () =>
    run('summary', async () => followSummary(await apiFetch<Job>(`/education/student/own-files/${lectureId}/summary`, { method: 'POST' })));
  useEffect(() => {
    if (own) currentJob('SUMMARIZE_OWN_FILE').then((open) => {
      if (open?.about === lectureId) void followSummary(open);
    }, () => {});
  }, []);

  const content = data?.content ?? [];
  const note = content.find((c) => c.content_id === shown) ?? content[0];
  const label = (c: Content) => (c.content_type === 'SUMMARY' ? 'Summary' : c.title || 'Explanation');

  return (
    <article className="card">
      <h2 className="reader-title">{data?.title ?? own?.title ?? 'Loading…'}</h2>
      <p className="muted">
        {from}
        {own && ` Added ${dateTime(own.file.uploaded_at)}.`}
      </p>

      <div className="row reader-actions">
        {ready && (
          <>
            <button className="btn btn-primary btn-sm" onClick={onTutor}>
              <Bot size={14} /> Ask the tutor
            </button>
            <button className="btn btn-outline btn-sm" onClick={onQuiz}>
              <HelpCircle size={14} /> Practice quiz
            </button>
          </>
        )}
        {data?.files.map((f) => (
          <button
            key={f.file_id}
            className="btn btn-outline btn-sm"
            onClick={() => openLectureFile(f.file_id, f.file_name).catch((err) => setError(err.message))}
          >
            <FileText size={14} /> Open {f.file_name}
          </button>
        ))}
        {own && !confirming && (
          <button className="btn btn-outline btn-sm" onClick={() => setConfirming(true)} disabled={study.reading(own)}>
            <Trash2 size={14} /> Delete
          </button>
        )}
      </div>

      {confirming && (
        <div className="note note-error">
          <p>Delete this file with its summary, tutor chats and quiz results? This cannot be undone.</p>
          <div className="row" style={{ marginTop: 10 }}>
            <button
              className="btn btn-danger btn-sm"
              disabled={busy === 'remove'}
              onClick={() =>
                run('remove', async () => {
                  await study.removeFile(lectureId);
                  onRemoved();
                })
              }
            >
              Delete for good
            </button>
            <button className="btn btn-outline btn-sm" onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </div>
        </div>
      )}
      <ErrorNote text={error} />

      {own && !ready && (
        <div className={`note ${status === 'FAILED' ? 'note-error' : ''}`} role="status">
          {study.reading(own) ? (
            <>
              <p>Reading your file. This can take a few minutes. You can keep using the website.</p>
              {study.job && study.job.about === own.file.material_id && <JobBar job={study.job} />}
            </>
          ) : (
            <>
              <p>{status === 'FAILED' ? own.file.failure_reason : 'This file is saved but has not been read yet.'}</p>
              <button
                className="btn btn-outline btn-sm"
                style={{ marginTop: 10 }}
                disabled={busy === 'read'}
                onClick={() => run('read', () => study.readAgain(lectureId))}
              >
                {status === 'FAILED' ? 'Try again' : 'Read it now'}
              </button>
            </>
          )}
        </div>
      )}

      {own && ready && data && content.length === 0 && (
        <div className="note">
          <p>There is no summary yet. The AI can write one from your file.</p>
          <button className="btn btn-primary btn-sm" style={{ marginTop: 10 }} onClick={writeSummary} disabled={busy === 'summary'}>
            <Sparkles size={14} /> {busy === 'summary' ? 'Writing…' : 'Write a summary'}
          </button>
          {job && <JobBar job={job} />}
        </div>
      )}

      {content.length > 1 && (
        <div className="tabs" role="group" aria-label="Notes">
          {content.map((c) => (
            <button key={c.content_id} className={c === note ? 'active' : ''} aria-pressed={c === note} onClick={() => setShown(c.content_id)}>
              {label(c)}
            </button>
          ))}
        </div>
      )}
      {note && (
        <section className="reading">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <span className={`pill ${own ? 'pill-warning' : 'pill-blue'}`}>
              {own ? 'AI-written, not reviewed' : 'AI-written, approved by your professor'}
            </span>
            <span className="muted">{slideList(note.slides)}</span>
          </div>
          {note.title && <h3 className="reading-title">{note.title}</h3>}
          <Notes text={note.text} />
          {note.uncertainties.length > 0 && (
            <div className="note">
              <p>The AI was not sure about:</p>
              <ul style={{ paddingLeft: 20 }}>
                {note.uncertainties.map((u) => (
                  <li key={u}>{u}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </article>
  );
}
