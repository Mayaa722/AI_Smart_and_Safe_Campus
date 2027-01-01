import { useEffect, useSyncExternalStore } from 'react';

/** The alarm of an open pop-up window. It repeats until somebody opens the danger or the request, never only once. */
export type Alarm = 'security' | 'clinic';
/** blocked: the browser plays no sound before the first click on the page */
export type SoundState = 'on' | 'off' | 'blocked';

type Note = [start: number, seconds: number, fromHz: number, toHz: number];
const ALARMS: Record<Alarm, { wave: OscillatorType; loud: number; every: number; notes: Note[] }> = {
  // Climbs three times
  security: { wave: 'sawtooth', loud: 0.9, every: 3, notes: [0, 1, 2].map((k): Note => [k * 0.6, 0.52, 450, 1250]) },
  // High, low, high, low
  clinic: { wave: 'triangle', loud: 0.9, every: 3, notes: [960, 720, 960, 720].map((hz, k): Note => [k * 0.42, 0.4, hz, hz]) },
};
const KEY = 'nexora_sound_off';
const RATE = 44100;

const context = typeof AudioContext === 'undefined' ? null : new AudioContext();
const listeners = new Set<() => void>();
const changed = () => listeners.forEach((l) => l());

const muted = () => localStorage.getItem(KEY) !== null;
const soundState = (): SoundState => (muted() ? 'off' : context && context.state !== 'running' ? 'blocked' : 'on');

if (context) {
  context.addEventListener('statechange', changed);
  const wake = () => {
    if (context.state !== 'running') context.resume().catch(() => {});
  };
  for (const event of ['pointerdown', 'click', 'keydown']) window.addEventListener(event, wake, true);
}
window.addEventListener('storage', (e) => e.key === KEY && changed()); // another tab turned it off or on

export function setSoundOff(off: boolean) {
  if (off) localStorage.setItem(KEY, '1');
  else localStorage.removeItem(KEY);
  changed();
}

/** One round of the alarm with its pause. The browser repeats it by itself, so it does not get slower in a background tab. */
function draw(alarm: Alarm): Promise<AudioBuffer> {
  const { wave, loud, every, notes } = ALARMS[alarm];
  const paper = new OfflineAudioContext(1, every * RATE, RATE);
  for (const [start, seconds, from, to] of notes) {
    const end = start + seconds;
    const tone = paper.createOscillator();
    const volume = paper.createGain();
    tone.type = wave;
    tone.frequency.setValueAtTime(from, start);
    tone.frequency.linearRampToValueAtTime(to, end);
    volume.gain.setValueAtTime(0, start); // soft edges, so it does not click
    volume.gain.linearRampToValueAtTime(loud, start + 0.015);
    volume.gain.setValueAtTime(loud, end - 0.03);
    volume.gain.linearRampToValueAtTime(0, end);
    tone.connect(volume).connect(paper.destination);
    tone.start(start);
    tone.stop(end);
  }
  return paper.startRendering();
}
const drawn = new Map<Alarm, Promise<AudioBuffer>>();

// Two tabs with the same page: one of them rings, and opening the danger in one stops the other as well.
const tabs = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('nexora_alarm');

/** Somebody opened it here: the other tabs stop ringing for it. */
export function silence(id: string) {
  tabs?.postMessage(id);
}

/** Rings until the returned function is called. */
function ring(alarm: Alarm, id: string): () => void {
  if (!context) return () => {};
  const waiting = new AbortController();
  let begun = false;
  let over = false;
  let source: AudioBufferSourceNode | null = null;
  let free = () => {};

  const play = async () => {
    if (!drawn.has(alarm)) drawn.set(alarm, draw(alarm));
    const sound = await drawn.get(alarm)!;
    if (over) return;
    source = context.createBufferSource();
    source.buffer = sound;
    source.loop = true;
    source.connect(context.destination);
    source.start();
    await new Promise<void>((done) => {
      free = done;
    });
  };
  const quiet = () => {
    source?.stop();
    source = null;
    free();
  };
  const follow = () => {
    if (over) return;
    if (soundState() === 'on' && !begun) {
      begun = true;
      const turn = navigator.locks
        ? navigator.locks.request(`nexora_alarm_${alarm}`, { signal: waiting.signal }, play)
        : play();
      Promise.resolve(turn).catch(() => {}); // stopped while another tab was ringing
    }
    if (source && soundState() === 'off') {
      quiet();
      begun = false;
    }
  };
  const stop = () => {
    over = true;
    listeners.delete(follow);
    tabs?.removeEventListener('message', heard);
    waiting.abort();
    const ringing = source;
    source = null;
    ringing?.stop();
    window.setTimeout(free, 300); // the other tabs hear about it before it is their turn
  };
  const heard = (e: MessageEvent) => e.data === id && stop();

  listeners.add(follow);
  tabs?.addEventListener('message', heard);
  follow();
  return stop;
}

export function useAlarm(alarm: Alarm, id: string) {
  useEffect(() => ring(alarm, id), [alarm, id]);
}

export function useSoundState(): SoundState {
  return useSyncExternalStore((listener) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }, soundState);
}
