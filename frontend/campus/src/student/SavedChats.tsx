import { Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../api';
import type { BloomChatSummary } from '../types';
import { ErrorNote } from './parts';

interface Props {
  /** The "save chat history" switch. Chats saved earlier stay here after it is turned off. */
  saving: boolean;
  openId: string;
  /** Any new value loads the list again. */
  changed: number;
  busy: boolean;
  onOpen: (chatId: string) => Promise<void>;
  /** Without an id: all chats are gone. */
  onDeleted: (chatId?: string) => void;
}

const CHATS = '/wellbeing/student/chats';

/** The student's own saved Bloom chats: open, continue or delete them. */
export function SavedChats({ saving, openId, changed, busy, onOpen, onDeleted }: Props) {
  const [chats, setChats] = useState<BloomChatSummary[]>([]);
  const [confirming, setConfirming] = useState(''); // a chat id, or 'all'
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => setChats(await apiFetch<BloomChatSummary[]>(CHATS)), []);

  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [load, changed, openId]);

  const run = async (work: () => Promise<unknown>) => {
    setWorking(true);
    setError('');
    try {
      await work();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setWorking(false);
    }
  };

  const remove = () =>
    run(async () => {
      const all = confirming === 'all';
      await apiFetch(all ? CHATS : `${CHATS}/${confirming}`, { method: 'DELETE' });
      onDeleted(all ? undefined : confirming);
      setConfirming('');
      await load();
    });

  if (chats.length === 0 && !saving && !error) return null;

  return (
    <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h4 style={{ fontSize: 14.5, fontWeight: 700 }}>Saved chats</h4>
        {chats.length > 1 && (
          <button className="btn btn-outline btn-sm" disabled={working || busy} onClick={() => setConfirming('all')}>
            <Trash2 size={14} /> Delete all
          </button>
        )}
      </div>

      {chats.length === 0 && (
        <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>No saved chats yet.</span>
      )}
      {chats.map((c) => (
        <div key={c.conversation_id} style={{ display: 'flex', gap: 8 }}>
          <button
            className="btn btn-outline btn-sm"
            style={{ flex: 1 }}
            aria-pressed={c.conversation_id === openId}
            disabled={working || busy}
            onClick={() => run(() => onOpen(c.conversation_id))}
          >
            {new Date(c.started_at).toLocaleString()} · {c.messages} messages
            {c.conversation_id === openId && ' · open'}
          </button>
          <button
            className="btn btn-outline btn-sm"
            aria-label="Delete this chat"
            disabled={working || busy}
            onClick={() => setConfirming(c.conversation_id)}
          >
            <Trash2 size={14} />
          </button>
        </div>
      ))}

      {confirming && (
        <div className="note note-error">
          <p>{confirming === 'all' ? 'Delete all your chats?' : 'Delete this chat?'} This cannot be undone.</p>
          <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
            <button className="btn btn-danger btn-sm" disabled={working || busy} onClick={remove}>
              Delete for good
            </button>
            <button className="btn btn-outline btn-sm" disabled={working} onClick={() => setConfirming('')}>
              Keep
            </button>
          </div>
        </div>
      )}
      <ErrorNote text={error} />
    </div>
  );
}
