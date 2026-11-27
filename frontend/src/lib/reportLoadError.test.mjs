// Run: node --test frontend/src/lib/reportLoadError.test.mjs
// The compare page must say what actually failed, and must load the report the user selected.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ApiError, reportLoadFailure } from './reportLoadError.ts';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => readFileSync(join(SRC, p), 'utf8');

test('each failure maps to its own message; only a real 404 says the report is gone', () => {
  const cases = [
    [new ApiError(404, 'The requested report was not found.'), 'not_found', 'browse'],
    [new ApiError(401, 'x'), 'sign_in', 'login'],
    [new ApiError(403, 'x'), 'forbidden', 'browse'],
    [new ApiError(0, 'x'), 'unavailable', 'retry'],
    [new ApiError(500, 'x'), 'server', 'retry'],
    [new ApiError(503, 'x'), 'server', 'retry'],
    [new ApiError(400, 'x'), 'unexpected', 'retry'],
    // the bug that caused "REPORT NOT FOUND": a client-side TypeError after a successful 200
    [new TypeError('api.getMyClaims is not a function'), 'unexpected', 'retry'],
    [new Error('anything'), 'unexpected', 'retry'],
    ['not even an error', 'unexpected', 'retry'],
  ];
  for (const [err, kind, action] of cases) {
    const f = reportLoadFailure(err);
    assert.equal(f.kind, kind, String(err));
    assert.equal(f.action, action, String(err));
    assert.equal(/removed|doesn't exist/i.test(f.body), kind === 'not_found', String(err));
  }
});

test('messages never echo server text, exception details or stack traces', () => {
  const secret = 'sqlite3.OperationalError: no such table: custody_records at /Users/x/app.db';
  for (const status of [0, 400, 401, 403, 404, 500]) {
    const f = reportLoadFailure(new ApiError(status, secret));
    assert.ok(!f.body.includes('sqlite') && !f.label.includes('sqlite'), String(status));
  }
  assert.ok(!reportLoadFailure(new Error(secret)).body.includes('sqlite'));
});

test('compare link carries the report the user is looking at', () => {
  const item = read('app/item/[id]/page.tsx');
  assert.match(item, /router\.push\(`\/item\/\$\{item\.report_id\}\/compare`\)/);
});

test('compare page loads, claims and links back with the route id', () => {
  const page = read('app/item/[id]/compare/page.tsx');
  assert.match(page, /const \{ id \} = params;/);
  assert.match(page, /api\.getReport\(id\)/);
  assert.match(page, /api\.createClaim\(\{ report_id: id,/);
  assert.match(page, /setError\(reportLoadFailure\(err\)\)/);
  assert.doesNotMatch(page, /It may have been removed/);   // the old catch-all message is gone
  // the claim-status lookup is secondary and can never fail the whole page
  assert.match(page, /try \{ claims = await api\.getMyClaims\(\); \} catch \{ claims = \[\]; \}/);
});

test('every api.* function the compare page calls exists in services/api.ts', () => {
  const page = read('app/item/[id]/compare/page.tsx');
  const client = read('services/api.ts');
  const used = [...new Set([...page.matchAll(/\bapi\.(\w+)\(/g)].map((m) => m[1]))];
  assert.ok(used.length >= 3);
  for (const name of used) assert.match(client, new RegExp(`\\n  ${name}: async`), name);
});

test('getReport requests /reports/<encoded id> and keeps the HTTP status on failure', () => {
  const client = read('services/api.ts');
  const body = client.slice(client.indexOf('getReport: async'), client.indexOf('getMyClaims: async'));
  assert.match(body, /\$\{API_BASE\}\/reports\/\$\{encodeURIComponent\(id\)\}/);
  assert.match(body, /throw new ApiError\(0,/);                 // network failure / API down
  assert.match(body, /throw new ApiError\(res\.status,/);       // 401 / 403 / 404 / 5xx
});
