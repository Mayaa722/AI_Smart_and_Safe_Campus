/** Joud's activities (update spec part C): what do you need right now, "I'm here with you", the quiet story, the lamp
 * game, writing that stays private, the slow word game and "would you rather". Every activity comes from the server's
 * approved list (calming_activity). After each one: "Did this help?". Nothing here has a score, a clock or losing. */
import { useEffect, useState } from 'react';
import { apiFetch } from '../../api';
import { Joud } from '../Joud';
import { usePrefs } from '../prefs';
import { go, href, withQuery } from '../router';
import { HelpLine, useNamed } from './Talk';
import { type Consent, WB } from './wbData';

export interface Activity {
  activity_id: string;
  key?: string;
  kind: 'breathe' | 'steps' | 'game' | 'story' | 'write' | 'words' | 'rather' | 'talk' | 'plan' | 'dalil';
  title: string;
  steps: string[];
  duration_minutes: number;
  feelings: string[];
  approved_by: string | null;
  helped_last: boolean;
}

/** The five buttons of wb-do, and the feeling each one means. Panic goes to "I'm here with you". */
const FEELINGS: [string, string][] = [
  ['panic', 'I feel panicky'],
  ['anxious', 'I’m anxious'],
  ['sleep', 'I can’t sleep'],
  ['low', 'I feel low'],
  ['bored', 'I’m bored'],
  ['study', 'I’m stressed by study'],
];
/** Part C: the two or three activities Joud offers for each feeling, in this order (the same list as the server's
 * activities.OFFERS, which chooses the chat's cards). */
const OFFERS: Record<string, string[]> = {
  anxious: ['worry', 'plan', 'walk'],
  sleep: ['story', 'list', 'words'],
  low: ['memory', 'story', 'tiny'],
  bored: ['lamps', 'rather', 'hello'],
  study: ['plan', 'dalil', 'lamps'],
};
export const SUBTITLE: Record<string, string> = {
  walk: 'Five minutes, outside or along a corridor',
  story: 'The lamp keeper, {n} minutes',
  list: 'Put it here, so your head can rest',
  words: 'Easy words, no winning',
  lamps: 'No score and no clock',
  worry: 'It waits here, and you can open it later',
  rather: 'Two easy choices, no wrong answer',
  hello: 'A few words to someone you like',
  memory: 'Tell Joud about one good moment',
  tiny: 'One small thing, two minutes',
  plan: 'Make the next step smaller',
  dalil: 'Ask the Tutor about the hard part',
};

export function useActivities() {
  const [list, setList] = useState<Activity[] | null>(null);
  useEffect(() => {
    apiFetch<Activity[]>(`${WB}/activities?every=true`).then(setList, () => setList([]));
  }, []);
  return list;
}

/** Where an activity opens. */
export function activityHref(a: Activity): string {
  if (a.kind === 'breathe') return href('wellbeing', 'breathe');
  if ((a.kind === 'talk' || a.kind === 'plan') && a.key) return withQuery(href('wellbeing', 'talk'), { start: a.key });
  if (a.kind === 'dalil') return href('tutor');
  if (a.kind === 'steps') return href('wellbeing', 'steps', a.activity_id);
  return href('wellbeing', a.key ?? 'do', a.kind === 'write' ? a.key : undefined);
}

// ---------- what do you need right now? ----------

export function WhatDoYouNeed({ consent }: { consent: Consent | null }) {
  const { t } = usePrefs();
  const named = useNamed();
  const list = useActivities();
  const [feeling, setFeeling] = useState('');
  const offers = (OFFERS[feeling] ?? []).map((k) => (list ?? []).find((a) => a.key === k)).filter((a): a is Activity => !!a).slice(0, 3);
  return (
    <>
      <h1 className="pt">{t('What do you need right now?')}</h1>
      <div className="row5 fe" role="group" aria-label={t('What do you need right now?')}>
        {FEELINGS.map(([f, label]) => (
          <button key={f} type="button" aria-pressed={feeling === f} onClick={() => (f === 'panic' ? go('wellbeing', 'calm') : setFeeling(f))}>
            {t(label)}
          </button>
        ))}
      </div>
      {offers.length > 0 && (
        <div className="ac">
          {offers.map((a) => (
            <a key={a.activity_id} href={activityHref(a)}>
              <b>{t(a.title)}</b>
              <span>{a.key && SUBTITLE[a.key] ? t(SUBTITLE[a.key]).replace('{n}', String(a.duration_minutes)) : ''}</span>
              {a.helped_last && <em>{t('Helped you last time')}</em>}
            </a>
          ))}
        </div>
      )}
      <p className="q" style={{ marginTop: 16 }}>
        {t('Or skip this and')} <a href={href('wellbeing', 'talk')}>{named('just talk to {name}')}</a>.
      </p>
      <HelpLine consent={consent} />
    </>
  );
}

// ---------- "I'm here with you": panic ----------

export function Calm({ consent }: { consent: Consent | null }) {
  const { t } = usePrefs();
  const list = useActivities();
  const senses = list?.find((a) => a.kind === 'steps' && a.feelings.includes('panic'));
  return (
    <div style={{ textAlign: 'center', maxWidth: 620, margin: '0 auto', width: '100%' }}>
      <div className="art" style={{ marginTop: 12 }}>
        <Joud mood="okay" size={158} />
      </div>
      <h1 style={{ fontSize: 34, marginTop: 14 }}>{t('I’m here with you.')}</h1>
      <p style={{ fontSize: 18 }}>{t('This feeling will pass. Stay where you are if you can.')}</p>
      <div className="cl">
        <a className="sec" href={href('wellbeing', 'breathe')}>{t('Breathe with my light')}</a>
        <a className="sec" href={href('wellbeing', 'lamps')}>{t('Light the lamps with me')}</a>
        <a className="sec" href={senses ? href('wellbeing', 'steps', senses.activity_id) : href('wellbeing', 'talk')}>{t('Name five things I can see')}</a>
        <a className="sec" href={href('wellbeing', 'talk')}>{t('Just talk to me')}</a>
      </div>
      <p className="mh">
        {t('Chest pain, or it doesn’t ease in 20 minutes? Get medical help now.')}
        <br />
        <strong>123456 (DEMO NUMBER, NOT REAL)</strong>
      </p>
      <HelpLine consent={consent} />
    </div>
  );
}

// ---------- did this help? ----------

export function DidThisHelp({ activity }: { activity?: Activity }) {
  const { t } = usePrefs();
  const [sent, setSent] = useState('');
  if (!activity) return null;
  const answer = (value: string) => {
    setSent(value);
    void apiFetch(`${WB}/activities/${activity.activity_id}/feedback`, { method: 'POST', body: JSON.stringify({ answer: value }) }).catch(() => {});
  };
  if (sent) return <p className="dd" role="status">{t('Thank you. That helps next time.')}</p>;
  return (
    <div className="dd">
      <span>{t('Did this help?')}</span>
      <button type="button" className="sec" onClick={() => answer('YES')}>{t('Yes')}</button>
      <button type="button" className="sec" onClick={() => answer('A_LITTLE')}>{t('A little')}</button>
      <button type="button" className="sec" onClick={() => answer('NOT_TODAY')}>{t('Not today')}</button>
    </div>
  );
}

const byKey = (list: Activity[] | null, key: string) => list?.find((a) => a.key === key);

// ---------- the quiet story ----------

const STORY = [
  'Every evening, when the old street went quiet, the lamp keeper came out with a small flame and a wooden ladder.',
  'There were forty lamps. Nobody asked for all forty at once. So the keeper never counted them. There was only this lamp, and then the next one.',
  'One night the wind blew half of them out. The keeper looked back, sat down on the step, and drank some warm tea. The dark street waited. It was not angry.',
  'Then the keeper stood up and lit one lamp. Under it, a cat was already asleep.',
  '“That one is enough for now,” said the keeper, and the street agreed.',
];

export function Story() {
  const { t } = usePrefs();
  const list = useActivities();
  return (
    <div style={{ maxWidth: 620, margin: '0 auto', width: '100%' }}>
      <p className="q">{t('A quiet story, {n} minutes').replace('{n}', '2')}</p>
      <h1 className="pt" style={{ marginBottom: 12 }}>{t('The lamp keeper')}</h1>
      <div className="ty">
        {STORY.map((p) => (
          <p key={p}>{t(p)}</p>
        ))}
      </div>
      <DidThisHelp activity={byKey(list, 'story')} />
    </div>
  );
}

// ---------- light the lamps ----------

export function Lamps() {
  const { t } = usePrefs();
  const list = useActivities();
  const [on, setOn] = useState<boolean[]>(() => Array(12).fill(false));
  return (
    <div style={{ maxWidth: 620, margin: '0 auto', width: '100%', textAlign: 'center' }}>
      <h1 className="pt">{t('Light the lamps')}</h1>
      <p className="q">{t('Tap them in any order. There is no score and no clock.')}</p>
      <div className="gm">
        {on.map((lit, i) => (
          <label key={i}>
            <input type="checkbox" checked={lit} aria-label={t('Lamp {n}').replace('{n}', String(i + 1))} onChange={() => setOn(on.map((v, j) => (j === i ? !v : v)))} />
            <i />
          </label>
        ))}
        <p className="al" role="status" style={{ visibility: on.every(Boolean) ? 'visible' : 'hidden' }}>{t('All lit. Look at that.')}</p>
      </div>
      <DidThisHelp activity={byKey(list, 'lamps')} />
    </div>
  );
}

// ---------- steps (five senses, a short walk) ----------

export function Steps({ id }: { id: string }) {
  const { t } = usePrefs();
  const list = useActivities();
  const a = list?.find((x) => x.activity_id === id);
  if (!list) return null;
  if (!a) return <p className="q">{t('This activity is not available.')}</p>;
  return (
    <div style={{ maxWidth: 620, margin: '0 auto', width: '100%' }}>
      <h1 className="pt">{t(a.title)}</h1>
      <ol className="ty" style={{ paddingInlineStart: 24 }}>
        {a.steps.map((s) => (
          <li key={s}>{t(s)}</li>
        ))}
      </ol>
      <DidThisHelp activity={a} />
    </div>
  );
}

// ---------- writing that stays private: the worry box, tomorrow's list, a hello ----------

export function Write({ which, consent }: { which: string; consent: Consent | null }) {
  const { t } = usePrefs();
  const list = useActivities();
  const a = byKey(list, which);
  const [text, setText] = useState('');
  const [keep, setKeep] = useState(false);
  const [done, setDone] = useState('');
  const finish = async () => {
    if (keep && text.trim()) {
      try {
        await apiFetch(`${WB}/journal`, { method: 'POST', body: JSON.stringify({ text, kind: which }) });
        setDone(t('Kept. Only you can open it, in Privacy and settings.'));
      } catch (e) {
        setDone((e as Error).message);
      }
    } else setDone(t('Done. Nothing was saved.'));
    setText('');
  };
  if (!list) return null;
  if (!a) return <p className="q">{t('This activity is not available.')}</p>;
  return (
    <div style={{ maxWidth: 620, margin: '0 auto', width: '100%' }}>
      <h1 className="pt">{t(a.title)}</h1>
      {a.steps.map((s) => (
        <p key={s} className="q">{t(s)}</p>
      ))}
      <textarea className="wt" rows={6} dir="auto" maxLength={4000} aria-label={t(a.title)} value={text} onChange={(e) => setText(e.target.value)} />
      <label className="kp">
        <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
        {t('Keep it, locked, so I can read it later')}
      </label>
      <div className="row" style={{ marginTop: 12 }}>
        <button type="button" className="nx-btn main" onClick={() => void finish()} disabled={!text.trim() && !keep}>
          {which === 'worry' ? t('Close the box') : t('Done')}
        </button>
      </div>
      {done && <p role="status" style={{ marginTop: 12 }}>{done}</p>}
      <DidThisHelp activity={a} />
      <HelpLine consent={consent} />
    </div>
  );
}

// ---------- the slow word game: a word that starts with the last letter, no winning ----------

const START_WORDS = ['tea', 'lamp', 'cloud', 'river', 'bread', 'moon', 'garden', 'window'];

export function Words() {
  const { t } = usePrefs();
  const list = useActivities();
  const [chain, setChain] = useState<string[]>(() => [START_WORDS[new Date().getDate() % START_WORDS.length]]);
  const [word, setWord] = useState('');
  const last = chain[chain.length - 1];
  const letter = last.slice(-1);
  const add = () => {
    const w = word.trim().toLowerCase();
    if (!w) return;
    setChain([...chain, w].slice(-8));
    setWord('');
  };
  return (
    <div style={{ maxWidth: 620, margin: '0 auto', width: '100%' }}>
      <h1 className="pt">{t('Slow word game')}</h1>
      <p className="q">{t('Write any word that starts with the last letter. Take your time. Nobody wins.')}</p>
      <p className="wc" dir="ltr">{chain.join(' · ')}</p>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          add();
        }}
      >
        <input className="wi" dir="auto" value={word} onChange={(e) => setWord(e.target.value)} aria-label={t('A word that starts with “{letter}”').replace('{letter}', letter)}
          placeholder={t('A word that starts with “{letter}”').replace('{letter}', letter)} maxLength={40} />
        <button type="submit" className="nx-btn main">{t('Add')}</button>
      </form>
      <DidThisHelp activity={byKey(list, 'words')} />
    </div>
  );
}

// ---------- would you rather ----------

const RATHER: [string, string][] = [
  ['A quiet beach', 'A quiet mountain'],
  ['Tea', 'Hot chocolate'],
  ['Read a book', 'Watch a film'],
  ['Morning walk', 'Evening walk'],
  ['A cat', 'A dog'],
  ['Rain outside', 'Sun outside'],
  ['Cook something', 'Order something'],
  ['Draw', 'Sing'],
];

export function Rather() {
  const { t } = usePrefs();
  const list = useActivities();
  const [n, setN] = useState(0);
  const [a, b] = RATHER[n % RATHER.length];
  return (
    <div style={{ maxWidth: 620, margin: '0 auto', width: '100%', textAlign: 'center' }}>
      <h1 className="pt">{t('Would you rather')}</h1>
      <p className="q">{t('Two easy choices. There is no wrong answer.')}</p>
      <div className="cl">
        <button type="button" className="sec" onClick={() => setN(n + 1)}>{t(a)}</button>
        <button type="button" className="sec" onClick={() => setN(n + 1)}>{t(b)}</button>
      </div>
      <DidThisHelp activity={byKey(list, 'rather')} />
    </div>
  );
}
