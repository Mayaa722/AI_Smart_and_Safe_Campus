import { useCallback, useEffect, useRef, useState } from 'react';
import { apiFetch, post } from '../api';
import { ACTION, ACTION_HINT } from '../lib/rules';
import { clock } from '../lib/time';
import type { ActionType, IncidentItem } from '../types';
import { Icon } from './Icon';
import { ErrorNote } from './Shell';

interface Props {
  incident: IncidentItem;
  /** confirm = the first alert, which also confirms the incident. update = replaces the active alert. */
  kind: 'confirm' | 'update';
  onClose: () => void;
  onSent: (text: string) => void;
}

/** The last step before every student and professor is alerted. The text is ready and can be changed. */
export function AlertDialog({ incident, kind, onClose, onSent }: Props) {
  const [action, setAction] = useState<ActionType | null>(null);
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const dialog = useRef<HTMLDialogElement | null>(null);
  const draft = useRef(''); // the ready text, to know whether Security changed it
  const textNow = useRef('');
  textNow.current = text;
  const asked = useRef(0);
  const id = incident.incident_id;

  const loadDraft = useCallback(
    async (wanted: ActionType | null) => {
      const request = ++asked.current;
      try {
        const query = wanted ? `?action_type=${wanted}` : '';
        const next = await apiFetch<{ action_type: ActionType; instructions: string }>(
          `/safety/incidents/${id}/alert-draft${query}`,
        );
        if (request !== asked.current) return; // another action was chosen meanwhile
        setAction(next.action_type);
        // A text that Security wrote is never replaced.
        if (textNow.current === draft.current) setText(next.instructions);
        draft.current = next.instructions;
        setError('');
      } catch (err) {
        if (request === asked.current) setError(`The ready text could not be loaded. ${(err as Error).message}`);
      }
    },
    [id],
  );

  useEffect(() => {
    const element = dialog.current;
    if (element && !element.open) element.showModal();
    loadDraft(null);
  }, [loadDraft]);

  const send = async () => {
    if (!action || !text.trim() || sending) return;
    setSending(true);
    setError('');
    try {
      const body = { action_type: action, instructions: text.trim() };
      await post(`/safety/incidents/${id}/${kind === 'confirm' ? 'confirm' : 'alerts'}`, body);
      onSent(kind === 'confirm' ? 'Confirmed. The campus is being alerted.' : 'The updated alert is being sent.');
    } catch (err) {
      setError((err as Error).message);
      setSending(false);
    }
  };

  const current = incident.alerts?.[0];
  return (
    <dialog
      ref={dialog}
      className="alert-dialog"
      aria-labelledby="alert-title"
      onCancel={(e) => {
        e.preventDefault();
        if (!sending) onClose();
      }}
    >
      <header>
        <h2 id="alert-title">{kind === 'confirm' ? 'Confirm and alert the campus' : 'Send an updated alert'}</h2>
        <button type="button" className="icon-button" onClick={onClose} disabled={sending} aria-label="Close">
          <Icon name="close" size={22} />
        </button>
      </header>
      <div className="columns">
        <div className="edit">
          <fieldset>
            <legend>What should people do?</legend>
            {(Object.keys(ACTION) as ActionType[]).map((a) => (
              <label key={a} className="option">
                <input
                  type="radio"
                  name="action"
                  checked={action === a}
                  onChange={() => {
                    setAction(a);
                    loadDraft(a);
                  }}
                />
                <span>
                  {ACTION[a]} <small>{ACTION_HINT[a]}</small>
                </span>
              </label>
            ))}
          </fieldset>
          <label className="field">
            <span>Alert text</span>
            <textarea rows={7} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} placeholder="Write what people should do" />
          </label>
          {draft.current && text !== draft.current && (
            <button type="button" className="text-button" onClick={() => setText(draft.current)}>
              Use the ready text for “{action && ACTION[action].toLowerCase()}”
            </button>
          )}
        </div>
        <div className="preview">
          <span>What students and professors will see</span>
          <div className="alert-preview">
            <strong>
              {action ? ACTION[action] : 'Alert'}: {incident.location}
            </strong>
            <p>{text}</p>
          </div>
          <p className="muted">They never see the score, the severity or the picture.</p>
          {kind === 'update' && current && <p className="muted">This replaces the alert sent at {clock(current.sent_at)}.</p>}
        </div>
      </div>
      <ErrorNote>{error}</ErrorNote>
      <footer>
        <p>
          Goes to <b>every student and professor</b> at once.
        </p>
        <div className="row">
          <button type="button" className="button" onClick={onClose} disabled={sending}>
            Cancel
          </button>
          <button
            type="button"
            className="button strong"
            disabled={!action || !text.trim() || sending}
            // The second click of a double-click on the button that opened this window must not send it.
            onClick={(e) => e.detail < 2 && send()}
          >
            <Icon name="horn" />
            {sending ? 'Sending' : kind === 'confirm' ? 'Confirm and send alert' : 'Send updated alert'}
          </button>
        </div>
      </footer>
    </dialog>
  );
}
