const PETAL = 'M716 219C690 222 614 210 614 158 614 135 630 118 655 118 700 118 716 180 716 219Z';
const PETALS = [undefined, 'translate(1448 0) scale(-1 1)', 'translate(0 456) scale(1 -1)', 'translate(1448 456) scale(-1 -1)'];

/** The camera lens of the logo: the sign of the Safety part of Nexora. */
export function Lens() {
  return (
    <>
      <circle r="108" className="lens-ring" />
      <circle r="75" className="lens-gap" />
      <circle r="50" className="lens-eye" />
      <circle cx="17" cy="-19" r="14" className="lens-gap" />
      <circle cx="64" cy="-65" r="13" fill="#ff6b6b" />
    </>
  );
}

export function LensPicture({ size }: { size: number }) {
  return (
    <svg className="lens" width={size} height={size} viewBox="-112 -112 224 224" aria-hidden="true">
      <Lens />
    </svg>
  );
}

/**
 * The Nexora wordmark. In the taskbar only the lens has a color. On the sign-in page every part has its own:
 * the pencil for learning, the flower for well-being, the lens for safety.
 */
export function Logo({ full = false }: { full?: boolean }) {
  return (
    <svg className={`logo${full ? ' full' : ''}`} viewBox="56 34 1400 316" role="img" aria-label="Nexora">
      <path d="M62 48H172L185 68 118 112V332H62ZM221 270 289 226 306 326ZM315 48H370V332H315Z" />
      <path className="pencil" d="M125 127 192 83 278 210 211 254Z" />
      {PETALS.map((transform) => (
        <path key={transform ?? 'first'} className="petal" transform={transform} d={PETAL} />
      ))}
      <g fontWeight="700" fontSize="404">
        <text x="391" y="332" textLength="222" lengthAdjust="spacingAndGlyphs">
          e
        </text>
        <text x="1084" y="332">
          r
        </text>
        <text x="1236" y="332" textLength="222" lengthAdjust="spacingAndGlyphs">
          a
        </text>
      </g>
      <g transform="translate(968 228)">
        <Lens />
      </g>
    </svg>
  );
}
