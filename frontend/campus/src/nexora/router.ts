/** Pages are addresses after the #, like #/courses/3f2…/assignments, so the back button, a reload and a link from a
 * notification all open the same page. No extra package: the browser's own hashchange event. */
import { useEffect, useState } from 'react';

export interface Route {
  /** The parts of the address: "#/courses/12/grades" gives ["courses", "12", "grades"]. */
  parts: string[];
  query: URLSearchParams;
}

function read(): Route {
  const raw = window.location.hash.replace(/^#\/?/, '');
  const [path, search = ''] = raw.split('?');
  return { parts: path.split('/').filter(Boolean).map(decodeURIComponent), query: new URLSearchParams(search) };
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(read);
  useEffect(() => {
    const onChange = () => {
      setRoute(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return route;
}

/** The address of a page, for href. */
export const href = (...parts: (string | number | undefined | null)[]) =>
  '#/' + parts.filter((p) => p !== undefined && p !== null && p !== '').map((p) => encodeURIComponent(String(p))).join('/');

export function go(...parts: (string | number | undefined | null)[]) {
  window.location.hash = href(...parts);
}

export function withQuery(base: string, query: Record<string, string | undefined>) {
  const q = new URLSearchParams();
  Object.entries(query).forEach(([k, v]) => v && q.set(k, v));
  const s = q.toString();
  return s ? `${base}?${s}` : base;
}
