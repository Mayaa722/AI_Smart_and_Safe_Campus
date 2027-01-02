// Dalil in Arabic (Maya, 2 January 2027): checks on the source that need no browser.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = (p) => readFileSync(new URL(`../src/nexora/${p}`, import.meta.url), 'utf8');
const study = src('student/Study.tsx');
const label = new Function(`return ${study.match(/export const EXTRA_LABEL = (\/.*\/i);/)[1]}`)();

test('"Additional teaching:" is shown as "Not from your lecture", in Arabic too', () => {
  assert.match(src('ui.tsx'), /t\('Not from your lecture'\)/);
  assert.ok(src('ar-update.ts').includes(`'Not from your lecture': 'مش من محاضرتك'`));
  for (const p of ['Additional teaching: a transformer is…', '**Additional teaching:** more', 'شرح إضافي: كمان']) assert.ok(label.test(p), p);
});

test('only the labelled part is "Not from your lecture": a follow-up question is not', () => {
  for (const p of ['Would you like an example?', 'TCP keeps order [slide 2].', 'The additional teaching staff']) assert.ok(!label.test(p), p);
  assert.doesNotMatch(study, /const cited = cites\.test\(p\)/); // no longer "every paragraph without a slide"
});

test('"not in the lecture" is said in the language of the question', () => {
  assert.match(study, /isArabic\(question\?\.text\) \? \(AR_UPDATE\[key\] \?\? key\) : key/);
});

test('a label in the middle of a paragraph starts its own "Not from your lecture" part', () => {
  const inline = new Function(`return ${study.match(/const INLINE_LABEL = (\/.*\/gi);/)[1]}`)();
  const text = 'الـ dropout بيتقفل وقت الـ test [slide 2]. Additional teaching: بنعمل كده عشان الشبكة تبقى أقوى.';
  const parts = text.replace(inline, '$1\n\n').split(/\n{2,}/);
  assert.equal(parts.length, 2);
  assert.ok(label.test(parts[1]) && !label.test(parts[0]));
  assert.equal('The additional teaching staff helped.'.replace(inline, '$1\n\n'), 'The additional teaching staff helped.');
});
