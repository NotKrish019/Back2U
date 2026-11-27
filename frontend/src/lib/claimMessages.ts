/**
 * User-facing text for claim submission failures and claim statuses.
 *
 * The backend's claim errors are written for users ({detail: {code, message}}, e.g. "You already
 * have a claim for this report.") and arrive here already extracted by `apiErrorMessage`. They are
 * shown as-is; anything that looks like an auth failure, a network failure or raw server output
 * (HTML, JSON, stack traces, file paths, very long text) is replaced by a safe fallback.
 * Kept free of imports so it can be unit-tested with plain Node (see claimMessages.test.ts).
 */

export const CLAIM_FALLBACK = "We couldn't submit your claim right now. Please try again in a moment.";

export interface ClaimError {
  text: string;
  /** true when the user has to sign in before claiming */
  needsLogin: boolean;
}

const AUTH = /not authenticated|invalid authentication|unauthori[sz]ed|\b401\b|\btoken\b/i;
const NETWORK = /failed to fetch|networkerror|network request failed|load failed/i;
const RAW = /<[a-z!/]|^\s*[{[]|traceback|exception|\bat\s+\S+\s+\(|\bfile\s+"|\/users\/|\/home\/|[a-z]:\\|\.py\b|sqlalchemy|sqlite/i;

export function claimErrorMessage(raw: unknown): ClaimError {
  const msg = (raw instanceof Error ? raw.message : typeof raw === 'string' ? raw : '').trim();
  if (AUTH.test(msg)) return { text: 'Log in to submit a claim.', needsLogin: true };
  if (NETWORK.test(msg)) return { text: "Couldn't reach Back2U. Check your connection and try again.", needsLogin: false };
  if (!msg || msg.length > 240 || RAW.test(msg)) return { text: CLAIM_FALLBACK, needsLogin: false };
  return { text: msg, needsLogin: false };
}

export interface ClaimStatusCopy {
  label: string;
  body: string;
  tone: 'pending' | 'ok' | 'denied';
  /** whether the user may submit a new claim (the backend allows a new one after a staff denial) */
  canClaimAgain: boolean;
}

/**
 * What the CLAIMANT sees for each claim status (finder-first workflow; see
 * src/api/services/claim_flow.py). A claim is never "returned" until staff approve it.
 */
export function claimStatusCopy(status: string): ClaimStatusCopy {
  switch (status) {
    case 'pending_finder':
      return { label: 'Claim sent to finder', tone: 'pending', canClaimAgain: false,
               body: 'Your claim has been sent to the finder. You will be notified when they respond. Their contact details will be shared only if they accept your claim and agree to share them.' };
    case 'finder_accepted':
      return { label: 'Claim accepted', tone: 'ok', canClaimAgain: false,
               body: 'Your claim has been accepted. The finder is completing the contact-sharing step.' };
    case 'contact_shared':
      return { label: 'Claim accepted: finder contact details shared', tone: 'ok', canClaimAgain: false,
               body: 'Your claim has been accepted. You can contact the finder to coordinate the return of your item.' };
    case 'finder_rejected':
      return { label: 'Not accepted by the finder', tone: 'denied', canClaimAgain: false,
               body: 'Your claim was not accepted by the finder. If you still believe this item belongs to you, please contact university Lost and Found staff for further assistance.' };
    case 'staff_review':
      return { label: 'Under staff review', tone: 'pending', canClaimAgain: false,
               body: 'University staff are reviewing your claim. They will contact you with their decision.' };
    case 'approved':
      return { label: 'Claim approved', tone: 'ok', canClaimAgain: false,
               body: 'Staff verified your claim and recorded the item as returned to you.' };
    case 'denied':
      return { label: 'Claim not approved', tone: 'denied', canClaimAgain: true,
               body: "Staff couldn't verify ownership from the details given. You can submit a new claim with more specific proof." };
    default: // 'pending': staff-first claims made before finder review existed
      return { label: 'Claim pending staff review', tone: 'pending', canClaimAgain: false,
               body: 'Staff will compare your proof with the item before anything is returned.' };
  }
}

/** What the FINDER sees for a claim on an item they reported. */
export function finderStatusLabel(status: string): string {
  return ({
    pending_finder: 'Waiting for your review',
    finder_accepted: 'Accepted: share your contact details',
    contact_shared: 'Accepted: contact details shared',
    finder_rejected: 'You rejected this claim',
    staff_review: 'Claimant asked staff to review',
    approved: 'Approved by staff: item returned',
    denied: 'Closed by staff',
    pending: 'With staff for review',
  } as Record<string, string>)[status] ?? status;
}
