"use client";

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { AlertCircle, ArrowLeft, RefreshCw, UserPlus } from 'lucide-react';
import { custodyApi as api, CampusStaffOut, CustodyItem } from '@/services/custodyApi';
import { B2Button, Eyebrow, SafeImg, prettyName, resolveImage } from '@/components/brand/primitives';
import { CUSTODY_STATES, CustodyState, custodyActions, custodyCopy } from '@/lib/custody';
import '../staff.css';
import '@/styles/custody.css';

const when = (s?: string | null) => (s ? new Date(s).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '—');
const safe = (e: unknown, fallback: string) => {
  const m = e instanceof Error ? e.message : '';
  return m && m.length < 240 && !/[<{]|traceback/i.test(m) ? m : fallback;
};

/** Lost & Found office: confirm physical receipt and return, and authorise campus staff reporters.
 *  Rendered inside the staff layout (AdminGate); every action is re-checked by the backend. */
export default function CustodyDesk() {
  const [filter, setFilter] = useState<CustodyState | 'ALL'>('HANDED_OVER');
  const [items, setItems] = useState<CustodyItem[]>([]);
  const [staff, setStaff] = useState<CampusStaffOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [offices, setOffices] = useState<Record<string, string>>({});
  const [grant, setGrant] = useState({ email: '', note: '' });
  const [grantMsg, setGrantMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [queue, people] = await Promise.all([
        api.getAdminCustody(filter === 'ALL' ? undefined : filter),
        api.getCampusStaff(),
      ]);
      setItems(queue); setStaff(people);
    } catch (e) {
      setError(safe(e, 'Could not load the custody desk.'));
    } finally { setLoading(false); }
  }, [filter]);

  useEffect(() => { setLoading(true); load(); }, [load]);

  const move = async (rid: string, to: string, noteRequired: boolean) => {
    const note = (notes[rid] || '').trim();
    if (noteRequired && !note) { setError('Add a short note explaining why the item was not received.'); return; }
    setBusy(rid + to); setError(null);
    try {
      await api.moveCustody(rid, { to_state: to, note: note || undefined,
                                   office: to === 'RECEIVED_BY_OFFICE' ? (offices[rid] || '').trim() || undefined : undefined });
      setNotes((n) => ({ ...n, [rid]: '' }));
      await load();
    } catch (e) { setError(safe(e, 'That action did not go through.')); }
    finally { setBusy(null); }
  };

  const doGrant = async () => {
    setGrantMsg(null);
    if (!grant.email.trim() || grant.note.trim().length < 3) { setGrantMsg('Enter the account email and how you verified the employee.'); return; }
    setBusy('grant');
    try {
      await api.grantCampusStaff(grant.email.trim(), grant.note.trim());
      setGrant({ email: '', note: '' }); setGrantMsg('Campus staff access granted.');
      await load();
    } catch (e) { setGrantMsg(safe(e, 'Could not grant access.')); }
    finally { setBusy(null); }
  };

  const revoke = async (p: CampusStaffOut) => {
    if (!window.confirm(`Remove campus staff access for ${p.email || p.user_id}?`)) return;
    setBusy('revoke' + p.user_id);
    try { await api.revokeCampusStaff(p.user_id); await load(); }
    catch (e) { setError(safe(e, 'Could not remove access.')); }
    finally { setBusy(null); }
  };

  return (
    <div className="st">
      <header className="b2-container st-head">
        <div>
          <Link href="/staff" className="b2-back"><ArrowLeft size={16} /> Staff dashboard</Link>
          <Eyebrow className="mt-6">Lost &amp; Found office · Custody</Eyebrow>
          <h1 className="b2-display b2-d1 mt-6">Who has <em>the item?</em></h1>
          <p className="b2-lead mt-6">A finder saying &ldquo;I handed it over&rdquo; is not proof. Confirm receipt only when the item is physically here, and record the return only after the owner&rsquo;s claim is approved.</p>
        </div>
        <div className="st-head__aside">
          <B2Button variant="ghost" size="sm" onClick={() => { setLoading(true); load(); }} icon={<RefreshCw size={15} />}>Refresh</B2Button>
        </div>
      </header>

      {error && <div className="b2-container"><div className="b2-alert" role="alert"><AlertCircle size={18} /><div><b>{error}</b></div></div></div>}

      <section className="b2-container" aria-label="Custody queue">
        <div className="b2-custody__filters" role="tablist" aria-label="Filter by custody state">
          {(['HANDED_OVER', 'WITH_FINDER', 'RECEIVED_BY_OFFICE', 'RETURNED_TO_OWNER', 'ALL'] as const).map((s) => (
            <button key={s} role="tab" aria-selected={filter === s} className="b2-tag" data-active={filter === s} onClick={() => setFilter(s)}>
              {s === 'ALL' ? 'All' : custodyCopy(s)!.label}
            </button>
          ))}
        </div>
        {loading ? <p className="b2-label mt-6">Loading…</p> : items.length === 0 ? (
          <p className="st-panel__note mt-6">Nothing in this queue.</p>
        ) : (
          <ul className="b2-custody">
            {items.map(({ report, custody }) => {
              if (!custody) return null;
              const img = resolveImage(report.image_reference);
              const copy = custodyCopy(custody.state);
              const actions = custodyActions(custody.state, { asFinder: false, moderator: true })
                .filter((a) => custody.allowed_moves.includes(a.to));
              const rid = report.report_id;
              return (
                <li key={rid} className="b2-custody__item">
                  <div className="b2-custody__media b2-plate">
                    {img.src ? <SafeImg src={img.src} alt={prettyName(report.item_category)} /> : <span className="b2-noimg">No photo</span>}
                  </div>
                  <div className="b2-custody__body">
                    <div className="b2-custody__top">
                      <h2 className="b2-custody__title">{prettyName(report.item_category)}</h2>
                      <span className="b2-num b2-custody__ref">{rid}</span>
                    </div>
                    <p className="b2-custody__meta">
                      {report.location || 'No location'} · found {when(custody.discovered_at || report.created_at)} ·
                      reported by {custody.reporter_role === 'campus_staff' ? 'campus staff' : custody.reporter_role} · report {report.status}
                    </p>
                    <p className="b2-custody__meta"><b>{copy?.label}</b>{custody.office ? ` · ${custody.office}` : ''}
                      {custody.received_at ? ` · received ${when(custody.received_at)}` : ''}
                      {custody.returned_at ? ` · returned ${when(custody.returned_at)}` : ''}</p>
                    {report.description && <p className="b2-custody__note">{report.description}</p>}
                    {actions.length > 0 && (
                      <div className="b2-custody__actions">
                        {actions.some((a) => a.to === 'RECEIVED_BY_OFFICE') && (
                          <input className="b2-input" aria-label="Receiving office" placeholder="Receiving office (optional)" maxLength={120}
                                 value={offices[rid] || ''} onChange={(e) => setOffices((o) => ({ ...o, [rid]: e.target.value }))} />
                        )}
                        <input className="b2-input" aria-label="Note" placeholder="Note (shelf, reason, ID checked …)" maxLength={500}
                               value={notes[rid] || ''} onChange={(e) => setNotes((n) => ({ ...n, [rid]: e.target.value }))} />
                        {actions.map((a) => {
                          const blocked = a.needsApprovedClaim && custody.has_approved_claim === false;
                          return (
                            <B2Button key={a.to} size="sm" variant={a.tone} disabled={busy !== null || blocked}
                                      onClick={() => move(rid, a.to, a.noteRequired)}>
                              {busy === rid + a.to ? 'Saving' : a.label}
                            </B2Button>
                          );
                        })}
                        {actions.some((a) => a.needsApprovedClaim) && custody.has_approved_claim === false && (
                          <span className="b2-custody__note">Waiting for an approved ownership claim.</span>
                        )}
                      </div>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="b2-container mt-16" aria-labelledby="cs-title">
        <Eyebrow>Accounts</Eyebrow>
        <h2 id="cs-title" className="b2-display b2-d2 mt-4">Campus staff <em>reporters.</em></h2>
        <p className="b2-lead mt-4">Employees (cleaners, security, maintenance, faculty) can report found items once you enable their account. They sign in to Back2U once first. Check their staff ID in person; this does not give them any moderator rights.</p>
        <div className="b2-custody__grant mt-6">
          <input className="b2-input" type="email" aria-label="Account email" placeholder="Account email" value={grant.email}
                 onChange={(e) => setGrant((g) => ({ ...g, email: e.target.value }))} />
          <input className="b2-input" aria-label="How you verified them" placeholder="How you verified them (e.g. staff ID card seen at desk)" maxLength={300}
                 value={grant.note} onChange={(e) => setGrant((g) => ({ ...g, note: e.target.value }))} />
          <B2Button size="sm" onClick={doGrant} disabled={busy !== null} icon={<UserPlus size={15} />}>Enable</B2Button>
        </div>
        {grantMsg && <p className="b2-custody__note mt-4" role="status">{grantMsg}</p>}
        <ul className="b2-custody__staff mt-6">
          {staff.length === 0 && <li className="st-panel__note">No campus staff reporters yet.</li>}
          {staff.map((p) => (
            <li key={p.user_id}>
              <span><b>{p.display_name || p.email || p.user_id}</b>{p.email && p.display_name ? ` · ${p.email}` : ''}</span>
              <span className="b2-custody__meta">since {when(p.granted_at)}{p.verification_note ? ` · ${p.verification_note}` : ''}</span>
              <B2Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => revoke(p)}>Remove</B2Button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
