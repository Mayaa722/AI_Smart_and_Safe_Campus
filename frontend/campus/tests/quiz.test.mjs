// Step 4, the quiz (Maya, 2 January 2027): checks on the source that need no browser.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = (p) => readFileSync(new URL(`../src/nexora/${p}`, import.meta.url), 'utf8');
const study = src('student/Study.tsx');
const take = study.slice(study.indexOf('export function QuizTake('), study.indexOf('/** One line of AI text with a formula in it'));
const result = study.slice(study.indexOf('// ---------- practice quiz: result ----------'));
const css = src('nexora.css');

test('before Finish nothing says whether a choice is right', () => {
  for (const word of ['correct', 'explanation', 'PencilCircle', "'Right'", 'Not quite', 'why_']) assert.ok(!take.includes(word), word);
});

test('each choice is saved, can change with Back, and the quiz resumes from the saved choices', () => {
  assert.match(take, /attempts\/\$\{attemptId\}\/check/);
  assert.match(take, /attempts\/\$\{a\.attempt_id\}\/checked/);
  assert.match(take, /setAt\(at - 1\)/);
  assert.ok(!/disabled=\{Boolean\(done\)/.test(take)); // an answered question is not locked
  assert.match(take, /tf\('question', \{ n: at \+ 1, of: questions\.length \}\)/);
});

test('Finish names the empty questions and does not send the quiz', () => {
  assert.match(take, /if \(missing\.length\) return;/);
  assert.match(take, /tf\('notAnswered'/);
  assert.match(src('texts.ts'), /notAnswered: \{ en: .*, ar: .* \}/);
});

test('the results page shows every option, the circle on the right one, and no red cross', () => {
  assert.match(result, /q\.options\.map/);
  assert.match(result, /\{right && <RingAround \/>\}/);
  assert.match(result, /t\('Your answer'\)/);
  assert.match(result, /t\(q\.correct \? 'Right' : 'Not quite'\)/);
  assert.ok(!/✗|×<|cross/i.test(result));
  assert.match(result, /<details className="nx-qz-others">/);
  assert.match(result, /o\.why_wrong/);
  assert.match(result, /q\.why_right/);
  assert.match(result, /onSlide=\{onSlide\}/); // the reason's slide link
});

test('Dalil once, the two columns and the two buttons', () => {
  assert.equal((result.match(/<Dalil /g) ?? []).length, 1);
  assert.match(result, /t\('Read this section again'\)/);
  assert.match(result, /t\('Concepts in this quiz'\)/);
  assert.match(result, /tf\('quizOn'/);
  assert.match(result, /t\('Ask the tutor'\)/);
  assert.match(result, /<Strokes n=\{right\} \/>/);
});

test('circles are drawn when seen, and are simply there with reduced motion', () => {
  assert.match(result, /IntersectionObserver/);
  assert.match(css, /\.nx-qz-wait \.nx-qz-circle \.ring \{ animation: none; stroke-dashoffset: 1; \}/);
  assert.match(css, /prefers-reduced-motion: reduce\) \{ \.nx-qz-wait \.nx-qz-circle \.ring \{ stroke-dashoffset: 0; \}/);
});

test('every new quiz text is in Arabic too', () => {
  const ar = src('ar-update.ts') + src('ar.json');
  for (const k of ['Why the other options are wrong', 'You can change your answer until you press Finish. The answers come after Finish.',
    'Concepts in this quiz', 'Your answer', 'Not quite', 'Right', 'Back']) assert.ok(ar.includes(`'${k}'`) || ar.includes(`"${k}"`), k);
  assert.match(src('ar-update.ts'), /\banswered: '/);
});

test('coming back opens the first empty question once, from the saved choices only (not after a new choice)', () => {
  assert.match(take, /if \(moved\.current \|\| !quiz\.data \|\| !restored\) return;/);
  assert.match(take, /\}, \[quiz\.data, restored\]\);/);
});
