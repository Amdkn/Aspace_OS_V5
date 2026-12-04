// Parses the space-delimited `scope` field of an OAuth 2.0 token response (RFC 6749 §3.3).
// Falls back to `fallback` when the provider omits the field or sends an empty string.
export function parseGrantedScopes(scope: unknown, fallback: string[]): string[] {
  if (typeof scope !== 'string' || !scope.trim()) return fallback;
  return scope.trim().split(/\s+/);
}

// True when every granted scope was part of the allowed set.
export function scopesWithin(granted: string[], allowed: string[]): boolean {
  return granted.every((scope) => allowed.includes(scope));
}
