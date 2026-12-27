import { Cloud, CloudLightning, CloudRain, CloudSun, Eye, Footprints, Sun, Wind, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { apiFetch } from '../api';
import { GlimCharacter } from './GlimCharacter';
import { ErrorNote } from './parts';

export type ActivityKey = 'breathing' | 'senses' | 'walk';

const MOODS = [
  { label: 'Very low', icon: CloudLightning },
  { label: 'Low', icon: CloudRain },
  { label: 'Okay', icon: Cloud },
  { label: 'Good', icon: CloudSun },
  { label: 'Very good', icon: Sun },
];
const STRESS = ['Calm', 'Okay', 'Tense', 'Heavy', 'Too much'];

/** "server" is the activity's title on the server. Its length in minutes comes from there. */
const ACTIVITIES: { key: ActivityKey; title: string; server: string; minutes: number; icon: typeof Eye }[] = [
  { key: 'breathing', title: 'Breathe with Foxy', server: 'Slow breathing', minutes: 3, icon: Wind },
  { key: 'senses', title: 'Five senses', server: 'Five senses', minutes: 5, icon: Eye },
  { key: 'walk', title: 'Short walk', server: 'Short walk', minutes: 10, icon: Footprints },
];

const SENSES = [
  [5, 'things you can see'],
  [4, 'things you can touch'],
  [3, 'things you can hear'],
  [2, 'things you can smell'],
  [1, 'thing you can taste'],
] as const;

interface TodayProps {
  active: boolean;
  open: boolean;
  setOpen: (open: boolean) => void;
  /** 1 to 5, 0 = not chosen. The page keeps it, because the sky follows it. */
  mood: number;
  setMood: (mood: number) => void;
  onActivity: (key: ActivityKey) => void;
  onSaved: () => void;
  /** The student wants to talk after saving. */
  onTalk: () => void;
}

/** Beside the chat: today's check-in and the calming activities. Closed until the student presses "Check in". */
export function GlimToday({ active, open, setOpen, mood, setMood, onActivity, onSaved, onTalk }: TodayProps) {
  const [stress, setStress] = useState(0);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState('');
  const [minutes, setMinutes] = useState<Record<string, number>>({});

  useEffect(() => {
    if (!active) return;
    apiFetch<{ title: string; duration_minutes: number }[]>('/wellbeing/student/activities')
      .then((list) => setMinutes(Object.fromEntries(list.map((a) => [a.title, a.duration_minutes]))))
      .catch(() => {}); // the usual lengths stay
  }, [active]);

  const save = async () => {
    setSaving(true);
    setError('');
    try {
      await apiFetch('/wellbeing/student/check-ins', { method: 'POST', body: JSON.stringify({ mood, stress }) });
      setSaved(true);
      onSaved();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  if (!open) return null;

  return (
    <aside id="glim-today" className="glim-today" aria-label="Today">
      <section>
        <div className="glim-card-head">
          <div>
            <h2>Today&apos;s check-in</h2>
            <p className="glim-small">Only you can see this.</p>
          </div>
          <button
            type="button"
            className="glim-button glim-icon-button"
            aria-label="Close the Today panel"
            onClick={() => setOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        <div className="glim-ask mood">
          <span>1. Your mood</span>
          <strong id="glim-mood">How are you today?</strong>
          <div className="glim-moods" role="group" aria-labelledby="glim-mood">
            {MOODS.map(({ label, icon: Icon }, i) => (
              <button
                key={label}
                type="button"
                className="glim-mood"
                aria-pressed={mood === i + 1}
                onClick={() => {
                  setMood(i + 1);
                  setSaved(false);
                }}
              >
                <Icon size={22} aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="glim-ask stress">
          <span>2. Your stress</span>
          <strong id="glim-stress">How stressed are you?</strong>
          <div className="glim-bars" role="group" aria-labelledby="glim-stress">
            {STRESS.map((label, i) => (
              <button
                key={label}
                type="button"
                className={i < stress ? 'glim-bar filled' : 'glim-bar'}
                aria-pressed={stress === i + 1}
                onClick={() => {
                  setStress(i + 1);
                  setSaved(false);
                }}
              >
                <i aria-hidden="true" style={{ height: 16 + i * 8 }} />
                {label}
              </button>
            ))}
          </div>
        </div>

        <ErrorNote text={error} />
        {saved ? (
          <div className="glim-after">
            <div className="glim-saved" role="status">
              Saved. Thanks for checking in today.
            </div>
            <strong>Do you want to talk more about it?</strong>
            <div className="glim-dialog-actions">
              <button type="button" className="glim-button primary" onClick={onTalk}>
                Yes, open the chat
              </button>
              <button type="button" className="glim-button" onClick={() => setOpen(false)}>
                Not now
              </button>
            </div>
          </div>
        ) : (
          <button type="button" className="glim-button primary wide" disabled={!mood || !stress || saving} onClick={save}>
            {saving ? 'Saving…' : 'Save check-in'}
          </button>
        )}
      </section>

      <section>
        <h2>Calm down with Foxy</h2>
        <div className="glim-activities">
          {ACTIVITIES.map(({ key, title, server, minutes: usual, icon: Icon }) => (
            <button key={key} type="button" className="glim-activity" onClick={() => onActivity(key)}>
              <Icon size={20} aria-hidden="true" />
              <strong>{title}</strong>
              <small>{minutes[server] ?? usual} min</small>
            </button>
          ))}
        </div>
      </section>
    </aside>
  );
}

interface ActivityProps {
  activity: ActivityKey;
  /** The safety reply this activity would cover, or ''. It is shown first, and nothing moves. */
  help: string;
  onDone: () => void;
}

/** One calming activity, shown over the messages. The help number under the chat stays visible. */
export function GlimActivity({ activity, help, onDone }: ActivityProps) {
  const title = ACTIVITIES.find((a) => a.key === activity)!.title;
  const done = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    done.current?.focus({ preventScroll: true });
    return () => before?.focus({ preventScroll: true });
  }, []);

  return (
    <div
      className="glim-overlay"
      role="dialog"
      aria-label={title}
      onKeyDown={(e) => {
        if (e.key === 'Escape') onDone();
      }}
    >
      {help && <div className="glim-bubble help">{help}</div>}
      <div className="glim-overlay-title">{title}</div>
      {activity === 'breathing' && (
        <>
          <div className="glim-breath-space" aria-hidden="true">
            <div className="glim-breath">
              <GlimCharacter size={200} breathing />
            </div>
          </div>
          <div className="glim-breath-text" aria-hidden="true">
            <span className="in">Breathe in… 4</span>
            <span className="out">Breathe out… 6</span>
          </div>
          <p>
            {help
              ? 'Breathe in for 4 seconds, and out for 6 seconds.'
              : "Breathe in for 4 seconds as Foxy grows, and out for 6 seconds as Foxy shrinks."}{' '}
            Keep going for about 3 minutes. Stop if you feel dizzy or uncomfortable.
          </p>
        </>
      )}
      {activity === 'senses' && (
        <ol className="glim-senses">
          {SENSES.map(([count, text]) => (
            <li key={count}>
              <strong>{count}</strong> {text}
            </li>
          ))}
        </ol>
      )}
      {activity === 'walk' && (
        <p className="glim-walk">
          Step outside or walk a quiet corridor for 10 minutes. Leave your phone in your pocket, and notice your steps and
          the air. I&apos;ll be here when you&apos;re back.
        </p>
      )}
      <button ref={done} type="button" className="glim-button primary" onClick={onDone}>
        I&apos;m done
      </button>
    </div>
  );
}
