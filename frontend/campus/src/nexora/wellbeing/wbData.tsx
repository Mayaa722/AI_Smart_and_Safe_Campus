/** Well-being data on the page: the API, the moods and their faces, and the colour of the space. The server keeps
 * one check-in a Cairo day; the page only shows what it sends. Reused from Manar's Well-being pages (Well_being_UI). */
import { useSyncExternalStore } from 'react';
import { getSavedUser } from '../../api';

export const WB = '/wellbeing/student';

export interface Consent {
  analysis: boolean;
  trends: boolean;
  chat: boolean;
  therapist: boolean;
  academic: boolean;
  grades: boolean;
  streak: boolean;
  reminder: boolean;
  popups: boolean;
}
export interface JoudState {
  hello: boolean;
  streak: boolean;
  reminder: boolean;
  popups: boolean;
}
export interface CheckIn {
  check_in_id: string;
  mood: number;
  stress: number;
  submitted_at: string;
  day: string | null; // the Cairo day, YYYY-MM-DD
}
/** The streak, worked out by the server from the saved days (spec A3). Not shown: the switches are off, or the
 * server has a reason it does not give. */
export type StreakState = 'good' | 'waiting' | 'dim' | 'ends' | 'out' | 'none' | 'care';
export type Streak =
  | { shown: false; reminder: null }
  | {
      shown: true;
      state: StreakState;
      days: number;
      back: boolean;
      week: { day: string; lit: boolean }[];
      reminder: { kind: 'dim' | 'ends' | 'care'; at: string } | null;
    };
/** One of the approved lines, the same all day (the day picks it). */
export const pick = <T,>(list: T[], day: string) => list[[...day].reduce((n, c) => n + c.charCodeAt(0), 0) % list.length];
export const DIM_LINES = ['One word about your day is enough.', 'Your light is a little dim. One check-in brings it back.', 'Not every day has to be good. How was this one?'];
export const ENDS_LINES = ['{days} of light. Let’s not let it go out tonight.', 'I’m keeping your light until midnight. Just say hi.', 'Your streak ends at midnight. One check-in keeps it.'];

export interface ChatCard {
  activity_id: string;
  key?: string;
  kind: string;
  title: string;
  duration_minutes: number;
  helped_last: boolean;
}

export interface ChatMessage {
  sender: 'STUDENT' | 'BLOOM';
  kind: 'MESSAGE' | 'HELP' | 'ACTIVITY' | 'NO_REPLY';
  text: string;
  activities?: ChatCard[]; // chosen by the server's code, never by the AI (update spec A2 "Chat")
  calm?: boolean; // panic words: one button to "I'm here with you"
}

export const MOODS = ['Very low', 'Low', 'Okay', 'Good', 'Very good'];
export const STRESS = ['Calm', 'Okay', 'Tense', 'Heavy', 'Too much'];
const FACE_FILL = ['#a9b8d9', '#bcd3ea', '#dbe6f0', '#ffe08f', '#ffcb52'];
const MOUTHS = ['M7 17q5-6 10 0', 'M8 16q4-3 8 0', 'M8 15h8', 'M8 14q4 3 8 0', 'M7 13q5 7 10 0'];

/** A mood face, 1 (very low) to 5 (very good). 0: a day without a check-in, a dashed circle. */
export function Face({ mood, size }: { mood: number; size?: number }) {
  const style = size ? { width: size, height: size } : undefined;
  if (!mood) return <span className="face none" style={style} aria-hidden="true" />;
  return (
    <svg className="face" viewBox="0 0 24 24" aria-hidden="true" style={style}>
      <circle cx="12" cy="12" r="11" fill={FACE_FILL[mood - 1]} />
      <g fill="none" stroke="#2a2140" strokeWidth="1.6" strokeLinecap="round">
        <path d="M8.5 9v.8M15.5 9v.8" />
        <path d={MOUTHS[mood - 1]} />
      </g>
    </svg>
  );
}

/** The light of the space after today's check-in. */
export const skyOf = (mood: number) => (mood >= 4 ? 'good' : mood === 2 ? 'low' : mood === 1 ? 'verylow' : undefined);
export const joudOf = (mood: number) => (mood >= 4 ? 'good' : mood && mood <= 2 ? 'hard' : 'okay') as 'good' | 'hard' | 'okay';

/** The student's local time with its offset, as the schedule tools expect: 2026-12-20T17:05:00+02:00 */
export function localNow(): string {
  const d = new Date();
  const offset = -d.getTimezoneOffset();
  const two = (n: number) => String(Math.floor(Math.abs(n))).padStart(2, '0');
  const local = new Date(d.getTime() + offset * 60000).toISOString().slice(0, 19);
  return `${local}${offset < 0 ? '-' : '+'}${two(offset / 60)}:${two(offset % 60)}`;
}

/** Today in Cairo, YYYY-MM-DD: the same day the server counts. */
export const cairoToday = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo' }).format(new Date());

// ---------- the colour of the space: kept in this browser only, as in Manar's pages ----------

export const COLOURS = [
  { id: 'sky', name: 'Baby blue', dot: '#93c5e8' },
  { id: 'purple', name: 'Nexora purple', dot: '#7c3aed' },
  { id: 'teal', name: 'Teal lagoon', dot: '#2fa69d' },
  { id: 'sage', name: 'Sage garden', dot: '#7a9e5c' },
  { id: 'lavender', name: 'Soft lavender', dot: '#8f79d6' },
];
const unsaved = new Map<string, string>();
const colourKey = () => `nx_wb_colour_${getSavedUser()?.user_id ?? 'student'}`;
const listeners = new Set<() => void>();
const readColour = () => {
  let v: string | null = unsaved.get(colourKey()) ?? null;
  try {
    v = v ?? localStorage.getItem(colourKey());
  } catch {
    /* storage is off */
  }
  return COLOURS.some((c) => c.id === v) ? (v as string) : 'sky';
};
export function setColour(id: string) {
  try {
    localStorage.setItem(colourKey(), id);
  } catch {
    unsaved.set(colourKey(), id);
  }
  listeners.forEach((l) => l());
}
export function forgetColour() {
  try {
    localStorage.removeItem(colourKey());
  } catch {
    /* storage is off */
  }
  unsaved.delete(colourKey());
  listeners.forEach((l) => l());
}
export const useColour = () =>
  useSyncExternalStore((l) => {
    listeners.add(l);
    return () => void listeners.delete(l);
  }, readColour);
