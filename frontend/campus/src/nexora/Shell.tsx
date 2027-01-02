/** The frame of every Education page (spec section 6, NAVIGATION-UPDATE): the safety line, one side menu with the open
 * course's sections, the top of the page with light and dark, the bell and the account menu, the emergency box, and on
 * the student's home page on a phone the menu at the bottom. */
import { createContext, ReactElement, ReactNode, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { apiFetch, connectCampusSocket, logoutCampus } from '../api';
import { MovingLogo, useMovingLogo } from './MovingLogo';
import type { CampusAlert, User } from '../types';
import { usePrefs } from './prefs';
import { href } from './router';
import { Icon, SideIcon } from './ui';

interface Session {
  user: User;
  signOut: () => void;
}
const SessionContext = createContext<Session | null>(null);
export const useSession = () => useContext(SessionContext)!;

/** The course a page belongs to, so the side menu shows its name and sections, and which section is marked. */
export interface InCourse {
  courseId: string;
  section: string;
}
/** True while Security has a confirmed alert open: Joud and Dalil say nothing then (update spec A2, B3). */
export const EmergencyContext = createContext(false);
export const useEmergency = () => useContext(EmergencyContext);

export const InCourseContext = createContext<(c: InCourse | null) => void>(() => {});
/** Pages inside a course (a lecture, an assignment, one student's work) keep its section marked. */
export function useInCourse(courseId: string | null | undefined, section: string) {
  const set = useContext(InCourseContext);
  useEffect(() => {
    if (courseId) set({ courseId, section });
  }, [courseId, section, set]);
}

/** A lecture's pages mark its course; an own file (no course) marks My material under Tutor. */
export function useLectureMenu(data: { course_id: string | null } | null | undefined) {
  const set = useContext(InCourseContext);
  const loaded = !!data;
  const courseId = data?.course_id ?? null;
  useEffect(() => {
    if (loaded) set(courseId ? { courseId, section: 'lectures' } : { courseId: '', section: 'material' });
  }, [loaded, courseId, set]);
}

export interface NavItem {
  id: string;
  label: string;
  to: string;
  icon: () => ReactElement;
  /** a number waiting, like the drafts to review; nothing at 0 */
  count?: number;
  /** what opens under it: the open course's sections, or My material under Tutor */
  sub?: { title?: string; items: { id: string; label: string; to: string }[]; active?: string; menuOnly?: boolean };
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
  /** Below a thin line at the bottom of the side menu (Well-being). */
  bottom?: NavItem;
  /** The student's home page keeps its menu at the bottom on a phone. */
  phoneMenu?: boolean;
  /** A message from Joud at the top of the bell (students only). */
  bellTop?: ReactNode;
  /** At the start of the top bar: the small study timer. */
  topStart?: ReactNode;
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

export function Shell({ user, onSignedOut, nav, active, module = 'education', linkOf, menuExtra, bottom, phoneMenu, bellTop, topStart, children }: Props) {
  const { theme, t } = usePrefs();
  const [alerts, setAlerts] = useState<CampusAlert[] | null>(null);
  const [, setConnected] = useState(false);

  useEffect(() => {
    document.title = module === 'wellbeing' ? 'Nexora Well-being' : 'Nexora Education';
    // the tab icon: the violet flower on Well-being pages, the pencil again back in Education (update spec A0)
    const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"][type="image/svg+xml"]');
    if (icon) icon.href = module === 'wellbeing' ? '/favicon-wellbeing.svg' : '/favicon-education.svg';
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
      <EmergencyContext.Provider value={activeAlerts.length > 0}>
      <div className="nx" data-module={module} data-theme={theme}>
        <a className="sr" href="#nx-main" onClick={(e) => { e.preventDefault(); document.getElementById('nx-main')?.focus(); }}>
          {t('Skip to the page')}
        </a>
        <Safety alerts={activeAlerts} onAcknowledged={(id) =>
          setAlerts((list) => list && list.map((a) => (a.alert_id === id ? { ...a, acknowledged: true } : a)))} />
        <div className="nx-shell">
          <SideMenu nav={nav} active={active} module={module} bottom={bottom} />
          <div className="nx-body">
            <div className="nx-top">
              {topStart}
              <ModeSwitch />
              <Bell linkOf={linkOf} top={bellTop} />
              <Account user={user} onSignOut={signOut} extra={menuExtra} />
            </div>
            <main id="nx-main" tabIndex={-1} style={{ outline: 'none', flex: 1, display: 'flex', flexDirection: 'column' }}>
              {children}
            </main>
          </div>
        </div>
        {phoneMenu && (
          <nav className="nx-phone-menu" aria-label={t('Main')}>
            {[...nav, ...(bottom ? [bottom] : [])].map((item) => (
              <button key={item.id} type="button" className={active === item.id ? 'on' : ''} aria-current={active === item.id ? 'page' : undefined}
                onClick={() => (window.location.hash = item.to)}>
                <item.icon />
                {item.label}
              </button>
            ))}
          </nav>
        )}
      </div>
      </EmergencyContext.Provider>
    </SessionContext.Provider>
  );
}

// ---------- the side menu ----------

function SideMenu({ nav, active, module, bottom }: { nav: NavItem[]; active: string; module: string; bottom?: NavItem }) {
  const { t } = usePrefs();
  const [open, setOpen] = useState(false); // the phone's "Menu"
  const brand = useRef<HTMLAnchorElement>(null);
  useMovingLogo(brand);
  useEffect(() => {
    const close = () => setOpen(false);
    window.addEventListener('hashchange', close);
    return () => window.removeEventListener('hashchange', close);
  }, []);
  const item = (n: NavItem) => (
    <a className={`nx-i${active === n.id ? ' on' : ''}`} href={n.to} aria-current={active === n.id && !n.sub?.active ? 'page' : undefined}>
      <n.icon />
      <span>{n.label}</span>
      {!!n.count && <b>{n.count}</b>}
    </a>
  );
  const sub = (n: NavItem) =>
    n.sub && n.sub.items.length > 0 ? (
      <div className={`nx-sub${n.sub.menuOnly ? ' menu-only' : ''}`}>
        {n.sub.title && <div className="nx-cn" dir="auto">{n.sub.title}</div>}
        {n.sub.items.map((s) => (
          <a key={s.id} href={s.to} aria-current={n.sub!.active === s.id ? 'page' : undefined}>
            {s.label}
          </a>
        ))}
      </div>
    ) : null;
  return (
    <aside className="nx-side">
      <div className={`nx-in${open ? ' open' : ''}`}>
        <div className="nx-brand">
          <a ref={brand} href={href('home')} aria-label={t('Nexora home')}>
            {module === 'wellbeing' ? <MovingLogo height={36} kind="wellbeing" /> : <MovingLogo height={45} />}
            <span>{t(module === 'wellbeing' ? 'Well-being' : 'Education')}</span>
          </a>
          <button type="button" className="nx-burger" aria-expanded={open} aria-label={t('Menu')} onClick={() => setOpen(!open)}>
            {open ? <SideIcon.close /> : <SideIcon.menu />}
          </button>
        </div>
        <nav className="nx-nav" aria-label={t('Main')}>
          {nav.map((n) => (
            <div key={n.id} style={{ display: 'contents' }}>
              {item(n)}
              {sub(n)}
            </div>
          ))}
        </nav>
        {bottom && (
          <div className="nx-well">
            {item(bottom)}
            {sub(bottom)}
          </div>
        )}
      </div>
    </aside>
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

/** The bell. `top`: a message from Joud above the list (the student's evening reminder), with its own dot. */
function Bell({ linkOf, top }: { linkOf: (n: Notice) => string; top?: ReactNode }) {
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
  const label = unread || top ? `${t('Notifications')}, ${unread + (top ? 1 : 0)} ${t('new')}` : t('Notifications');
  return (
    <div className={`nx-menu${open ? ' open' : ''}`} ref={box}>
      <button type="button" aria-label={label} aria-expanded={open} onClick={toggle}>
        <Icon.bell />
        {(unread > 0 || !!top) && <span className="nx-dot" />}
      </button>
      {open && (
        <div className="nx-pop">
          <strong>{t('New')}</strong>
          {top}
          {!data?.notifications.length && !top && <p className="nx-muted" style={{ padding: '6px 12px 12px' }}>{t('Nothing new')}</p>}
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

/** Nothing while all is clear; a red bar and a pop-up box while Security has a confirmed alert. */
function Safety({ alerts, onAcknowledged }: { alerts: CampusAlert[]; onAcknowledged: (id: string) => void }) {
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
  return null; // nothing is shown while there is no alert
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
