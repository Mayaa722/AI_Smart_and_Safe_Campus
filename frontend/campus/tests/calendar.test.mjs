// The calendar (Maya, 2 January 2027): course filters, Today, and icons with a key.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const src = (p) => readFileSync(new URL(`../src/nexora/${p}`, import.meta.url), 'utf8');
const cal = src('Calendar.tsx');

test('course filters: all courses or one', () => {
  assert.match(cal, /courses\.length > 0 &&/);
  assert.match(cal, /t\('All courses'\)/);
  assert.match(cal, /entries\.filter\(\(e\) => !course \|\| e\.courseId === course\)/);
  for (const page of ['student/Mine.tsx', 'professor/Items.tsx']) assert.match(src(page), /courseId: i\.course_id,/);
});

test('Today goes back to this month', () => {
  assert.match(cal, /onClick=\{\(\) => setMonth\(thisMonth\(\)\)\}>\s*\{t\('Today'\)\}/);
});

test('an icon for each kind, and a key that says them in words', () => {
  assert.match(cal, /<KindIcon kind=\{e\.kind\} \/>/);
  assert.match(cal, /aria-label=\{t\('Key'\)\}/);
  assert.match(cal, /<KindIcon kind="EXAM" \/> \{t\('Exam'\)\}/);
  assert.match(cal, /<KindIcon kind="ASSIGNMENT" \/> \{t\('Assignment'\)\}/);
  assert.match(src('ar-update.ts'), /\bKey: '/);
});
