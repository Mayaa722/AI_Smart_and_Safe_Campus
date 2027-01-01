import { useRef, type ReactNode } from 'react';
import { setSoundOff, useSoundState, type SoundState } from '../lib/alarm';
import { isUrgent, NAME, whyUrgent } from '../lib/rules';
import { go, incidentPath } from '../lib/route';
import { useTheme } from '../lib/theme';
import type { IncidentItem } from '../types';
import { Logo } from './Brand';
import { Icon, LevelMark } from './Icon';

export function ThemeButton() {
  const [theme, toggle] = useTheme();
  return (
    <button type="button" className="icon-button" onClick={toggle} aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
      <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={22} />
    </button>
  );
}

const SOUND: Record<SoundState, { text: string; label: string }> = {
  on: { text: '', label: 'Turn the alarm sound off' },
  off: { text: 'Sound off', label: 'Sound off. Turn the alarm sound on' },
  blocked: { text: 'Click for sound', label: 'Click for sound. The browser needs one click first' },
};

function SoundButton() {
  const state = useSoundState();
  // The first click on the page already unblocks the sound, so the same click must not turn it off.
  const before = useRef(state);
  const remember = () => {
    before.current = state;
  };
  const { text, label } = SOUND[state];
  return (
    <button
      type="button"
      className={`icon-button sound ${state}`}
      onPointerDownCapture={remember}
      onKeyDownCapture={remember}
      onClick={() => before.current !== 'blocked' && setSoundOff(state !== 'off')}
      aria-label={label}
      title={label}
    >
      <Icon name={state === 'on' ? 'sound' : 'soundOff'} size={22} />
      {text && <span>{text}</span>}
    </button>
  );
}

interface TaskbarProps {
  area: 'Security' | 'Clinic';
  userName: string;
  /** null while the first connection is being made */
  connected: boolean | null;
  links: { path: string; label: string; current: boolean }[];
  onRefresh: () => void;
  onSignOut: () => void;
}

export function Taskbar({ area, userName, connected, links, onRefresh, onSignOut }: TaskbarProps) {
  return (
    <>
      <header className="taskbar">
        <a className="home" href="#/" aria-label={`Nexora ${area}, first page`}>
          <Logo />
          <span>{area}</span>
        </a>
        <nav aria-label="Pages">
          {links.map((l) => (
            <a key={l.path} href={`#/${l.path}`} aria-current={l.current ? 'page' : undefined}>
              {l.label}
            </a>
          ))}
        </nav>
        <div className="me">
          <span className={`live${connected ? '' : ' off'}`} role="status">
            <i />
            {connected ? 'Live' : connected === null ? 'Connecting' : 'Reconnecting'}
          </span>
          <SoundButton />
          <ThemeButton />
          <button type="button" className="icon-button" onClick={onRefresh} aria-label="Refresh" title="Refresh">
            <Icon name="refresh" />
          </button>
          <button type="button" className="icon-button" onClick={onSignOut} aria-label={`Sign out ${userName}`} title={`Sign out ${userName}`}>
            <Icon name="out" />
          </button>
        </div>
      </header>
      <div className="tape" />
    </>
  );
}

export function OfflineBar({ connected, what }: { connected: boolean | null; what: string }) {
  if (connected !== false) return null;
  return (
    <div className="notice waiting" role="alert">
      <p>
        <b>The live connection dropped.</b> New {what} may be missing. It reconnects by itself and then loads everything again.
      </p>
    </div>
  );
}

/** Shown on every Security page while an incident that is not on the screen is urgent. */
export function UrgentBar({ incidents, except, another }: { incidents: IncidentItem[]; except?: string[]; another?: boolean }) {
  const urgent = incidents.find((i) => isUrgent(i) && !except?.includes(i.incident_id));
  if (!urgent) return null;
  return (
    <div role="alert">
      <button type="button" className="notice urgent" onClick={() => go(incidentPath(urgent.incident_id))}>
        <LevelMark level="critical" size={26} />
        <b>{another ? 'Another urgent incident' : 'Urgent incident'}</b>
        <span>
          {NAME[urgent.event_type]}, {urgent.location}. {whyUrgent(urgent)}
        </span>
        <em>Open it</em>
      </button>
    </div>
  );
}

export function ErrorNote({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <p className="error-note" role="alert">
      {children}
    </p>
  );
}

export function ComingSoon({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2>{title}</h2>
      <p className="muted">{children} Coming soon.</p>
    </section>
  );
}
