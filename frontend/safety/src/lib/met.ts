import { useCallback, useState } from 'react';
import { becameFire, inReview, isLate, isUrgent } from './rules';
import type { IncidentItem } from '../types';

/** An incident asks for attention once in each stage: when it is new, when it is late, and when smoke became fire. */
type Stage = 'new' | 'late' | 'fire';
const KEY = 'safety_met';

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

export function forgetMet() {
  sessionStorage.removeItem(KEY);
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
  const next = incidents
    .filter((i) => stageOf(i) && i.incident_id !== openId && !met.includes(keyOf(i)))
    .sort((a, b) => Number(isUrgent(b)) - Number(isUrgent(a)) || Date.parse(a.detected_at) - Date.parse(b.detected_at))[0];

  const meet = useCallback((seen: IncidentItem[]) => add(seen.map(keyOf)), [add]);

  return [next, meet] as const;
}
