// Run: node --test frontend/src/lib/potentialMatches.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { potentialMatchesCopy, potentialMatchesFailure } from './potentialMatches.ts';
import { ApiError } from './reportLoadError.ts';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => readFileSync(join(SRC, p), 'utf8');

test('finder copy talks about lost reports and never claims ownership or shares contacts', () => {
  const c = potentialMatchesCopy('found');
  assert.equal(c.eyebrow, 'Potential lost-item matches');
  assert.match(c.lead, /may correspond to the item you reported/);
  assert.match(c.note, /not verified ownership/);
  assert.match(c.note, /contact details are never shown/);
  assert.match(potentialMatchesCopy('lost').empty, /No strong matches found yet/);
});

test('"matching could not run" is never presented as "no matches"', () => {
  for (const err of [new ApiError(503, 'x'), new ApiError(0, 'x'), new ApiError(500, 'x'), new TypeError('boom')]) {
    const f = potentialMatchesFailure(err);
    assert.match(f.title, /couldn’t be completed/);
    assert.match(f.body, /does not mean there are no matches/);
    assert.equal(f.retry, true);
  }
  assert.match(potentialMatchesFailure(new ApiError(401, 'x')).title, /Log in/);
  assert.match(potentialMatchesFailure(new ApiError(403, 'x')).title, /Not your report/);
});

test('found-report confirmation shows the finder its potential lost-item matches', () => {
  const flow = read('components/report/ReportFlow.tsx');
  assert.match(flow, /const created = await api\.createReport\(formData\)/);
  assert.match(flow, /setCreatedId\(created\?\.report_id \?\? null\)/);
  assert.match(flow, /<PotentialMatches reportId=\{createdId\} reportType="found" \/>/);
});

test('My reports → /matches uses the same persisted endpoint for every open report', () => {
  const reports = read('app/reports/page.tsx');
  assert.match(reports, /View potential matches/);
  assert.doesNotMatch(reports, /NO MATCH YET/);
  const page = read('app/matches/page.tsx');
  assert.match(page, /<PotentialMatches reportId=\{reportId\} reportType=\{report\.report_type\}/);
  const panel = read('components/PotentialMatches.tsx');
  assert.match(panel, /api\.getPotentialMatches\(reportId\)/);
  assert.match(panel, /displayableMatches\(result\?\.results\)/);
  const client = read('services/api.ts');
  assert.match(client, /\/reports\/\$\{encodeURIComponent\(reportId\)\}\/potential-matches/);
});
