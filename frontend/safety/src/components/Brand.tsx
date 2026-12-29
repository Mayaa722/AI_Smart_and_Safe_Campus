import { useState, type AnimationEvent, type PointerEvent } from 'react';

const PETAL = 'M716 219C690 222 614 210 614 158 614 135 630 118 655 118 700 118 716 180 716 219Z';
const PETALS = [undefined, 'translate(1448 0) scale(-1 1)', 'translate(0 456) scale(1 -1)', 'translate(1448 456) scale(-1 -1)'];

/** One blink each time the mouse enters. It always finishes, also when the mouse has left. */
function useBlink() {
  const [blinking, setBlinking] = useState(false);
  const enter = (e: PointerEvent) => {
    if (e.pointerType === 'touch' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    setBlinking(true);
  };
  return { blinking, enter, done: () => setBlinking(false) };
}

/** All lenses follow the clock of the page, so a lens that appears later moves together with the others. */
function followClock(e: AnimationEvent) {
  if (e.animationName === 'lens-wink') return;
  (e.target as Element).getAnimations().forEach((a) => {
    a.startTime = 0;
  });
}

/**
 * The camera lens of the logo: the sign of the Safety part of Nexora. Every 30 seconds it looks left, right, and blinks.
 * The blink for the mouse has its own group, so it never touches the 30 seconds.
 */
function Lens({ blinking, onBlinked }: { blinking: boolean; onBlinked: () => void }) {
  return (
    <>
      <circle r="108" className="lens-ring" />
      <g className="lens-lid" onAnimationStart={followClock}>
        <g className={blinking ? 'lens-wink' : undefined} onAnimationEnd={onBlinked}>
          <circle r="75" className="lens-gap" />
          <g className="lens-look">
            <circle r="50" className="lens-eye" />
            <circle cx="17" cy="-19" r="14" className="lens-gap" />
          </g>
        </g>
      </g>
      <circle cx="64" cy="-65" r="13" fill="#ff6b6b" />
    </>
  );
}

export function LensPicture({ size }: { size?: number }) {
  const blink = useBlink();
  return (
    <svg className="lens" width={size} height={size} viewBox="-112 -112 224 224" aria-hidden="true">
      <g onPointerEnter={blink.enter}>
        <Lens blinking={blink.blinking} onBlinked={blink.done} />
      </g>
    </svg>
  );
}

/**
 * The Nexora wordmark, with the lens bigger than the letters. In the taskbar only the lens has a color. On the sign-in page every part has its own:
 * the pencil for learning, the flower for well-being, the lens for safety.
 */
export function Logo({ full = false }: { full?: boolean }) {
  const blink = useBlink();
  return (
    <svg className={`logo${full ? ' full' : ''}`} viewBox="56 34 1472 316" role="img" aria-label="Nexora" onPointerEnter={blink.enter}>
      <path d="M62 48H172L185 68 118 112V332H62ZM221 270 289 226 306 326ZM315 48H370V332H315Z" />
      <path className="pencil" d="M125 127 192 83 278 210 211 254Z" />
      {PETALS.map((transform) => (
        <path key={transform ?? 'first'} className="petal" transform={transform} d={PETAL} />
      ))}
      <g fontWeight="700" fontSize="404">
        <text x="391" y="332" textLength="222" lengthAdjust="spacingAndGlyphs">
          e
        </text>
        <text x="1160" y="332">
          r
        </text>
        <text x="1312" y="332" textLength="222" lengthAdjust="spacingAndGlyphs">
          a
        </text>
      </g>
      <g transform="translate(1006 190) scale(1.35)">
        <Lens blinking={blink.blinking} onBlinked={blink.done} />
      </g>
    </svg>
  );
}
