import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchFile } from '../api';
import { drawBoxes, frameAt, type Box, type Boxes } from '../lib/boxes';
import { NAME } from '../lib/rules';
import { duration as clock } from '../lib/time';
import type { ClipItem } from '../types';
import { Icon } from './Icon';

interface Clip {
  times: number[];
  pictures: Blob[];
  checked: Boxes['frames'];
}

const MAGIC = 8; // bytes of "NXCLIP1\n" before the length of the header

/** The file of backend/app/safety/clips.py: a header with the times, sizes and boxes, then the JPEG pictures. */
function read(file: ArrayBuffer): Clip {
  const start = MAGIC + 4;
  const length = new DataView(file).getUint32(MAGIC);
  const header: { times: number[]; sizes: number[]; boxes: (Box[] | null)[] } = JSON.parse(
    new TextDecoder().decode(new Uint8Array(file, start, length)),
  );
  let at = start + length;
  const pictures = header.sizes.map((size) => {
    at += size;
    return new Blob([new Uint8Array(file, at - size, size)], { type: 'image/jpeg' });
  });
  const checked = header.times.flatMap((t, n) => (header.boxes[n] ? [{ t, boxes: header.boxes[n]! }] : []));
  return { times: header.times, pictures, checked };
}

interface Props {
  clip: ClipItem;
  /** The violence was borderline */
  possible?: boolean;
  /** In the pop-up: only the seconds around the danger, without buttons */
  small?: boolean;
}

/** Plays the recorded moment of a live danger, with the boxes of the models, again and again. */
export function ClipPlayer({ clip, possible = false, small = false }: Props) {
  const [data, setData] = useState<Clip | null>(null);
  const [problem, setProblem] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [time, setTime] = useState(0);
  const position = useRef(0);
  const picture = useRef<HTMLCanvasElement | null>(null);
  const overlay = useRef<HTMLCanvasElement | null>(null);
  const { clip_id: id, moment_seconds: moment, complete } = clip;

  // The first part is ready with the danger. It is loaded again once the seconds after it are added.
  useEffect(() => {
    let cancelled = false;
    setProblem('');
    fetchFile(`/safety/clips/${id}`)
      .then((file) => file.arrayBuffer())
      .then((file) => !cancelled && setData(read(file)))
      .catch((err) => !cancelled && setProblem(`The recording could not be loaded. ${err.message}`));
    return () => {
      cancelled = true;
    };
  }, [id, complete, attempt]);

  const length = data?.times[data.times.length - 1] ?? 0;
  const from = small ? Math.max(0, moment - 1) : 0;
  const to = small ? Math.min(length, moment + 5) : length;

  const show = useCallback((seconds: number) => {
    position.current = seconds;
    setTime(seconds);
  }, []);

  useEffect(() => {
    if (small) show(from);
  }, [small, from, show]);

  useEffect(() => {
    if (!data) return;
    let handle = 0;
    let before = performance.now();
    let shown = -1;
    let loading = false;
    let stopped = false;
    const draw = (now: number) => {
      handle = requestAnimationFrame(draw);
      const passed = Math.min(0.25, (now - before) / 1000); // a tab in the background does not jump ahead
      before = now;
      if (playing) {
        const next = position.current + passed;
        position.current = next > to + 0.5 ? from : next; // the last picture stays for half a second
        if (Math.floor(next * 10) !== Math.floor((next - passed) * 10) || next > to) setTime(Math.min(position.current, to));
      }
      let index = data.times.findIndex((t) => t > position.current + 0.001) - 1;
      if (index < 0) index = data.times[0] > position.current ? 0 : data.times.length - 1;
      const canvas = picture.current;
      if (!canvas) return;
      if (index !== shown && !loading) {
        loading = true;
        createImageBitmap(data.pictures[index])
          .then((image) => {
            if (!stopped) {
              canvas.width = image.width;
              canvas.height = image.height;
              canvas.getContext('2d')?.drawImage(image, 0, 0);
            }
            image.close();
          })
          .catch(() => {}) // one broken picture is skipped
          .finally(() => {
            shown = index;
            loading = false;
          });
      }
      drawBoxes(overlay.current, canvas, frameAt(data.checked, position.current)?.boxes ?? [], possible ? 'Possible violence' : 'Violence');
    };
    handle = requestAnimationFrame(draw);
    return () => {
      stopped = true;
      cancelAnimationFrame(handle);
    };
  }, [data, playing, from, to, possible]);

  const name = NAME[clip.event_type].toLowerCase();
  return (
    <div className="clip">
      <div className="screen">
        <canvas ref={picture} className="fill" role="img" aria-label={`The recorded moment of the ${name}`} />
        <canvas ref={overlay} />
        {data && <span className="recorded-badge">Recorded</span>}
        {(problem || !data) && (
          <div className="screen-message">
            <p>{problem || 'Loading the recording'}</p>
            {problem && !small && (
              <button type="button" className="button on-dark" onClick={() => setAttempt((n) => n + 1)}>
                Try again
              </button>
            )}
          </div>
        )}
      </div>
      {!small && data && (
        <div className="player">
          <button type="button" className="play" onClick={() => setPlaying(!playing)} aria-label={playing ? 'Pause' : 'Play'}>
            <Icon name={playing ? 'pause' : 'play'} size={24} />
          </button>
          <div className="clip-line">
            <input
              type="range"
              min={0}
              max={length || 1}
              step={0.1}
              value={Math.min(time, length)}
              aria-label="Position in the recording"
              aria-valuetext={clock(time * 1000)}
              onChange={(e) => show(Number(e.target.value))}
            />
            <button
              type="button"
              className={`clip-moment ${clip.event_type.toLowerCase()}`}
              style={{ left: `${length ? Math.min(100, (100 * moment) / length) : 0}%` }}
              onClick={() => show(Math.min(moment, length))}
            >
              {NAME[clip.event_type]} detected
            </button>
          </div>
          <time>
            {clock(time * 1000)} / {clock(length * 1000)}
          </time>
        </div>
      )}
    </div>
  );
}
