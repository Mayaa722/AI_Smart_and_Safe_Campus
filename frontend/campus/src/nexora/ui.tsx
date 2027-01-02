/** Small shared parts of the Nexora design (spec section 6). */
import { ReactNode, useEffect, useState } from 'react';
import Markdown from 'react-markdown';
import rehypeKatex from 'rehype-katex';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import 'katex/dist/katex.min.css';
import type { Job } from '../components/JobBar';
import { dollars } from '../student/parts';
import { usePrefs } from './prefs';

// ---------- icons (from the reference screens) ----------

const stroke = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round' } as const;

export const Icon = {
  sun: () => (
    <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="4" {...stroke} />
      <path d="M12 3V5M12 19V21M3 12H5M19 12H21M5.6 5.6L7 7M17 17L18.4 18.4M18.4 5.6L17 7M7 17L5.6 18.4" {...stroke} />
    </svg>
  ),
  moon: () => (
    <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M20 14.5A8.5 8.5 0 0 1 9.5 4A8.5 8.5 0 1 0 20 14.5Z" {...stroke} />
    </svg>
  ),
  bell: () => (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M6 10A6 6 0 0 1 18 10V15L20 18H4L6 15ZM10 21H14" {...stroke} />
    </svg>
  ),
  down: () => (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
      <path d="M3 5L7 9L11 5" {...stroke} />
    </svg>
  ),
  next: () => (
    <svg className="nx-flip" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" style={{ flex: 'none' }}>
      <path d="M7 4L12 9L7 14" fill="none" stroke="var(--muted)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  back: () => (
    <svg className="nx-flip" width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" {...stroke} strokeWidth={2}>
      <path d="M12.5 4.5L7 10l5.5 5.5" />
    </svg>
  ),
  forward: () => (
    <svg className="nx-flip" width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" {...stroke} strokeWidth={2}>
      <path d="M7.5 4.5L13 10l-5.5 5.5" />
    </svg>
  ),
  petals: () => (
    <svg viewBox="-6 -6 120 112" height="17" width="18" style={{ flex: 'none' }} aria-hidden="true">
      {[45, 135, 225, 315].map((a) => (
        <path key={a} transform={`translate(54 50) rotate(${a}) scale(60)`} fill="currentColor"
          d="M0 -.09C-.27 -.36 -.34 -.62 -.27 -.84C-.2 -1.06 .2 -1.06 .27 -.84C.34 -.62 .27 -.36 0 -.09Z" />
      ))}
    </svg>
  ),
  upload: () => (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" {...stroke}>
      <path d="M12 15V4M7.5 8.5L12 4l4.5 4.5M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15" />
    </svg>
  ),
  check: () => (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" style={{ flex: 'none' }}>
      <path d="M3 8.5L6.5 12L13 4.5" fill="none" stroke="var(--good)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  alert: () => (
    <svg width="44" height="44" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 3L22 20H2ZM12 10V14M12 17V17.1" {...stroke} />
    </svg>
  ),
  plus: () => (
    <svg width="22" height="22" viewBox="0 0 26 26" aria-hidden="true">
      <path d="M13 4V22M4 13H22" stroke="var(--teal)" strokeWidth="3" strokeLinecap="round" />
    </svg>
  ),
  home: () => (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M4 11L12 4L20 11V20H14V14H10V20H4Z" {...stroke} strokeWidth={2} />
    </svg>
  ),
  book: () => (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M5 4H19V20H5ZM9 4V20" {...stroke} strokeWidth={2} />
    </svg>
  ),
  chat: () => (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M4 5H20V16H11L6 20V16H4Z" {...stroke} strokeWidth={2} />
    </svg>
  ),
  chart: () => (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M5 20V12M12 20V5M19 20V9" {...stroke} strokeWidth={2} />
    </svg>
  ),
  person: () => (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="8" r="4" {...stroke} />
      <path d="M4 21C5 16 8 14.5 12 14.5S19 16 20 21" {...stroke} />
    </svg>
  ),
};

/** The side menu's icons (20 px, from the reference screens). */
const side = (d: ReactNode) => () => (
  <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" {...stroke} style={{ flex: 'none' }}>
    {d}
  </svg>
);
export const SideIcon = {
  home: side(<path d="M4 11l8-7 8 7v8.5a.5.5 0 0 1-.5.5H15v-6H9v6H4.5a.5.5 0 0 1-.5-.5z" />),
  courses: side(<path d="M12 6.5C10 5 7 4.5 4 5v13c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5V5c-3-.5-6 0-8 1.5zM12 6.5v13" />),
  calendar: side(<><rect x="4" y="5.5" width="16" height="14.5" rx="2" /><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" /></>),
  drafts: side(<path d="M6 3.5h8.5L19 8v12.5H6zM9 12h6.5M9 16h4" />),
  tutor: side(<path d="M4 5.5h16v11H11l-4.5 3.5v-3.5H4z" />),
  progress: side(<path d="M5 19V12M12 19V5M19 19v-9" />),
  menu: () => (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" {...stroke} style={{ flex: 'none' }}>
      <path d="M4 7h16M4 12h16M4 17h16" />
    </svg>
  ),
  close: () => (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" {...stroke} strokeWidth={2} style={{ flex: 'none' }}>
      <path d="M6 6l12 12M18 6L6 18" />
    </svg>
  ),
};

/** The pencil N alone: the tutor's sign (logo/icon-education.svg). */
export function PencilN({ size = 28 }: { size?: number }) {
  return (
    <svg viewBox="-6 -6 120 112" height={size} width={size * 1.07} style={{ flex: 'none' }} aria-hidden="true">
      <path d="M0 0H19V100H0ZM89 0H108V100H89Z" fill="var(--ink)" />
      <path d="M10.1 0.0L37.8 0.0L42.5 7.1L18.5 23.3L5.1 3.4ZM79.4 61.8L86.4 98.1L55.4 78.0Z" fill="var(--ink)" />
      <path d="M45.9 12.0L76.1 56.8L52.0 73.0L21.8 28.3Z" fill="var(--teal)" />
    </svg>
  );
}

// ---------- pencil progress bar ----------

/** Eraser, teal body and navy tip, then a thin line for what is left. At 0 it is only the line. In Arabic it
 * fills from the right. Always shown with the real step next to it (PencilSteps), never a made-up percentage. */
export function Pencil({ part, label, big = false }: { part: number; label: string; big?: boolean }) {
  const percent = Math.max(0, Math.min(100, Math.round(part * 100)));
  return (
    <div className={`nx-pencil${big ? ' big' : ''}`} role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={percent}>
      {percent > 0 && (
        <div className="nx-pencil-body" style={{ width: `${percent}%` }}>
          <div className="eraser" />
          <div className="wood" />
          <svg className="nx-pencil-tip" width={big ? 21 : 15} height={big ? 18 : 12} viewBox="0 0 15 12" preserveAspectRatio="none"
            aria-hidden="true" style={{ flex: 'none' }}>
            <path d="M0 0L15 6L0 12Z" fill="var(--ink)" />
          </svg>
        </div>
      )}
      <div className="nx-pencil-rest" />
    </div>
  );
}

/** An AI request that is running: the pencil follows the server's own steps. */
/** The requests whose writer the page can choose, so the small "Gemini" or "Luna" shows while they work. */
const WRITES = ['TUTOR', 'PRACTICE_QUIZ', 'GENERATE', 'SUMMARIZE_OWN_FILE'];

export function PencilJob({ job, title, note }: { job: Job; title: string; note?: string }) {
  const { t, tf } = usePrefs();
  const steps = job.steps.length ? job.steps : [t('Waiting to start')];
  const count = steps.length;
  const queued = job.state === 'QUEUED';
  const done = job.state === 'DONE' ? 1 : queued ? 0 : (job.step + Math.max(job.part, 0.15)) / count;
  return (
    <section className="nx-working" aria-live="polite">
      <div className="nx-split">
        <h2 style={{ fontSize: 19 }}>
          {title}
          {job.writer && WRITES.includes(job.kind.replace(/_(SUMMARY|EXPLANATION)$/, '')) && (
            <span className="nx-writer-tag">{job.writer === 'luna' ? 'Luna' : 'Gemini'}</span>
          )}
        </h2>
        {!queued && count > 1 && <span className="nx-small">{tf('stepOf', { n: job.step + 1, of: count })}</span>}
      </div>
      <Pencil part={done} label={queued ? t('Waiting to start') : t(steps[job.step] ?? '')} big />
      <ol className="nx-steps" style={{ gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }}>
        {steps.map((s, i) => (
          <li key={s} className={!queued && i === job.step ? 'now' : ''}>
            {t(s)}
          </li>
        ))}
      </ol>
      {job.detail && <p className="nx-small nx-muted">{job.detail}</p>}
      {note && <p className="nx-tiny nx-muted">{note}</p>}
    </section>
  );
}

// ---------- AI text ----------

const PLUGINS = { remarkPlugins: [remarkGfm, remarkMath], rehypePlugins: [rehypeKatex], unwrapDisallowed: true };

/** AI text with headings, lists and formulas. [Slide 12] citations become slide chips when onSlide is given. */
export function AiText({ text, onSlide, current }: { text: string; onSlide?: (n: number) => void; current?: number }) {
  if (!onSlide) {
    return (
      <div className="nx-notes">
        <Markdown {...PLUGINS} disallowedElements={['a', 'img']}>{dollars(text)}</Markdown>
      </div>
    );
  }
  // "[Slide 12]" or "[slide 3, 4]" -> a marker the renderer turns into chips
  const marked = dollars(text).replace(/\[(?:slides?|Slides?)\s*([\d,\s]+)\]/g, (_, nums: string) => `\`slide:${nums.replace(/\s/g, '')}\``);
  return (
    <div className="nx-notes">
      <Markdown
        {...PLUGINS}
        disallowedElements={['a', 'img']}
        components={{
          code: ({ children }) => {
            const raw = String(children);
            if (!raw.startsWith('slide:')) return <code>{children}</code>;
            return (
              <>
                {raw.slice(6).split(',').filter(Boolean).map((n) => (
                  <SlideChip key={n} n={Number(n)} onOpen={onSlide} on={current === Number(n)} />
                ))}
              </>
            );
          },
        }}
      >
        {marked}
      </Markdown>
    </div>
  );
}

/** One line of approved text inside other text (the notebook): formulas drawn as in the full summary, no paragraph. */
export function MathLine({ text }: { text: string }) {
  return (
    <Markdown {...PLUGINS} disallowedElements={['a', 'img']} components={{ p: ({ children }) => <>{children}</> }}>
      {dollars(text)}
    </Markdown>
  );
}

export function SlideChip({ n, onOpen, on }: { n: number; onOpen: (n: number) => void; on?: boolean }) {
  const { tf } = usePrefs();
  return (
    <button type="button" className={`nx-chip${on ? ' on' : ''}`} onClick={() => onOpen(n)} aria-pressed={on}>
      [{tf('slide', { n })}]
    </button>
  );
}

/** Text that goes beyond the slides: dashed border, no slide chip. */
export function AdditionalTeaching({ children }: { children: ReactNode }) {
  const { t } = usePrefs();
  return (
    <div className="nx-extra">
      <div className="nx-extra-label">{t('Not from your lecture')}</div>
      {children}
    </div>
  );
}

// ---------- states ----------

export function Failed({ title, text, onRetry }: { title?: string; text: string; onRetry?: () => void }) {
  const { t } = usePrefs();
  return (
    <div className="nx-msg warn" role="alert" style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
      <div>
        {title && <strong style={{ display: 'block' }}>{title}</strong>}
        <span>{text}</span>
      </div>
      {onRetry && (
        <button type="button" className="nx-btn" onClick={onRetry}>
          {t('Try again')}
        </button>
      )}
    </div>
  );
}

export function Empty({ title, text, children }: { title: string; text?: string; children?: ReactNode }) {
  return (
    <div className="nx-card" style={{ textAlign: 'center', padding: '36px 28px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
      <h2 style={{ fontSize: 20 }}>{title}</h2>
      {text && <p className="nx-muted" style={{ maxWidth: 520 }}>{text}</p>}
      {children}
    </div>
  );
}

export function Loading() {
  const { t } = usePrefs();
  return (
    <p className="nx-muted" role="status">
      {t('Loading…')}
    </p>
  );
}

export function ErrorLine({ text }: { text: string }) {
  return text ? (
    <div className="nx-msg bad" role="alert">
      {text}
    </div>
  ) : null;
}

/** A feature that is agreed but not built: title, one sentence, the label. No link, no button, no numbers. */
export function GradTwo({ title, text }: { title: string; text: string }) {
  const { t } = usePrefs();
  return (
    <section className="nx-soon">
      <div style={{ flex: '1 1 320px', minWidth: 0 }}>
        <h3>{t(title)}</h3>
        <p>{t(text)}</p>
      </div>
      <span className="nx-soon-tag">{t('Coming soon · GRAD II')}</span>
    </section>
  );
}

/** A delete that asks once. */
export function useConfirm() {
  const { t } = usePrefs();
  return (question: string) => window.confirm(t(question));
}

/** "2 days, 9 hours" between now and a date; negative when it has passed. */
export function useTimeLeft(iso: string | null | undefined) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);
  return iso ? new Date(iso).getTime() - now : null;
}

export function useSpan() {
  const { count } = usePrefs();
  return (ms: number) => {
    const minutes = Math.floor(Math.abs(ms) / 60_000);
    const days = Math.floor(minutes / 1440);
    const hours = Math.floor((minutes % 1440) / 60);
    if (days) return hours ? `${count(days, 'day')}, ${count(hours, 'hour')}` : count(days, 'day');
    if (hours) return count(hours, 'hour');
    return count(Math.max(1, minutes % 60), 'minute');
  };
}

export function Tabs<T extends string>({ tabs, value, onChange, label }: {
  tabs: { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
  label: string;
}) {
  return (
    <div className="nx-tabs" role="tablist" aria-label={label}>
      {tabs.map((tab) => (
        <button key={tab.id} type="button" role="tab" aria-selected={value === tab.id} onClick={() => onChange(tab.id)}>
          {tab.label}
        </button>
      ))}
    </div>
  );
}

/** Text people wrote inside a sentence in another language: numbers and full stops stay in place. */
export const Own = ({ children }: { children: ReactNode }) => <bdi>{children}</bdi>;

/** One line, one click (spec section 6): a name, a quiet line under it, a status and an arrow. The whole line is the link. */
export function Line({ to, onClick, title, sub, status, tone }: {
  to?: string;
  onClick?: () => void;
  title: ReactNode;
  sub?: ReactNode;
  status?: ReactNode;
  tone?: 'warn' | 'good';
}) {
  const inner = (
    <>
      <span>
        <span className="t"><bdi>{title}</bdi></span>
        {sub ? <span className="d" dir="auto">{sub}</span> : null}
      </span>
      <span className={`s${tone ? ` ${tone}` : ''}`}>{status}</span>
      <Icon.next />
    </>
  );
  return to ? (
    <a className="nx-line" href={to}>{inner}</a>
  ) : (
    <button type="button" className="nx-line" onClick={onClick}>{inner}</button>
  );
}

/** The page title, with a quiet line over it ("Lecture 4") or under it (the course and its professor). */
export function PageTitle({ title, over, under }: { title: ReactNode; over?: ReactNode; under?: ReactNode }) {
  return (
    <div className="nx-title">
      {over ? <div className="over" dir="auto">{over}</div> : null}
      <h1 dir="auto">{title}</h1>
      {under ? <div className="under" dir="auto">{under}</div> : null}
    </div>
  );
}
