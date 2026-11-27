// Run: node --test frontend/src/lib/matchResults.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { NO_MATCH_COPY, displayableMatches, isUsableScore } from './matchResults.ts';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');

test('zero, invalid and rejected rows are never drawn', () => {
  const rows = [
    { id: 'laptop', similarity_score: 0, decision: 'reject' },
    { id: 'phone', similarity_score: 0.0, decision: 'review' },
    { id: 'nan', similarity_score: NaN },
    { id: 'inf', similarity_score: Infinity },
    { id: 'neg', similarity_score: -0.3 },
    { id: 'big', similarity_score: 1.4 },
    { id: 'str', similarity_score: '0.9' },
    { id: 'missing' },
    { id: 'null', similarity_score: null },
    { id: 'rejected', similarity_score: 0.5, decision: 'reject' },
    { id: 'wallet-b', similarity_score: 0.84, decision: 'candidate' },
    { id: 'wallet-a', similarity_score: 0.91, decision: 'candidate' },
  ];
  assert.deepEqual(displayableMatches(rows).map((r) => r.id), ['wallet-a', 'wallet-b']);
});

test('keeps best-first order and never invents rows', () => {
  const rows = [{ id: 'a', similarity_score: 0.2 }, { id: 'b', similarity_score: 0.7 },
                { id: 'c', similarity_score: 0.7 }, { id: 'd', similarity_score: 0.45 }];
  assert.deepEqual(displayableMatches(rows).map((r) => r.id), ['b', 'c', 'd', 'a']);
  assert.deepEqual(displayableMatches([]), []);
  assert.deepEqual(displayableMatches(undefined), []);
  assert.equal(rows.length, 4); // input untouched
});

test('score validity', () => {
  for (const v of [0.01, 0.5, 1]) assert.ok(isUsableScore(v), String(v));
  for (const v of [0, -1, 1.01, NaN, Infinity, '0.5', null, undefined]) assert.ok(!isUsableScore(v), String(v));
});

test('search page sends the item kind, filters results and shows the honest empty state', () => {
  const page = readFileSync(join(SRC, 'app/search/page.tsx'), 'utf8');
  assert.match(page, /item_category: itemName\.trim\(\) \|\| undefined/);
  assert.match(page, /displayableMatches\(result\?\.results\)/);
  assert.doesNotMatch(page, /result\?\.results \|\| \[\]/);
  assert.match(page, /NO_MATCH_COPY\.title/);
  assert.equal(NO_MATCH_COPY.title, 'No strong matches found yet.');
  assert.match(NO_MATCH_COPY.body, /Your report is saved/);
});

test('every result is labelled a potential, unverified match and says what it rests on', async () => {
  const { matchBasisNote } = await import('./matchResults.ts');
  assert.equal(matchBasisNote({ match_basis: 'photo', category_check: 'match' }),
               'Potential match based on photo similarity · not verified');
  assert.match(matchBasisNote({ match_basis: 'photo', category_check: 'conflict' }), /different item type/);
  assert.match(matchBasisNote({ match_basis: 'photo_and_description' }), /shared details/);
  assert.match(matchBasisNote({}), /^Potential match · not verified$/);
  for (const b of ['photo', 'photo_and_description', 'description', undefined])
    assert.doesNotMatch(matchBasisNote({ match_basis: b }), /confirmed|verified match|is yours/i);
});

test('result card and face-off show the potential-match note; no "Strong match" claim', () => {
  const card = readFileSync(join(SRC, 'components/ResultCard.tsx'), 'utf8');
  const page = readFileSync(join(SRC, 'app/search/page.tsx'), 'utf8');
  assert.match(card, /matchBasisNote\(item\)/);
  assert.match(page, /matchBasisNote\(top\)/);
  assert.doesNotMatch(card, /"Strong match"/);
});
