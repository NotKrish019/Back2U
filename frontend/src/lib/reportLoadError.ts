/**
 * Why a report could not be loaded, so a page never says "removed" for an auth, network or
 * client-side failure. Pure (no Firebase import) so it can be unit-tested with `node --test`.
 */

/** HTTP failure from the BACK2U API. status 0 = the request never got a response (network / API down). */
export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export type ReportLoadFailure = {
  kind: 'not_found' | 'sign_in' | 'forbidden' | 'unavailable' | 'server' | 'unexpected';
  label: string;
  body: string;
  /** What the page should offer: go browse, log in, or try again. */
  action: 'browse' | 'login' | 'retry';
};

export function reportLoadFailure(err: unknown): ReportLoadFailure {
  const status = err instanceof ApiError ? err.status : null;
  if (status === 404) {
    return { kind: 'not_found', label: 'Report not found', action: 'browse',
             body: "This report doesn't exist, or it has been removed." };
  }
  if (status === 401) {
    return { kind: 'sign_in', label: 'Sign in needed', action: 'login',
             body: 'Your session has expired. Log in again to open this comparison.' };
  }
  if (status === 403) {
    return { kind: 'forbidden', label: 'No access', action: 'browse',
             body: "Your account doesn't have permission to view this report." };
  }
  if (status === 0) {
    return { kind: 'unavailable', label: 'Service unavailable', action: 'retry',
             body: "We couldn't reach BACK2U. Check your connection and try again." };
  }
  if (status !== null && status >= 500) {
    return { kind: 'server', label: 'Server error', action: 'retry',
             body: 'Something went wrong on our side. Try again in a moment.' };
  }
  // Any other failure (a client-side bug, an unexpected status): never claim the report is gone.
  return { kind: 'unexpected', label: 'Something went wrong', action: 'retry',
           body: "We couldn't open this comparison. Reload the page to try again." };
}
