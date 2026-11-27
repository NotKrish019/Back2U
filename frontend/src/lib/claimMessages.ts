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
  /** whether the user may submit a new claim (the backend allows a new one after a denial) */
  canClaimAgain: boolean;
}

export function claimStatusCopy(status: string): ClaimStatusCopy {
  switch (status) {
    case 'approved':
      return { label: 'Claim approved', tone: 'ok', canClaimAgain: false,
               body: 'Staff verified your claim. Contact the front desk to arrange collection.' };
    case 'denied':
      return { label: 'Claim not approved', tone: 'denied', canClaimAgain: true,
               body: "Staff couldn't verify ownership from the details given. You can submit a new claim with more specific proof." };
    default:
      return { label: 'Claim pending review', tone: 'pending', canClaimAgain: false,
               body: 'Staff will compare your proof with the item before anything is returned.' };
  }
}
