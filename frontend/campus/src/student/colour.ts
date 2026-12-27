/** What a student chose in Dafi's settings: the colour, and how much the mood calendar shows. Kept in this browser only. */
import { useSyncExternalStore } from 'react';
import { getSavedUser } from '../api';

export const COLOURS = [
  { id: 'sky', name: 'Baby blue', scarf: '#6fb0e8', tail: '#4d8fc9' },
  { id: 'nexora', name: 'Nexora purple', scarf: '#7c3aed', tail: '#6d28d9' },
  { id: 'teal', name: 'Teal lagoon', scarf: '#2fa69d', tail: '#1f827a' },
  { id: 'sage', name: 'Sage garden', scarf: '#7a9e5c', tail: '#5e7f44' },
  { id: 'lavender', name: 'Soft lavender', scarf: '#8f79d6', tail: '#6f58b8' },
];

/** A browser may refuse storage (blocked or full). The choice then lasts until the page is closed. */
const unsaved = new Map<string, string>();
export function readStored(name: string): string | null {
  try {
    return unsaved.get(name) ?? localStorage.getItem(name);
  } catch {
    return unsaved.get(name) ?? null;
  }
}
export function store(name: string, value: string) {
  try {
    localStorage.setItem(name, value);
    unsaved.delete(name);
  } catch {
    unsaved.set(name, value);
  }
}

const key = () => `glim_colour_${getSavedUser()?.user_id ?? 'student'}`;
const listeners = new Set<() => void>();
const read = () => (COLOURS.find((c) => c.id === readStored(key())) ?? COLOURS[0]).id;
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export function setColour(id: string) {
  store(key(), id);
  listeners.forEach((l) => l());
}

/** The chosen colour, the same for every part of the page that asks. */
export function useColour() {
  const id = useSyncExternalStore(subscribe, read);
  return COLOURS.find((c) => c.id === id)!;
}

export type Period = 'week' | 'month';
const periodKey = () => `glim_period_${getSavedUser()?.user_id ?? 'student'}`;
const readPeriod = (): Period => (readStored(periodKey()) === 'month' ? 'month' : 'week');

export function setPeriod(period: Period) {
  store(periodKey(), period);
  listeners.forEach((l) => l());
}

export const usePeriod = () => useSyncExternalStore(subscribe, readPeriod);
