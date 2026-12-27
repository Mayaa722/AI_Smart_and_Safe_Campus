/// <reference types="vite/client" />
import { createContext, useContext } from 'react';
import { useColour } from './colour';
import sad from './paper-sad.svg?raw';
import cloud from './paper-cloud.svg?raw';
import sun from './paper-sun.svg?raw';

/** How the friend looks: a cloud as usual, the sun after a good check-in, a sad cloud beside a very low one. */
export type GlimPose = 'listen' | 'happy' | 'sad';
type Drawing = GlimPose | 'breathe';

const PICTURES: Record<Drawing, { picture: string; label: string }> = {
  listen: { picture: cloud, label: 'a little cloud, listening' },
  happy: { picture: sun, label: 'a happy little sun' },
  sad: { picture: sad, label: 'a little cloud, sad with you' },
  breathe: { picture: cloud, label: 'a little cloud, breathing' },
};

/** The cloud is drawn with a sky blue layer behind it; this puts the student's colour there. */
const coloured = (svg: string, colour: string) => `data:image/svg+xml,${encodeURIComponent(svg.replace(/#7fb6e8/gi, colour))}`;

export const GlimMood = createContext<GlimPose>('listen');

interface GlimProps {
  /** Width and height in pixels. */
  size: number;
  /** A small round place, such as beside a reply. */
  face?: boolean;
  /** For the breathing exercise. */
  breathing?: boolean;
  /** Say what is in the picture to screen readers. Leave it out when Foxy is only a decoration. */
  named?: boolean;
}

/** Foxy. To change the character, replace the paper-*.svg pictures. */
export function GlimCharacter({ size, face, breathing, named }: GlimProps) {
  const pose = useContext(GlimMood);
  const { scarf } = useColour();
  const friend = PICTURES[breathing ? 'breathe' : pose];
  const image = (
    <img className="glim-picture" src={coloured(friend.picture, scarf)} width={size} height={size} alt={named ? `Foxy, ${friend.label}` : ''} />
  );
  if (!face) return image;
  return (
    <span className="glim-face" style={{ width: size, height: size }}>
      {image}
    </span>
  );
}

/** Foxy floats in and says hi. The page decides when it starts and stops. */
export function GlimGreeting({ onSkip }: { onSkip: () => void }) {
  return (
    <div className="glim-overlay glim-greeting">
      <div className="glim-fly">
        <GlimCharacter size={260} />
      </div>
      <div className="glim-hello" role="status">
        Hi! I&apos;m Foxy.
      </div>
      <button type="button" className="glim-button glim-skip" onClick={onSkip}>
        Skip
      </button>
    </div>
  );
}
