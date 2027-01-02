// AI settings (Maya, 2 January 2027): free Gemini or paid OpenAI Luna, only for professors, never a key.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
const page = read('../src/nexora/professor/AiSettings.tsx');
const professor = read('../src/nexora/professor/ProfessorApp.tsx');
const student = read('../src/nexora/student/StudentApp.tsx');
const ar = read('../src/nexora/ar-update.ts');

test('only the professor has the page and its link; the student app never opens it', () => {
  assert.match(professor, /case 'ai-settings':\s*body = <AiSettings \/>/);
  assert.match(professor, /<a href=\{href\('ai-settings'\)\}>\{t\('AI settings'\)\}<\/a>/);
  assert.doesNotMatch(student, /ai-settings|AiSettings/);
});

test('two buttons, the one in use marked, and Paid asks first', () => {
  assert.match(page, /gemini: 'Free: Gemini', luna: 'Paid: OpenAI Luna'/);
  assert.match(page, /aria-pressed=\{view\.writer === w\}/);
  assert.match(page, /t\('In use'\)/);
  assert.match(page, /needsAsking\(view\.writer, to\) && !window\.confirm\(t\('This uses paid calls\. Continue\?'\)\)/);
  const body = page.match(/export function needsAsking\(from: Writer, to: Writer\) \{([\s\S]*?)\n\}/)[1];
  const needsAsking = new Function('from', 'to', body);
  assert.equal(needsAsking('gemini', 'luna'), true);
  assert.equal(needsAsking('luna', 'gemini'), false);
  assert.equal(needsAsking('luna', 'luna'), false);
});

test('key states only, and a paid failure offers "Use free" without changing anything alone', () => {
  assert.match(page, /ready: 'Ready', not_set: 'Not set', refused: 'Refused'/);
  assert.doesNotMatch(page, /api_key|API_KEY|sk-/);
  assert.match(page, /view\.paid_failure && \(/);
  assert.match(page, /onClick=\{\(\) => choose\('gemini'\)\}>\{t\('Use free'\)\}/);
});

test('every text of the page has Arabic', () => {
  for (const text of ['AI settings', 'Free: Gemini', 'Paid: OpenAI Luna', 'In use', 'This uses paid calls. Continue?', 'Keys',
    'Ready', 'Not set', 'Refused', 'Paid calls today', 'The paid AI failed.', 'It stays on paid until you choose.', 'Use free',
    'Who writes the summaries, explanations, tutor answers and quizzes.', 'Writer',
    'The change is at once. Work that already started finishes with its old writer.']) {
    assert.ok(ar.includes(`'${text}':`) || ar.includes(`  ${text}:`), text);
  }
});

// ---------- the Free / Paid switch on the pages that use AI ----------
const sw = read('../src/nexora/WriterSwitch.tsx');
const study = read('../src/nexora/student/Study.tsx');
const lectures = read('../src/nexora/professor/Lectures.tsx');

test('Paid asks once in each visit, and only when it is pressed', () => {
  const body = sw.match(/export function asksFirst\(from: Writer, to: Writer, alreadyAsked: boolean\) \{([\s\S]*?)\n\}/)[1];
  const asksFirst = new Function('from', 'to', 'alreadyAsked', body);
  assert.equal(asksFirst('gemini', 'luna', false), true);
  assert.equal(asksFirst('gemini', 'luna', true), false); // already accepted in this visit
  assert.equal(asksFirst('luna', 'luna', false), false);
  assert.equal(asksFirst('luna', 'gemini', false), false);
  assert.match(sw, /const asked = useRef\(false\)/); // per page visit, not saved
});

test('the switch is shown only to those who may choose, and starts with AI settings', () => {
  assert.match(sw, /if \(!w\.can\) return null;/);
  assert.match(sw, /const writer: Writer = \(can && picked\) \|\| choice\.data\?\.writer \|\| 'gemini';/);
  assert.match(sw, /return can \? \{ writer \} : \{\};/); // a student who may not choose sends nothing
});

test('Dalil, the quiz, the new draft and My material send the page choice', () => {
  assert.equal((study.match(/\.\.\.w\.body\(\)/g) || []).length, 3); // Dalil, the professor chat, the quiz
  assert.match(study, /own-files\/\$\{lectureId\}\/summary`, \{ method: 'POST', body: JSON\.stringify\(w\.body\(\)\) \}/);
  assert.equal((lectures.match(/\.\.\.w\.body\(\)/g) || []).length, 2); // one draft, or one for each topic
  assert.ok((study.match(/<WriterSwitch w=\{w\} \/>/g) || []).length >= 4);
  assert.match(lectures, /<WriterSwitch w=\{w\} \/>/);
});

test('a failed paid request says so with "Use free"; nothing changes alone', () => {
  assert.match(sw, /if \(w\.used !== 'luna'\) return <ErrorLine text=\{error\} \/>;/);
  assert.match(sw, /\{w\.can && \(\s*<button type="button" className="nx-btn main" onClick=\{w\.useFree\}>/);
  assert.doesNotMatch(sw, /setPicked\('gemini'\)[\s\S]*catch/);
});

test('the small Gemini or Luna shows while it works and on the result', () => {
  assert.match(read('../src/nexora/ui.tsx'), /job\.writer === 'luna' \? 'Luna' : 'Gemini'/);
  assert.match(study, /<WriterTag writer=\{shown\.writer\} \/>/);
  assert.match(study, /<WriterTag writer=\{quiz\.data\?\.writer\} \/>/);
  assert.match(lectures, /<WriterTag writer=\{c\.writer\} \/>/);
});

test('AI settings has the students switch, the page frame, and Arabic for every new text', () => {
  assert.match(page, /<div className="nx-main narrow">/);
  assert.match(page, /JSON\.stringify\(\{ students_may_choose: on \}\)/);
  for (const text of ['Free', 'Paid', 'Free or Paid', 'Written by', 'Let students choose Free or Paid',
    'Off when the backend starts again. Paid calls of everyone count in the same daily limit.',
    'The daily limit of paid calls is reached. Use free, or try again tomorrow.']) {
    assert.ok(ar.includes(`'${text}':`) || ar.includes(`  ${text}:`), text);
  }
});
