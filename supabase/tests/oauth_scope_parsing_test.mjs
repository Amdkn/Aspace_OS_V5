// Regression test — Red Team review 2026-12-04, blocker 1 (PR #63).
//
// The OAuth scope split in adapter-oauth-callback and adapter-worker used
// a double-escaped whitespace pattern (backslash + "s" instead of the
// whitespace class), so any provider returning several scopes in one
// string (e.g. Google Drive) produced a single unsplit scope and was
// rejected as OAUTH_SCOPE_ESCALATION_REJECTED.
//
// This test extracts the actual split regex from each function source and
// verifies multi-scope parsing plus the escalation check against it, so it
// fails if the double-escaped form ever returns.
//
// Run: node --test supabase/tests/oauth_scope_parsing_test.mjs

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const FUNCTIONS = [
  join(here, '..', 'functions', 'adapter-oauth-callback', 'index.ts'),
  join(here, '..', 'functions', 'adapter-worker', 'index.ts'),
];

function scopeSplitRegex(sourcePath) {
  const src = readFileSync(sourcePath, 'utf8');
  const m = src.match(/tokens\.scope\.trim\(\)\.split\(\/(.+?)\/\)/);
  assert.ok(m, `scope split expression not found in ${sourcePath}`);
  return new RegExp(m[1]);
}

// Mirrors the granted-scope line in both functions.
function grantedScopes(scopeValue, requested, re) {
  return typeof scopeValue === 'string' && scopeValue.trim()
    ? scopeValue.trim().split(re)
    : requested;
}

function escalationRejected(granted, requested) {
  return granted.some((scope) => !requested.includes(scope));
}

for (const fn of FUNCTIONS) {
  const name = fn.split('/').slice(-2)[0];

  test(`${name}: multi-scope string splits into individual scopes`, () => {
    const re = scopeSplitRegex(fn);
    assert.deepEqual(grantedScopes('a b', ['a', 'b'], re), ['a', 'b']);
    assert.equal(
      escalationRejected(grantedScopes('a b', ['a', 'b'], re), ['a', 'b']),
      false,
    );
  });

  test(`${name}: Google Drive style multi-scope response is accepted`, () => {
    const re = scopeSplitRegex(fn);
    const drive =
      'https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/drive.file';
    const requested = drive.split(' ');
    assert.deepEqual(grantedScopes(drive, requested, re), requested);
    assert.equal(
      escalationRejected(grantedScopes(drive, requested, re), requested),
      false,
    );
  });

  test(`${name}: whitespace runs, tabs, single scope, escalation, fallback`, () => {
    const re = scopeSplitRegex(fn);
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
}
