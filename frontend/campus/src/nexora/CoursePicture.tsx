/** Every course has a picture from the first day (spec: course picture). No AI makes these pictures.
 * Automatic from the course name when nobody chose one; the professor can choose another drawing or upload a JPG
 * or PNG, which fills the frame and is cut at the edges. Drawings use the theme's colours; uploads stay as they are. */
import { useEffect, useState } from 'react';
import { getToken } from '../api';
import type { CourseView } from './data';

export const DRAWINGS = ['CURVE', 'GRID', 'BOXES', 'CYLINDER', 'BELL', 'NETWORK', 'CODE', 'WAVE', 'TEXT', 'LETTERS'] as const;
export type Drawing = (typeof DRAWINGS)[number];

export const DRAWING_NAMES: Record<Drawing, string> = {
  CURVE: 'Curve',
  GRID: 'Grid',
  BOXES: 'Boxes',
  CYLINDER: 'Database',
  BELL: 'Bell curve',
  NETWORK: 'Network',
  CODE: 'Code',
  WAVE: 'Wave',
  TEXT: 'Text',
  LETTERS: 'Letters',
};

const RULES: [RegExp, Drawing][] = [
  [/machine learning|\bai\b|artificial intelligence|deep learning|neural|تعلم الآلة|الذكاء الاصطناعي/i, 'CURVE'],
  [/vision|image|graphics|رؤية|صور/i, 'GRID'],
  [/software|برمجيات/i, 'BOXES'],
  [/database|data base|sql|قواعد البيانات/i, 'CYLINDER'],
  [/statistic|probabilit|إحصاء|احتمال/i, 'BELL'],
  [/network|شبكات/i, 'NETWORK'],
  [/programming|coding|\bcode\b|برمجة/i, 'CODE'],
  [/signal|physics|إشارات|فيزياء/i, 'WAVE'],
  [/language|writing|english|arabic|لغة|كتابة/i, 'TEXT'],
];

export function drawingFor(title: string): Drawing {
  return RULES.find(([rule]) => rule.test(title))?.[1] ?? 'LETTERS';
}

/** "Data Mining" -> "DM"; one word -> its first two letters. */
export function initials(title: string): string {
  const words = title.trim().split(/\s+/).filter((w) => !/^(of|and|the|to|in|for|و|في)$/i.test(w));
  if (!words.length) return '?';
  if (words.length === 1) return Array.from(words[0]).slice(0, 2).join('').toUpperCase();
  return words.slice(0, 2).map((w) => Array.from(w)[0]).join('').toUpperCase();
}

const ink = { stroke: 'var(--ink)', strokeWidth: 2.5 };
const GRID_ON = new Set(['0,0', '1,0', '1,1', '2,1', '2,2', '3,2', '3,3', '4,3']);

export function DrawingSvg({ drawing, title, height }: { drawing: Drawing; title: string; height?: number }) {
  const style = height ? { height, maxWidth: '90%' } : undefined;
  let body;
  switch (drawing) {
    case 'CURVE':
      body = (
        <>
          <path d="M20 120C40 50 90 26 220 20" fill="none" stroke="var(--teal)" strokeWidth="5" />
          <path d="M20 120L220 20" stroke="var(--teal)" strokeWidth="2" strokeDasharray="5 7" />
          <path d="M20 12V120H228" fill="none" {...ink} />
        </>
      );
      break;
    case 'GRID':
      body = (
        <>
          {[0, 1, 2, 3, 4].flatMap((x) =>
            [0, 1, 2, 3].map((y) => (
              <rect key={`${x},${y}`} x={52 + 26 * x} y={14 + 26 * y} width="23" height="23" fill={GRID_ON.has(`${x},${y}`) ? 'var(--teal)' : 'var(--blank)'} />
            )),
          )}
        </>
      );
      break;
    case 'BOXES':
      body = (
        <>
          <path d="M66 66H98M150 66H182M124 40V24" {...ink} />
          <rect x="18" y="46" width="48" height="40" fill="var(--blank)" {...ink} />
          <rect x="98" y="40" width="52" height="52" fill="var(--ink)" />
          <rect x="182" y="46" width="48" height="40" fill="var(--blank)" {...ink} />
        </>
      );
      break;
    case 'CYLINDER':
      body = (
        <>
          <path d="M74 82V106C74 120 174 120 174 106V82" fill="var(--teal)" {...ink} />
          <path d="M74 56V80C74 94 174 94 174 80V56" fill="var(--blank)" {...ink} />
          <path d="M74 30V54C74 68 174 68 174 54V30" fill="var(--blank)" {...ink} />
          <ellipse cx="124" cy="30" rx="50" ry="13" fill="var(--blank)" {...ink} />
        </>
      );
      break;
    case 'BELL':
      body = (
        <>
          <path d="M24 112C84 112 88 24 124 24S164 112 224 112" fill="none" stroke="var(--teal)" strokeWidth="5" />
          <path d="M20 118H228" {...ink} />
          <path d="M124 34V118" {...ink} strokeDasharray="5 7" />
        </>
      );
      break;
    case 'NETWORK':
      body = (
        <>
          <path d="M124 66L56 30M124 66L192 30M124 66L56 106M124 66L192 106" {...ink} />
          <circle cx="124" cy="66" r="18" fill="var(--teal)" />
          {[
            [56, 30],
            [192, 30],
            [56, 106],
            [192, 106],
          ].map(([cx, cy]) => (
            <circle key={`${cx}${cy}`} cx={cx} cy={cy} r="13" fill="var(--blank)" {...ink} />
          ))}
        </>
      );
      break;
    case 'CODE':
      body = (
        <>
          <path d="M84 34L44 67L84 100M164 34L204 67L164 100" fill="none" stroke="var(--ink)" strokeWidth="5" />
          <path d="M138 24L110 110" stroke="var(--teal)" strokeWidth="7" />
        </>
      );
      break;
    case 'WAVE':
      body = (
        <>
          <path d="M20 67H228" {...ink} />
          <path d="M20 67C46 6 72 6 98 67S150 128 176 67S215 20 228 50" fill="none" stroke="var(--teal)" strokeWidth="5" />
        </>
      );
      break;
    case 'TEXT':
      body = (
        <>
          <rect x="72" y="12" width="104" height="110" fill="var(--blank)" {...ink} />
          <path d="M90 36H158M90 72H158M90 90H134" {...ink} />
          <path d="M90 54H158" stroke="var(--teal)" strokeWidth="7" />
        </>
      );
      break;
    default:
      body = (
        <text x="124" y="94" textAnchor="middle" fontFamily="Cairo, sans-serif" fontWeight="700" fontSize="78" fill="var(--teal)">
          {initials(title)}
        </text>
      );
  }
  return (
    <svg viewBox="0 0 248 134" aria-hidden="true" style={style}>
      {body}
    </svg>
  );
}

/** An uploaded picture needs the session token, so it is fetched and shown from memory. */
function useUploaded(course: CourseView) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    if (course.picture !== 'UPLOAD') return;
    let made = '';
    let stopped = false;
    fetch(`/api/education/courses/${course.course_id}/picture?v=${course.picture_version ?? ''}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    })
      .then((res) => (res.ok ? res.blob() : Promise.reject()))
      .then((blob) => {
        if (stopped) return;
        made = URL.createObjectURL(blob);
        setUrl(made);
      })
      .catch(() => setUrl(''));
    return () => {
      stopped = true;
      if (made) URL.revokeObjectURL(made);
    };
  }, [course.course_id, course.picture, course.picture_version]);
  return url;
}

export function CoursePicture({ course, height = 116 }: { course: CourseView; height?: number }) {
  const uploaded = useUploaded(course);
  const drawing = (course.picture && course.picture !== 'UPLOAD' ? course.picture : drawingFor(course.title)) as Drawing;
  return (
    <div className="nx-cover" style={{ height }}>
      {course.picture === 'UPLOAD' && uploaded ? <img src={uploaded} alt="" /> : <DrawingSvg drawing={drawing} title={course.title} height={height * 0.74} />}
    </div>
  );
}
