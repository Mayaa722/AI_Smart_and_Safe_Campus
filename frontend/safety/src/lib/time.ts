import { useEffect, useState } from 'react';

/** The current time, updated every second. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return now;
}

export const since = (iso: string, now: number) => Math.max(0, now - Date.parse(iso));

/** 4:16, or 3 h 12 min */
export function duration(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  if (s < 3600) return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}

export function ago(iso: string, now: number): string {
  const m = Math.floor(since(iso, now) / 60000);
  if (m < 1) return 'less than a minute ago';
  if (m < 60) return `${m} min ago`;
  if (m < 1440) return `${Math.floor(m / 60)} h ${m % 60} min ago`;
  const days = Math.floor(m / 1440);
  return days === 1 ? '1 day ago' : `${days} days ago`;
}

export const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** Today, Yesterday, or the date */
export function dayName(iso: string, now: number): string {
  const date = new Date(iso);
  const days = Math.round((midnight(new Date(now)) - midnight(date)) / 86400000);
  if (days <= 0) return 'Today';
  if (days === 1) return 'Yesterday';
  return date.toLocaleDateString('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: date.getFullYear() === new Date(now).getFullYear() ? undefined : 'numeric',
  });
}

export const startOfToday = (now: number) => midnight(new Date(now));
