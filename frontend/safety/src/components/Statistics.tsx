import { useState, type ReactNode } from 'react';
import { NAME } from '../lib/rules';
import { useNow } from '../lib/time';
import type { EventType } from '../types';
import { Choice } from './Choice';
import { Icon, type IconName } from './Icon';
import { ErrorNote } from './Shell';

const PERIODS = { WEEK: 'This week', MONTH: 'This month', YEAR: 'This year' };
const DAYS = { WEEK: 7, MONTH: 30, YEAR: 365 };
const TYPES: EventType[] = ['FIRE', 'SMOKE', 'VIOLENCE'];

export interface Item {
  type: EventType;
  place: string;
  at: string;
  /** One of the ends below */
  end: string;
}

export interface Tile {
  value: ReactNode;
  name: string;
  note: string;
}

interface Props<T extends Item> {
  about: string;
  items: T[];
  ready: boolean;
  error: string;
  /** How something can end, in the order of the bar. The class gives the color. */
  ends: { key: string; name: string; color: 'done' | 'middle' | 'light' | 'open' }[];
  tiles: (items: T[]) => Tile[];
  placesTitle: string;
  empty: string;
}

export const share = (part: number, all: number) => `${all ? Math.round((100 * part) / all) : 0}%`;

/** The Analytics page of Security and of the Clinic: the same page, counted from different lists. */
export function Statistics<T extends Item>({ about, items, ready, error, ends, tiles, placesTitle, empty }: Props<T>) {
  const [period, setPeriod] = useState<keyof typeof PERIODS>('WEEK');
  const from = useNow() - DAYS[period] * 86400000;
  const all = items.filter((i) => Date.parse(i.at) >= from);

  const places = new Map<string, { name: string; count: number }>();
  for (const i of all) {
    // Security types the place of a video by hand, so "Library" and "library " are one place.
    const key = i.place.trim().toLowerCase();
    const known = places.get(key);
    if (known) known.count++;
    else places.set(key, { name: i.place.trim(), count: 1 });
  }
  const most = [...places.values()].sort((a, b) => b.count - a.count).slice(0, 4);

  return (
    <main className="analytics">
      <div className="page-title">
        <div>
          <h1>Analytics</h1>
          <p>{about}</p>
        </div>
        <Choice name="Period" options={PERIODS} value={period} onChange={setPeriod} />
      </div>
      <ErrorNote>{error}</ErrorNote>
      {!ready ? (
        !error && <p className="muted">Loading</p>
      ) : (
        <>
          <dl className="tiles">
            {tiles(all).map((t) => (
              <div key={t.name}>
                <dt>{t.name}</dt>
                <dd>{t.value}</dd>
                <small>{t.note}</small>
              </div>
            ))}
          </dl>
          <div className="charts">
            <section>
              <h2>By type and how it ended</h2>
              <ul className="bars">
                {TYPES.map((type) => {
                  const mine = all.filter((i) => i.type === type);
                  const parts = ends.map((e) => ({ ...e, count: mine.filter((i) => i.end === e.key).length }));
                  return (
                    <li key={type}>
                      <span>
                        <Icon name={type.toLowerCase() as IconName} />
                        {NAME[type]}
                      </span>
                      <div role="img" aria-label={`${NAME[type]}: ${parts.map((p) => `${p.count} ${p.name.toLowerCase()}`).join(', ')}`}>
                        {parts.map(
                          (p) =>
                            p.count > 0 && (
                              <i key={p.key} className={p.color} style={{ flex: p.count }} title={`${p.name}: ${p.count}`} />
                            ),
                        )}
                      </div>
                      <b>{mine.length}</b>
                    </li>
                  );
                })}
              </ul>
              <p className="legend">
                {ends.map((e) => (
                  <span key={e.key}>
                    <i className={e.color} />
                    {e.name}
                  </span>
                ))}
              </p>
            </section>
            <section>
              <h2>{placesTitle}</h2>
              <ol className="places">
                {most.map((p) => (
                  <li key={p.name}>
                    <span>{p.name}</span>
                    <b>{p.count}</b>
                  </li>
                ))}
                {most.length === 0 && <li className="muted">{empty}</li>}
              </ol>
            </section>
          </div>
        </>
      )}
    </main>
  );
}
