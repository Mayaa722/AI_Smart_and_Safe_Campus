/** Exams, assignments and grades of one course, for the professor. */
import { ArrowLeft, Download, FileText, Plus, Upload } from 'lucide-react';
import { useState } from 'react';
import { apiFetch } from '../api';
import { ErrorNote } from '../student/parts';
import { openFile } from '../student/study';
import type { Course } from '../types';
import { type BadRow, ImportResult } from './Participants';
import { downloadCsv, fromField, fullDate, type Grade, type GradeItem, type Submission, toField, useAction } from './shared';

export interface Person {
  participant_id: string;
  student_number: string;
  name: string;
  email: string;
  /** true = this student has no account on the website yet. */
  pending: boolean;
  /** By item_id. */
  grades: Record<string, Grade>;
  submissions: Record<string, Submission>;
}

export interface Book {
  items: GradeItem[];
  participants: Person[];
}

interface Props {
  course: Course;
  book: Book;
  reload: () => Promise<void>;
}

const PROF = '/education/professor';

// ---------- the two tabs ----------

export function Assignments({ course, book, reload }: Props) {
  const [openId, setOpenId] = useState('');
  const [adding, setAdding] = useState(false);
  const items = book.items.filter((i) => i.kind === 'ASSIGNMENT');
  const open = items.find((i) => i.item_id === openId);
  if (open) return <ItemPage key={open.item_id} item={open} book={book} reload={reload} onBack={() => setOpenId('')} />;
  return (
    <>
      {adding ? (
        <ItemForm kind="ASSIGNMENT" courseId={course.course_id} onClose={() => setAdding(false)} reload={reload} />
      ) : (
        <button className="btn btn-primary btn-sm" style={{ alignSelf: 'flex-start' }} onClick={() => setAdding(true)}>
          <Plus size={14} /> Add an assignment
        </button>
      )}
      <div className="card">
        {items.length === 0 && <p className="muted">No assignments yet. Students hand in a PDF, PowerPoint or Word file.</p>}
        <ul className="plain-list">
          {items.map((i) => (
            <li key={i.item_id}>
              <span>
                <strong>{i.title}</strong>
                <span className="muted" style={{ display: 'block' }}>
                  {i.due_at ? `Due ${fullDate(i.due_at)}` : 'No due date'}, {book.participants.filter((p) => p.submissions[i.item_id]).length} of{' '}
                  {book.participants.length} handed in
                </span>
              </span>
              <span className="row">
                <Published item={i} />
                <button className="btn btn-outline btn-sm" onClick={() => setOpenId(i.item_id)}>
                  Open
                </button>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}

export function Grades({ course, book, reload }: Props) {
  const [openId, setOpenId] = useState('');
  const [adding, setAdding] = useState(false);
  const open = book.items.find((i) => i.item_id === openId);
  if (open) return <ItemPage key={open.item_id} item={open} book={book} reload={reload} onBack={() => setOpenId('')} />;
  const { items, participants } = book;
  return (
    <>
      <div className="row">
        {!adding && (
          <button className="btn btn-primary btn-sm" onClick={() => setAdding(true)}>
            <Plus size={14} /> Add an exam
          </button>
        )}
        {items.length > 0 && participants.length > 0 && (
          <button
            className="btn btn-outline btn-sm"
            onClick={() =>
              downloadCsv(`${course.code}-grades.csv`, [
                ['Student ID', 'Name', 'Email', ...items.map((i) => `${i.title} (max ${i.max_score})`), 'Total %'],
                ...participants.map((p) => [p.student_number, p.name, p.email, ...items.map((i) => p.grades[i.item_id]?.score ?? ''), total(items, p.grades) ?? '']),
              ])
            }
          >
            <Download size={14} /> Download all grades
          </button>
        )}
      </div>
      {adding && <ItemForm kind="EXAM" courseId={course.course_id} onClose={() => setAdding(false)} reload={reload} onMade={setOpenId} />}
      <div className="card">
        {items.length === 0 ? (
          <p className="muted">No exams yet. Add one, then upload its grades or type them in.</p>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Student</th>
                  {items.map((i) => (
                    <th key={i.item_id}>
                      <button className="link-button" onClick={() => setOpenId(i.item_id)}>
                        {i.title}
                      </button>
                      <div className="muted">out of {i.max_score}</div>
                      <Published item={i} />
                    </th>
                  ))}
                  <th>Total</th>
                </tr>
              </thead>
              <tbody>
                {participants.map((p) => (
                  <tr key={p.participant_id}>
                    <td>
                      {p.name}
                      <div className="muted">{p.student_number}</div>
                    </td>
                    {items.map((i) => (
                      <td key={i.item_id}>{p.grades[i.item_id]?.score ?? <span className="muted">none</span>}</td>
                    ))}
                    <td>
                      <strong>{percent(total(items, p.grades))}</strong>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {items.length > 0 && (
          <p className="muted" style={{ marginTop: 12 }}>
            Click an exam or assignment to enter, upload or publish its grades. The total counts only graded work.
          </p>
        )}
      </div>
    </>
  );
}

/** Points reached of the points possible, in the work that has a grade. */
export function total(items: GradeItem[], grades: Record<string, Grade | undefined>): number | null {
  const graded = items.filter((i) => grades[i.item_id]);
  const best = graded.reduce((sum, i) => sum + i.max_score, 0);
  return best ? Math.round((1000 * graded.reduce((sum, i) => sum + grades[i.item_id]!.score, 0)) / best) / 10 : null;
}
export const percent = (value: number | null) => (value === null ? 'None yet' : `${value}%`);

const Published = ({ item }: { item: GradeItem }) => (
  <span className={`pill ${item.published_at ? 'pill-success' : 'pill-muted'}`}>{item.published_at ? 'Grades published' : 'Grades hidden'}</span>
);

// ---------- add or change an exam or assignment ----------

interface FormProps {
  kind: GradeItem['kind'];
  courseId: string;
  item?: GradeItem;
  reload: () => Promise<void>;
  onClose: () => void;
  onMade?: (itemId: string) => void;
}

function ItemForm({ kind, courseId, item, reload, onClose, onMade }: FormProps) {
  const [title, setTitle] = useState(item?.title ?? '');
  const [max, setMax] = useState(String(item?.max_score ?? 100));
  const [due, setDue] = useState(toField(item?.due_at ?? null));
  const [instructions, setInstructions] = useState(item?.instructions ?? '');
  const { busy, error, run } = useAction();
  const exam = kind === 'EXAM';
  return (
    <form
      className="card add-file"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const values = { title, max_score: Number(max), due_at: fromField(due), instructions };
          const saved = item
            ? await apiFetch<GradeItem>(`${PROF}/items/${item.item_id}`, { method: 'PATCH', body: JSON.stringify(values) })
            : await apiFetch<GradeItem>(`${PROF}/courses/${courseId}/items`, { method: 'POST', body: JSON.stringify({ kind, ...values }) });
          await reload();
          onClose();
          onMade?.(saved.item_id);
        });
      }}
    >
      <div className="form-row">
        <div className="field" style={{ flex: '1 1 240px' }}>
          <label htmlFor="item-title">{exam ? 'Exam name' : 'Assignment name'}</label>
          <input id="item-title" className="input" maxLength={200} placeholder={exam ? 'Midterm' : 'Report 1'} value={title} onChange={(e) => setTitle(e.target.value)} required />
        </div>
        <div className="field" style={{ flex: '0 1 130px' }}>
          <label htmlFor="item-max">Maximum grade</label>
          <input id="item-max" className="input" type="number" min={0.5} max={1000} step={0.5} value={max} onChange={(e) => setMax(e.target.value)} required />
        </div>
        <div className="field" style={{ flex: '0 1 220px' }}>
          <label htmlFor="item-due">{exam ? 'Exam date (optional)' : 'Due date (optional)'}</label>
          <input id="item-due" className="input" type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
        </div>
      </div>
      <div className="field">
        <label htmlFor="item-text">{exam ? 'Notes for students (optional)' : 'What should students do?'}</label>
        <textarea id="item-text" className="textarea" rows={3} maxLength={10000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
      </div>
      <p className="muted">Students of this course see it at once. Its grades stay hidden until you publish them.</p>
      <ErrorNote text={error} />
      <div className="row">
        <button className="btn btn-primary btn-sm" type="submit" disabled={busy || !title.trim()}>
          {item ? 'Save' : exam ? 'Create exam' : 'Create assignment'}
        </button>
        <button className="btn btn-outline btn-sm" type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}

// ---------- one exam or assignment: files, grades, publish ----------

function ItemPage({ item, book, reload, onBack }: { item: GradeItem; book: Book; reload: () => Promise<void>; onBack: () => void }) {
  const [changes, setChanges] = useState<Record<string, { score: string; feedback: string }>>({});
  const [file, setFile] = useState<File | null>(null);
  const [fileField, setFileField] = useState(0);
  const [result, setResult] = useState<{ text: string; errors: BadRow[] } | null>(null);
  const [mode, setMode] = useState<'' | 'edit' | 'delete'>('');
  const { busy, error, run } = useAction();
  const path = `${PROF}/items/${item.item_id}`;
  const graded = book.participants.filter((p) => p.grades[item.item_id]).length;
  const changed = Object.keys(changes).length;

  const valueOf = (p: Person) => changes[p.participant_id] ?? { score: String(p.grades[item.item_id]?.score ?? ''), feedback: p.grades[item.item_id]?.feedback ?? '' };
  const edit = (p: Person, part: Partial<{ score: string; feedback: string }>) => setChanges((c) => ({ ...c, [p.participant_id]: { ...valueOf(p), ...part } }));

  const save = () =>
    run(async () => {
      await apiFetch(`${path}/grades`, {
        method: 'PUT',
        body: JSON.stringify({
          grades: Object.entries(changes).map(([participant_id, c]) => ({ participant_id, score: c.score === '' ? null : Number(c.score), feedback: c.feedback })),
        }),
      });
      await reload();
      setChanges({});
      setResult({ text: 'The grades are saved.', errors: [] });
    });
  const upload = () =>
    run(async () => {
      setResult(null);
      const body = new FormData();
      body.append('file', file!);
      const r = await apiFetch<{ saved: number; empty: number; errors: BadRow[] }>(`${path}/grades/import`, { method: 'POST', body });
      await reload();
      setChanges({});
      setFile(null);
      setFileField((n) => n + 1);
      setResult({ text: `${r.saved} grades saved.${r.empty ? ` ${r.empty} rows had no grade.` : ''}`, errors: r.errors });
    });

  if (mode === 'edit') return <ItemForm kind={item.kind} courseId={item.course_id} item={item} reload={reload} onClose={() => setMode('')} />;
  return (
    <>
      <div className="card">
        <button className="link-button" onClick={onBack}>
          <ArrowLeft size={14} /> Back
        </button>
        <div className="card-head" style={{ marginBottom: 6 }}>
          <h3 className="reader-title">{item.title}</h3>
          <Published item={item} />
        </div>
        <p className="muted">
          {item.kind === 'EXAM' ? 'Exam' : 'Assignment'}, out of {item.max_score}.{' '}
          {item.due_at && `${item.kind === 'EXAM' ? 'On' : 'Due'} ${fullDate(item.due_at)}. `}
          {graded} of {book.participants.length} students graded.
        </p>
        {item.instructions && <p className="plain-text">{item.instructions}</p>}
        <div className="row" style={{ marginTop: 14 }}>
          <button
            className={`btn btn-sm ${item.published_at ? 'btn-outline' : 'btn-teal'}`}
            disabled={busy || changed > 0 || (!item.published_at && graded === 0)}
            onClick={() =>
              run(async () => {
                await apiFetch(`${path}/${item.published_at ? 'unpublish' : 'publish'}`, { method: 'POST' });
                setResult(null);
                await reload();
              })
            }
          >
            {item.published_at ? 'Hide grades from students' : 'Publish grades to students'}
          </button>
          <button className="btn btn-outline btn-sm" onClick={() => setMode('edit')}>
            Change details
          </button>
          <button className="btn btn-outline btn-sm" onClick={() => setMode('delete')}>
            Delete
          </button>
        </div>
        {mode === 'delete' && (
          <div className="note note-error">
            <p>Delete &quot;{item.title}&quot; with all its grades{item.kind === 'ASSIGNMENT' ? ' and the files students handed in' : ''}? This cannot be undone.</p>
            <div className="row" style={{ marginTop: 10 }}>
              <button
                className="btn btn-danger btn-sm"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await apiFetch(`${path}?with_grades=true`, { method: 'DELETE' });
                    await reload();
                    onBack();
                  })
                }
              >
                Delete for good
              </button>
              <button className="btn btn-outline btn-sm" onClick={() => setMode('')}>
                Keep it
              </button>
            </div>
          </div>
        )}
      </div>

      <form
        className="card add-file"
        onSubmit={(e) => {
          e.preventDefault();
          void upload();
        }}
      >
        <h3 className="card-title">Upload the grades</h3>
        <p className="muted">Excel (.xlsx) or CSV with the columns Student ID (or Email) and Grade. A Feedback column is optional.</p>
        <div className="form-row">
          <input key={fileField} className="input" style={{ flex: '1 1 260px' }} aria-label="Grade list" type="file" accept=".xlsx,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <button className="btn btn-primary btn-sm" type="submit" disabled={!file || busy}>
            <Upload size={14} /> Upload grades
          </button>
          <button
            className="btn btn-outline btn-sm"
            type="button"
            disabled={book.participants.length === 0}
            onClick={() =>
              downloadCsv(`${item.title}-grades.csv`.replace(/[\\/:*?"<>|]/g, ' '), [
                ['Student ID', 'Name', 'Email', 'Grade', 'Feedback'],
                ...book.participants.map((p) => [p.student_number, p.name, p.email, p.grades[item.item_id]?.score ?? '', p.grades[item.item_id]?.feedback ?? '']),
              ])
            }
          >
            <Download size={14} /> List to fill in
          </button>
        </div>
      </form>
      <ErrorNote text={error} />
      {result && <ImportResult {...result} />}

      <div className="card">
        <div className="card-head">
          <h3 className="card-title">Grades</h3>
          <button className="btn btn-primary btn-sm" disabled={busy || changed === 0} onClick={save}>
            Save grades{changed > 0 && ` (${changed} changed)`}
          </button>
        </div>
        {book.participants.length === 0 ? (
          <p className="muted">This course has no students yet. Add them under Participants.</p>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Student</th>
                  {item.kind === 'ASSIGNMENT' && <th>Handed in</th>}
                  <th>Grade out of {item.max_score}</th>
                  <th>Feedback</th>
                </tr>
              </thead>
              <tbody>
                {book.participants.map((p) => {
                  const work = p.submissions[item.item_id];
                  return (
                    <tr key={p.participant_id}>
                      <td>
                        {p.name}
                        <div className="muted">{p.student_number}</div>
                      </td>
                      {item.kind === 'ASSIGNMENT' && (
                        <td>
                          {work ? (
                            <>
                              <button className="link-button" onClick={() => run(() => openFile(`${PROF}/submissions/${work.submission_id}`, work.file_name))}>
                                <FileText size={14} /> {work.file_name}
                              </button>
                              <div className="muted">
                                {fullDate(work.submitted_at)} {work.late && <span className="pill pill-warning">Late</span>}
                              </div>
                            </>
                          ) : (
                            <span className="muted">Nothing yet</span>
                          )}
                        </td>
                      )}
                      <td>
                        <input
                          className="input"
                          style={{ width: 100 }}
                          type="number"
                          min={0}
                          max={item.max_score}
                          step="any"
                          aria-label={`Grade of ${p.name}`}
                          value={valueOf(p).score}
                          onChange={(e) => edit(p, { score: e.target.value })}
                        />
                      </td>
                      <td>
                        <input className="input" style={{ minWidth: 160 }} aria-label={`Feedback for ${p.name}`} maxLength={10000} value={valueOf(p).feedback} onChange={(e) => edit(p, { feedback: e.target.value })} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
