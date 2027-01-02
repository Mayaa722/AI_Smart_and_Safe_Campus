/** The professor's Home: piles of paper, one for each kind of waiting work (update spec D1, edu-desk). The height
 * shows the number; the words and numbers are real HTML, the drawing is decoration. The smallest pile comes first in
 * the line under them, so the professor can clear it quickly. */
import { usePrefs } from '../prefs';
import { href } from '../router';
import type { Draft, ProfessorItem } from './Home';
import { Pencil } from '../student/PencilPath';

const MAX_PILES = 3;
const SHEET = 7; // px of height for one paper, up to the tallest pile
const TALLEST = 22;
const FEWEST = 3; // even one waiting paper is drawn as a small pile, so it reads as a pile on the desk
const TINTS = ['var(--pile-a)', 'var(--pile-b)', 'var(--pile-c)'];

interface Pile {
  key: string;
  title: string;
  count: number;
  what: string;
  to: string;
  open: string;
}

export function Piles({ drafts, toGrade }: { drafts: Draft[]; toGrade: ProfessorItem[] }) {
  const { t, count } = usePrefs();
  const piles: Pile[] = [
    ...toGrade.filter((i) => i.to_grade > 0).map((i) => ({
      key: i.item_id, title: i.title, count: i.to_grade, what: count(i.to_grade, 'student'), to: href('work', i.item_id),
      open: t('Open {title}').replace('{title}', i.title),
    })),
    ...(drafts.length ? [{
      key: 'drafts', title: t('Lecture drafts'), count: drafts.length, what: t('{n} to approve').replace('{n}', String(drafts.length)),
      to: href('review', drafts[0].content_id), open: t('Open the first draft'),
    }] : []),
  ];
  if (!piles.length) {
    return (
      <section className="nx-desk nx-desk-empty">
        <p>{t('Nothing is waiting on your desk.')}</p>
      </section>
    );
  }
  const shown = [...piles].sort((a, b) => b.count - a.count).slice(0, MAX_PILES);
  const rest = piles.filter((p) => !shown.includes(p));
  const smallest = [...piles].sort((a, b) => a.count - b.count)[0];
  return (
    <>
      <section className="nx-desk" aria-label={t('Waiting work')}>
        <ul>
          {shown.map((p, n) => {
            const sheets = Math.max(FEWEST, Math.min(TALLEST, p.count));
            const h = sheets * SHEET + 16;
            return (
              <li key={p.key}>
                <a href={p.to}>
                  <span className="nx-desk-stand">
                  <svg className="nx-desk-pile" viewBox={`0 0 120 ${h}`} style={{ height: h }} aria-hidden="true">
                    {Array.from({ length: sheets }, (_, i) => {
                      const y = h - 14 - i * SHEET;
                      const dx = ((i * 5 + n * 3) % 5) - 2; // the papers lie a little uneven
                      return <path key={i} d={`M${18 + dx} ${y}H${112 + dx}L${102 + dx} ${y + 12}H${8 + dx}Z`} fill={TINTS[n % TINTS.length]} stroke="var(--ink)" strokeWidth="1.5" strokeLinejoin="round" />;
                    })}
                  </svg>
                  </span>
                  <span className="nx-desk-t" dir="auto">{p.title}</span>
                  <span className="nx-desk-n">{p.what}</span>
                </a>
              </li>
            );
          })}
        </ul>
        {/* the desk line under the piles, and the pencil at its end */}
        <svg className="nx-desk-pen" viewBox="0 0 60 130" aria-hidden="true"><Pencil x={22} y={124} scale={0.78} /></svg>
      </section>
      {rest.length > 0 && (
        <p className="nx-small">
          {t('Also waiting')}:{' '}
          {rest.map((p, i) => (
            <span key={p.key}>{i ? ', ' : ''}<a className="nx-link" href={p.to}><bdi>{p.title}</bdi></a> ({p.what})</span>
          ))}
        </p>
      )}
      <div className="nx-split nx-desk-next">
        <div>
          {piles.length > 1 && <h2>{t('Start with the small one')}</h2>}
          <p className={piles.length > 1 ? 'nx-muted' : undefined} dir="auto">{smallest.title}: {smallest.what}</p>
        </div>
        <a className="nx-btn main" href={smallest.to}><bdi>{smallest.open}</bdi></a>
      </div>
    </>
  );
}
