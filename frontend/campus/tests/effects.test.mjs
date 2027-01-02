// An effect may return nothing or a clean-up function. If its arrow body is an expression, React gets the value of
// that expression: in new browsers element.scrollIntoView() returns a Promise, and the chat page went blank
// ("destroy is not a function"). This test finds every effect whose body is not a block.
// Run: node --test tests/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

// effects that return a clean-up on purpose: the function they call is typed to return () => void
const CLEAN_UP_ON_PURPOSE = ['connectCampusSocket('];

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path);
    return /\.(tsx?|jsx?)$/.test(name) ? [path] : [];
  });
}

/** Effects whose body is an expression, with the start of that expression. */
export function expressionEffects(source) {
  const found = [];
  const start = /use(?:Layout)?Effect\(\s*(?:async\s*)?\(\s*\)\s*=>\s*/g;
  for (let m = start.exec(source); m; m = start.exec(source)) {
    const rest = source.slice(m.index + m[0].length);
    if (rest.startsWith('{')) continue;
    found.push({ line: source.slice(0, m.index).split('\n').length, body: rest.slice(0, 60).replace(/\s+/g, ' ') });
  }
  return found;
}

test('the finder catches an effect that returns a Promise', () => {
  const bad = "useEffect(() => end.current?.scrollIntoView({ block: 'end' }), [messages]);";
  const good = "useEffect(() => {\n  end.current?.scrollIntoView({ block: 'end' });\n}, [messages]);";
  assert.equal(expressionEffects(bad).length, 1);
  assert.equal(expressionEffects(good).length, 0);
  assert.equal(expressionEffects('useEffect(async () => { await load(); }, []);').length, 0); // caught by the next check
});

test('no effect returns the value of an expression by accident', () => {
  const problems = [];
  for (const file of files(new URL('../src', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'))) {
    const source = readFileSync(file, 'utf8');
    for (const e of expressionEffects(source)) {
      if (!CLEAN_UP_ON_PURPOSE.some((name) => e.body.includes(name))) problems.push(`${file}:${e.line} ${e.body}`);
    }
    if (/use(?:Layout)?Effect\(\s*async/.test(source)) problems.push(`${file}: an async effect returns a Promise`);
  }
  assert.deepEqual(problems, []);
});
