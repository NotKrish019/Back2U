"use client";

import { useCallback, useEffect, useMemo, useState } from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { AlertCircle, ArrowUpRight, Check, RefreshCw, X } from 'lucide-react';
import { api } from '@/services/api';
import { B2Button, Eyebrow, SafeImg, prettyName, resolveImage, splitLocation } from '@/components/brand/primitives';
import { STRONG_MATCH } from '@/components/ResultCard';
import './staff.css';

/* Thresholds shown on the dashboard — the same values the backend uses. */
const AUTO_MATCH = 0.70;      // configs/matching_thresholds.json → auto_match_min_score
const UNCERTAIN_BELOW = 0.80; // src/api/routers/admin.py → uncertain queue

type Tab = 'candidates' | 'uncertain' | 'claims' | 'reports' | 'returned';
/** Claims staff should act on first, and every state staff may still decide (claim_flow.STAFF_DECIDABLE). */
const STAFF_ACTION = ['pending', 'staff_review'];
const STAFF_DECIDABLE = ['pending', 'staff_review', 'pending_finder', 'finder_accepted', 'contact_shared', 'finder_rejected'];
const CLAIM_LABEL: Record<string, string> = {
  pending: 'staff review', staff_review: 'disputed: staff review', pending_finder: 'with finder',
  finder_accepted: 'finder accepted', contact_shared: 'contact shared', finder_rejected: 'finder rejected',
  approved: 'approved', denied: 'denied',
};

type Side = { item_category?: string; description?: string; image_reference?: string } | null;
type Candidate = { match_id: string; similarity_score: number; status: string; created_at: string; lost_report: Side; found_report: Side };
type Claim = { claim_id: string; claimer_user_id: string; status: string; proof_text?: string; created_at: string; report: (Side & { report_id?: string }) | null;
  contact_shared?: boolean; history?: { from: string | null; to: string; by: string; at: string; note?: string | null }[] };
type Report = { report_id: string; report_type: 'lost' | 'found'; item_category?: string; description?: string; location?: string; status: string; created_at: string; image_reference?: string };
type Item = { item_instance_id: string; item_category?: string; description?: string; created_at: string; resolved_at?: string };
type Overview = { pending_claims: number; pending_matches: number; uncertain_matches: number; open_lost_reports: number; recently_found: number; returned_items: number };

/** Inline CSS custom properties (React's CSSProperties doesn't type `--*` keys). */
const cssVars = (v: Record<string, string | number>) => v as React.CSSProperties;

const fmtDate = (s?: string) => (s ? new Date(s).toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' }) : '—');

function ago(s?: string) {
  if (!s) return '';
  const diff = (Date.now() - new Date(s).getTime()) / 1000;
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 86400 * 30) return `${Math.floor(diff / 86400)}d ago`;
  return fmtDate(s);
}

function Plate({ ref_, alt, className = '' }: { ref_?: string | null; alt: string; className?: string }) {
  const { src, blurred } = resolveImage(ref_);
  return (
    <div className={`b2-plate ${blurred ? 'b2-plate--blur' : ''} ${className}`}>
      {src ? <SafeImg src={src} alt={alt} loading="lazy" /> : <span className="b2-noimg">No photo</span>}
    </div>
  );
}

function StatusTag({ status }: { status: string }) {
  const s = status.toLowerCase();
  const cls = s === 'pending' ? 'b2-tag--brass' : s === 'approved' || s === 'accepted' || s === 'resolved' ? 'b2-tag--ok' : s === 'open' ? '' : 'b2-tag--ink';
  return <span className={`b2-tag ${cls}`}>{s}</span>;
}

export default function StaffDashboard() {
  const reduce = useReducedMotion();
  const [tab, setTab] = useState<Tab>('candidates');
  const [overview, setOverview] = useState<Overview | null>(null);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [claims, setClaims] = useState<Claim[]>([]);
  const [reports, setReports] = useState<Report[]>([]);
  const [returned, setReturned] = useState<Item[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reportFilter, setReportFilter] = useState<'all' | 'lost' | 'found'>('all');
  const [stamp, setStamp] = useState<Date | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [ov, cand, cl, rep, items] = await Promise.all([
        api.getAdminOverview(),
        api.getAdminCandidates(),
        api.getAdminClaims(),
        api.getAdminReports(),
        api.getAdminItems(true),
      ]);
      setOverview(ov); setCandidates(cand); setClaims(cl); setReports(rep); setReturned(items);
      setStamp(new Date());
    } catch (e: unknown) {
      setError((e instanceof Error && e.message) || 'Could not reach the Back2U API.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const act = async (id: string, fn: () => Promise<unknown>) => {
    setBusy(id);
    try { await fn(); await load(); }
    catch (e: unknown) { setError((e instanceof Error && e.message) || 'That action did not go through.'); }
    finally { setBusy(null); }
  };

  /* ---------------------------------------------------------- derived data */
  const pendingCands = useMemo(() => candidates.filter(c => c.status === 'pending'), [candidates]);
  const uncertainCands = useMemo(() => pendingCands.filter(c => c.similarity_score < UNCERTAIN_BELOW), [pendingCands]);
  // Claims needing STAFF: staff-first claims and disputed finder rejections. Claims still with the
  // finder are listed too (staff can override any undecided claim), after these.
  const pendingClaims = useMemo(() => claims.filter(c => STAFF_ACTION.includes(c.status)), [claims]);
  const openReports = useMemo(() => reports.filter(r => r.status === 'open'), [reports]);

  const funnel = useMemo(() => {
    const lost = reports.filter(r => r.report_type === 'lost').length;
    const found = reports.filter(r => r.report_type === 'found').length;
    const matched = new Set(candidates.map(c => c.match_id)).size;
    const confirmed = candidates.filter(c => c.status === 'accepted').length;
    const claimed = claims.length;
    const approved = claims.filter(c => c.status === 'approved').length;
    const back = returned.length;
    const rows = [
      { k: 'Reports filed', sub: `${lost} lost · ${found} found`, n: lost + found, c: 'var(--b2-aluminium)' },
      { k: 'AI candidates', sub: `${confirmed} confirmed by staff`, n: matched, c: '#a88b57' },
      { k: 'Claims made', sub: `${approved} approved`, n: claimed, c: '#c8899a' },
      { k: 'Returned', sub: 'handed back', n: back, c: '#f0617f' },
    ];
    const max = Math.max(1, ...rows.map(r => r.n));
    const rate = lost > 0 ? Math.round((back / lost) * 100) : 0;
    return { rows, max, rate, lost };
  }, [reports, candidates, claims, returned]);

  const hist = useMemo(() => {
    const bins = Array(10).fill(0);
    candidates.forEach(c => { bins[Math.min(9, Math.max(0, Math.floor(c.similarity_score * 10)))]++; });
    const max = Math.max(1, ...bins);
    const avg = candidates.length ? candidates.reduce((a, c) => a + c.similarity_score, 0) / candidates.length : 0;
    return { bins, max, avg };
  }, [candidates]);

  const cats = useMemo(() => {
    const m = new Map<string, { l: number; f: number }>();
    openReports.forEach(r => {
      const k = prettyName(r.item_category || 'other');
      const v = m.get(k) || { l: 0, f: 0 };
      if (r.report_type === 'lost') v.l++; else v.f++;
      m.set(k, v);
    });
    const rows = Array.from(m.entries()).map(([k, v]) => ({ k, ...v, t: v.l + v.f })).sort((a, b) => b.t - a.t).slice(0, 6);
    const max = Math.max(1, ...rows.map(r => r.t));
    return { rows, max };
  }, [openReports]);

  const feed = useMemo(() => {
    const ev: { t: string; c: string; node: React.ReactNode }[] = [];
    reports.forEach(r => ev.push({ t: r.created_at, c: r.report_type === 'lost' ? 'var(--b2-signal)' : 'var(--b2-ink)', node: <>{r.report_type === 'lost' ? 'Lost' : 'Found'} report filed — <b>{prettyName(r.item_category)}</b>{r.location ? ` at ${splitLocation(r.location).place}` : ''}</> }));
    candidates.forEach(c => ev.push({ t: c.created_at, c: 'var(--b2-brass)', node: <>AI paired <b>{prettyName(c.lost_report?.item_category)}</b> with a found item · <span className="b2-num">{c.similarity_score.toFixed(2)}</span></> }));
    claims.forEach(c => ev.push({ t: c.created_at, c: 'var(--b2-warn)', node: <>Ownership claim on <b>{prettyName(c.report?.item_category)}</b> · {c.status}</> }));
    returned.forEach(i => i.resolved_at && ev.push({ t: i.resolved_at, c: 'var(--b2-ok)', node: <><b>{prettyName(i.item_category)}</b> returned to its owner</> }));
    return ev.filter(e => e.t).sort((a, b) => +new Date(b.t) - +new Date(a.t)).slice(0, 7);
  }, [reports, candidates, claims, returned]);

  const kpis: { tab: Tab; label: string; n: number; sub: string; alert?: boolean }[] = [
    { tab: 'candidates', label: 'Matches to review', n: overview?.pending_matches ?? pendingCands.length, sub: 'AI pairs waiting for a staff decision' },
    { tab: 'uncertain', label: 'Uncertain', n: overview?.uncertain_matches ?? uncertainCands.length, sub: `Score below ${UNCERTAIN_BELOW.toFixed(2)} — look closely`, alert: (overview?.uncertain_matches ?? 0) > 0 },
    { tab: 'claims', label: 'Claims waiting', n: overview?.pending_claims ?? pendingClaims.length, sub: 'Owners asking to collect an item', alert: (overview?.pending_claims ?? 0) > 0 },
    { tab: 'reports', label: 'On the books', n: (overview?.open_lost_reports ?? 0) + (overview?.recently_found ?? 0), sub: `${overview?.open_lost_reports ?? 0} lost · ${overview?.recently_found ?? 0} found, still open` },
    { tab: 'returned', label: 'Returned', n: overview?.returned_items ?? returned.length, sub: 'Items back with their owners' },
  ];

  const tabs: { id: Tab; label: string; n: number }[] = [
    { id: 'candidates', label: 'Matches', n: pendingCands.length },
    { id: 'uncertain', label: 'Uncertain', n: uncertainCands.length },
    { id: 'claims', label: 'Claims', n: pendingClaims.length },
    { id: 'reports', label: 'Open reports', n: openReports.length },
    { id: 'returned', label: 'Returned', n: returned.length },
  ];

  const jump = (t: Tab) => {
    setTab(t);
    document.getElementById('st-queue')?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  };

  const today = new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  const shownReports = openReports.filter(r => reportFilter === 'all' || r.report_type === reportFilter);
  const caseList = tab === 'uncertain' ? uncertainCands : pendingCands;

  return (
    <div className="st">
      {/* ------------------------------------------------------------ header */}
      <header className="b2-container st-head">
        <div>
          <Eyebrow>Staff operations · Front desk</Eyebrow>
          <h1 className="b2-display b2-d1 mt-6">The desk, <em>today.</em></h1>
          <p className="b2-lead mt-6">Every report, AI match and ownership claim on campus — in one place. Review the queue, confirm what belongs together, hand things back.</p>
        </div>
        <div className="st-head__aside">
          <span className="st-head__date">{today}</span>
          <span className="st-live">{stamp ? `Live · synced ${stamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : 'Connecting…'}</span>
          <B2Button variant="ghost" size="sm" onClick={() => { setLoading(true); load(); }} icon={<RefreshCw size={15} />}>Refresh</B2Button>
          <B2Button variant="ghost" size="sm" href="/staff/custody">Custody desk</B2Button>
        </div>
      </header>

      {error && (
        <div className="b2-container">
          <div className="b2-alert" role="alert">
            <AlertCircle size={18} />
            <div><b>Something didn&rsquo;t load.</b><span className="b2-num">{error.slice(0, 240)}</span></div>
          </div>
        </div>
      )}

      {/* --------------------------------------------------------------- KPIs */}
      <section className="b2-container" aria-label="Today at a glance">
        <div className="st-kpis">
          {kpis.map((k, i) => (
            <motion.button
              key={k.tab}
              className="st-kpi"
              data-active={tab === k.tab}
              data-alert={k.alert ? 'true' : undefined}
              onClick={() => jump(k.tab)}
              initial={reduce ? false : { opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: 0.05 * i, ease: [0.16, 1, 0.3, 1] }}
            >
              <span className="st-kpi__top">
                <span className={`b2-label ${k.alert ? 'b2-label--dot' : ''}`}>{k.label}</span>
                <ArrowUpRight size={16} className="st-kpi__go" />
              </span>
              <span className="st-kpi__n">{loading && !overview ? '–' : k.n}</span>
              <span className="st-kpi__sub">{k.sub}</span>
            </motion.button>
          ))}
        </div>
      </section>

      {/* ---------------------------------------------------------- analytics */}
      <section className="b2-container st-grid" aria-label="Dashboard">
        <div className="st-panel st-panel--wide st-panel--dark">
          <div className="st-panel__head">
            <div>
              <span className="b2-label">Recovery pipeline</span>
              <h2 className="st-panel__title mt-2">From <em>lost</em> to back in hand.</h2>
            </div>
          </div>
          <div className="st-funnel">
            {funnel.rows.map((r, i) => (
              <div className="st-funnel__row" key={r.k}>
                <span className="st-funnel__label">{r.k}<small>{r.sub}</small></span>
                <span className="st-funnel__track">
                  <span className="st-funnel__fill" style={cssVars({ '--w': r.n / funnel.max, '--c': r.c, '--d': `${i * 120}ms` })} />
                </span>
                <span className="st-funnel__n">{r.n}</span>
              </div>
            ))}
          </div>
          <div className="st-funnel__foot">
            <div><span className="b2-label">Recovery rate</span><b>{funnel.rate}%</b></div>
            <div><span className="b2-label">Lost reports</span><b>{funnel.lost}</b></div>
            <div><span className="b2-label">Mean AI score</span><b className="b2-num" style={{ fontFamily: 'var(--b2-font-display)' }}>{hist.avg ? hist.avg.toFixed(2) : '—'}</b></div>
          </div>
        </div>

        <div className="st-panel st-panel--narrow">
          <div className="st-panel__head">
            <div>
              <span className="b2-label">Latest activity</span>
              <h2 className="st-panel__title mt-2">What just <em>happened.</em></h2>
            </div>
          </div>
          {feed.length === 0 ? (
            <p className="st-panel__note">Nothing yet. New reports, matches and claims appear here as they come in.</p>
          ) : (
            <ul className="st-feed">
              {feed.map((e, i) => (
                <li key={i}>
                  <span className="st-feed__dot" style={cssVars({ '--c': e.c })} />
                  <span className="st-feed__t">{e.node}</span>
                  <span className="st-feed__when">{ago(e.t)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="st-panel">
          <div className="st-panel__head">
            <div>
              <span className="b2-label">Match confidence</span>
              <h2 className="st-panel__title mt-2">How sure is <em>the model?</em></h2>
            </div>
            <span className="b2-tag">{candidates.length} pairs</span>
          </div>
          <div>
            <div className="st-hist">
              {hist.bins.map((n, i) => (
                <div key={i} className="st-hist__bar"
                  data-band={i / 10 >= STRONG_MATCH ? 'strong' : i / 10 >= AUTO_MATCH ? 'review' : undefined}
                  style={cssVars({ '--h': n / hist.max, '--d': `${i * 50}ms` })}
                  title={`${(i / 10).toFixed(1)}–${((i + 1) / 10).toFixed(1)}: ${n}`}>
                  {n > 0 && <span>{n}</span>}
                </div>
              ))}
              <span className="st-hist__mark" style={cssVars({ '--x': AUTO_MATCH })}><i>Auto-match {AUTO_MATCH.toFixed(2)}</i></span>
            </div>
            <div className="st-hist__axis" style={{ marginTop: 8 }}><span>0.0</span><span>0.5</span><span>1.0</span></div>
          </div>
          <div className="st-legend">
            <span><i style={cssVars({ '--c': 'var(--b2-paper-2)' })} />Weak</span>
            <span><i style={cssVars({ '--c': 'rgba(168,139,87,.45)' })} />Possible</span>
            <span><i style={cssVars({ '--c': 'var(--b2-signal)' })} />Strong (≥ {STRONG_MATCH.toFixed(2)})</span>
          </div>
        </div>

        <div className="st-panel">
          <div className="st-panel__head">
            <div>
              <span className="b2-label">Open by category</span>
              <h2 className="st-panel__title mt-2">What goes <em>missing.</em></h2>
            </div>
            <div className="st-legend">
              <span><i style={cssVars({ '--c': 'var(--b2-signal)' })} />Lost</span>
              <span><i style={cssVars({ '--c': 'var(--b2-ink)' })} />Found</span>
            </div>
          </div>
          {cats.rows.length === 0 ? (
            <p className="st-panel__note">No open reports right now.</p>
          ) : (
            <div className="st-cats">
              {cats.rows.map(r => (
                <div className="st-cat" key={r.k}>
                  <span className="st-cat__name">{r.k}</span>
                  <span className="st-cat__bars">
                    <i className="l" style={cssVars({ '--w': r.l / cats.max })} />
                    <i className="f" style={cssVars({ '--w': r.f / cats.max })} />
                  </span>
                  <span className="st-cat__n">{r.t}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* -------------------------------------------------------------- queue */}
      <section id="st-queue" className="b2-container st-queue" style={{ scrollMarginTop: 80 }}>
        <div className="st-queue__bar">
          <h2 className="st-queue__h">Work queue</h2>
          <div className="b2-seg b2-seg--scroll" role="tablist" aria-label="Queue">
            {tabs.map(t => (
              <button key={t.id} role="tab" aria-selected={tab === t.id} className="b2-seg__b" onClick={() => setTab(t.id)}>
                {tab === t.id && <motion.span layoutId="st-seg" className="b2-seg__pill" transition={reduce ? { duration: 0 } : { type: 'spring', stiffness: 420, damping: 36 }} />}
                {t.label}<span className="st-count">{t.n}</span>
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="st-list">
            <div className="b2-skeleton st-skel" />
            <div className="b2-skeleton st-skel" />
          </div>
        ) : (
          <motion.div key={tab} initial={reduce ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, ease: [0.16, 1, 0.3, 1] }}>
            {/* Candidate matches */}
            {(tab === 'candidates' || tab === 'uncertain') && (
              caseList.length === 0 ? (
                <div className="st-empty">
                  <span className="b2-label">Queue clear</span>
                  <h3>{tab === 'uncertain' ? <>No <em>uncertain</em> pairs.</> : <>Nothing to <em>review.</em></>}</h3>
                  <p>When the AI pairs a lost report with a found item, it lands here for a staff decision.</p>
                </div>
              ) : (
                <div className="st-list">
                  {caseList.map(m => {
                    const strong = m.similarity_score >= STRONG_MATCH;
                    return (
                      <article className="st-case" key={m.match_id}>
                        <div className="st-case__pair">
                          {([['Lost report', m.lost_report, 'b2-label--dot'], ['Found item', m.found_report, '']] as const).map(([lbl, s, dot]) => (
                            <div className="st-side" key={lbl}>
                              <Plate ref_={s?.image_reference} alt={`${lbl}: ${prettyName(s?.item_category)}`} className="st-side__plate" />
                              <div className="st-side__body">
                                <span className={`b2-label ${dot}`}>{lbl}</span>
                                <h3 className="st-side__name">{prettyName(s?.item_category)}</h3>
                                <p className="st-side__desc">{s?.description || 'No description given.'}</p>
                              </div>
                            </div>
                          ))}
                        </div>
                        <div className="st-case__verdict">
                          <div className="b2-score" style={{ marginTop: 0 }}>
                            <span className="b2-label">Similarity score</span>
                            <span className="st-case__score">{m.similarity_score.toFixed(2)}</span>
                            <div className="b2-score__track">
                              <span className="b2-score__fill" data-strong={strong} style={cssVars({ '--s': m.similarity_score })} />
                              <span className="b2-score__mark" style={{ left: `${AUTO_MATCH * 100}%` }} />
                            </div>
                            <span><span className={`b2-tag ${strong ? 'b2-tag--signal' : 'b2-tag--brass'}`}>{strong ? 'Strong match' : 'Needs a closer look'}</span></span>
                          </div>
                          <div className="st-case__actions">
                            <B2Button size="sm" disabled={busy === m.match_id} onClick={() => act(m.match_id, () => api.updateAdminCandidate(m.match_id, 'accepted'))} icon={<Check size={15} />}>Same item — accept</B2Button>
                            <B2Button size="sm" variant="ghost" disabled={busy === m.match_id} onClick={() => act(m.match_id, () => api.updateAdminCandidate(m.match_id, 'rejected'))} icon={<X size={15} />}>Not the same</B2Button>
                          </div>
                          <div className="st-case__meta"><span>{m.match_id}</span><span>{ago(m.created_at)}</span></div>
                        </div>
                      </article>
                    );
                  })}
                </div>
              )
            )}

            {/* Claims */}
            {tab === 'claims' && (
              claims.length === 0 ? (
                <div className="st-empty">
                  <span className="b2-label">Queue clear</span>
                  <h3>No <em>claims</em> yet.</h3>
                  <p>When an owner says &ldquo;that&rsquo;s mine&rdquo; and describes how they can prove it, the claim appears here.</p>
                </div>
              ) : (
                <div className="st-list">
                  {[...pendingClaims, ...claims.filter(c => !STAFF_ACTION.includes(c.status))].map(c => (
                    <article className="st-claim" key={c.claim_id}>
                      <Plate ref_={c.report?.image_reference} alt={prettyName(c.report?.item_category)} className="st-claim__plate" />
                      <div className="st-claim__body">
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                          <StatusTag status={c.status} />
                          <span className="b2-label">{CLAIM_LABEL[c.status] ?? c.status} · {fmtDate(c.created_at)}</span>
                        </div>
                        <h3 className="st-side__name">{prettyName(c.report?.item_category)}</h3>
                        <span className="b2-label b2-label--brass">Ownership evidence</span>
                        <p className="st-proof">&ldquo;{c.proof_text || 'No proof given.'}&rdquo;</p>
                        {!!c.history?.length && (
                          <ol className="st-history" aria-label="Claim history">
                            {c.history.map((h, i) => (
                              <li key={i} className="b2-label">{fmtDate(h.at)} · {h.by}: {CLAIM_LABEL[h.to] ?? h.to}{h.note ? ` (“${h.note}”)` : ''}</li>
                            ))}
                          </ol>
                        )}
                      </div>
                      <div className="st-claim__side">
                        <span className="b2-label">Claimant</span>
                        <span className="b2-num" style={{ fontSize: '0.8rem', wordBreak: 'break-all' }}>{c.claimer_user_id}</span>
                        {STAFF_DECIDABLE.includes(c.status) ? (
                          <>
                            <B2Button size="sm" disabled={busy === c.claim_id} onClick={() => act(c.claim_id, () => api.updateAdminClaim(c.claim_id, 'approved'))} icon={<Check size={15} />}>Approve &amp; return</B2Button>
                            <B2Button size="sm" variant="ghost" disabled={busy === c.claim_id} onClick={() => act(c.claim_id, () => api.updateAdminClaim(c.claim_id, 'denied'))} icon={<X size={15} />}>Deny</B2Button>
                          </>
                        ) : <p className="st-panel__note">Decision recorded.</p>}
                      </div>
                    </article>
                  ))}
                </div>
              )
            )}

            {/* Open reports */}
            {tab === 'reports' && (
              <>
                <div className="b2-seg" role="tablist" aria-label="Report type" style={{ marginBottom: 24 }}>
                  {(['all', 'lost', 'found'] as const).map(f => (
                    <button key={f} role="tab" aria-selected={reportFilter === f} className="b2-seg__b" onClick={() => setReportFilter(f)} style={{ textTransform: 'capitalize' }}>
                      {reportFilter === f && <motion.span layoutId="st-seg2" className="b2-seg__pill" transition={reduce ? { duration: 0 } : { type: 'spring', stiffness: 420, damping: 36 }} />}
                      {f}
                    </button>
                  ))}
                </div>
                {shownReports.length === 0 ? (
                  <div className="st-empty"><span className="b2-label">Nothing open</span><h3>The books are <em>clear.</em></h3></div>
                ) : (
                  <div className="st-ledger-wrap">
                    <table className="st-ledger">
                      <thead><tr><th /><th>Item</th><th>Type</th><th className="st-hide-sm">Where</th><th className="st-hide-sm">Filed</th><th>Status</th></tr></thead>
                      <tbody>
                        {shownReports.map(r => (
                          <tr key={r.report_id}>
                            <td style={{ width: 64 }}><Plate ref_={r.image_reference} alt={prettyName(r.item_category)} className="st-ledger__thumb" /></td>
                            <td><div className="st-ledger__name">{prettyName(r.item_category)}</div><div className="st-ledger__desc">{r.description || '—'}</div></td>
                            <td><span className={`b2-tag ${r.report_type === 'lost' ? 'b2-tag--signal' : 'b2-tag--ink'}`}>{r.report_type}</span></td>
                            <td className="st-hide-sm">{splitLocation(r.location).place}</td>
                            <td className="st-hide-sm"><span className="b2-num">{fmtDate(r.created_at)}</span></td>
                            <td><StatusTag status={r.status} /></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}

            {/* Returned */}
            {tab === 'returned' && (
              returned.length === 0 ? (
                <div className="st-empty">
                  <span className="b2-label">Nothing yet</span>
                  <h3>The first <em>reunion</em> is coming.</h3>
                  <p>Items appear here once a claim is approved and the owner has them back.</p>
                </div>
              ) : (
                <div className="st-ledger-wrap">
                  <table className="st-ledger">
                    <thead><tr><th>Item</th><th className="st-hide-sm">Reference</th><th>Logged</th><th>Returned</th></tr></thead>
                    <tbody>
                      {returned.map(i => (
                        <tr key={i.item_instance_id}>
                          <td><div className="st-ledger__name">{prettyName(i.item_category)}</div><div className="st-ledger__desc">{i.description || '—'}</div></td>
                          <td className="st-hide-sm"><span className="b2-num">{i.item_instance_id}</span></td>
                          <td><span className="b2-num">{fmtDate(i.created_at)}</span></td>
                          <td><span className="b2-tag b2-tag--ok">{fmtDate(i.resolved_at)}</span></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}
          </motion.div>
        )}
      </section>
    </div>
  );
}
