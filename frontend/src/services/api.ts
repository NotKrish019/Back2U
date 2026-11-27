import { auth } from '../lib/firebase/config';

const API_BASE = 'http://127.0.0.1:8000/api/v1';

export interface ReportCreate {
  report_type: 'lost' | 'found';
  item_category?: string;
  description?: string;
  location?: string;
  image_reference?: string;
  /** Structured context, e.g. { event_at: ISO time lost/found, place } (used by context matching). */
  attributes?: Record<string, unknown>;
}

export interface RetrievalQuery {
  image?: string;
  text?: string;
  top_k?: number;
  /** 'lost' (default): search open FOUND reports. 'found': search open LOST reports. */
  query_type?: 'lost' | 'found';
  exclude_report_id?: string;
  /** Where and when it was lost/found; scored against each candidate's place and time. */
  location?: string;
  event_at?: string;
}

export interface RetrievalResultItem {
  item_instance_id: string;
  similarity_score: number;
  rank: number;
  report_id?: string;
  report_type?: string;
  item_category?: string;
  location?: string;
  image_reference?: string;
  image_blurred?: boolean;
  decision?: 'candidate' | 'review' | 'reject';
  status?: string;
  /** Only sent to matched lost owners, approved claimants and staff. */
  finder_email?: string | null;
  finder_name?: string | null;
  /** Why it matched: shared description details, and the place/time reasons. */
  match_evidence?: string[] | null;
  context_evidence?: string[] | null;
}

export interface RetrievalResult {
  model_version: string;
  results: RetrievalResultItem[];
  /** OK | UNSUPPORTED_ITEM (photo is not a supported item; no search ran) | NO_ELIGIBLE_ITEMS */
  status?: 'OK' | 'UNSUPPORTED_ITEM' | 'NO_ELIGIBLE_ITEMS' | string;
  message?: string;
  mode?: string;
  perception?: { decision?: string; category?: string | null; candidate_category?: string | null; confidence?: number; reason?: string } | null;
}

/** Human-readable message from a structured API error ({detail: {code, message}}) or plain text. */
export const apiErrorMessage = (raw: string): string => {
  try {
    const body = JSON.parse(raw);
    const d = body?.detail;
    if (typeof d === 'string') return d;
    if (d?.message) return d.message;
    if (Array.isArray(d) && d[0]?.msg) return d[0].msg;
  } catch { /* not JSON */ }
  return raw;
};

const getHeaders = async () => {
  // On a fresh page load Firebase restores the saved session asynchronously; without waiting,
  // the first requests go out anonymous (e.g. a finder or staff member gets the blurred photo).
  await auth.authStateReady();
  const token = await auth.currentUser?.getIdToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
};

export interface ReportOut {
  report_id: string;
  report_type: 'lost' | 'found';
  item_category?: string;
  description?: string;
  image_reference?: string;
  attributes?: any;
  location?: string;
  user_id?: string;
  item_instance_id?: string;
  status: string;
  created_at: string;
  match_count: number; // pending candidate matches (always sent by the backend, default 0)
  image_blurred?: boolean; // true when the server returned a blurred derivative (found items)
  /** Finder contact: only sent to matched lost owners, approved claimants and staff. */
  finder_email?: string | null;
  finder_name?: string | null;
  /** The viewer's own lost report matched to this found report (used by the compare view). */
  viewer_lost_report_id?: string | null;
}

export interface ClaimOut {
  claim_id: string;
  report_id: string;
  /** pending → approved | denied (staff decision) */
  status: 'pending' | 'approved' | 'denied' | string;
  proof_text: string;
}

export const api = {
  createReport: async (data: ReportCreate) => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/reports`, {
      method: 'POST',
      headers,
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  search: async (query: RetrievalQuery): Promise<RetrievalResult> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/retrieval/search`, {
      method: 'POST',
      headers,
      body: JSON.stringify(query),
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getUserReports: async (): Promise<ReportOut[]> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/users/me/reports`, {
      method: 'GET',
      headers,
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getAllReports: async (): Promise<ReportOut[]> => {
    const headers = await getHeaders();  // signed-in owners/staff see their own originals
    const res = await fetch(`${API_BASE}/reports`, {
      method: 'GET',
      headers,
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getReport: async (id: string): Promise<ReportOut> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/reports/${id}`, {
      method: 'GET',
      headers,
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  /** The signed-in user's own claims (GET /claims only ever returns the caller's claims). */
  getMyClaims: async (): Promise<ClaimOut[]> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/claims`, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  createClaim: async (data: { report_id: string, proof_text: string }): Promise<ClaimOut> => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/claims`, {
      method: 'POST',
      headers,
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  deleteReport: async (id: string) => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/reports/${id}`, {
      method: 'DELETE',
      headers,
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    // 204 No Content doesn't have a JSON body
    if (res.status === 204) return true;
    return res.json();
  },
  
  // Admin endpoints
  getAdminOverview: async () => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/admin/overview`, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getAdminClaims: async (status?: string) => {
    const headers = await getHeaders();
    const url = status ? `${API_BASE}/admin/claims?status=${status}` : `${API_BASE}/admin/claims`;
    const res = await fetch(url, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  updateAdminClaim: async (id: string, status: string) => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/admin/claims/${id}`, {
      method: 'PATCH',
      headers,
      body: JSON.stringify({ status })
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getAdminCandidates: async (status?: string, uncertain?: boolean) => {
    const headers = await getHeaders();
    let url = `${API_BASE}/admin/candidates?`;
    if (status) url += `status=${status}&`;
    if (uncertain) url += `uncertain=true`;
    const res = await fetch(url, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  updateAdminCandidate: async (id: string, status: string) => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/admin/candidates/${id}`, {
      method: 'PATCH',
      headers,
      body: JSON.stringify({ status })
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getAdminReports: async (type?: string) => {
    const headers = await getHeaders();
    const url = type ? `${API_BASE}/admin/reports?report_type=${type}` : `${API_BASE}/admin/reports`;
    const res = await fetch(url, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },
  getAdminItems: async (resolved?: boolean) => {
    const headers = await getHeaders();
    let url = `${API_BASE}/admin/items`;
    if (resolved !== undefined) url += `?resolved=${resolved}`;
    const res = await fetch(url, { method: 'GET', headers });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  },

  getReportMatches: async (reportId: string) => {
    const headers = await getHeaders();
    const res = await fetch(`${API_BASE}/reports/${reportId}/matches`, {
      method: 'GET',
      headers,
    });
    if (!res.ok) throw new Error(apiErrorMessage(await res.text()));
    return res.json();
  }
};

