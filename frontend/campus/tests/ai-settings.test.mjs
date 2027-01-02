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
