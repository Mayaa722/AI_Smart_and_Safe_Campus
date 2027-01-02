// The gradebook (Maya, 2 January 2027): one table, show or hide, download.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const course = readFileSync(new URL('../src/nexora/professor/Course.tsx', import.meta.url), 'utf8');
const body = course.match(/export function csvCell\(value: string \| number\): string \{([\s\S]*?)\n\}/)[1];
const csvCell = new Function('value', body);

test('the download is safe for Excel: formulas are not run, quotes are kept', () => {
  assert.equal(csvCell('=SUM(A1:A9)'), `"'=SUM(A1:A9)"`);
  assert.equal(csvCell('+20'), `"'+20"`);
  assert.equal(csvCell('@cmd'), `"'@cmd"`);
  assert.equal(csvCell('Nour "N" Samir'), '"Nour ""N"" Samir"');
  assert.equal(csvCell(8.5), '"8.5"');
  assert.equal(csvCell('سلمى عادل'), '"سلمى عادل"');
});

test('the file starts with a byte order mark, so Arabic names open correctly in Excel', () => {
  assert.match(course, /return '\\uFEFF' \+ rows/);
  assert.match(course, /type: 'text\/csv;charset=utf-8'/);
});

test('one table with every student and every exam or assignment, each column shown or hidden', () => {
  assert.match(course, /function GradeTable\(/);
  assert.match(course, /book\.participants\.map\(\(p\) => \(\s*<tr/);
  assert.match(course, /\$\{visible \? 'publish' : 'unpublish'\}/);
  assert.match(course, /t\(i\.published_at \? 'Shown' : 'Hidden'\)/);
  assert.match(course, /const items = \(book\.data\?\.items \?\? \[\]\)\.filter\(\(i\) => !i\.draft\);/); // no drafts
});
