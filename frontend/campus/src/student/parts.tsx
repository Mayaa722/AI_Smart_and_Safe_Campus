import { FolderOpen, Upload } from 'lucide-react';
import { FormEvent, useState } from 'react';
import Markdown from 'react-markdown';
import rehypeKatex from 'rehype-katex';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import 'katex/dist/katex.min.css';
import { JobBar } from '../components/JobBar';
import type { LectureSummary } from '../types';
import type { OwnFile, Study } from './study';

export function ErrorNote({ text }: { text: string }) {
  return text ? (
    <div className="note note-error" role="alert">
      {text}
    </div>
  ) : null;
}

const PLUGINS = { remarkPlugins: [remarkGfm, remarkMath], rehypePlugins: [rehypeKatex], unwrapDisallowed: true };

/** "$x^2$" is a formula, "$5 and $10" are prices: a formula never ends after a space or before a digit. */
export const dollars = (text: string) =>
  text.replace(/\$\$[\s\S]*?\$\$|\\\$|\$(?![\s$])[^$\n]*(?<![\s\\])\$(?![\d$])|\$/g, (m) => (m === '$' ? '\\$' : m));

/** AI text with headings, lists and formulas. Links and pictures are left out: the AI must not send students elsewhere. */
export function Notes({ text }: { text: string }) {
  return (
    <div className="notes">
      <Markdown {...PLUGINS} disallowedElements={['a', 'img']}>
        {dollars(text)}
      </Markdown>
    </div>
  );
}

/** One line of AI text that can contain a formula, such as a quiz question or an answer. */
export function Line({ text }: { text: string }) {
  const line = text.replace(/^\s*(\d+)([.)])/, '$1\\$2').replace(/^\s*([-+#>])/, '\\$1'); // not a list or a heading
  return (
    <span>
      <Markdown {...PLUGINS} disallowedElements={['p', 'a', 'img', 'table', 'pre', 'hr']}>
        {dollars(line)}
      </Markdown>
    </span>
  );
}

export function AddFile({ study, onAdded, onCancel }: { study: Study; onAdded: (f: OwnFile) => void; onCancel: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError('');
    try {
      onAdded(await study.addFile(file, title));
    } catch (err: any) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <form className="card add-file" onSubmit={submit}>
      <h3 className="card-title">Add my own file</h3>
      <p className="muted">
        PDF, PowerPoint (PPTX) or Word (DOCX), up to 50 MB. Your professors and other students cannot see it. The AI
        services read its text to help you, so do not add private documents.
      </p>
      <div className="field">
        <label htmlFor="own-file">File</label>
        <input id="own-file" className="input" type="file" accept=".pdf,.pptx,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </div>
      <div className="field">
        <label htmlFor="own-title">Title (optional)</label>
        <input id="own-title" className="input" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <ErrorNote text={error} />
      <div className="row">
        <button className="btn btn-primary btn-sm" type="submit" disabled={!file || busy}>
          <Upload size={14} /> {busy ? 'Uploading…' : 'Add file'}
        </button>
        <button className="btn btn-outline btn-sm" type="button" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
      </div>
    </form>
  );
}

interface LibraryProps {
  study: Study;
  value: string;
  onSelect: (id: string) => void;
  onAdd: () => void;
  /** For the tutor and the quizzes: files that are not read yet cannot be chosen. */
  readyOnly?: boolean;
}

/** One card for each course with its lectures, and one for the student's own uploads. */
export function Library({ study, value, onSelect, onAdd, readyOnly = false }: LibraryProps) {
  const item = (id: string) => ({
    className: `library-item ${id === value ? 'active' : ''}`,
    'aria-current': id === value,
    onClick: () => onSelect(id),
  });
  const lectureList = (lectures: LectureSummary[]) =>
    lectures.length === 0 ? (
      <p className="muted">Nothing is published yet.</p>
    ) : (
      lectures.map((l) => (
        <button key={l.lecture_id} {...item(l.lecture_id)}>
          {l.title}
        </button>
      ))
    );
  return (
    <>
      {study.courses.length === 0 && (
        <div className="card library-section muted">{study.loading ? 'Loading…' : 'You are not in a course yet.'}</div>
      )}
      {study.courses.map(({ course, lectures }) => (
        <section key={course.course_id} className="card library-section" aria-label={`${course.code}: ${course.title}`}>
          <div>
            <span className="pill pill-blue">{course.code}</span>
            <h3 className="library-title" style={{ marginTop: 8 }}>
              {course.title}
            </h3>
          </div>
          <div className="library-scroll">{lectureList(lectures)}</div>
        </section>
      ))}
      <section className="card library-section" aria-label="My uploads">
        <h3 className="library-title">
          <FolderOpen size={17} color="#0f766e" /> My uploads
        </h3>
        <div className="library-scroll">
          {study.ownFiles.length === 0 && !study.loading && (
            <p className="muted">Add anything you want to explore. Only you can see it.</p>
          )}
          {study.ownFiles.map((f) => (
            <div key={f.lecture_id}>
            <button {...item(f.lecture_id)} disabled={readyOnly && f.file.status !== 'READY'}>
              <span>{f.title}</span>
              {f.file.status !== 'READY' && (
                <span className={`pill ${f.file.status === 'FAILED' ? 'pill-danger' : 'pill-muted'}`}>
                  {f.file.status === 'FAILED' ? 'Not read' : study.reading(f) ? 'Reading…' : 'Waiting'}
                </span>
              )}
            </button>
            {study.job?.about === f.file.material_id && <JobBar job={study.job} compact />}
            </div>
          ))}
        </div>
        <button className="btn btn-outline btn-sm" type="button" onClick={onAdd}>
          <Upload size={14} /> Add my own file
        </button>
      </section>
    </>
  );
}

/** The cards side by side, for the tutor and the quizzes. */
export function SourcePicker({ study, value, onSelect }: { study: Study; value: string; onSelect: (id: string) => void }) {
  const [adding, setAdding] = useState(false);
  return (
    <>
      <div className="sources">
        <Library study={study} value={value} onSelect={onSelect} onAdd={() => setAdding(true)} readyOnly />
      </div>
      <ErrorNote text={study.error} />
      {adding && <AddFile study={study} onAdded={() => setAdding(false)} onCancel={() => setAdding(false)} />}
    </>
  );
}
