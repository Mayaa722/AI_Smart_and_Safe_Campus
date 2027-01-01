/** The study timer's state (update spec D3). It lives in this browser, so it keeps going on other pages and after a
 * reload. Time is counted from saved end times, never by adding seconds, so a tab or a laptop that slept is still
 * right when it wakes. A finished round is sent once with the time it really ended; if the network is down it waits in
 * a small queue and is sent later (the server saves a round id only once). A round stopped early is not sent. */
import { useSyncExternalStore } from 'react';
import { apiFetch } from '../../api';

export interface TimerLimits {
  presets: { study: number; rest: number }[];
  default_study: number;
  own: { study: { min: number; max: number; step: number }; rest: { min: number; max: number; step: number } };
  rounds_in_a_set: number;
  long_rest: number;
}

export interface TimerState {
  lectureId: string;
  courseId: string | null;
  place: string; // "Course, Lecture": shown over the clock
  study: number; // minutes
  rest: number;
  own: boolean;
  roundId: string | null; // a round started and not finished or stopped
  studyLeft: number; // ms left in the round while it is paused or during a break in it
  studyEndsAt: number | null; // the round is running until this time
  restEndsAt: number | null; // a break is running until this time
  longRest: boolean;
  done: number; // rounds finished in this set
}

interface Saved {
  state: TimerState | null;
  choice: { study: number; rest: number; own: boolean } | null; // Nexora remembers the last choice
  queue: { round_id: string; lecture_id: string; minutes: number; ended_at: string }[];
}

const MIN = 60_000;
let who = 'anyone';
const key = () => `nx-study-timer:${who}`;
let saved: Saved = { state: null, choice: null, queue: [] };
let now = Date.now();
const listeners = new Set<() => void>();
let ticking: number | undefined;
let limits: TimerLimits = {
  presets: [{ study: 15, rest: 5 }, { study: 25, rest: 5 }, { study: 50, rest: 10 }],
  default_study: 25,
  own: { study: { min: 5, max: 120, step: 5 }, rest: { min: 1, max: 30, step: 1 } },
  rounds_in_a_set: 4,
  long_rest: 20,
};

function load() {
  try {
    const raw = localStorage.getItem(key());
    saved = raw ? { state: null, choice: null, queue: [], ...JSON.parse(raw) } : { state: null, choice: null, queue: [] };
  } catch {
    saved = { state: null, choice: null, queue: [] };
  }
}

function store() {
  try {
    localStorage.setItem(key(), JSON.stringify(saved));
  } catch {
    /* private mode: the timer still works on this page */
  }
}

function emit() {
  listeners.forEach((l) => l());
}

let sending = false;
async function send() {
  if (sending || !saved.queue.length) return;
  sending = true;
  try {
    while (saved.queue.length) {
      const next = saved.queue[0];
      try {
        await apiFetch('/education/student/study-rounds', { method: 'POST', body: JSON.stringify(next) });
      } catch (error) {
        // the lecture can't be opened any more, or the round is too old: it can never be saved, so it is dropped
        const status = (error as { status?: number }).status;
        if (status !== 404 && status !== 422) break;
      }
      saved.queue = saved.queue.slice(1);
      store();
      window.dispatchEvent(new Event('nx-study-time-changed'));
    }
  } finally {
    sending = false;
  }
}

/** Moves the timer on to what is true at this moment: a round that ended, a break that ended. */
function settle() {
  now = Date.now();
  const s = saved.state;
  if (!s) return;
  let changed = false;
  if (s.studyEndsAt !== null && s.studyEndsAt <= now && s.roundId) {
    saved.queue = [...saved.queue, { round_id: s.roundId, lecture_id: s.lectureId, minutes: s.study, ended_at: new Date(s.studyEndsAt).toISOString() }];
    const done = s.done + 1;
    const longRest = done >= limits.rounds_in_a_set;
    // the break starts when the round ended, so a laptop that slept through both is right too
    saved.state = { ...s, roundId: null, studyLeft: 0, studyEndsAt: null, done, longRest, restEndsAt: s.studyEndsAt + (longRest ? limits.long_rest : s.rest) * MIN };
    changed = true;
    void send();
  }
  const t = saved.state!;
  if (t.restEndsAt !== null && t.restEndsAt <= now) {
    saved.state = { ...t, restEndsAt: null, longRest: t.longRest && t.done >= limits.rounds_in_a_set };
    changed = true;
  }
  if (changed) store();
}

function tick() {
  settle();
  emit();
}

export function startTimer(user: string) {
  if (who !== user) {
    who = user;
    load();
  }
  if (ticking === undefined) {
    ticking = window.setInterval(tick, 1000);
    document.addEventListener('visibilitychange', tick); // a tab that woke up shows the right time at once
    window.addEventListener('online', () => void send());
  }
  tick();
  void send();
  apiFetch<TimerLimits>('/education/student/timer').then((l) => { limits = l; emit(); }).catch(() => {});
}

function set(next: TimerState | null) {
  saved.state = next;
  store();
  tick();
}

export function setChoice(study: number, rest: number, own: boolean) {
  saved.choice = { study, rest, own };
  const s = saved.state;
  if (s && !s.roundId && s.restEndsAt === null) saved.state = { ...s, study, rest, own };
  store();
  emit();
}

/** The page of a lecture opens the timer for it. A timer already running for another lecture is kept. */
export function openFor(lectureId: string, courseId: string | null, place: string) {
  const s = saved.state;
  if (s && (s.roundId || s.restEndsAt !== null) && s.lectureId !== lectureId) return;
  const c = saved.choice ?? { study: limits.default_study, rest: limits.presets.find((p) => p.study === limits.default_study)?.rest ?? 5, own: false };
  if (s && s.lectureId === lectureId) set({ ...s, place, courseId });
  else set({ lectureId, courseId, place, study: c.study, rest: c.rest, own: c.own, roundId: null, studyLeft: 0, studyEndsAt: null, restEndsAt: null, longRest: false, done: 0 });
}

const uuid = () =>
  (crypto as Crypto & { randomUUID?: () => string }).randomUUID?.() ??
  'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });

/** Start a new round, or go on with the one that was paused or had a break. */
export function study() {
  const s = saved.state;
  if (!s) return;
  const t = Date.now();
  if (s.roundId) return set({ ...s, restEndsAt: null, studyEndsAt: t + s.studyLeft, studyLeft: 0 });
  const done = s.done >= limits.rounds_in_a_set ? 0 : s.done;
  set({ ...s, done, longRest: false, restEndsAt: null, roundId: uuid(), studyEndsAt: t + s.study * MIN, studyLeft: 0 });
}

export function pause() {
  const s = saved.state;
  if (!s || s.studyEndsAt === null) return;
  set({ ...s, studyLeft: Math.max(0, s.studyEndsAt - Date.now()), studyEndsAt: null });
}

/** A break at any time: the round's remaining time is kept. */
export function breakNow() {
  const s = saved.state;
  if (!s) return;
  const t = Date.now();
  const left = s.studyEndsAt !== null ? Math.max(0, s.studyEndsAt - t) : s.studyLeft;
  set({ ...s, studyLeft: left, studyEndsAt: null, restEndsAt: t + s.rest * MIN });
}

/** Stop the round without saving it. Nothing says it failed. */
export function stopRound() {
  const s = saved.state;
  if (!s) return;
  set({ ...s, roundId: null, studyLeft: 0, studyEndsAt: null, restEndsAt: null });
}

export type Phase = 'idle' | 'study' | 'paused' | 'rest';

export interface TimerView {
  state: TimerState | null;
  limits: TimerLimits;
  phase: Phase;
  left: number; // ms on the clock
  progress: number; // 0..1 of the round drawn
  roundActive: boolean; // no pop-up appears while this is true
}

let view: TimerView | null = null;
let viewKey = '';
function snapshot(): TimerView {
  const s = saved.state;
  const phase: Phase = !s ? 'idle' : s.restEndsAt !== null ? 'rest' : s.studyEndsAt !== null ? 'study' : s.roundId ? 'paused' : 'idle';
  const left = !s ? 0
    : phase === 'rest' ? s.restEndsAt! - now
    : phase === 'study' ? s.studyEndsAt! - now
    : phase === 'paused' ? s.studyLeft
    : s.study * MIN;
  const studyLeft = !s ? 0 : s.studyEndsAt !== null ? s.studyEndsAt - now : s.roundId ? s.studyLeft : s.study * MIN;
  const progress = s ? Math.min(1, Math.max(0, 1 - studyLeft / (s.study * MIN))) : 0;
  const k = `${JSON.stringify(s)}|${Math.ceil(left / 1000)}|${limits.long_rest}|${limits.presets.length}`;
  if (view && k === viewKey) return view;
  viewKey = k;
  view = { state: s, limits, phase, left: Math.max(0, left), progress, roundActive: !!s?.roundId };
  return view;
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

export const useTimer = () => useSyncExternalStore(subscribe, snapshot);

export function clock(ms: number) {
  const total = Math.ceil(ms / 1000);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}
