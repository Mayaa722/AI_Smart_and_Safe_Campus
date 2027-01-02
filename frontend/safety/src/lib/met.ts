import { useCallback, useEffect, useState } from 'react';
import { becameFire, inReview, isLate, isUrgent, REVIEW_SECONDS } from './rules';
import type { IncidentItem } from '../types';

/** An incident asks for attention in each stage: when it is new, when it is late, and when smoke became fire.
 *  A late one asks again and again, until somebody decides. */
type Stage = 'new' | 'late' | 'fire';
const KEY = 'safety_met';
const LATE_KEY = 'safety_late_seen'; // when the window of a late incident was last answered
const AGAIN_MS = REVIEW_SECONDS * 1000;

const stageOf = (i: IncidentItem): Stage | null =>
  becameFire(i) ? 'fire' : isLate(i) ? 'late' : inReview(i) ? 'new' : null;
const keyOf = (i: IncidentItem) => `${i.incident_id} ${stageOf(i)}`;

function saved(): string[] {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? '[]') as string[];
  } catch {
    return [];
  }
}

function savedTimes(): Record<string, number> {
  try {
    return JSON.parse(sessionStorage.getItem(LATE_KEY) ?? '{}') as Record<string, number>;
  } catch {
    return {};
  }
}

export function forgetMet() {
  sessionStorage.removeItem(KEY);
  sessionStorage.removeItem(LATE_KEY);
}

/** What a pop-up window has shown already, and a function that adds to it. A page refresh does not repeat a window. */
export function useMet() {
  const [met, setMet] = useState(saved);
  const add = useCallback((keys: string[]) => {
    setMet((old) => {
      const all = [...new Set([...old, ...keys])];
      sessionStorage.setItem(KEY, JSON.stringify(all));
      return all;
    });
  }, []);
  return [met, add] as const;
}

/** Which danger the pop-up window shows now, and a function that marks dangers as seen. */
export function useDanger(incidents: IncidentItem[], openId: string | undefined) {
  const [met, add] = useMet();
  const [answered, setAnswered] = useState(savedTimes);
  const [, wake] = useState(0);
  const now = Date.now();
  const againAt = (i: IncidentItem) => (answered[i.incident_id] ?? 0) + AGAIN_MS;
  const asks = (i: IncidentItem) => {
    if (!stageOf(i)) return false;
    // Nobody decided in time: it also asks on its own page, because somebody can open it and walk away.
    if (isLate(i)) return !met.includes(keyOf(i)) || now >= againAt(i);
    return i.incident_id !== openId && !met.includes(keyOf(i));
  };
  const next = incidents
    .filter(asks)
    .sort((a, b) => Number(isUrgent(b)) - Number(isUrgent(a)) || Date.parse(a.detected_at) - Date.parse(b.detected_at))[0];

  // Wake up when the next late incident has to ask again.
  const due = Math.min(...incidents.filter((i) => isLate(i) && !asks(i)).map(againAt));
  useEffect(() => {
    if (!Number.isFinite(due)) return;
    const timer = window.setTimeout(() => wake((n) => n + 1), Math.max(0, due - Date.now()) + 50);
    return () => window.clearTimeout(timer);
  }, [due]);

  const meet = useCallback(
    (seen: IncidentItem[]) => {
      add(seen.map(keyOf));
      setAnswered((old) => {
        const all = { ...old, ...Object.fromEntries(seen.filter(isLate).map((i) => [i.incident_id, Date.now()])) };
        sessionStorage.setItem(LATE_KEY, JSON.stringify(all));
        return all;
      });
    },
    [add],
  );

  return [next, meet] as const;
}
