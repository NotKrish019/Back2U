// Run: node --test frontend/src/lib/claimWorkflow.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { claimStatusCopy, finderStatusLabel } from './claimMessages.ts';
import { CONSENT_TEXT, validateContact } from './claimForm.ts';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');
const ROOT = join(SRC, '..', '..');
const read = (p) => readFileSync(join(SRC, p), 'utf8');

test('claimant sees "Claim sent to finder" for a new claim, and every state has its own copy', () => {
  const sent = claimStatusCopy('pending_finder');
  assert.equal(sent.label, 'Claim sent to finder');
  assert.match(sent.body, /^Your claim has been sent to the finder\. You will be notified when they respond\./);
  assert.match(sent.body, /contact details will be shared only if they accept your claim and agree to share them/);
  assert.equal(claimStatusCopy('finder_accepted').body, 'Your claim has been accepted. The finder is completing the contact-sharing step.');
  assert.equal(claimStatusCopy('contact_shared').body, 'Your claim has been accepted. You can contact the finder to coordinate the return of your item.');
  assert.equal(claimStatusCopy('finder_rejected').body, 'Your claim was not accepted by the finder. If you still believe this item belongs to you, please contact university Lost and Found staff for further assistance.');
  const states = ['pending_finder', 'finder_accepted', 'contact_shared', 'finder_rejected', 'staff_review', 'approved', 'denied', 'pending'];
  assert.equal(new Set(states.map((s) => claimStatusCopy(s).label)).size, states.length);
  assert.match(claimStatusCopy('finder_rejected').body, /Lost and Found staff/);
  // only a staff approval says the item was returned
  for (const s of states.filter((x) => x !== 'approved')) assert.doesNotMatch(claimStatusCopy(s).body, /returned to you/);
  assert.equal(finderStatusLabel('pending_finder'), 'Waiting for your review');
});

test('contact form needs a name, a way to reach you, and explicit consent', () => {
  const ok = { name: 'Riya', email: 'riya@example.org', phone: '', instructions: '', consent: true };
  assert.deepEqual(validateContact(ok), {});
  assert.ok(validateContact({ ...ok, consent: false }).consent);
  assert.ok(validateContact({ ...ok, email: '', phone: '' }).email);
  assert.ok(validateContact({ ...ok, email: 'nope' }).email);
  assert.deepEqual(validateContact({ ...ok, email: '', phone: '+91 98765 43210' }), {});
  assert.ok(validateContact({ ...ok, phone: 'call me' }).phone);
  assert.ok(validateContact({ ...ok, name: ' ' }).name);
});

test('the consent sentence shown is exactly the one the backend records', () => {
  const py = readFileSync(join(ROOT, 'src/api/services/claim_flow.py'), 'utf8');
  assert.ok(py.includes(`CONSENT_TEXT = "${CONSENT_TEXT}"`));
});

test('claims page: reject needs a confirmation step; contact form has the consent checkbox', () => {
  const page = read('app/claims/page.tsx');
  const confirmBlock = page.slice(page.indexOf("mode === 'rejecting'"), page.indexOf('c.needs_contact &&'));
  assert.match(confirmBlock, /Confirm rejection/);
  assert.match(confirmBlock, /api\.rejectClaim/);
  assert.doesNotMatch(page.slice(0, page.indexOf("mode === 'rejecting'")).split('IncomingClaim(')[1] || '', /api\.rejectClaim\(c\.claim_id/);
  assert.match(page, /type="checkbox" checked=\{draft\.consent\}/);
  assert.match(page, /\{CONSENT_TEXT\}/);
  assert.match(page, /Ask staff to review my claim/);
  assert.match(page, /Lost and Found office/);   // honest fallback when no contact is configured
});

test('compare page links the claimant lost report and lets them track the claim', () => {
  const page = read('app/item/[id]/compare/page.tsx');
  assert.match(page, /lost_report_id: item\?\.viewer_lost_report_id \?\? null/);
  assert.match(page, /\/claims\?claim=\$\{myClaim\.claim_id\}/);
});

test('navigation shows claims and the notification bell; My reports separates claims from suggestions', () => {
  assert.match(read('lib/custody.ts'), /label: 'Claims', href: '\/claims'/);
  assert.match(read('components/Navigation.tsx'), /<NotificationBell \/>/);
  const reports = read('app/reports/page.tsx');
  assert.match(reports, /CLAIM\$\{claims > 1 \? 'S' : ''\} TO REVIEW/);
  assert.match(reports, /FLAGGED FOR STAFF/);
  assert.match(read('app/notifications/page.tsx'), /api\.getNotifications\(\)/);
});

test('compare page: no staff-first footer; finder contact only via the consented card after sharing', () => {
  const page = read('app/item/[id]/compare/page.tsx');
  assert.doesNotMatch(page, /A claim is a request, not a handover/);
  assert.doesNotMatch(page, /Staff verify ownership before anything is returned/);
  assert.doesNotMatch(page, /ShieldCheck/);                        // its icon went with it
  assert.match(page, /myClaim\.status === 'contact_shared' && <SharedContactCard claimId=\{myClaim\.claim_id\} \/>/);
  const card = read('components/SharedContactCard.tsx');
  assert.match(card, /api\.getSharedContact\(claimId\)/);
  assert.match(card, /\{c\.phone && /);                            // only fields the finder provided
  const account = read('components/FinderContact.tsx');
  assert.match(account, /staff only/);
  assert.doesNotMatch(account, /matched this item to your lost report/);
  for (const f of ['app/item/[id]/compare/page.tsx', 'app/claims/page.tsx', 'app/reports/page.tsx', 'app/notifications/page.tsx'])
    assert.doesNotMatch(read(f), /Found by/, f);
});
