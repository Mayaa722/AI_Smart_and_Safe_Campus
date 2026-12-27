/** The frame of every Education page (spec section 6): safety line, top bar with the bell and the account menu,
 * the emergency box, and the menu at the bottom on a phone. */
import { createContext, ReactElement, ReactNode, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { apiFetch, connectCampusSocket, logoutCampus } from '../api';
import { NexoraLogo } from '../components/NexoraLogo';
import type { CampusAlert, User } from '../types';
import { usePrefs } from './prefs';
import { href } from './router';
import { Icon } from './ui';

interface Session {
  user: User;
  signOut: () => void;
}
const SessionContext = createContext<Session | null>(null);
export const useSession = () => useContext(SessionContext)!;

export interface NavItem {
  id: string;
  label: string;
  to: string;
  icon: () => ReactElement;
}

interface Props {
  user: User;
  onSignedOut: () => void;
  nav: NavItem[];
  active: string;
  /** education, or wellbeing on the Well-being pages */
  module?: 'education' | 'wellbeing';
  /** Where a notification leads. */
  linkOf: (n: Notice) => string;
  /** Extra line in the account menu (the professor's Timetable line). */
  menuExtra?: ReactNode;
  children: ReactNode;
}

export interface Notice {
  notification_id: string;
  kind: string;
  title: string;
  link: Record<string, string>;
  created_at: string;
  read: boolean;
}

export function Shell({ user, onSignedOut, nav, active, module = 'education', linkOf, menuExtra, children }: Props) {
  const { theme, t } = usePrefs();
  const [alerts, setAlerts] = useState<CampusAlert[] | null>(null);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    document.title = module === 'wellbeing' ? 'Nexora Well-being' : 'Nexora Education';
  }, [module]);

  const loadAlerts = useCallback(async () => {
    try {
      setAlerts(await apiFetch<CampusAlert[]>('/campus/alerts'));
    } catch {
      setAlerts(null); // not known: nothing is shown rather than a wrong "all clear"
    }
  }, []);

  useEffect(
    () =>
      connectCampusSocket((msg) => {
        // READY comes after every connection: catch up on what was missed
        if (msg.type === 'READY' || msg.type === 'ALERT' || msg.type === 'ALL_CLEAR') void loadAlerts();
        else if (msg.type === 'SESSION_EXPIRED') {
          sessionStorage.setItem('nx-session-ended', '1');
          onSignedOut();
        }
      }, setConnected),
    [loadAlerts, onSignedOut],
  );

  const signOut = useCallback(() => {
    void logoutCampus().finally(onSignedOut);
  }, [onSignedOut]);

  const activeAlerts = (alerts ?? []).filter((a) => !a.replaced);

  return (
    <SessionContext.Provider value={{ user, signOut }}>
      <div className="nx" data-module={module} data-theme={theme}>
        <a className="sr" href="#nx-main" onClick={(e) => { e.preventDefault(); document.getElementById('nx-main')?.focus(); }}>
          {t('Skip to the page')}
        </a>
        <Safety alerts={activeAlerts} known={alerts !== null && connected} onAcknowledged={(id) =>
          setAlerts((list) => list && list.map((a) => (a.alert_id === id ? { ...a, acknowledged: true } : a)))} />
        <header className="nx-top">
          <a className="nx-brand" href={href('home')} aria-label={t('Nexora home')}>
            <NexoraLogo height={30} />
            <span className="nx-brand-name">{t(module === 'wellbeing' ? 'Well-being' : 'Education')}</span>
          </a>
          <nav className="nx-nav" aria-label={t('Main')}>
            {nav.map((item) => (
              <a key={item.id} href={item.to} className={active === item.id ? 'on' : ''} aria-current={active === item.id ? 'page' : undefined}>
                {item.label}
              </a>
            ))}
          </nav>
          <div className="nx-tools">
            <ModeSwitch />
            <Bell linkOf={linkOf} />
            <Account user={user} onSignOut={signOut} extra={menuExtra} />
          </div>
        </header>
        <main id="nx-main" tabIndex={-1} style={{ outline: 'none', flex: 1, display: 'flex', flexDirection: 'column' }}>
          {children}
        </main>
        <nav className="nx-phone-menu" aria-label={t('Main')}>
          {nav.map((item) => (
            <button key={item.id} type="button" className={active === item.id ? 'on' : ''} aria-current={active === item.id ? 'page' : undefined}
              onClick={() => (window.location.hash = item.to)}>
              <item.icon />
              {item.label}
            </button>
          ))}
        </nav>
      </div>
    </SessionContext.Provider>
  );
}

// ---------- light and dark ----------

export function ModeSwitch() {
  const { theme, setTheme, t } = usePrefs();
  return (
    <div className="nx-mode" role="group" aria-label={t('Light or dark mode')}>
      <button type="button" aria-pressed={theme === 'light'} aria-label={t('Light mode')} title={t('Light mode')} onClick={() => setTheme('light')}>
        <Icon.sun />
      </button>
      <button type="button" aria-pressed={theme === 'dark'} aria-label={t('Dark mode')} title={t('Dark mode')} onClick={() => setTheme('dark')}>
        <Icon.moon />
      </button>
    </div>
  );
}

/** "English" when the page is in Arabic, "العربية" when it is in English: each in its own language. */
export function LanguageSwitch({ className = 'nx-plain' }: { className?: string }) {
  const { lang, setLang } = usePrefs();
  const next = lang === 'en' ? 'ar' : 'en';
  return (
    <button type="button" className={className} lang={next} onClick={() => setLang(next)}>
      {next === 'ar' ? 'العربية' : 'English'}
    </button>
  );
}

// ---------- menus ----------

/** A menu that closes on Escape, on a click outside, and when another one opens. */
function useMenu() {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        (box.current?.querySelector('button') as HTMLButtonElement | null)?.focus();
      }
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);
  useEffect(() => {
    const close = () => setOpen(false);
    window.addEventListener('hashchange', close);
    return () => window.removeEventListener('hashchange', close);
  }, []);
  return { open, setOpen, box };
}

const KIND: Record<string, string> = {
  ANNOUNCEMENT: 'Announcement',
  PUBLISHED: 'Newly published',
  QUIZ_READY: 'Practice quiz',
  FILE_FAILED: 'File not read',
  DRAFT_READY: 'Draft ready',
  HANDED_IN: 'Handed in',
};

function Bell({ linkOf }: { linkOf: (n: Notice) => string }) {
  const { t, date } = usePrefs();
  const { open, setOpen, box } = useMenu();
  const [data, setData] = useState<{ unread: number; notifications: Notice[] } | null>(null);

  const load = useCallback(() => apiFetch<{ unread: number; notifications: Notice[] }>('/education/notifications').then(setData, () => {}), []);
  useEffect(() => {
    void load();
    const timer = setInterval(load, 30_000);
    return () => clearInterval(timer);
  }, [load]);

  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next && data?.unread) {
      // seen when the list is opened; the list still shows which were new
      apiFetch('/education/notifications/read', { method: 'POST', body: JSON.stringify({ ids: null }) })
        .then(() => setData((d) => d && { ...d, unread: 0 }), () => {});
    }
    if (!next) void load();
  };

  const unread = data?.unread ?? 0;
  const label = unread ? `${t('Notifications')}, ${unread} ${t('new')}` : t('Notifications');
  return (
    <div className={`nx-menu${open ? ' open' : ''}`} ref={box}>
      <button type="button" aria-label={label} aria-expanded={open} onClick={toggle}>
        <Icon.bell />
        {unread > 0 && <span className="nx-dot" />}
      </button>
      {open && (
        <div className="nx-pop">
          <strong>{t('New')}</strong>
          {!data?.notifications.length && <p className="nx-muted" style={{ padding: '6px 12px 12px' }}>{t('Nothing new')}</p>}
          {data?.notifications.map((n) => (
            <a key={n.notification_id} href={linkOf(n)} className={n.read ? '' : 'unread'}>
              <span dir="auto">{n.title}</span>
              <small>
                {t(KIND[n.kind] ?? 'Notification')}, {date(n.created_at)}
              </small>
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

function Account({ user, onSignOut, extra }: { user: User; onSignOut: () => void; extra?: ReactNode }) {
  const { t } = usePrefs();
  const { open, setOpen, box } = useMenu();
  return (
    <div className={`nx-menu${open ? ' open' : ''}`} ref={box}>
      <button type="button" aria-label={t('Account menu')} aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="nx-wide-only" style={{ maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          <bdi>{user.name || t(user.role === 'PROFESSOR' ? 'Professor' : 'Student')}</bdi>
        </span>
        <span className="nx-phone-only" style={{ display: 'flex' }}><Icon.person /></span>
        <Icon.down />
      </button>
      {open && (
        <div className="nx-pop" style={{ width: 280 }}>
          <div style={{ padding: '10px 12px' }}>
            <bdi style={{ fontWeight: 600 }}>{user.name}</bdi>
            <small className="nx-muted" style={{ display: 'block', overflowWrap: 'anywhere' }}>{user.email}</small>
          </div>
          <LanguageSwitch className="" />
          {extra}
          <button type="button" onClick={onSignOut}>
            {t('Sign out')}
          </button>
        </div>
      )}
    </div>
  );
}

// ---------- safety ----------

const ACTION: Record<string, string> = {
  EVACUATE: 'Evacuate',
  AVOID_AREA: 'Avoid the area',
  SHELTER_IN_PLACE: 'Shelter in place',
};

const SEEN_KEY = 'nx-understood';
const understood = (): string[] => {
  try {
    return JSON.parse(localStorage.getItem(SEEN_KEY) || '[]');
  } catch {
    return [];
  }
};

/** Only real status. Nothing when the alerts cannot be known; red while Security has a confirmed alert. */
function Safety({ alerts, known, onAcknowledged }: { alerts: CampusAlert[]; known: boolean; onAcknowledged: (id: string) => void }) {
  const { t } = usePrefs();
  const [seen, setSeen] = useState<string[]>(understood);
  const [shown, setShown] = useState<string>(''); // "See the details" opens a box again

  const open = alerts.find((a) => a.alert_id === shown) ?? alerts.find((a) => !seen.includes(a.alert_id));

  const close = (alert: CampusAlert) => {
    const next = [...new Set([...seen, alert.alert_id])].slice(-50);
    localStorage.setItem(SEEN_KEY, JSON.stringify(next));
    setSeen(next);
    setShown('');
    if (!alert.acknowledged) {
      apiFetch(`/campus/alerts/${alert.alert_id}/acknowledge`, { method: 'POST' }).then(() => onAcknowledged(alert.alert_id), () => {});
    }
  };

  if (alerts.length) {
    return (
      <>
        {alerts.map((a) => (
          <div key={a.alert_id} className="nx-alarm" role="alert">
            <strong>
              {t('Safety alert')}: {t(ACTION[a.action_type] ?? a.action_type)}
              {a.location && <>, <bdi>{a.location}</bdi></>}
            </strong>
            <span dir="auto">{a.instructions}</span>
            <button type="button" onClick={() => setShown(a.alert_id)}>
              {t('See the details')}
            </button>
          </div>
        ))}
        {open && <EmergencyBox alert={open} onClose={() => close(open)} />}
      </>
    );
  }
  if (!known) return null;
  return (
    <div className="nx-safe" role="status">
      <i aria-hidden="true" />
      {t('Campus safety: all clear')}
    </div>
  );
}

function EmergencyBox({ alert, onClose }: { alert: CampusAlert; onClose: () => void }) {
  const { t, date } = usePrefs();
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    button.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Tab') {
        e.preventDefault(); // one button: focus stays on it
        button.current?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      before?.focus?.();
    };
  }, [alert.alert_id]);
  return (
    <div className="nx-veil">
      <div className="nx-sos" role="alertdialog" aria-modal="true" aria-labelledby="nx-sos-t" aria-describedby="nx-sos-d">
        <div className="nx-sos-head">
          <Icon.alert />
          <h2 id="nx-sos-t">
            {t('Emergency')}: {t(ACTION[alert.action_type] ?? alert.action_type)}
          </h2>
        </div>
        <div className="nx-sos-body">
          {alert.location && (
            <p>
              <strong>{t('Where')}:</strong> <bdi>{alert.location}</bdi>
            </p>
          )}
          <p id="nx-sos-d" dir="auto" style={{ fontSize: 18 }}>
            {alert.instructions}
          </p>
          <p className="nx-muted nx-small">
            {t('Security confirmed this alert.')} {date(alert.sent_at, { hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short' })}
          </p>
          <p className="nx-small">
            {t('Help line')}: <strong>123456 (DEMO NUMBER, NOT REAL)</strong>
          </p>
          <div className="nx-actions">
            <button ref={button} type="button" className="nx-btn main" onClick={onClose}>
              {t('I understand')}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
