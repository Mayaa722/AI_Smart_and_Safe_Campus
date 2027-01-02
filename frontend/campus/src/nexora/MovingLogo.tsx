/** The moving Education logo (spec section 3), used exactly as drawn in logo/education/. The pencil leaves the N,
 * draws a line under the name, rubs it out and goes back. 4.4 s: once when the website opens, every 30 seconds, and when
 * the mouse is on it or it gets the keyboard focus. "Reduce motion" keeps it still (in the CSS). */
import { useEffect, useRef } from 'react';
import './logo/logo-moving.css';
import pages from './logo/logo-education-moving.svg?raw';
import signIn from './logo/logo-sign-in-moving.svg?raw';
import './logo/logo-wellbeing-page.css';
import wellbeing from './logo/logo-wellbeing-page.svg?raw';

const LENGTH = 4450;
const EVERY = 30_000;
const SESSION_KEY = 'nexora-logo';

function play(svg: SVGElement | null | undefined) {
  if (!svg || svg.classList.contains('go')) return;
  svg.classList.add('go');
  window.setTimeout(() => svg.classList.remove('go'), LENGTH);
}

/** Plays it on mouse-over and keyboard focus of `box` (the link around it), once per session, and every 30 seconds.
 * The 30 seconds count from the moment the website opened, so opening another page does not start them again. */
export function useMovingLogo(box: React.RefObject<HTMLElement | null>) {
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const svg = () => el.querySelector<SVGElement>('.nx-lg, .nx-logo-wellbeing');
    const onEnter = (e: PointerEvent) => e.pointerType === 'mouse' && play(svg());
    const onFocus = () => el.matches(':focus-visible') && play(svg());
    el.addEventListener('pointerenter', onEnter);
    el.addEventListener('focus', onFocus);
    const first = window.setTimeout(() => {
      let seen: string | null = null;
      try {
        seen = sessionStorage.getItem(SESSION_KEY);
        sessionStorage.setItem(SESSION_KEY, '1');
      } catch {
        /* storage is off */
      }
      if (!seen) play(svg());
    }, 700);
    let next = 0;
    const again = () => {
      next = window.setTimeout(() => {
        play(svg());
        again();
      }, EVERY - (performance.now() % EVERY));
    };
    again();
    return () => {
      el.removeEventListener('pointerenter', onEnter);
      el.removeEventListener('focus', onFocus);
      window.clearTimeout(first);
      window.clearTimeout(next);
    };
  }, [box]);
}

/** The SVG itself, inline so it takes the page's colours. `kind`: pages (Education side menu), wellbeing (the X as
 * four violet petals; its flower opens and closes once, update spec A0) or signIn (full colour). */
export function MovingLogo({ height, kind = 'pages' }: { height: number; kind?: 'pages' | 'signIn' | 'wellbeing' }) {
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const svg = box.current?.querySelector('svg');
    if (!svg) return;
    const [, , w, h] = (svg.getAttribute('viewBox') ?? '0 0 1 1').split(/\s+/).map(Number);
    svg.setAttribute('height', String(height));
    svg.setAttribute('width', String(Math.round((height * w) / h)));
  }, [height, kind]);
  return (
    <span ref={box} className="nx-lg-box" style={{ display: 'inline-flex', flex: 'none' }}
      dangerouslySetInnerHTML={{ __html: kind === 'signIn' ? signIn : kind === 'wellbeing' ? wellbeing : pages }} />
  );
}
