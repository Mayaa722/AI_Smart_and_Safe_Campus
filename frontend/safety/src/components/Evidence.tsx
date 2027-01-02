import { useEffect, useRef, useState } from 'react';
import { fetchImage } from '../api';
import { NAME } from '../lib/rules';
import type { IncidentItem } from '../types';
import { Icon } from './Icon';

// Pictures already loaded, so lists do not ask for them again. Emptied when the user signs out.
const loaded = new Map<string, string>();

export function forgetPictures() {
  loaded.forEach((url) => URL.revokeObjectURL(url));
  loaded.clear();
}

/** The saved picture of an incident. It is loaded only when it comes near the screen. */
export function Evidence({ incident }: { incident: IncidentItem }) {
  const { incident_id: id, has_evidence: has } = incident;
  // The backend replaces the picture when a stronger detection arrives, so the score is part of the key.
  const key = `${id} ${incident.confidence_score}`;
  const [url, setUrl] = useState(loaded.get(key) ?? '');
  const [state, setState] = useState<'loading' | 'none' | 'failed'>(has ? 'loading' : 'none');
  const holder = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const known = loaded.get(key);
    if (known) {
      setUrl(known);
      return;
    }
    if (!has) {
      setState('none');
      return;
    }
    if (!holder.current) return;
    let cancelled = false;
    const load = async () => {
      try {
        const picture = await fetchImage(`/safety/incidents/${id}/evidence`);
        if (cancelled) return;
        if (!picture) return setState('none');
        const next = loaded.get(key) ?? URL.createObjectURL(picture);
        loaded.set(key, next);
        setUrl(next);
      } catch {
        if (!cancelled) setState('failed');
      }
    };
    const observer = new IntersectionObserver(
      (seen) => {
        if (!seen.some((s) => s.isIntersecting)) return;
        observer.disconnect();
        load();
      },
      { rootMargin: '300px' },
    );
    observer.observe(holder.current);
    return () => {
      cancelled = true;
      observer.disconnect();
    };
  }, [id, key, has]);

  return (
    <div className="picture" ref={holder}>
      {url ? (
        <img src={url} alt={`${NAME[incident.event_type]} at ${incident.location}`} />
      ) : (
        <div className="no-picture">
          <Icon name="camera" size={26} />
          <span>{state === 'loading' ? 'Loading' : state === 'failed' ? 'Picture not loaded' : 'No picture was saved'}</span>
        </div>
      )}
    </div>
  );
}
