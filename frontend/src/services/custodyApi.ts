/**
 * API client for Milestone 2: campus staff reporters, custody tracking, campus-staff accounts.
 *
 * Kept separate from services/api.ts so that file stays identical to the reviewed pre-demo patch.
 * Same conventions: waits for Firebase to restore the session, sends the ID token, and turns
 * structured API errors into readable messages. The backend authorises every call.
 */
import { auth } from '../lib/firebase/config';
import { apiErrorMessage, ReportOut } from './api';

const API_BASE = 'http://127.0.0.1:8000/api/v1';

const getHeaders = async () => {
  await auth.authStateReady();
  const token = await auth.currentUser?.getIdToken();
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  return headers;
};

export const custodyApi = {
  /** The signed-in user's profile; `roles` drives what the UI shows (the backend re-checks). */
  getMe: async (): Promise<MeOut> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/users/me`, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  createCampusFoundReport: async (data: CampusFoundReportCreate): Promise<ReportOut> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/campus/found-reports`, { method: 'POST', headers, body: JSON.stringify(data) });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getMyCustody: async (): Promise<CustodyItem[]> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/custody/mine`, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getCustody: async (reportId: string): Promise<CustodyOut> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/custody/${encodeURIComponent(reportId)}`, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  moveCustody: async (reportId: string, move: { to_state: string; note?: string; office?: string }): Promise<CustodyOut> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/custody/${encodeURIComponent(reportId)}/transitions`, {
      method: 'POST', headers, body: JSON.stringify(move),
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getAdminCustody: async (state?: string): Promise<CustodyItem[]> => {
    const headers = await getHeaders();
    const url = state ? `${API_BASE}/admin/custody?state=${encodeURIComponent(state)}` : `${API_BASE}/admin/custody`;
    const res = await fetch(url, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getCampusStaff: async (): Promise<CampusStaffOut[]> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/admin/campus-staff`, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  grantCampusStaff: async (email: string, verification_note: string): Promise<CampusStaffOut> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/admin/campus-staff`, {
      method: 'POST', headers, body: JSON.stringify({ email, verification_note }),
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  revokeCampusStaff: async (userId: string) => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/admin/campus-staff/${encodeURIComponent(userId)}`, { method: 'DELETE', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
};
export interface MeOut {
  id: string;
  email?: string | null;
  display_name?: string | null;
  is_admin: string;
  roles?: { moderator: boolean; campus_staff: boolean };
}

export interface CampusFoundReportCreate {
  item_category: string;
  item_name?: string;
  description: string;
  image_reference?: string;
  location: string;
  discovered_at: string; // ISO 8601 with timezone
  custody_state: 'WITH_FINDER' | 'HANDED_OVER';
  office?: string;
  handover_note?: string;
}

export interface CustodyEventOut {
  from_state: string | null;
  to_state: string;
  actor_role: 'finder' | 'moderator' | string;
  note?: string | null;
  office?: string | null;
  created_at: string;
  actor_user_id?: string; // moderators only
}

export interface CustodyOut {
  report_id: string;
  state: string;
  reporter_role: string;
  discovered_at?: string | null;
  office?: string | null;
  received_at?: string | null;
  returned_at?: string | null;
  updated_at?: string | null;
  allowed_moves: string[];
  has_approved_claim?: boolean | null; // moderators only
  received_by_user_id?: string | null; // moderators only
  reporter_user_id?: string | null;    // moderators only
  history?: CustodyEventOut[];
}

export interface CustodyItem {
  report: { report_id: string; item_category?: string | null; description?: string | null; location?: string | null;
            status: string; created_at: string; image_reference?: string | null; image_blurred?: boolean };
  custody: CustodyOut | null;
}

export interface CampusStaffOut {
  user_id: string;
  email?: string | null;
  display_name?: string | null;
  granted_at?: string | null;
  granted_by_user_id?: string | null;
  verification_note?: string | null;
}

