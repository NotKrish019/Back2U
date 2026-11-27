// Run: node --test frontend/src/lib/claimMessages.test.mjs   (Node 22.18+ imports .ts directly)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { CLAIM_FALLBACK, claimErrorMessage, claimStatusCopy } from './claimMessages.ts';

test('backend claim validation messages are shown as written', () => {
  for (const m of [
    'You already have a claim for this report.',
    'This item has already been returned or closed.',
    'You cannot claim your own found report.',
    'Describe something only the owner would know.',
    "You can only claim 'found' reports.",
    'Target report not found.',
    'Something went wrong on our side. Please try again.',
  ]) {
    assert.deepEqual(claimErrorMessage(new Error(m)), { text: m, needsLogin: false });
  }
});

test('auth failures ask the user to log in', () => {
  for (const m of ['Not authenticated', 'Invalid authentication credentials', '401 Unauthorized']) {
    assert.equal(claimErrorMessage(new Error(m)).needsLogin, true, m);
  }
});

test('network failures get a connection message', () => {
  assert.match(claimErrorMessage(new TypeError('Failed to fetch')).text, /connection/);
});

test('raw or malformed server output is never shown', () => {
  for (const m of [
    '',
    '<!DOCTYPE html><html><body>Internal Server Error</body></html>',
    '{"detail": {"weird": true}}',
    'Traceback (most recent call last): File "/Users/x/src/api/routers/claims.py", line 3',
    'sqlalchemy.exc.OperationalError: no such table: claims',
    'x'.repeat(500),
  ]) {
    assert.equal(claimErrorMessage(new Error(m)).text, CLAIM_FALLBACK, m.slice(0, 40));
  }
  assert.equal(claimErrorMessage(undefined).text, CLAIM_FALLBACK);
  assert.equal(claimErrorMessage({ message: 42 }).text, CLAIM_FALLBACK);
});

test('claim statuses map to clear copy', () => {
  assert.equal(claimStatusCopy('pending').label, 'Claim pending staff review');   // staff-first (legacy) claims
  assert.equal(claimStatusCopy('approved').tone, 'ok');
  assert.equal(claimStatusCopy('denied').canClaimAgain, true);
  assert.equal(claimStatusCopy('pending').canClaimAgain, false);
});
