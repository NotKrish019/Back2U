// Run: node --test frontend/src/lib/securityGuards.test.mjs
// Static guards for client-side shortcuts that must not come back. The backend enforces staff
// access on every /admin endpoint (tests/api/test_auth_tokens.py); these keep the UI honest too.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');

function sourceFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return sourceFiles(p);
    return /\.(tsx?|jsx?)$/.test(name) ? [p] : [];
  });
}

test('no TEST_MODE (or similar) browser-storage bypass anywhere in the frontend', () => {
  const offenders = sourceFiles(SRC).filter((f) => /TEST_MODE|isTestMode/.test(readFileSync(f, 'utf8')));
  assert.deepEqual(offenders, []);
});

test('staff gate decides only from the signed-in user and the backend staff flag', () => {
  const gate = readFileSync(join(SRC, 'app/staff/layout.tsx'), 'utf8');
  assert.doesNotMatch(gate, /localStorage|sessionStorage|searchParams/);
  assert.match(gate, /if \(!isAdmin\)/);
  const ctx = readFileSync(join(SRC, 'lib/firebase/AuthContext.tsx'), 'utf8');
  assert.match(ctx, /\/api\/v1\/users\/me/);           // role comes from the backend…
  assert.match(ctx, /is_admin === "true"/);             // …not from anything the browser stores
});

test('compare page resolves images through resolveImage (no raw image_reference in src)', () => {
  const page = readFileSync(join(SRC, 'app/item/[id]/compare/page.tsx'), 'utf8');
  assert.match(page, /resolveImage\(item\.image_reference\)/);
  assert.doesNotMatch(page, /src=\{item\.image_reference\}/);
  assert.doesNotMatch(page, /alert\(/);                // errors are shown inline, not via alert()
});

// Firebase `User` objects carry the ID token and the refresh token (stsTokenManager); a
// UserCredential carries the same. None of these may reach the browser console.
const SENSITIVE_ARG = /\b(currentUser|user|users|credential|userCredential|result|token|idToken|accessToken|refreshToken|stsTokenManager|password)\b/i;

/** Arguments of every console.* call, with string literals removed (so messages may mention "user"). */
function consoleCallArgs(code) {
  const calls = [];
  const re = /console\.(log|info|debug|warn|error|trace|dir|table)\s*\(/g;
  let m;
  while ((m = re.exec(code))) {
    let depth = 1, i = re.lastIndex, quote = null;
    for (; i < code.length && depth > 0; i++) {
      const ch = code[i];
      if (quote) { if (ch === '\\') i++; else if (ch === quote) quote = null; continue; }
      if (ch === '"' || ch === "'" || ch === '`') quote = ch;
      else if (ch === '(') depth++;
      else if (ch === ')') depth--;
    }
    const args = code.slice(re.lastIndex, i - 1);
    const line = code.slice(0, m.index).split('\n').length;
    calls.push({ line, args, code: args.replace(/(["'`])(?:\\.|(?!\1)[^\\])*\1/g, '""') });
  }
  return calls;
}

/** Sensitive identifier passed directly, or interpolated inside a template literal. */
const SENSITIVE_INTERPOLATION = new RegExp('\\$\\{[^}]*' + SENSITIVE_ARG.source + '[^}]*\\}', 'i');
const isSensitive = (c) => SENSITIVE_ARG.test(c.code) || SENSITIVE_INTERPOLATION.test(c.args);

test('no console call logs Firebase users, credentials or tokens', () => {
  const offenders = sourceFiles(SRC).flatMap((f) =>
    consoleCallArgs(readFileSync(f, 'utf8'))
      .filter(isSensitive)
      .map((c) => `${f.slice(SRC.length + 1)}:${c.line}  console(${c.args.trim().slice(0, 80)})`));
  assert.deepEqual(offenders, []);
});

test('the console-scan helper itself catches the patterns it must catch', () => {
  const bad = [
    'console.log("User:", currentUser)', 'console.log(auth.currentUser)', 'console.log(token)',
    'console.debug("cred", result)', 'console.log({ user })', 'console.info(`x ${user.refreshToken}`)',
  ];
  for (const s of bad) assert.ok(isSensitive(consoleCallArgs(s)[0]), s);
  const ok = ['console.log("auth state changed:", signedIn ? "signed in" : "signed out")',
              'console.error("Firebase updateEmail failed:", err)', 'console.warn("user token missing")'];
  for (const s of ok) assert.ok(!isSensitive(consoleCallArgs(s)[0]), s);
});

// useAuth() only works under <AuthProvider>, which only the staff layout mounts. Anywhere else it
// returns {user: null, loading: true} forever (the Claims page sat on "Loading…" because of this).
test('useAuth() is only used inside the staff area, where AuthProvider is mounted', () => {
  const outside = sourceFiles(SRC).filter((f) => !f.includes('/app/staff/') && !f.endsWith('AuthContext.tsx')
    && !f.endsWith('.test.mjs') && /\buseAuth\(\)/.test(readFileSync(f, 'utf8')));
  assert.deepEqual(outside.map((f) => f.slice(SRC.length + 1)), []);
  assert.match(readFileSync(join(SRC, 'app/staff/layout.tsx'), 'utf8'), /<AuthProvider>/);
});
