import type { ReactNode } from 'react';
import type { Level } from '../lib/rules';

const SHAPES = {
  fire: <path d="M12 3c1 4 6 6 6 11a6 6 0 0 1-12 0c0-2 1-3 2-4 0 2 1 3 2 3 1-3-1-6 2-10Z" />,
  smoke: <path d="M4 17h11a3 3 0 1 0-2-5 5 5 0 0 0-9 1M8 21h9M14 6a3 3 0 1 1 5 2" />,
  violence: (
    <>
      <circle cx="7" cy="5" r="2" />
      <circle cx="17" cy="5" r="2" />
      <path d="M7 9v6l-2 6M7 15l2 6M17 9v6l2 6M17 15l-2 6M7 11l5 1 5-1" />
    </>
  ),
  crowd: (
    <>
      <circle cx="8" cy="8" r="3" />
      <circle cx="17" cy="9" r="2.5" />
      <path d="M2 20c0-4 2.5-6.5 6-6.5s6 2.5 6 6.5M15.5 14c3.5 0 6 2 6 5.5" />
    </>
  ),
  video: <path d="M3 6h12v12H3zM15 10l6-3v10l-6-3z" />,
  camera: (
    <>
      <path d="M4 8h4l2-3h4l2 3h4v11H4z" />
      <circle cx="12" cy="13" r="3.5" />
    </>
  ),
  refresh: <path d="M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5" />,
  out: <path d="M10 4H5v16h5M14 8l4 4-4 4M18 12H9" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  eye: (
    <>
      <path d="M2 12s4-6 10-6 10 6 10 6-4 6-10 6-10-6-10-6Z" />
      <circle cx="12" cy="12" r="2.5" />
    </>
  ),
  horn: <path d="M4 10v4h3l8 5V5l-8 5zM19 9v6" />,
  hornOff: <path d="M4 10v4h3l8 5V5l-8 5zM19 10l3 4M22 10l-3 4" />,
  sound: <path d="M4 10v4h3l5 4V6l-5 4zM15.5 9a4.5 4.5 0 0 1 0 6M18.3 6.5a8 8 0 0 1 0 11" />,
  soundOff: <path d="M4 10v4h3l5 4V6l-5 4zM16 9.5l5 5M21 9.5l-5 5" />,
  medical: <path d="M9 4h6v5h5v6h-5v5H9v-5H4V9h5z" />,
  check: <path d="m5 12 5 5 9-10" />,
  next: <path d="m9 5 7 7-7 7" />,
  back: <path d="m15 5-7 7 7 7" />,
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4" />
    </>
  ),
  moon: <path d="M20 14A8 8 0 0 1 10 4a8 8 0 1 0 10 10Z" />,
  play: <path d="M7 5v14l11-7z" />,
  pause: <path d="M8 5v14M16 5v14" />,
  stop: <path d="M6 6h12v12H6z" />,
  upload: <path d="M12 16V5M7 9l5-5 5 5M5 20h14" />,
  expand: <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />,
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof SHAPES;

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      className="icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {SHAPES[name]}
    </svg>
  );
}

const LEVEL_NAME: Record<Level, string> = { critical: 'Critical', warning: 'Warning', normal: 'Normal' };

/** The shape differs for each level, so color is never the only sign. */
export function LevelMark({ level, size = 20 }: { level: Level; size?: number }) {
  return (
    <svg className={`mark ${level}`} width={size} height={size} viewBox="0 0 20 20" role="img" aria-label={LEVEL_NAME[level]}>
      {level === 'critical' && <path className="shape" d="M6 1h8l5 5v8l-5 5H6l-5-5V6z" />}
      {level === 'warning' && <path className="shape" d="M10 1.5 19.2 18H.8z" />}
      {level === 'normal' && <circle className="shape" cx="10" cy="10" r="8.5" />}
      <path
        className="sign"
        d={level === 'critical' ? 'M10 5v6M10 14.4v.1' : level === 'warning' ? 'M10 7.5v5M10 15.4v.1' : 'm6 10 3 3 5-6'}
      />
    </svg>
  );
}
