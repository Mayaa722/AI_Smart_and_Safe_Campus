/** Joud (جود), the Well-being character (update spec A1): a soft violet creature curled around a small light. The
 * drawings are used exactly as they are in art/. Joud is never mirrored, also not in Arabic, and every copy on the page
 * gets its own gradient ids, or the colours of a second copy disappear. The name is in texts.ts (NAMES). */
import { useId, useMemo } from 'react';
import './art/joud-first-visit.css';

export type JoudMood = 'okay' | 'good' | 'hard' | 'breathe' | 'dim' | 'ends' | 'out' | 'first-visit';

const ART = import.meta.glob('./art/joud-*.svg', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

/** Gives the drawing's ids (gradients, filters) an ending that is unique to this copy. */
export function uniqueIds(svg: string, ending: string) {
  const ids = [...svg.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
  let out = svg;
  for (const id of ids) {
    const safe = id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    out = out
      .replace(new RegExp(`id="${safe}"`, 'g'), `id="${id}-${ending}"`)
      .replace(new RegExp(`url\\(#${safe}\\)`, 'g'), `url(#${id}-${ending})`)
      .replace(new RegExp(`href="#${safe}"`, 'g'), `href="#${id}-${ending}"`);
  }
  return out;
}

/** `size` is the height in px. Decoration only: the page says in words what matters. */
export function Joud({ mood = 'okay', size = 120, className = '' }: { mood?: JoudMood; size?: number; className?: string }) {
  const ending = useId().replace(/[^a-zA-Z0-9]/g, '');
  const html = useMemo(() => uniqueIds(ART[`./art/joud-${mood}.svg`] ?? '', ending), [mood, ending]);
  return (
    <span
      className={`nx-joud ${className}`}
      aria-hidden="true"
      style={{ display: 'inline-flex', height: size, width: 'auto', direction: 'ltr' }}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
