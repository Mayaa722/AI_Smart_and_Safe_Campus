// Step 2 of the update package (2 January 2027): checks on the source that need no browser.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = (p) => readFileSync(new URL(`../src/nexora/${p}`, import.meta.url), 'utf8');
const AR = src('ar-update.ts') + src('texts.ts') + src('ar.json');

test('every new text has Arabic', () => {
  for (const key of [
    'I can’t find this in lecture {n}, so I won’t guess.',
    'I can’t find this in your file, so I won’t guess.',
    'Round {n} of {of}',
    'Talk to {name}',
    'Tell {name} about it',
    'The exam is close',
  ]) assert.ok(AR.includes(`'${key}'`) || AR.includes(`"${key}"`), key);
});

test('Joud and Dalil are never on the same page', () => {
  const corner = src('wellbeing/JoudCorner.tsx');
  assert.match(corner, /const dalilHere = useDalilOnPage\(\);/);
  assert.match(corner, /if \(dalilHere\) return null;/);
  assert.match(src('student/StudentApp.tsx'), /page === 'result' \? 'quiz'/);
});

test('"Not now" shows only after a mood is chosen', () => {
  assert.match(src('wellbeing/Talk.tsx'), /\{\(was \|\| mood > 0\) && \(\s*<button type="button" className="txt" onClick=\{onSkip\}>/);
});

test('the missed check-in pop-up says "Talk to Joud"', () => {
  assert.match(src('wellbeing/JoudCorner.tsx'), /missed_check_in: \{[^\n]*\['Talk to Joud', 'talk'\]/);
});

test('"The exam is close" is always offered', () => {
  const stuck = src('student/Stuck.tsx');
  assert.match(stuck, /\['exam', 'The exam is close'\]/);
  assert.match(stuck, /const reasons = REASONS;/);
});

test('dialogs open in the middle although the page reset takes away their margin', () => {
  assert.match(src('wellbeing/wb.css'), /\.nx-dlg:modal \{ margin: auto; inset: 0; \}/);
});

test('the timer names the round being studied and fills a mark only for finished rounds', () => {
  const timer = src('student/Timer.tsx');
  assert.match(timer, /className=\{i < done \? 'on' : ''\}/);
  assert.match(timer, /during=\{!other && \(phase === 'study' \|\| phase === 'paused'\)\}/);
});

test('the Tutor uses the two Dalil pictures from the designs', () => {
  const star = src('art/dalil-star.svg');
  const book = src('art/dalil-behind-book.svg');
  assert.match(star, /fill="#ffd668"/); // the star he holds in edu-dalil-room
  assert.match(star, /M92\.5 85Q99 92\.5 105\.5 85/); // the smile
  assert.doesNotMatch(book, /fill="#ffd668"/); // behind the book his paws are free: no star
  assert.match(src('student/Study.tsx'), /className="nx-dl-paw nx-dl-paw2"/);
});
