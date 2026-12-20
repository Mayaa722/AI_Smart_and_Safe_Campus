/** The student list of a course: add one student, upload a list, remove a student. */
import { Download, Upload } from 'lucide-react';
import { useState } from 'react';
import { apiFetch } from '../api';
import { ErrorNote } from '../student/parts';
import type { Course } from '../types';
import type { Person } from './Gradebook';
import { downloadCsv, useAction } from './shared';

export interface BadRow {
  line: number;
  student: string;
  problem: string;
}

const PROF = '/education/professor';

/** What happened to an uploaded list, with every row that was not saved. */
export function ImportResult({ text, errors }: { text: string; errors: BadRow[] }) {
  return (
    <div className={`note ${errors.length ? 'note-error' : ''}`} role="status">
      <p>{text}</p>
      {errors.length > 0 && (
        <>
          <p>
            {errors.length} {errors.length === 1 ? 'row was' : 'rows were'} not saved. Correct the list and upload it again:
          </p>
          <ul style={{ paddingLeft: 20, maxHeight: 180, overflowY: 'auto' }}>
            {errors.map((e) => (
              <li key={e.line}>
                Row {e.line} ({e.student}): {e.problem}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

export function Participants({ course, people, reload }: { course: Course; people: Person[]; reload: () => Promise<void> }) {
  const [file, setFile] = useState<File | null>(null);
  const [fileField, setFileField] = useState(0); // a new number empties the file field
  const [form, setForm] = useState({ student_number: '', name: '', email: '' });
  const [result, setResult] = useState<{ text: string; errors: BadRow[] } | null>(null);
  const [removing, setRemoving] = useState('');
  const [search, setSearch] = useState('');
  const { busy, error, run } = useAction();
  const path = `${PROF}/courses/${course.course_id}/participants`;
  const found = people.filter((p) => `${p.name} ${p.student_number} ${p.email}`.toLowerCase().includes(search.trim().toLowerCase()));

  const upload = () =>
    run(async () => {
      setResult(null);
      const body = new FormData();
      body.append('file', file!);
      const r = await apiFetch<{ added: number; updated: number; unchanged: number; errors: BadRow[] }>(`${path}/import`, { method: 'POST', body });
      setResult({ text: `${r.added} added, ${r.updated} updated, ${r.unchanged} already in the course.`, errors: r.errors });
      setFile(null);
      setFileField((n) => n + 1);
      await reload();
    });

  const addOne = () =>
    run(async () => {
      setResult(null);
      await apiFetch(path, { method: 'POST', body: JSON.stringify(form) });
      setForm({ student_number: '', name: '', email: '' });
      await reload();
    });

  return (
    <>
      <div className="grid-2">
        <form
          className="card add-file"
          onSubmit={(e) => {
            e.preventDefault();
            void upload();
          }}
        >
          <h3 className="card-title">Upload a student list</h3>
          <p className="muted">
            Excel (.xlsx) or CSV with the columns Student ID, Name and Email. A participants list from Moodle works too.
          </p>
          <div className="field">
            <label htmlFor="students-file">Student list</label>
            <input key={fileField} id="students-file" className="input" type="file" accept=".xlsx,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
          <div className="row">
            <button className="btn btn-primary btn-sm" type="submit" disabled={!file || busy}>
              <Upload size={14} /> Upload students
            </button>
            <button
              className="btn btn-outline btn-sm"
              type="button"
              onClick={() => downloadCsv('student-list-example.csv', [['Student ID', 'Name', 'Email'], ['221001234', 'Example Student', 'student@example.com']])}
            >
              <Download size={14} /> Example list
            </button>
          </div>
        </form>
        <form
          className="card add-file"
          onSubmit={(e) => {
            e.preventDefault();
            void addOne();
          }}
        >
          <h3 className="card-title">Add one student</h3>
          {(
            [
              ['student_number', 'Student ID', 'text'],
              ['name', 'Name', 'text'],
              ['email', 'Email', 'email'],
            ] as const
          ).map(([key, label, type]) => (
            <div key={key} className="field">
              <label htmlFor={`student-${key}`}>{label}</label>
              <input id={`student-${key}`} className="input" type={type} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} required />
            </div>
          ))}
          <button className="btn btn-primary btn-sm" style={{ alignSelf: 'flex-start' }} type="submit" disabled={busy}>
            Add student
          </button>
        </form>
      </div>
      <ErrorNote text={error} />
      {result && <ImportResult {...result} />}

      <div className="card">
        <div className="card-head">
          <h3 className="card-title">Students in this course ({people.length})</h3>
          <input className="input" style={{ width: 240 }} aria-label="Search students" placeholder="Search…" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        {people.length === 0 ? (
          <p className="muted">No students yet. Upload your list or add them one by one.</p>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Student ID</th>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Account</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {found.map((p) => (
                  <tr key={p.participant_id}>
                    <td>{p.student_number}</td>
                    <td>{p.name}</td>
                    <td>{p.email}</td>
                    <td>
                      <span className={`pill ${p.pending ? 'pill-warning' : 'pill-success'}`}>{p.pending ? 'No account yet' : 'Connected'}</span>
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      {removing === p.participant_id ? (
                        <span className="row" style={{ justifyContent: 'flex-end' }}>
                          <button
                            className="btn btn-danger btn-sm"
                            disabled={busy}
                            onClick={() =>
                              run(async () => {
                                await apiFetch(`${PROF}/participants/${p.participant_id}`, { method: 'DELETE' });
                                setRemoving('');
                                await reload();
                              })
                            }
                          >
                            Remove from course
                          </button>
                          <button className="btn btn-outline btn-sm" onClick={() => setRemoving('')}>
                            Keep
                          </button>
                        </span>
                      ) : (
                        <button className="btn btn-outline btn-sm" onClick={() => setRemoving(p.participant_id)} aria-label={`Remove ${p.name}`}>
                          Remove
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {people.some((p) => p.pending) && (
          <p className="muted" style={{ marginTop: 12 }}>
            A student with no account yet can already get grades. They are connected when an account with the same student
            ID and email exists.
          </p>
        )}
      </div>
    </>
  );
}
