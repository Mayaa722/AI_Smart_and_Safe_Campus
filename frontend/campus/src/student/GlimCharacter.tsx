/// <reference types="vite/client" />
import { createContext, useContext } from 'react';
import { useColour } from './colour';
import breathe from './dafi-breathe.svg?raw';
import happy from './dafi-happy.svg?raw';
import listen from './dafi-listen.svg?raw';
import sad from './dafi-sad.svg?raw';

/** How Dafi looks: listening as usual, happy after a good check-in, sad beside a very low one. */
export type GlimPose = 'listen' | 'happy' | 'sad';
type Drawing = GlimPose | 'breathe';

/** Only the head, so there is no scarf to colour. */
const picture = (drawing: Drawing) => new URL(`./dafi-${drawing}-face.svg`, import.meta.url).href;

const PICTURES: Record<Drawing, { body: string; face: string; label: string }> = {
  listen: { body: listen, face: picture('listen'), label: 'a little fennec fox, listening' },
  happy: { body: happy, face: picture('happy'), label: 'a happy little fennec fox, waving' },
  sad: { body: sad, face: picture('sad'), label: 'a little fennec fox holding a warm cup' },
  breathe: { body: breathe, face: picture('breathe'), label: 'a little fennec fox, breathing' },
};

/** The body pictures are drawn with a sky blue scarf; this puts the student's colour on it. */
const withScarf = (svg: string, scarf: string, tail: string) =>
  `data:image/svg+xml,${encodeURIComponent(svg.replace(/#6fb0e8/gi, scarf).replace(/#4d8fc9/gi, tail))}`;

export const GlimMood = createContext<GlimPose>('listen');

interface GlimProps {
  /** Height in pixels. With "face" it is the width of the head too. */
  size: number;
  /** Only the head and ears: the whole body is not clear at small sizes. */
  face?: boolean;
  /** Eyes closed, for the breathing exercise. */
  breathing?: boolean;
  /** Say what is in the picture to screen readers. Leave it out when Dafi is only a decoration. */
  named?: boolean;
}

/** Dafi. To change the character, replace the dafi-*.svg pictures. */
export function GlimCharacter({ size, face, breathing, named }: GlimProps) {
  const pose = useContext(GlimMood);
  const { scarf, tail } = useColour();
  const friend = PICTURES[breathing ? 'breathe' : pose];
  const image = (
    <img
      className="glim-picture"
      src={face ? friend.face : withScarf(friend.body, scarf, tail)}
      width={size}
      height={size}
      alt={named ? `Dafi, ${friend.label}` : ''}
    />
  );
  if (!face) return image;
  return (
    <span className="glim-face" style={{ width: size, height: size }}>
      {image}
    </span>
  );
}

/** Dafi floats in and says hi. The page decides when it starts and stops. */
export function GlimGreeting({ onSkip }: { onSkip: () => void }) {
  return (
    <div className="glim-overlay glim-greeting">
      <div className="glim-fly">
        <GlimCharacter size={260} />
      </div>
      <div className="glim-hello" role="status">
        Hi! I&apos;m Dafi.
      </div>
      <button type="button" className="glim-button glim-skip" onClick={onSkip}>
        Skip
      </button>
    </div>
  );
}
