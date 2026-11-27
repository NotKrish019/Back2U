'use client';

import { Suspense, useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { AlertCircle, Check, Mail, Phone, ShieldCheck, X } from 'lucide-react';
import { api, ClaimView, SupportContact } from '@/services/api';
import { B2Button, Eyebrow, SafeImg, prettyName, resolveImage } from '@/components/brand/primitives';
import { claimStatusCopy, finderStatusLabel } from '@/lib/claimMessages';
import { CONSENT_TEXT, ContactDraft, validateContact } from '@/lib/claimForm';
import { useSignedInUser } from '@/lib/useSignedInUser';
import SharedContactCard from '@/components/SharedContactCard';

const when = (iso?: string | null) => (iso ? new Date(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z').toLocaleString() : '');

function Thumb({ ref_, alt }: { ref_?: string | null; alt: string }) {
  const { src, blurred } = resolveImage(ref_ ?? null);
  return (
    <div className={`b2-plate b2-claimcard__thumb ${blurred ? 'b2-plate--blur' : ''}`}>
      {src ? <SafeImg src={src} alt={alt} /> : <span className="b2-noimg">No photo</span>}
    </div>
  );
}

function StaffContact({ s }: { s: SupportContact | null }) {
  if (!s || !s.configured) {
    return <p>Please contact your university&rsquo;s Lost and Found office for further assistance and review.</p>;
  }
  return (
    <div className="b2-claimcard__contact">
      <span className="b2-label">Contact university staff</span>
      {s.office_name && <b>{s.office_name}</b>}
      {s.email && <a className="b2-link" href={`mailto:${s.email}`}><Mail size={14} /> {s.email}</a>}
      {s.phone && <a className="b2-link" href={`tel:${s.phone.replace(/[^+0-9]/g, '')}`}><Phone size={14} /> {s.phone}</a>}
      {s.url && <a className="b2-link" href={s.url} target="_blank" rel="noreferrer">{s.url}</a>}
    </div>
  );
}

/* ---------------------------------------------------------------- finder side */
function IncomingClaim({ c, highlight, onChange }: { c: ClaimView; highlight: boolean; onChange: (v: ClaimView) => void }) {
  const [mode, setMode] = useState<'idle' | 'rejecting'>('idle');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<ContactDraft>({ name: '', email: '', phone: '', instructions: '', consent: false });
  const [fieldErr, setFieldErr] = useState<Partial<Record<keyof ContactDraft, string>>>({});
  const run = async (fn: () => Promise<ClaimView>) => {
    setBusy(true); setError(null);
    try { onChange(await fn()); setMode('idle'); } catch (e) { setError(e instanceof Error ? e.message : 'Something went wrong.'); }
    finally { setBusy(false); }
  };
  const submitContact = () => {
    const errs = validateContact(draft);
    setFieldErr(errs);
    if (Object.keys(errs).length) return;
    run(() => api.shareContact(c.claim_id, { name: draft.name.trim(), email: draft.email.trim() || undefined,
      phone: draft.phone.trim() || undefined, instructions: draft.instructions.trim() || undefined, consent: true }));
  };
  const set = (k: keyof ContactDraft) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setDraft((d) => ({ ...d, [k]: k === 'consent' ? (e.target as HTMLInputElement).checked : e.target.value }));

  return (
    <article id={`claim-${c.claim_id}`} className="b2-claimcard" data-highlight={highlight || undefined}>
      <div className="b2-claimcard__media">
        <Thumb ref_={c.found_report?.image_reference} alt={`Your found ${prettyName(c.item_category)}`} />
        {c.lost_report && <Thumb ref_={c.lost_report.image_reference} alt="The claimant's lost-item photo" />}
      </div>
      <div className="b2-claimcard__body">
        <span className="b2-label">{finderStatusLabel(c.status)} · {when(c.created_at)}</span>
        <h3 className="b2-display b2-d3" style={{ textTransform: 'capitalize' }}>Claim on your {prettyName(c.item_category)}</h3>
        <dl className="b2-spec">
          <div><dt className="b2-label">Their proof of ownership</dt><dd>{c.proof_text}</dd></div>
          {c.lost_report && <div><dt className="b2-label">Their lost report</dt><dd>{[prettyName(c.lost_report.item_category), c.lost_report.description, c.lost_report.location?.split('(')[0]].filter(Boolean).join(' · ')}</dd></div>}
          <div><dt className="b2-label">Your report</dt><dd className="b2-num">{c.report_id}</dd></div>
        </dl>
        {error && <div className="b2-alert" role="alert"><AlertCircle size={18} /><div><b>{error}</b></div></div>}

        {c.can_decide && mode === 'idle' && (
          <div className="b2-claimcard__actions">
            <B2Button onClick={() => run(() => api.acceptClaim(c.claim_id))} disabled={busy} icon={<Check size={16} />}>Accept claim</B2Button>
            <B2Button variant="ghost" onClick={() => setMode('rejecting')} disabled={busy} icon={<X size={16} />}>Reject claim</B2Button>
          </div>
        )}
        {c.can_decide && mode === 'rejecting' && (
          <div className="b2-claimcard__confirm" role="group" aria-label="Confirm rejection">
            <p><b>Reject this claim?</b> The claimant will be told you did not recognise it as a match, and pointed to university staff.</p>
            <label className="b2-field">
              <span className="b2-field__label">Reason <span className="b2-field__hint">Optional, shown to the claimant</span></span>
              <textarea value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} placeholder="e.g. The sticker described isn't on this wallet." />
            </label>
            <div className="b2-claimcard__actions">
              <B2Button onClick={() => run(() => api.rejectClaim(c.claim_id, reason.trim()))} disabled={busy}>Confirm rejection</B2Button>
              <B2Button variant="ghost" onClick={() => setMode('idle')} disabled={busy}>Cancel</B2Button>
            </div>
          </div>
        )}
        {c.needs_contact && (
          <form className="b2-claimcard__form" onSubmit={(e) => { e.preventDefault(); submitContact(); }} noValidate>
            <h4 className="b2-display">Claim accepted. Share your contact details.</h4>
            <p>Please provide the contact information you are comfortable sharing so the owner can contact you to arrange the return of the item. Only this claimant (and university staff) will see it; your account details are never shared automatically.</p>
            {([['name', 'Contact name', 'text', 'name'], ['email', 'Contact email', 'email', 'email'], ['phone', 'Contact phone', 'tel', 'tel']] as const).map(([k, label, type, auto]) => (
              <label key={k} className="b2-field" data-invalid={fieldErr[k] ? 'true' : undefined}>
                <span className="b2-field__label">{label}{k === 'name' ? <span className="b2-field__hint">Required</span> : <span className="b2-field__hint">Email or phone</span>}</span>
                <input className="b2-input" type={type} autoComplete={auto} value={draft[k]} onChange={set(k)} />
                {fieldErr[k] && <span className="b2-field__error">{fieldErr[k]}</span>}
              </label>
            ))}
            <label className="b2-field" data-invalid={fieldErr.instructions ? 'true' : undefined}>
              <span className="b2-field__label">Additional instructions <span className="b2-field__hint">Optional</span></span>
              <textarea value={draft.instructions} maxLength={500} onChange={set('instructions')} placeholder="e.g. Library front desk, weekdays after 4 pm" />
              {fieldErr.instructions && <span className="b2-field__error">{fieldErr.instructions}</span>}
            </label>
            <label className="b2-claimcard__consent" data-invalid={fieldErr.consent ? 'true' : undefined}>
              <input type="checkbox" checked={draft.consent} onChange={set('consent')} />
              <span>{CONSENT_TEXT}</span>
            </label>
            {fieldErr.consent && <span className="b2-field__error">{fieldErr.consent}</span>}
            <div className="b2-claimcard__actions"><B2Button type="submit" disabled={busy}>Share contact details</B2Button></div>
          </form>
        )}
        {c.contact_shared && (
          <>
            <p className="b2-claimcard__ok"><Check size={16} /> Your contact details were shared with the claimant.</p>
            <SharedContactCard claimId={c.claim_id} />
          </>
        )}
      </div>
    </article>
  );
}

/* ---------------------------------------------------------------- claimant side */
function MyClaim({ c, highlight, support, onChange }: { c: ClaimView; highlight: boolean; support: SupportContact | null; onChange: (v: ClaimView) => void }) {
  const copy = claimStatusCopy(c.status);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const askStaff = async () => {
    setBusy(true); setError(null);
    try { onChange(await api.askStaffReview(c.claim_id)); } catch (e) { setError(e instanceof Error ? e.message : 'Something went wrong.'); }
    finally { setBusy(false); }
  };
  return (
    <article id={`claim-${c.claim_id}`} className="b2-claimcard" data-highlight={highlight || undefined}>
      <div className="b2-claimcard__body">
        <span className="b2-label">Submitted {when(c.created_at)}</span>
        <h3 className="b2-display b2-d3" style={{ textTransform: 'capitalize' }}>Your claim on a {prettyName(c.item_category)}</h3>
        <div className={`b2-compare__status b2-compare__status--${copy.tone}`} role="status">
          <span className="b2-label">{copy.label}</span>
          <p>{copy.body}</p>
        </div>
        {c.status === 'finder_rejected' && c.finder_reason && <p><b>The finder said:</b> {c.finder_reason}</p>}
        {(c.status === 'finder_rejected' || c.status === 'staff_review') && <StaffContact s={support} />}
        {c.can_ask_staff && <div className="b2-claimcard__actions"><B2Button onClick={askStaff} disabled={busy}>Ask staff to review my claim</B2Button></div>}
        {c.contact_shared && <SharedContactCard claimId={c.claim_id} />}
        {error && <div className="b2-alert" role="alert"><AlertCircle size={18} /><div><b>{error}</b></div></div>}
        <dl className="b2-spec">
          <div><dt className="b2-label">Your proof</dt><dd>{c.proof_text}</dd></div>
          <div><dt className="b2-label">Item</dt><dd><Link className="b2-link" href={`/item/${c.report_id}/compare`}>{c.report_id}</Link></dd></div>
        </dl>
      </div>
    </article>
  );
}

function ClaimsContent() {
  const focus = useSearchParams().get('claim');
  const { user, loading } = useSignedInUser();
  const [incoming, setIncoming] = useState<ClaimView[] | null>(null);
  const [mine, setMine] = useState<ClaimView[] | null>(null);
  const [support, setSupport] = useState<SupportContact | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [i, m] = await Promise.all([api.getIncomingClaims(), api.getMyClaims()]);
      setIncoming(i); setMine(m); setError(null);
    } catch (e) { setError(e instanceof Error ? e.message : 'Claims could not be loaded.'); }
  }, []);
  useEffect(() => { if (user) load(); }, [user, load]);
  useEffect(() => { api.getSupportContact().then(setSupport).catch(() => setSupport(null)); }, []);
  useEffect(() => {
    if (focus && (incoming || mine)) document.getElementById(`claim-${focus}`)?.scrollIntoView({ block: 'center' });
  }, [focus, incoming, mine]);

  const replace = (list: 'in' | 'mine') => (v: ClaimView) =>
    (list === 'in' ? setIncoming : setMine)((xs) => (xs || []).map((x) => (x.claim_id === v.claim_id ? v : x)));

  if (!loading && !user) {
    return <div className="b2-container b2-empty" style={{ paddingTop: 96 }}><span className="b2-label">Claims</span><h1 className="b2-display b2-d2">Log in to see your claims.</h1><B2Button href="/login">Log in</B2Button></div>;
  }
  const toReview = (incoming || []).filter((c) => c.can_decide || c.needs_contact).length;
  return (
    <div className="b2-page">
      <header className="b2-container b2-pagehead">
        <Eyebrow>Ownership claims</Eyebrow>
        <h1 className="b2-display b2-d2 mt-4">Claims</h1>
        <p className="b2-lead mt-4">When someone claims an item you found, you review it first. A claim is never proof of return: handing the item back is a separate step that staff record.</p>
      </header>
      {error && <div className="b2-container"><div className="b2-alert" role="alert"><AlertCircle size={18} /><div><b>{error}</b></div></div></div>}

      <section className="b2-container b2-claims" aria-labelledby="h-incoming">
        <h2 id="h-incoming" className="b2-display b2-d3">Claims on items you found {toReview > 0 && <span className="b2-tag b2-tag--signal">{toReview} need{toReview === 1 ? 's' : ''} you</span>}</h2>
        {incoming === null ? <p role="status">Loading…</p> : incoming.length === 0
          ? <p className="b2-body">No one has claimed an item you reported yet.</p>
          : incoming.map((c) => <IncomingClaim key={c.claim_id} c={c} highlight={c.claim_id === focus} onChange={replace('in')} />)}
      </section>

      <section className="b2-container b2-claims" aria-labelledby="h-mine">
        <h2 id="h-mine" className="b2-display b2-d3">Your claims</h2>
        {mine === null ? <p role="status">Loading…</p> : mine.length === 0
          ? <p className="b2-body">You haven&rsquo;t claimed anything. Open a found item and choose &ldquo;This might be mine&rdquo;.</p>
          : mine.map((c) => <MyClaim key={c.claim_id} c={c} highlight={c.claim_id === focus} support={support} onChange={replace('mine')} />)}
      </section>
      <p className="b2-container b2-potential__note"><ShieldCheck size={16} />Proof is only visible to the finder of that item and university staff. Contact details are only shared when the finder agrees.</p>
    </div>
  );
}

export default function ClaimsPage() {
  return <Suspense fallback={<div className="b2-page" />}><ClaimsContent /></Suspense>;
}
