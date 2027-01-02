/** The sounds of the campus alerts. The alarm repeats until the person presses "I understand", never only once.
 * It is the same rising alarm as on the Security page (frontend/safety/src/lib/alarm.ts). */

type Note = [start: number, seconds: number, fromHz: number, toHz: number];
const RATE = 44100;
const SOUNDS = {
  // climbs three times, then a short pause
  alarm: { wave: 'sawtooth' as OscillatorType, loud: 0.9, seconds: 3, notes: [0, 1, 2].map((k): Note => [k * 0.6, 0.52, 450, 1250]) },
  // two soft notes, once
  clear: { wave: 'sine' as OscillatorType, loud: 0.5, seconds: 1.2, notes: [[0, 0.5, 523, 523], [0.22, 0.8, 784, 784]] as Note[] },
};

const context = typeof AudioContext === 'undefined' ? null : new AudioContext();

if (context) {
  // a browser plays no sound before the first click or key on the page
  const wake = () => {
    if (context.state !== 'running') context.resume().catch(() => {});
  };
  for (const event of ['pointerdown', 'click', 'keydown']) window.addEventListener(event, wake, true);
}

/** Drawn once with its pause. The browser repeats it by itself, so it does not get slower in a background tab. */
function draw(name: keyof typeof SOUNDS): Promise<AudioBuffer> {
  const { wave, loud, seconds, notes } = SOUNDS[name];
  const paper = new OfflineAudioContext(1, seconds * RATE, RATE);
  for (const [start, length, from, to] of notes) {
    const end = start + length;
    const tone = paper.createOscillator();
    const volume = paper.createGain();
    tone.type = wave;
    tone.frequency.setValueAtTime(from, start);
    tone.frequency.linearRampToValueAtTime(to, end);
    volume.gain.setValueAtTime(0, start); // soft edges, so it does not click
    volume.gain.linearRampToValueAtTime(loud, start + 0.015);
    volume.gain.setValueAtTime(loud, end - (name === 'clear' ? length * 0.5 : 0.03));
    volume.gain.linearRampToValueAtTime(0, end);
    tone.connect(volume).connect(paper.destination);
    tone.start(start);
    tone.stop(end);
  }
  return paper.startRendering();
}

/** Plays until the returned function is called; "clear" ends by itself. Several open tabs: one of them rings. */
export function play(name: keyof typeof SOUNDS): () => void {
  if (!context) return () => {};
  const waiting = new AbortController();
  let over = false;
  let begun = false;
  let source: AudioBufferSourceNode | null = null;
  let free = () => {};

  const sound = async () => {
    const drawn = await draw(name);
    if (over) return;
    source = context.createBufferSource();
    source.buffer = drawn;
    source.loop = name === 'alarm';
    source.connect(context.destination);
    source.start();
    await new Promise<void>((done) => {
      free = done;
      source!.onended = () => done();
    });
  };
  const begin = () => {
    if (over || begun || context.state !== 'running') return;
    begun = true;
    const turn = navigator.locks ? navigator.locks.request(`nexora_campus_${name}`, { signal: waiting.signal }, sound) : sound();
    Promise.resolve(turn).catch(() => {}); // stopped while another tab was ringing
  };
  context.addEventListener('statechange', begin);
  begin();
  return () => {
    over = true;
    context.removeEventListener('statechange', begin);
    waiting.abort();
    source?.stop();
    free();
  };
}
