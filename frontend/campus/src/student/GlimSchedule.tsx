import { Plus, Trash2, Upload, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ErrorNote } from './parts';
import { docxText } from './readFile';

export interface ScheduleItem {
  id: string;
  title: string;
  code: string;
  kind: string;
  day: string;
  date: string;
  start: string;
  end: string;
}

const KINDS = ['class', 'quiz', 'exam', 'assignment', 'other'];
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MAX_TEXT = 4000; // the server's limit

const FIELDS = ['title', 'code', 'kind', 'day', 'date', 'start', 'end'] as const;

/** The server reads text, not rows: one line per item, with the names its schedule reader uses. */
function asText(items: ScheduleItem[]): string {
  return items
    .map((i) => FIELDS.filter((f) => i[f].trim()).map((f) => `${f}: ${i[f].trim()}`).join('; '))
    .join('\n');
}

/** What is wrong with the rows, or '' when they can be saved. */
function problem(items: ScheduleItem[]): string {
  for (const [n, i] of items.entries()) {
    if (!i.title.trim()) return `Item ${n + 1} needs a name.`;
    if (!i.day && !i.date) return `"${i.title}" needs a day or a date.`;
    if (i.start && i.end && i.start >= i.end) return `"${i.title}" must end after it starts.`;
  }
  return asText(items).length > MAX_TEXT ? 'This schedule is too long. Please remove some items.' : '';
}

interface Props {
  /** The schedule this chat uses now. */
  items: ScheduleItem[];
  /** Sends the text to the server. null: it answered with a help reply, which the chat shows. */
  onRead: (text: string) => Promise<{ items: ScheduleItem[]; dropped: number } | null>;
  onRemove: () => Promise<void>;
  onClose: () => void;
}

export function GlimSchedule({ items, onRead, onRemove, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [step, setStep] = useState<'text' | 'rows'>(items.length ? 'rows' : 'text');
  const [text, setText] = useState('');
  const [way, setWay] = useState<'file' | 'type'>('file');
  const [fileName, setFileName] = useState(''); // the file the rows came from
  const [rows, setRows] = useState(items);
  const [changed, setChanged] = useState(false);
  const [unconfirmed, setUnconfirmed] = useState(false); // read by the server, not yet accepted by the student
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const box = dialog.current;
    box?.showModal();
    return () => box?.close();
  }, []);

  const run = async (work: () => Promise<void>) => {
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

  /** sent: the rows the text was made of, to see if the server read them differently. */
  const read = (source: string, sent?: ScheduleItem[]) =>
    run(async () => {
      const result = await onRead(source);
      if (!result) return onClose();
      setRows(result.items);
      setChanged(false);
      setUnconfirmed(true);
      setStep('rows');
      const left = result.dropped ? ` ${result.dropped} could not be read and were left out.` : '';
      setNote(
        result.items.length
          ? `${
              !sent
                ? 'Please check what Foxy understood.'
                : asText(sent) === asText(result.items)
                  ? 'Updated. Please confirm.'
                  : 'Updated, but Foxy read some items differently. Please check them.'
            }${left}`
          : `No classes or deadlines were found.${left} Add them below, or paste the text again.`,
      );
    });

  const upload = async (file: File) => {
    setError('');
    try {
      const found = await docxText(file);
      if (!found) return setError('No text was found in this file.');
      if (found.length > MAX_TEXT) return setError('This file is too long. Please upload only your schedule.');
      setFileName(file.name);
      await read(found);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const remove = () =>
    run(async () => {
      await onRemove();
      onClose();
    });

  /** Nothing the student did not confirm stays in use. */
  const leave = () => {
    if (busy) return;
    if (unconfirmed) remove();
    else onClose();
  };

  const confirm = () => {
    if (!rows.length) return remove();
    if (!changed) return onClose();
    const wrong = problem(rows);
    if (wrong) setError(wrong);
    else read(asText(rows), rows);
  };

  const edit = (id: string, change: Partial<ScheduleItem>) => {
    setRows((all) => all.map((r) => (r.id === id ? { ...r, ...change } : r)));
    setChanged(true);
  };

  return (
    <dialog
      ref={dialog}
      className="glim-dialog wide"
      aria-labelledby="glim-schedule-title"
      onCancel={(e) => {
        e.preventDefault();
        leave();
      }}
    >
      <div className="glim-card-head">
        <h2 id="glim-schedule-title">My schedule</h2>
        <button type="button" className="glim-button glim-icon-button" aria-label="Close" onClick={leave} disabled={busy}>
          <X size={18} />
        </button>
      </div>
      <p className="glim-small">Foxy uses this in the current chat only. It is never saved.</p>

      {step === 'text' ? (
        <>
          <div className="glim-tabs" role="group" aria-label="How to add your schedule">
            <button type="button" aria-pressed={way === 'file'} onClick={() => setWay('file')}>
              Upload a file
            </button>
            <button type="button" aria-pressed={way === 'type'} onClick={() => setWay('type')}>
              Type it
            </button>
          </div>
          <p className="glim-tip">Tip: write each course&apos;s name, not only its code.</p>
          {way === 'file' ? (
            <label className="glim-drop">
              <Upload size={28} aria-hidden="true" />
              <strong>{busy ? 'Reading…' : 'Upload your schedule'}</strong>
              <span>Word (.docx)</span>
              <input
                type="file"
                accept=".docx"
                disabled={busy}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = '';
                  if (file) upload(file);
                }}
              />
            </label>
          ) : (
            <>
          <label className="glim-question" htmlFor="glim-schedule-text">
            Your classes and deadlines
          </label>
          <textarea
            id="glim-schedule-text"
            className="textarea"
            dir="auto"
            rows={7}
            maxLength={MAX_TEXT}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="For example: Mon 10:30-12:30 Deep Learning lecture; Deep Learning quiz Wed 10:30; assignment due Thu 11:59 pm."
          />
            </>
          )}
          <ErrorNote text={error} />
          <div className="glim-dialog-actions">
            {way === 'type' && (
              <button
                type="button"
                className="glim-button primary"
                disabled={!text.trim() || busy}
                onClick={() => {
                  setFileName('');
                  read(text);
                }}
              >
                {busy ? 'Reading…' : 'Read my schedule'}
              </button>
            )}
            <button type="button" className="glim-button" disabled={busy} onClick={leave}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <>
          {fileName && <p className="glim-file">{fileName}</p>}
          {note && (
            <p className="glim-saved" role="status">
              {note}
            </p>
          )}
          <div className="glim-rows">
            {rows.map((r, n) => (
              <fieldset key={r.id} className="glim-row" disabled={busy}>
                <legend>Item {n + 1}</legend>
                <label className="grow">
                  Name
                  <input className="input" maxLength={80} value={r.title} onChange={(e) => edit(r.id, { title: e.target.value })} />
                </label>
                <label>
                  Type
                  <select className="select" value={r.kind} onChange={(e) => edit(r.id, { kind: e.target.value })}>
                    {KINDS.map((k) => (
                      <option key={k}>{k}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Day
                  <select className="select" value={r.day} onChange={(e) => edit(r.id, { day: e.target.value })}>
                    <option value="">-</option>
                    {DAYS.map((d) => (
                      <option key={d}>{d}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Date
                  <input className="input" type="date" value={r.date} onChange={(e) => edit(r.id, { date: e.target.value })} />
                </label>
                <label>
                  Start
                  <input className="input" type="time" value={r.start} onChange={(e) => edit(r.id, { start: e.target.value })} />
                </label>
                <label>
                  End
                  <input className="input" type="time" value={r.end} onChange={(e) => edit(r.id, { end: e.target.value })} />
                </label>
                <button
                  type="button"
                  className="glim-button glim-icon-button"
                  aria-label={`Remove ${r.title || `item ${n + 1}`}`}
                  onClick={() => {
                    setRows((all) => all.filter((x) => x.id !== r.id));
                    setChanged(true);
                  }}
                >
                  <Trash2 size={16} />
                </button>
              </fieldset>
            ))}
          </div>
          <ErrorNote text={error} />
          <div className="glim-dialog-actions">
            <button type="button" className="glim-button primary" disabled={busy} onClick={confirm}>
              {busy ? 'Saving…' : !rows.length ? 'Use no schedule' : changed ? 'Save changes' : 'Confirm'}
            </button>
            <button
              type="button"
              className="glim-button"
              disabled={busy}
              onClick={() => {
                const blank = { title: '', code: '', kind: 'class', day: '', date: '', start: '', end: '' };
                setRows((all) => [...all, { id: `new-${Date.now()}`, ...blank }]);
                setChanged(true);
              }}
            >
              <Plus size={15} /> Add item
            </button>
            <button type="button" className="glim-button" disabled={busy} onClick={() => setStep('text')}>
              Start over
            </button>
            {rows.length > 0 && (
              <button type="button" className="glim-button danger" disabled={busy} onClick={remove}>
                Remove schedule
              </button>
            )}
          </div>
        </>
      )}
    </dialog>
  );
}
