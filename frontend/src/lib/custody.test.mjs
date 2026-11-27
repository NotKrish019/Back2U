// Run: node --test frontend/src/lib/custody.test.mjs   (Node 22.18+ imports .ts directly)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  CAMPUS_CATEGORIES, CUSTODY_STATES, BASE_NAV, custodyActions, custodyCopy, discoveredAt, roleNav,
  rolesFromProfile, validateCampusForm, NO_ROLES,
} from './custody.ts';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');
const REPO = join(SRC, '..', '..');
const read = (p) => readFileSync(join(SRC, p), 'utf8');
const to = (actions) => actions.map((a) => a.to).sort();

test('role-aware navigation: extra links only for the matching role', () => {
  assert.deepEqual(roleNav(NO_ROLES), []);
  const student = { signedIn: true, moderator: false, campusStaff: false };
  assert.deepEqual(roleNav(student).map((i) => i.href), ['/claims', '/custody']);
  const janitor = { signedIn: true, moderator: false, campusStaff: true };
  assert.deepEqual(roleNav(janitor).map((i) => i.href), ['/campus/report', '/claims', '/custody']);
  const mod = { signedIn: true, moderator: true, campusStaff: false };
  assert.deepEqual(roleNav(mod).map((i) => i.href), ['/campus/report', '/claims', '/custody', '/staff/custody']);
  assert.ok(!roleNav(janitor).some((i) => i.href.startsWith('/staff')), 'campus staff never get staff links');
  assert.equal(BASE_NAV.length, 5);
});

test('roles come only from the /users/me response, defensively', () => {
  assert.deepEqual(rolesFromProfile(null), NO_ROLES);
  assert.deepEqual(rolesFromProfile({ roles: { campus_staff: true, moderator: false }, is_admin: 'false' }),
    { signedIn: true, moderator: false, campusStaff: true });
  assert.equal(rolesFromProfile({ roles: { campus_staff: 'true' } }).campusStaff, false); // strings are not booleans
  assert.equal(rolesFromProfile({ is_admin: 'true' }).moderator, true);                  // pre-milestone backend
  assert.equal(rolesFromProfile({ is_admin: true }).moderator, false);
});

test('custody actions mirror the backend transition table', () => {
  const finder = { asFinder: true, moderator: false };
  const mod = { asFinder: false, moderator: true };
  const stranger = { asFinder: false, moderator: false };
  assert.deepEqual(to(custodyActions('WITH_FINDER', finder)), ['HANDED_OVER']);
  assert.deepEqual(to(custodyActions('HANDED_OVER', finder)), ['WITH_FINDER']);
  assert.deepEqual(to(custodyActions('RECEIVED_BY_OFFICE', finder)), []);   // a handover is not a receipt
  assert.deepEqual(to(custodyActions('WITH_FINDER', mod)), ['RECEIVED_BY_OFFICE']);
  assert.deepEqual(to(custodyActions('HANDED_OVER', mod)), ['RECEIVED_BY_OFFICE', 'WITH_FINDER']);
  assert.deepEqual(to(custodyActions('RECEIVED_BY_OFFICE', mod)), ['RETURNED_TO_OWNER']);
  assert.deepEqual(to(custodyActions('RETURNED_TO_OWNER', mod)), []);
  for (const s of CUSTODY_STATES) assert.deepEqual(custodyActions(s, stranger), []);
  assert.equal(custodyActions('HANDED_OVER', mod).find((a) => a.to === 'WITH_FINDER').noteRequired, true);
  assert.equal(custodyActions('HANDED_OVER', finder)[0].noteRequired, false);
  assert.equal(custodyActions('RECEIVED_BY_OFFICE', mod)[0].needsApprovedClaim, true);
  assert.deepEqual(custodyActions('NOT_A_STATE', mod), []);
});

test('custody status copy covers every state', () => {
  for (const s of CUSTODY_STATES) assert.ok(custodyCopy(s)?.label, s);
  assert.equal(custodyCopy('RECEIVED_BY_OFFICE').tone, 'ok');
  assert.equal(custodyCopy(undefined), null);
});

test('campus staff form validation', () => {
  const now = new Date('2026-11-27T12:00:00');
  const ok = { category: 'wallet', itemName: '', description: 'Brown leather wallet', location: 'Room 204',
               date: '2026-11-27', time: '09:30', custodyState: 'WITH_FINDER', office: '', note: '' };
  assert.deepEqual(validateCampusForm(ok, now), {});
  assert.ok(validateCampusForm({ ...ok, category: 'water_bottle' }, now).category);
  assert.ok(validateCampusForm({ ...ok, category: 'other' }, now).itemName);
  assert.deepEqual(validateCampusForm({ ...ok, category: 'other', itemName: 'Umbrella' }, now), {});
  assert.ok(validateCampusForm({ ...ok, description: ' ' }, now).description);
  assert.ok(validateCampusForm({ ...ok, time: '' }, now).when);
  assert.ok(validateCampusForm({ ...ok, date: '2026-11-28' }, now).when);
  assert.equal(discoveredAt({ date: '2026-11-27', time: '09:30' }).getHours(), 9);
});

test('campus categories match the backend list (no new model classes)', () => {
  const py = readFileSync(join(REPO, 'src', 'categories.py'), 'utf8');
  const canonical = [...py.matchAll(/^\s+"([a-z_]+)",\s*$/gm)].map((m) => m[1]);
  const block = py.slice(py.indexOf('CANONICAL_CATEGORIES'), py.indexOf(')', py.indexOf('CANONICAL_CATEGORIES')));
  const inBlock = canonical.filter((c) => block.includes(`"${c}"`));
  assert.deepEqual([...CAMPUS_CATEGORIES], [...inBlock, 'other']);
});

test('pages use the backend for roles and actions (static guards)', () => {
  const form = read('app/campus/report/page.tsx');
  assert.match(form, /api\.createCampusFoundReport\(/);       // the one campus endpoint
  assert.match(form, /useViewerRoles\(/);
  assert.doesNotMatch(form, /localStorage|sessionStorage/);
  const mine = read('app/custody/page.tsx');
  assert.match(mine, /api\.getMyCustody\(/);
  assert.match(mine, /custodyActions\(/);
  const desk = read('app/staff/custody/page.tsx');            // under the staff layout's AdminGate
  assert.match(desk, /api\.getAdminCustody\(/);
  assert.match(desk, /api\.grantCampusStaff\(/);
  assert.match(read('app/staff/layout.tsx'), /if \(!isAdmin\)/);
  // role management is only reachable from the moderator area
  for (const p of ['app/campus/report/page.tsx', 'app/custody/page.tsx', 'components/Navigation.tsx']) {
    assert.doesNotMatch(read(p), /grantCampusStaff|revokeCampusStaff|admin\/campus-staff/, p);
  }
  const roles = read('lib/useViewerRoles.ts');
  assert.match(roles, /api\.getMe\(/);
  assert.doesNotMatch(roles, /localStorage|sessionStorage/);
});
