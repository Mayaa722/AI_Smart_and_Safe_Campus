/** Used by the course pages of the professor and of the student. */
import { useState } from 'react';

export interface GradeItem {
  item_id: string;
  course_id: string;
  kind: 'EXAM' | 'ASSIGNMENT';
  title: string;
  instructions: string;
  due_at: string | null;
  max_score: number;
  /** When the grades were published. null = students cannot see them. */
  published_at: string | null;
}

export interface Submission {
  submission_id: string;
  file_name: string;
  size_bytes: number;
  submitted_at: string;
  late: boolean;
}

export interface Grade {
  score: number;
  feedback: string;
}

export interface Announcement {
  announcement_id: string;
  title: string;
  text: string;
  posted_at: string;
  posted_by: string;
}

/** Runs one request at a time and keeps its error for the page. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError('');
    try {
      await work();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (id: T) => void }) {
  return (
    <div className="course-tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={t.id === value} className={t.id === value ? 'active' : ''} onClick={() => onChange(t.id)}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Announcements({ list, onDelete }: { list: Announcement[]; onDelete?: (a: Announcement) => void }) {
  if (list.length === 0) return <div className="card muted">There are no announcements yet.</div>;
  return (
    <>
      {list.map((a) => (
        <article key={a.announcement_id} className="card">
          <div className="card-head" style={{ marginBottom: 6 }}>
            <h3 className="card-title">{a.title}</h3>
            {onDelete && (
              <button className="btn btn-outline btn-sm" onClick={() => onDelete(a)} aria-label={`Delete ${a.title}`}>
                Delete
              </button>
            )}
          </div>
          <p className="muted">
            {a.posted_by}, {fullDate(a.posted_at)}
          </p>
          <p className="plain-text">{a.text}</p>
        </article>
      ))}
    </>
  );
}

export const fullDate = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });

/** The server's time <-> the value of a date and time field, which is in the user's own time. */
export const toField = (iso: string | null) => {
  if (!iso) return '';
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
};
export const fromField = (value: string) => (value ? new Date(value).toISOString() : null);

/** Saves a table as a CSV file that Excel opens correctly, with Arabic names too. */
export function downloadCsv(fileName: string, rows: (string | number)[][]) {
  const cell = (value: string | number) => {
    const text = typeof value === 'string' && /^[=+\-@\t]/.test(value) ? `'${value}` : String(value); // never a formula
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const url = URL.createObjectURL(new Blob(['\uFEFF' + rows.map((r) => r.map(cell).join(',')).join('\r\n')], { type: 'text/csv' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(url);
}
