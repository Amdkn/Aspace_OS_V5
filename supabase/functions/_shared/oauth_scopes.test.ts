import { assertEquals } from 'jsr:@std/assert@1';
import { parseGrantedScopes, scopesWithin } from './oauth_scopes.ts';

const requested = [
  'https://www.googleapis.com/auth/drive.file',
  'https://www.googleapis.com/auth/drive.metadata.readonly',
];

Deno.test('splits a multi-scope response on whitespace', () => {
  const granted = parseGrantedScopes(requested.join(' '), []);
  assertEquals(granted, requested);
  assertEquals(scopesWithin(granted, requested), true);
});

Deno.test('tolerates repeated and surrounding whitespace', () => {
  assertEquals(parseGrantedScopes(`  ${requested[0]}\t \n${requested[1]} `, []), requested);
});

Deno.test('falls back when scope is missing or empty', () => {
  assertEquals(parseGrantedScopes(undefined, requested), requested);
  assertEquals(parseGrantedScopes('   ', requested), requested);
});

Deno.test('still rejects an escalated scope', () => {
  const granted = parseGrantedScopes(`${requested[0]} https://www.googleapis.com/auth/drive`, []);
  assertEquals(scopesWithin(granted, requested), false);
});
