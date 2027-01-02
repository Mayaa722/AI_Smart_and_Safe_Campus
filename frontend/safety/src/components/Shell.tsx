import type { ReactNode } from 'react';
import { useSoundState } from '../lib/alarm';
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

/** Only while the browser still blocks the sound. Any click on the page starts it, so this button does nothing more. */
function SoundReminder() {
  if (useSoundState() !== 'blocked') return null;
  const label = 'Click for sound. The browser needs one click first';
  return (
    <button type="button" className="icon-button sound" aria-label={label} title={label}>
      <Icon name="soundOff" size={22} />
      <span>Click for sound</span>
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
          <SoundReminder />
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
