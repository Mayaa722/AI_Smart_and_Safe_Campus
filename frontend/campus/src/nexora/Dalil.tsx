/** Dalil (دليل), the Tutor character (update spec D4): pastel green, round ears, a soft tail and a golden star. The
 * drawings are used exactly as they are in art/. Dalil is never mirrored, also not in Arabic, and every copy gets its
 * own gradient ids (uniqueIds, as for Joud). The golden star belongs to Dalil only. */
import { useEffect, useId, useMemo, useSyncExternalStore } from 'react';
import './art/dalil-first-visit.css';
import { uniqueIds } from './Joud';

export type DalilHolds =
  | 'star' | 'hello' | 'find' | 'simple' | 'draw' | 'quiz' | 'summary' | 'own-file' | 'selected-part' | 'due'
  | 'continue' | 'practised' | 'timer' | 'not-found' | 'behind-book' | 'first-visit';

const ART = import.meta.glob('./art/dalil-*.svg', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
const LEVELS = import.meta.glob('./art/level-*.svg', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

// how many Dalils the page shows now: Joud's corner stays away while Dalil is on the page
let onPage = 0;
const watchers = new Set<() => void>();
const tell = () => watchers.forEach((w) => w());
export function useDalilOnPage(): boolean {
  return useSyncExternalStore((w) => { watchers.add(w); return () => { watchers.delete(w); }; }, () => onPage > 0);
}

/** `size` is the height in px. Decoration only: the page says in words what matters. */
export function Dalil({ holds = 'star', size = 120, className = '' }: { holds?: DalilHolds; size?: number; className?: string }) {
  const ending = useId().replace(/[^a-zA-Z0-9]/g, '');
  const html = useMemo(() => uniqueIds(ART[`./art/dalil-${holds}.svg`] ?? '', ending), [holds, ending]);
  useEffect(() => {
    onPage += 1;
    tell();
    return () => {
      onPage -= 1;
      tell();
    };
  }, []);
  return (
    <span
      className={`nx-dalil ${className}`}
      aria-hidden="true"
      style={{ display: 'inline-flex', height: size, width: 'auto', direction: 'ltr' }}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

/** One of the five level books (art/level-1.svg to level-5.svg). */
export function LevelBook({ level, size = 64 }: { level: number; size?: number }) {
  const ending = useId().replace(/[^a-zA-Z0-9]/g, '');
  const html = useMemo(() => uniqueIds(LEVELS[`./art/level-${level}.svg`] ?? '', ending), [level, ending]);
  return <span className="nx-dalil" aria-hidden="true" style={{ display: 'inline-flex', height: size, direction: 'ltr' }} dangerouslySetInnerHTML={{ __html: html }} />;
}
