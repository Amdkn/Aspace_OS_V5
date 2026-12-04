// Regression test — Red Team review 2026-12-04, blocker 1 (PR #63).
//
// The OAuth scope split in adapter-oauth-callback and adapter-worker used
// a double-escaped whitespace pattern (backslash + "s" instead of the
// whitespace class), so any provider returning several scopes in one
// string (e.g. Google Drive) produced a single unsplit scope and was
// rejected as OAUTH_SCOPE_ESCALATION_REJECTED.
//
// The fix (PR #72) moved parsing into supabase/functions/_shared/oauth_scopes.ts
// (parseGrantedScopes / scopesWithin), covered by Deno tests next to the
// helper. This Node test guards the same regression without a Deno runner:
// it extracts the actual split regex from the helper source, verifies
// multi-scope parsing and the escalation check against it, and asserts
// both adapter functions are wired to the helper with no inline scope
// split left behind.
//
// Run: node --test supabase/tests/oauth_scope_parsing_test.mjs

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const HELPER = join(here, '..', 'functions', '_shared', 'oauth_scopes.ts');
const FUNCTIONS = [
  join(here, '..', 'functions', 'adapter-oauth-callback', 'index.ts'),
  join(here, '..', 'functions', 'adapter-worker', 'index.ts'),
];

function helperSplitRegex() {
  const src = readFileSync(HELPER, 'utf8');
  const m = src.match(/scope\.trim\(\)\.split\(\/(.+?)\/\)/);
  assert.ok(m, 'scope split expression not found in oauth_scopes.ts');
  return new RegExp(m[1]);
}

// Mirrors parseGrantedScopes in the helper.
function grantedScopes(scopeValue, requested, re) {
  return typeof scopeValue === 'string' && scopeValue.trim()
    ? scopeValue.trim().split(re)
    : requested;
}

function escalationRejected(granted, requested) {
  return granted.some((scope) => !requested.includes(scope));
}

test('helper regex: multi-scope string splits into individual scopes', () => {
  const re = helperSplitRegex();
  assert.deepEqual(grantedScopes('a b', ['a', 'b'], re), ['a', 'b']);
  assert.equal(
    escalationRejected(grantedScopes('a b', ['a', 'b'], re), ['a', 'b']),
    false,
  );
});

test('helper regex: Google Drive style multi-scope response is accepted', () => {
  const re = helperSplitRegex();
  const drive =
    'https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/drive.file';
  const requested = drive.split(' ');
  assert.deepEqual(grantedScopes(drive, requested, re), requested);
  assert.equal(
    escalationRejected(grantedScopes(drive, requested, re), requested),
    false,
  );
});

test('helper regex: whitespace runs, tabs, single scope, escalation, fallback', () => {
  const re = helperSplitRegex();
  assert.deepEqual(
    grantedScopes('a  b\tc', ['a', 'b', 'c'], re),
    ['a', 'b', 'c'],
  );
  assert.deepEqual(grantedScopes('openid', ['openid'], re), ['openid']);
  assert.equal(
    escalationRejected(grantedScopes('a admin', ['a'], re), ['a']),
    true,
  );
  assert.deepEqual(grantedScopes(undefined, ['a'], re), ['a']);
  assert.deepEqual(grantedScopes('', ['a'], re), ['a']);
});

for (const fn of FUNCTIONS) {
  const name = fn.split('/').slice(-2)[0];

  test(`${name}: wired to the shared helper, no inline scope split`, () => {
    const src = readFileSync(fn, 'utf8');
    assert.match(
      src,
      /import \{ parseGrantedScopes, scopesWithin \} from '\.\.\/_shared\/oauth_scopes\.ts';/,
    );
    assert.match(src, /parseGrantedScopes\(tokens\.scope,/);
    assert.match(src, /scopesWithin\(/);
    assert.doesNotMatch(src, /tokens\.scope\.trim\(\)\.split\(/);
  });
}

test('no double-escaped whitespace split remains under supabase/functions', () => {
  const root = join(here, '..', 'functions');
  const stack = [root];
  const offenders = [];
  while (stack.length) {
    const dir = stack.pop();
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const p = join(dir, entry.name);
      if (entry.isDirectory()) stack.push(p);
      else if (entry.name.endsWith('.ts')) {
        const src = readFileSync(p, 'utf8');
        if (/split\(\/\\\\s\+\/\)/.test(src)) offenders.push(p);
      }
    }
  }
  assert.deepEqual(offenders, []);
});
