/** A small note from Dalil (update spec E1, picture edu-dalil-note). It comes through the same pop-up call as Joud's,
 * so only one speaks at a time and both share the limit of two a day. The server sends which note and its values;
 * the words are here, from texts/dalil-notes.json (Arabic drafts in ar-update.ts, waiting for a person's review). */
import { Dalil, type DalilHolds } from '../Dalil';
import { usePrefs } from '../prefs';
import { href } from '../router';
import { sketchFor } from '../sketches';

export interface DalilNoteData {
  shown_id: string;
  id: string;
  source: 'dalil';
  [value: string]: string | number;
}

const fill = (text: string, values: Record<string, string | number>) =>
  text.replace(/\{(\w+)\}/g, (all, k) => (values[k] !== undefined ? String(values[k]) : all));

/** Each note: its words, its button and where the button goes, and what Dalil holds. */
function noteOf(n: DalilNoteData): { text: string; button: string; to: string; holds: DalilHolds } | null {
  switch (n.id) {
    case 'wrong_twice': {
      // "Draw it for me" only with a checked drawing; without one, the same page's first way: "Say it simpler"
      const draw = !!sketchFor(String(n.concept));
      return { text: '{concept} again. Shall we try it another way?', button: draw ? 'Draw it for me' : 'Say it simpler',
        to: `${href('stuck', String(n.lecture_id))}?why=get&topic=${encodeURIComponent(String(n.concept))}`, holds: draw ? 'draw' : 'simple' };
    }
    case 'new_lecture':
      return { text: '{professor} added lecture {number}, {lecture}.', button: 'Open', to: href('lecture', String(n.lecture_id)), holds: 'find' };
    case 'due_tomorrow':
      return { text: '{assignment} is due tomorrow. You can add a first version now.', button: 'Add my file', to: href('assignment', String(n.item_id)), holds: 'due' };
    case 'notes':
      return { text: Number(n.count) === 1 ? '{professor} left a note on your work.' : '{professor} left {count} notes on your work.', button: 'Read the notes', to: href('assignment', String(n.item_id)), holds: 'summary' };
    case 'quiz_well':
      return { text: '{right} of {total}. You know this one.', button: 'See my progress', to: href('progress'), holds: 'practised' };
    case 'before_exam':
      return { text: '{count} concepts need another look.', button: 'Start', to: href('progress'), holds: 'star' };
    case 'first_visit':
      return { text: 'A few minutes finish what you started last time.', button: 'Start', to: href('quiz', String(n.quiz_id)), holds: 'continue' };
    default:
      return null;
  }
}

export function DalilNote({ note, onClose }: { note: DalilNoteData; onClose: (withX: boolean) => void }) {
  const { t } = usePrefs();
  const n = noteOf(note);
  if (!n) return null;
  const text = fill(t(n.text), note);
  const [title, ...rest] = text.split(/(?<=[.?!؟])\s+/);
  return (
    <div className="nx-jc nx-dn">
      <div className="nx-jc-b" role="dialog" aria-labelledby="nx-dn-t">
        <button type="button" className="nx-jc-x" aria-label={t('Close')} onClick={() => onClose(true)}>×</button>
        <p id="nx-dn-t" className="nx-jc-h" dir="auto">{title}</p>
        {rest.length > 0 && <p className="nx-jc-p" dir="auto">{rest.join(' ')}</p>}
        <div className="nx-jc-r">
          <a className="nx-btn dark" href={n.to} onClick={() => onClose(false)}>{t(n.button)}</a>
          <button type="button" className="nx-btn" onClick={() => onClose(false)}>{t('Later')}</button>
        </div>
      </div>
      <Dalil holds={n.holds} size={110} />
    </div>
  );
}
