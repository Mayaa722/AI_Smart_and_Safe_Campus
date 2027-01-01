/** Boxes of the models: what they look like, and drawing them on a picture. The same for videos, recordings and the live camera. */
export interface Box {
  label: 'FIRE' | 'SMOKE' | 'PERSON';
  confidence: number | null;
  x1: number; // 0 to 1, part of the picture
  y1: number;
  x2: number;
  y2: number;
  group?: boolean;
}

export interface Boxes {
  available: boolean;
  frames: { t: number; boxes: Box[] }[];
  windows: {
    start: number;
    end: number;
    score: number;
    people: number;
    alarm: 'VIOLENCE' | 'POSSIBLE_VIOLENCE' | null;
    off_by_fire: boolean;
  }[];
  fire_from: number | null;
  crowd_threshold: number;
  /** The scores from which each model reports something. Missing for videos checked before they were kept. */
  limits?: Partial<Record<'fire' | 'smoke' | 'violence' | 'possible_violence', number>> | null;
  /** There is a copy of this video that every browser can play */
  copy_ready?: boolean;
  /** The models are still working on it, so a copy can still come */
  checking?: boolean;
}

/** Shown when the browser cannot play a video, for example AVI, until its copy is there. */
export const PREPARING = 'Preparing the video. It starts by itself when it is ready.';

/** How many people, for the top of the picture. */
export const peopleText = (count: number) => `${count} ${count === 1 ? 'person' : 'people'}`;

export type Kind = 'FIRE' | 'SMOKE' | 'VIOLENCE' | 'CROWD';

// Boxes are drawn on the picture, so these colors are light in both themes.
const COLOR = { FIRE: '#ff8a6d', SMOKE: '#9cc9ff', VIOLENCE: '#e9a9f2' };
export const HOLD = 0.6; // seconds a box or an alarm stays, so it does not flicker between two checked pictures

export interface Span {
  start: number;
  end: number;
  possible?: boolean;
}

/** From when to when each danger was seen. */
export function alarmsIn(data: Boxes): Record<Kind, Span[]> {
  const spans: Record<Kind, Span[]> = { FIRE: [], SMOKE: [], VIOLENCE: [], CROWD: [] };
  const add = (kind: Kind, start: number, end: number, possible = false) => {
    const last = spans[kind][spans[kind].length - 1];
    if (last && start <= last.end + 0.4 && Boolean(last.possible) === possible) last.end = Math.max(last.end, end);
    else spans[kind].push({ start, end, possible });
  };
  for (const f of data.frames) {
    if (f.boxes.some((b) => b.label === 'FIRE')) add('FIRE', f.t, f.t + HOLD);
    if (f.boxes.some((b) => b.label === 'SMOKE')) add('SMOKE', f.t, f.t + HOLD);
    if (f.boxes.filter((b) => b.label === 'PERSON').length >= data.crowd_threshold) add('CROWD', f.t, f.t + HOLD);
  }
  for (const w of data.windows) {
    if (w.alarm) add('VIOLENCE', w.start, w.end, w.alarm === 'POSSIBLE_VIOLENCE');
  }
  return spans;
}

/** The newest checked picture at this time, or null when the models have not reached it yet. */
export function frameAt(frames: Boxes['frames'], t: number) {
  let low = 0;
  let high = frames.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (frames[middle].t <= t + 0.02) low = middle + 1;
    else high = middle;
  }
  const frame = frames[low - 1];
  return frame && t - frame.t < HOLD ? frame : null;
}

/**
 * Draws the boxes over a picture that fills its frame without being cut. The text keeps its size on a small picture.
 * People get a box only during violence: the group when there is one, otherwise everybody. Counting them needs no boxes.
 */
export function drawBoxes(
  canvas: HTMLCanvasElement | null,
  picture: { width: number; height: number },
  boxes: Box[],
  violent: boolean,
) {
  const ctx = canvas?.getContext('2d');
  if (!canvas || !ctx) return;
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
  }
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, width, height);
  if (!picture.width || !picture.height) return;
  // The picture inside its frame, without the black bars.
  const scale = Math.min(width / picture.width, height / picture.height);
  const w = picture.width * scale;
  const h = picture.height * scale;
  const left = (width - w) / 2;
  const top = (height - h) / 2;
  const anyGroup = boxes.some((b) => b.group);
  const people = violent ? boxes.filter((b) => b.label === 'PERSON' && (b.group || !anyGroup)) : [];
  ctx.font = '600 14px "IBM Plex Sans", sans-serif';
  ctx.textBaseline = 'middle';
  for (const b of [...people, ...boxes.filter((x) => x.label !== 'PERSON')]) {
    const color = COLOR[b.label === 'PERSON' ? 'VIOLENCE' : b.label];
    const x = left + b.x1 * w;
    const y = top + b.y1 * h;
    ctx.strokeStyle = color;
    ctx.lineWidth = 3;
    ctx.strokeRect(x, y, (b.x2 - b.x1) * w, (b.y2 - b.y1) * h);
    if (b.label === 'PERSON') continue;
    const text = `${b.label === 'FIRE' ? 'Fire' : 'Smoke'} ${Math.round((b.confidence ?? 0) * 100)}%`;
    const labelTop = Math.max(top, y - 24);
    ctx.fillStyle = color;
    ctx.fillRect(x - 1.5, labelTop, ctx.measureText(text).width + 12, 24);
    ctx.fillStyle = '#0f172a';
    ctx.fillText(text, x + 4.5, labelTop + 12.5);
  }
}
