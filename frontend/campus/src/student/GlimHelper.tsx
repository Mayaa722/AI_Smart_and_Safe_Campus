import { X } from 'lucide-react';
import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { GlimCharacter, GlimMood, type GlimPose } from './GlimCharacter';
import { useColour } from './colour';
import './glim.css';

const QUIET = 'glim_quiet'; // sessionStorage: the student closed a phrase, so no more of them

/** One short, kind line for each page. No pressure, and nothing about marks. */
const PHRASES: Record<string, string> = {
  dashboard: 'Want to talk?',
  'my-courses': 'One course at a time is enough.',
  courses: 'Too much to study? We can manage it together.',
  tutor: 'Feeling stuck is part of learning.',
  quizzes: 'A quiz is practice, not a verdict.',
};

interface Props {
  /** The portal page the student is on. */
  page: string;
  pose: GlimPose;
  onOpen: () => void;
}

/** The floating friend on the study pages. It says one line per page, and opens the chat. */
export function GlimHelper({ page, pose, onOpen }: Props) {
  const [phrase, setPhrase] = useState('');
  const said = useRef(new Set<string>());
  const colour = useColour();

  useEffect(() => {
    setPhrase('');
    const line = PHRASES[page];
    if (!line || said.current.has(page) || sessionStorage.getItem(QUIET)) return;
    const show = setTimeout(() => {
      said.current.add(page);
      setPhrase(line);
    }, 1500);
    const hide = setTimeout(() => setPhrase(''), 11500);
    return () => {
      clearTimeout(show);
      clearTimeout(hide);
    };
  }, [page]);

  return (
    <GlimMood.Provider value={pose}>
      <div className="glim-helper" data-colour={colour.id} style={{ '--say-layer': colour.scarf } as CSSProperties}>
        {phrase && (
          <div className="glim-say" role="status">
            <button type="button" className="glim-say-text" onClick={onOpen}>
              {phrase}
            </button>
            <button
              type="button"
              className="glim-say-close"
              aria-label="Stop these messages"
              title="Stop these messages"
              onClick={() => {
                sessionStorage.setItem(QUIET, '1');
                setPhrase('');
              }}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        )}
        <button type="button" className="glim-helper-button" aria-label="Talk to Foxy" title="Talk to Foxy" onClick={onOpen}>
          <GlimCharacter size={96} />
        </button>
      </div>
    </GlimMood.Provider>
  );
}
