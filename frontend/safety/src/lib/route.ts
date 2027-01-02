import { useEffect, useState } from 'react';

const read = () => window.location.hash.replace(/^#\/?/, '');

/** The page address after the #, for example ['incidents', '<id>']. It never holds a token. */
export function useRoute(): string[] {
  const [path, setPath] = useState(read);
  useEffect(() => {
    const changed = () => {
      setPath(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', changed);
    return () => window.removeEventListener('hashchange', changed);
  }, []);
  return path.split('/').filter(Boolean);
}

export const go = (path: string) => {
  window.location.hash = `/${path}`;
};
export const incidentPath = (id: string) => `incidents/${id}`;
export const videoPath = (uploadId: string, seconds?: number | null) =>
  seconds == null ? `video/${uploadId}` : `video/${uploadId}/${seconds}`;
