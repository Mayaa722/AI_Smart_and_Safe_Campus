/** A small line chart: one scale, values on hover or with the arrow keys, and the same numbers as a table. */
import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from 'react';

export interface Series {
  name: string;
  color: string;
  values: number[];
}

interface Props {
  title: string;
  series: Series[];
  /** One per value: short for the axis, long for the tooltip and the table. */
  points: { short: string; long: string }[];
  ticks: number[];
  format: (value: number) => string;
  reference?: { value: number; label: string };
}

const HEIGHT = 210;
const PAD = { top: 18, right: 18, bottom: 28, left: 44 };

export function LineChart({ title, series, points, ticks, format, reference }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(480);
  const [at, setAt] = useState<number | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([entry]) => setWidth(Math.max(240, entry.contentRect.width)));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  const last = points.length - 1;
  const low = ticks[0];
  const high = ticks[ticks.length - 1];
  const inner = width - PAD.left - PAD.right;
  const x = (i: number) => PAD.left + (last === 0 ? inner / 2 : (inner * i) / last);
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (HEIGHT - PAD.top - PAD.bottom);

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setAt(last === 0 ? 0 : Math.min(last, Math.max(0, Math.round(((px - PAD.left) / inner) * last))));
  };
  const onKey = (e: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    setAt((now) => Math.min(last, Math.max(0, (now ?? last) + step)));
  };
  const shownLabels = last === 0 ? [0] : width < 360 || last < 4 ? [0, last] : [0, Math.round(last / 2), last];

  return (
    <figure className="chart">
      {series.length > 1 && (
        <div className="legend">
          {series.map((s) => (
            <span key={s.name}>
              <i style={{ background: s.color }} /> {s.name}
            </span>
          ))}
        </div>
      )}
      <div ref={box} style={{ position: 'relative' }}>
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label={`${title}. Use the arrow keys to read the values.`}
          tabIndex={0}
          onPointerMove={onMove}
          onPointerLeave={() => setAt(null)}
          onFocus={() => setAt((now) => now ?? last)}
          onBlur={() => setAt(null)}
          onKeyDown={onKey}
        >
          {ticks.map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} stroke="var(--border)" />
              <text x={PAD.left - 8} y={y(t) + 4} textAnchor="end">
                {format(t)}
              </text>
            </g>
          ))}
          {shownLabels.map((i) => (
            <text key={i} x={x(i)} y={HEIGHT - 8} textAnchor={last === 0 ? 'middle' : i === 0 ? 'start' : i === last ? 'end' : 'middle'}>
              {points[i].short}
            </text>
          ))}
          {at !== null && <line x1={x(at)} x2={x(at)} y1={PAD.top} y2={HEIGHT - PAD.bottom} stroke="var(--border-strong)" />}
          {reference && (
            <line
              x1={PAD.left}
              x2={width - PAD.right}
              y1={y(reference.value)}
              y2={y(reference.value)}
              stroke="var(--text-secondary)"
              strokeWidth={1.5}
              strokeDasharray="6 4"
            />
          )}
          {series.map((s) => (
            <g key={s.name}>
              <polyline
                points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(' ')}
                fill="none"
                stroke={s.color}
                strokeWidth={2}
                strokeLinejoin="round"
                strokeLinecap="round"
              />
              {s.values.map((v, i) =>
                points.length <= 12 || i === last || i === at ? (
                  <circle key={i} cx={x(i)} cy={y(v)} r={i === at ? 5.5 : 4.5} fill={s.color} stroke="var(--surface)" strokeWidth={2} />
                ) : null,
              )}
            </g>
          ))}
        </svg>
        {at !== null && (
          <div className="chart-tip" role="status" style={x(at) > width / 2 ? { right: width - x(at) + 12 } : { left: x(at) + 12 }}>
            <div className="muted">{points[at].long}</div>
            {series.map((s) => (
              <div key={s.name}>
                <i style={{ background: s.color }} /> <strong>{format(s.values[at])}</strong> {s.name}
              </div>
            ))}
          </div>
        )}
      </div>
      {reference && (
        <div className="muted">
          Dashed line: {reference.label} {format(reference.value)}
        </div>
      )}
      <details>
        <summary>Show as a table</summary>
        <table>
          <thead>
            <tr>
              <th>When</th>
              {series.map((s) => (
                <th key={s.name}>{s.name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {points.map((p, i) => (
              <tr key={i}>
                <td>{p.long}</td>
                {series.map((s) => (
                  <td key={s.name}>{format(s.values[i])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
