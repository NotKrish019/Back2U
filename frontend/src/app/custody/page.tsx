'use client';

import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Check, RefreshCw } from 'lucide-react';
import { custodyApi as api, CustodyItem } from '@/services/custodyApi';
import { B2Button, Eyebrow, SafeImg, prettyName, resolveImage } from '@/components/brand/primitives';
import { CUSTODY_STATES, custodyActions, custodyCopy } from '@/lib/custody';
import { useViewerRoles } from '@/lib/useViewerRoles';
import '@/styles/custody.css';

const when = (s?: string | null) => (s ? new Date(s).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '—');

/** The signed-in person's found items and where each one physically is (any role). */
export default function MyHandoversPage() {
  const { roles, loading: rolesLoading } = useViewerRoles();
  const [items, setItems] = useState<CustodyItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [office, setOffice] = useState<Record<string, string>>({});
  const [open, setOpen] = useState<Record<string, boolean>>({});

  const load = useCallback(async () => {
    setError(null);
    try { setItems(await api.getMyCustody()); }
    catch (e) {
      const m = e instanceof Error ? e.message : '';
      setError(/migration|not enabled/i.test(m) ? 'Hand-over tracking is not switched on yet on this server.'
        : /not authenticated|invalid authentication/i.test(m) ? 'Log in to see your hand-overs.' : "We couldn't load your hand-overs.");
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { if (!rolesLoading && roles.signedIn) load(); else if (!rolesLoading) setLoading(false); }, [rolesLoading, roles.signedIn, load]);

  const move = async (reportId: string, to: string) => {
    setBusy(reportId + to);
    setError(null);
    try {
      await api.moveCustody(reportId, { to_state: to, office: to === 'HANDED_OVER' ? (office[reportId] || '').trim() || undefined : undefined });
      await load();
    } catch (e) {
      const m = e instanceof Error ? e.message : '';
      setError(m && m.length < 240 && !/[<{]/.test(m) ? m : "That didn't go through. Please try again.");
    } finally { setBusy(null); }
  };

  if (rolesLoading || loading) return <div className="b2-page b2-container pt-24"><span className="b2-label">Loading your hand-overs…</span></div>;
  if (!roles.signedIn) {
    return (
      <div className="b2-page"><div className="b2-container b2-empty" style={{ paddingTop: 96 }}>
        <span className="b2-label">Hand-overs</span>
        <h1 className="b2-display b2-d2">Log in to see <em>your hand-overs.</em></h1>
        <B2Button href="/login">Log in</B2Button>
      </div></div>
    );
  }

  return (
    <div className="b2-page">
      <header className="b2-container b2-pagehead">
        <Eyebrow>{roles.campusStaff ? 'Campus staff · ' : ''}Items you found</Eyebrow>
        <h1 className="b2-display b2-d1 mt-6">Where each item <em>is now.</em></h1>
        <p className="b2-lead mt-6">Record when you hand an item to the Lost &amp; Found office. It shows as received once the office confirms it has the item.</p>
        <div className="flex flex-wrap gap-3 mt-6">
          {(roles.campusStaff || roles.moderator) && <B2Button href="/campus/report">Report an item found on campus</B2Button>}
          <B2Button variant="ghost" size="sm" onClick={() => { setLoading(true); load(); }} icon={<RefreshCw size={15} />}>Refresh</B2Button>
        </div>
      </header>

      <section className="b2-container">
        {error && <div className="b2-alert" role="alert"><AlertCircle size={18} /><div><b>{error}</b></div></div>}
        {!error && items.length === 0 && (
          <div className="b2-empty"><span className="b2-label">Nothing yet</span><p className="b2-body">Found items you report appear here.</p></div>
        )}
        <ul className="b2-custody">
          {items.map(({ report, custody }) => {
            const img = resolveImage(report.image_reference);
            const copy = custodyCopy(custody?.state);
            const actions = custody ? custodyActions(custody.state, { asFinder: true, moderator: false })
              .filter((a) => custody.allowed_moves.includes(a.to)) : [];
            return (
              <li key={report.report_id} className="b2-custody__item">
                <div className="b2-custody__media b2-plate">
                  {img.src ? <SafeImg src={img.src} alt={prettyName(report.item_category)} /> : <span className="b2-noimg">No photo</span>}
                </div>
                <div className="b2-custody__body">
                  <div className="b2-custody__top">
                    <h2 className="b2-custody__title">{prettyName(report.item_category)}</h2>
                    <span className="b2-num b2-custody__ref">{report.report_id}</span>
                  </div>
                  <p className="b2-custody__meta">{report.location || 'No location'} · filed {when(report.created_at)}</p>
                  {!custody || !copy ? (
                    <p className="b2-custody__note">Hand-over tracking started after this report was filed.</p>
                  ) : (
                    <>
                      <ol className="b2-custody__steps" aria-label={`Custody: ${copy.label}`}>
                        {CUSTODY_STATES.map((s) => {
                          const c = custodyCopy(s)!;
                          return <li key={s} data-done={c.step <= copy.step} data-current={s === custody.state}>{c.label}</li>;
                        })}
                      </ol>
                      <div className={`b2-compare__status b2-compare__status--${copy.tone === 'ok' || copy.tone === 'done' ? 'ok' : 'pending'}`} role="status">
                        <span className="b2-label">{copy.tone === 'ok' || copy.tone === 'done' ? <Check size={13} /> : null}{copy.label}</span>
                        <p>{copy.finder}{custody.received_at ? ` Received ${when(custody.received_at)}${custody.office ? ` at ${custody.office}` : ''}.` : ''}</p>
                      </div>
                      {actions.length > 0 && (
                        <div className="b2-custody__actions">
                          {actions.some((a) => a.to === 'HANDED_OVER') && (
                            <input className="b2-input" aria-label="Office or desk (optional)" placeholder="Office or desk (optional)" maxLength={120}
                                   value={office[report.report_id] || ''} onChange={(e) => setOffice((o) => ({ ...o, [report.report_id]: e.target.value }))} />
                          )}
                          {actions.map((a) => (
                            <B2Button key={a.to} variant={a.tone} size="sm" disabled={busy !== null}
                                      onClick={() => move(report.report_id, a.to)}>
                              {busy === report.report_id + a.to ? 'Saving' : a.label}
                            </B2Button>
                          ))}
                        </div>
                      )}
                      {custody.history && custody.history.length > 0 && (
                        <details className="b2-custody__history" open={!!open[report.report_id]}
                                 onToggle={(e) => setOpen((o) => ({ ...o, [report.report_id]: (e.target as HTMLDetailsElement).open }))}>
                          <summary>History ({custody.history.length})</summary>
                          <ol>
                            {custody.history.map((h, i) => (
                              <li key={i}><span className="b2-num">{when(h.created_at)}</span>{' '}
                                {custodyCopy(h.to_state)?.label ?? h.to_state}
                                {h.actor_role === 'moderator' ? ' · by Lost & Found' : ' · by you'}
                                {h.office ? ` · ${h.office}` : ''}{h.note ? ` · “${h.note}”` : ''}</li>
                            ))}
                          </ol>
                        </details>
                      )}
                    </>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
