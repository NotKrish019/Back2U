/**
 * Custody states, actions and role-aware navigation for Milestone 2 (campus staff reporters).
 *
 * Mirrors src/api/services/custody.py so the UI only offers moves the backend allows. The backend
 * is the authority: it re-checks every move and every role. Kept free of imports so it can be
 * unit-tested with plain Node (see custody.test.mjs).
 */

export type CustodyState = 'WITH_FINDER' | 'HANDED_OVER' | 'RECEIVED_BY_OFFICE' | 'RETURNED_TO_OWNER';

export const CUSTODY_STATES: CustodyState[] = ['WITH_FINDER', 'HANDED_OVER', 'RECEIVED_BY_OFFICE', 'RETURNED_TO_OWNER'];

export interface CustodyCopy {
  label: string;
  /** what the state means for the person who found the item */
  finder: string;
  tone: 'neutral' | 'pending' | 'ok' | 'done';
  step: number; // 1..4, for the progress strip
}

export const CUSTODY_COPY: Record<CustodyState, CustodyCopy> = {
  WITH_FINDER: { label: 'With the finder', tone: 'neutral', step: 1,
    finder: 'You still have the item. Hand it to the Lost & Found office when you can, then record the handover here.' },
  HANDED_OVER: { label: 'Handed over, awaiting office confirmation', tone: 'pending', step: 2,
    finder: 'You recorded a handover. The Lost & Found office will confirm when they have the item.' },
  RECEIVED_BY_OFFICE: { label: 'Received by the Lost & Found office', tone: 'ok', step: 3,
    finder: 'The office confirmed they have the item. Thank you, nothing more is needed from you.' },
  RETURNED_TO_OWNER: { label: 'Returned to the owner', tone: 'done', step: 4,
    finder: 'Staff verified the owner and handed the item back.' },
};

export const custodyCopy = (state: string | null | undefined): CustodyCopy | null =>
  state && state in CUSTODY_COPY ? CUSTODY_COPY[state as CustodyState] : null;

export interface CustodyAction {
  to: CustodyState;
  label: string;
  /** a note is required by the backend for this move (moderator rejecting a handover) */
  noteRequired: boolean;
  /** the move also needs an approved ownership claim (checked by the backend) */
  needsApprovedClaim: boolean;
  tone: 'solid' | 'ghost';
}

type Actor = 'finder' | 'moderator';

/** Same table as TRANSITIONS in src/api/services/custody.py. */
const RULES: { from: CustodyState; to: CustodyState; actors: Actor[]; noteFor?: Actor[]; claim?: boolean }[] = [
  { from: 'WITH_FINDER', to: 'HANDED_OVER', actors: ['finder'] },
  { from: 'HANDED_OVER', to: 'WITH_FINDER', actors: ['finder', 'moderator'], noteFor: ['moderator'] },
  { from: 'HANDED_OVER', to: 'RECEIVED_BY_OFFICE', actors: ['moderator'] },
  { from: 'WITH_FINDER', to: 'RECEIVED_BY_OFFICE', actors: ['moderator'] },
  { from: 'RECEIVED_BY_OFFICE', to: 'RETURNED_TO_OWNER', actors: ['moderator'], claim: true },
];

const LABELS: Record<Actor, Partial<Record<CustodyState, string>>> = {
  finder: { HANDED_OVER: 'I handed it to Lost & Found', WITH_FINDER: 'Undo: I still have it' },
  moderator: { RECEIVED_BY_OFFICE: 'Confirm the office has it', WITH_FINDER: 'Not received: back to the finder',
               RETURNED_TO_OWNER: 'Record return to the owner' },
};

/**
 * Moves to offer this viewer. `asFinder`: the viewer filed this found report. A moderator acts
 * with moderator authority where the rule allows it (as the backend does).
 */
export function custodyActions(state: string | null | undefined, who: { asFinder: boolean; moderator: boolean }): CustodyAction[] {
  const out: CustodyAction[] = [];
  for (const r of RULES) {
    if (r.from !== state) continue;
    const actor: Actor | null = who.moderator && r.actors.includes('moderator') ? 'moderator'
      : who.asFinder && r.actors.includes('finder') ? 'finder' : null;
    if (!actor) continue;
    out.push({
      to: r.to,
      label: LABELS[actor][r.to] ?? r.to,
      noteRequired: !!r.noteFor?.includes(actor),
      needsApprovedClaim: !!r.claim,
      tone: r.to === 'WITH_FINDER' ? 'ghost' : 'solid',
    });
  }
  return out;
}

/** Role flags from GET /users/me (`roles`), never from anything the browser stores. */
export interface ViewerRoles {
  signedIn: boolean;
  moderator: boolean;
  campusStaff: boolean;
}

export const NO_ROLES: ViewerRoles = { signedIn: false, moderator: false, campusStaff: false };

/** Parse the /users/me response defensively: anything unexpected means "no extra role". */
export function rolesFromProfile(profile: unknown): ViewerRoles {
  const p = (profile && typeof profile === 'object' ? profile : {}) as { roles?: { moderator?: unknown; campus_staff?: unknown }; is_admin?: unknown };
  return {
    signedIn: !!profile,
    moderator: p.roles?.moderator === true || p.is_admin === 'true',
    campusStaff: p.roles?.campus_staff === true,
  };
}

export interface NavItem { label: string; href: string }

export const BASE_NAV: NavItem[] = [
  { label: 'Search', href: '/search' },
  { label: 'Browse found', href: '/browse' },
  { label: 'Report lost', href: '/report/lost' },
  { label: 'Report found', href: '/report/found' },
  { label: 'My reports', href: '/reports' },
];

/** Extra navigation for a role. Links only; every page and endpoint checks the role again. */
export function roleNav(roles: ViewerRoles): NavItem[] {
  const extra: NavItem[] = [];
  if (roles.campusStaff || roles.moderator) extra.push({ label: 'Campus report', href: '/campus/report' });
  if (roles.signedIn) extra.push({ label: 'Claims', href: '/claims' });
  if (roles.signedIn) extra.push({ label: 'Hand-overs', href: '/custody' });
  if (roles.moderator) extra.push({ label: 'Custody desk', href: '/staff/custody' });
  return extra;
}

/** Item types offered on the campus form; must equal src/api/categories_public.py. */
export const CAMPUS_CATEGORIES = ['laptop', 'mobile_phone', 'wallet', 'earphones', 'headphones', 'keys', 'book', 'other'] as const;

export interface CampusFormInput {
  category: string;
  itemName: string;
  description: string;
  location: string;
  date: string; // yyyy-mm-dd
  time: string; // HH:MM
  custodyState: 'WITH_FINDER' | 'HANDED_OVER';
  office: string;
  note: string;
}

export type CampusFormErrors = Partial<Record<'category' | 'itemName' | 'description' | 'location' | 'when', string>>;

/** Client-side checks matching the backend's (the backend re-validates everything). */
export function validateCampusForm(f: CampusFormInput, now: Date = new Date()): CampusFormErrors {
  const e: CampusFormErrors = {};
  if (!(CAMPUS_CATEGORIES as readonly string[]).includes(f.category)) e.category = 'Choose what kind of item it is.';
  if (f.category === 'other' && !f.itemName.trim()) e.itemName = 'Say what the item is.';
  if (f.description.trim().length < 3) e.description = 'Describe the item: colour, brand, visible marks.';
  if (f.location.trim().length < 2) e.location = 'Say where on campus you found it.';
  const when = discoveredAt(f);
  if (!when) e.when = 'Add the date and time you found it.';
  else if (when.getTime() > now.getTime() + 5 * 60 * 1000) e.when = "The time can't be in the future.";
  return e;
}

/** Local date + time inputs → Date (or null if incomplete/invalid). */
export function discoveredAt(f: Pick<CampusFormInput, 'date' | 'time'>): Date | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(f.date) || !/^\d{2}:\d{2}$/.test(f.time)) return null;
  const d = new Date(`${f.date}T${f.time}:00`);
  return Number.isNaN(d.getTime()) ? null : d;
}
