'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowLeft, Check, ChevronLeft, ChevronRight } from 'lucide-react';
import { api, ClaimOut, ReportOut } from '@/services/api';
import { auth } from '@/lib/firebase/config';
import FinderContact from '@/components/FinderContact';
import SharedContactCard from '@/components/SharedContactCard';
import { B2Button, Eyebrow, SafeImg, prettyName, resolveImage } from '@/components/brand/primitives';
import { ClaimError, claimErrorMessage, claimStatusCopy } from '@/lib/claimMessages';
import { ReportLoadFailure, reportLoadFailure } from '@/lib/reportLoadError';

/** The claim to show for this report: an active one (pending/approved) wins over a denied one. */
function pickClaim(claims: ClaimOut[], reportId: string): ClaimOut | null {
  const mine = claims.filter((c) => c.report_id === reportId);
  // Any claim still in the workflow (or approved / rejected by the finder) wins over a staff denial.
  return mine.find((c) => c.status !== 'denied') ?? mine[mine.length - 1] ?? null;
}

export default function ComparePage({ params }: { params: { id: string } }) {
  const { id } = params;
  const router = useRouter();
  const [value, setValue] = useState(50);

  const [item, setItem] = useState<ReportOut | null>(null);
  const [yourPhotoRef, setYourPhotoRef] = useState<string | null>(null);
  const [myClaim, setMyClaim] = useState<ClaimOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ReportLoadFailure | null>(null);
  const [attempt, setAttempt] = useState(0);

  const [mode, setMode] = useState<'idle' | 'claiming' | 'not'>('idle');
  const [proofText, setProofText] = useState('');
  const [proofMissing, setProofMissing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [claimError, setClaimError] = useState<ClaimError | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        // The backend decides which photo this viewer may see (original or blurred derivative).
        const res = await api.getReport(id);
        if (cancelled) return;
        setItem(res);
        // "Your photo" is the viewer's own lost report that the system matched to this item.
        if (res.viewer_lost_report_id) {
          try {
            const mine = await api.getReport(res.viewer_lost_report_id);
            if (!cancelled) setYourPhotoRef(mine.image_reference || null);
          } catch { /* fall back to the single-photo view */ }
        }
        // Only signed-in viewers can have claims (getReport above already waited for the session).
        // The claim lookup is secondary: if it fails for any reason the report still opens.
        let claims: ClaimOut[] = [];
        if (auth.currentUser) {
          try { claims = await api.getMyClaims(); } catch { claims = []; }
        }
        if (!cancelled) setMyClaim(pickClaim(claims, res.report_id));
      } catch (err) {
        // Say what actually failed: a missing report, an expired session, no permission, or an outage.
        if (!cancelled) setError(reportLoadFailure(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [id, attempt]);

  const retry = () => { setError(null); setItem(null); setLoading(true); setAttempt((n) => n + 1); };

  const submitClaim = async () => {
    if (!proofText.trim()) { setProofMissing(true); return; }
    setProofMissing(false);
    setClaimError(null);
    setSubmitting(true);
    try {
      const claim = await api.createClaim({ report_id: id, proof_text: proofText.trim(), lost_report_id: item?.viewer_lost_report_id ?? null });
      setMyClaim(claim);
      setMode('idle');
      setProofText('');
    } catch (err) {
      setClaimError(claimErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="b2-page">
        <div className="b2-container b2-compare" aria-busy="true">
          <div className="b2-plate b2-skeleton b2-compare__stage" />
          <div className="grid gap-4 content-start pt-6">
            <div className="b2-skeleton" style={{ height: 14, width: 120 }} />
            <div className="b2-skeleton" style={{ height: 56, width: '70%' }} />
            <div className="b2-skeleton" style={{ height: 14, width: '90%' }} />
          </div>
        </div>
      </div>
    );
  }

  if (error || !item) {
    return (
      <div className="b2-page">
        <div className="b2-container b2-empty" style={{ paddingTop: 96 }}>
          <span className="b2-label">{error?.label ?? 'Report not found'}</span>
          <h1 className="b2-display b2-d2">We couldn&rsquo;t open this comparison.</h1>
          <p className="b2-body">{error?.body ?? "This report doesn't exist, or it has been removed."}</p>
          {error?.action === 'login' ? (
            <B2Button onClick={() => router.push('/login')}>Log in</B2Button>
          ) : error?.action === 'retry' ? (
            <B2Button onClick={retry}>Try again</B2Button>
          ) : (
            <B2Button onClick={() => router.push('/browse')}>Browse found items</B2Button>
          )}
        </div>
      </div>
    );
  }

  const reported = resolveImage(item.image_reference);
  const yours = resolveImage(yourPhotoRef);
  const canOverlay = !!reported.src && !!yours.src;
  const name = prettyName(item.item_category);
  const status = myClaim ? claimStatusCopy(myClaim.status) : null;
  const isFound = item.report_type === 'found';
  const isOpen = item.status === 'open';
  const mayClaim = isFound && isOpen && (!status || status.canClaimAgain);

  const reportedImg = reported.src && (
    <div className={`b2-compare__layer${reported.blurred ? ' b2-plate--blur' : ''}`}>
      <SafeImg src={reported.src} alt={`Reported ${name}`} />
    </div>
  );

  return (
    <div className="b2-page">
      <div className="b2-container pt-8 md:pt-12">
        <button onClick={() => router.push(`/item/${id}`)} className="b2-back"><ArrowLeft size={16} /> Back to item</button>
      </div>

      <section className="b2-container b2-compare">
        <div className="b2-compare__media">
          {canOverlay ? (
            <div className="b2-plate b2-compare__stage">
              {reportedImg}
              <div className="b2-compare__layer" style={{ clipPath: `inset(0 ${100 - value}% 0 0)` }}>
                <SafeImg src={yours.src!} alt="Your lost-item photo" />
              </div>
              <div className="b2-compare__divider" style={{ left: `${value}%` }} aria-hidden="true">
                <span className="b2-compare__handle"><ChevronLeft size={14} /><ChevronRight size={14} /></span>
              </div>
              <span className="b2-compare__tag b2-compare__tag--left">Your photo</span>
              <span className="b2-compare__tag b2-compare__tag--right">Reported item</span>
              <input className="b2-compare__range" aria-label="Slide to compare your photo with the reported item"
                     type="range" min={0} max={100} value={value} onChange={(e) => setValue(Number(e.target.value))} />
            </div>
          ) : (
            <div className="b2-plate b2-compare__stage">
              {reportedImg || <span className="b2-noimg">No photo on file</span>}
              {reported.src && <span className="b2-compare__tag b2-compare__tag--right">Reported item</span>}
            </div>
          )}
          <p className="b2-compare__caption">
            {reported.blurred
              ? 'Photo blurred for privacy. The finder and staff see the original; you will too once the system matches it to your lost report or staff approve your claim.'
              : canOverlay
                ? 'Drag across the photos to line up the details.'
                : 'No matched lost report of yours with a photo, so there is nothing to overlay. Compare against what you remember.'}
          </p>
        </div>

        <div className="b2-compare__info">
          <Eyebrow>Compare</Eyebrow>
          <h1 className="b2-display b2-d2">Could this be <em>yours?</em></h1>
          <p className="b2-lead">Look for the small details only the owner would know: stickers, scratches, a case, a lock screen.</p>

          <dl className="b2-spec">
            <div><dt className="b2-label">Item</dt><dd style={{ textTransform: 'capitalize' }}>{name}</dd></div>
            <div><dt className="b2-label">Finder&rsquo;s notes</dt><dd>{item.description || 'No description provided.'}</dd></div>
            <div><dt className="b2-label">Reference</dt><dd className="b2-num">{item.report_id}</dd></div>
          </dl>

          {/* Finder account details: the backend sends them to staff only (privacy.finder_contact). */}
          <FinderContact email={item.finder_email} name={item.finder_name} item={name} />

          <div className="b2-compare__claim">
            {status && (
              <div className={`b2-compare__status b2-compare__status--${status.tone}`} role="status">
                <span className="b2-label">{status.label}</span>
                <p>{status.body}</p>
                {myClaim && <Link href={`/claims?claim=${myClaim.claim_id}`} className="b2-link" style={{ backgroundSize: '100% 1px', width: 'fit-content' }}>Track this claim</Link>}
              </div>
            )}
            {/* Only after the finder accepted AND shared details with consent (server-enforced). */}
            {myClaim && myClaim.status === 'contact_shared' && <SharedContactCard claimId={myClaim.claim_id} />}

            {!isFound ? (
              <p className="b2-compare__note">This is a lost report. Only found items can be claimed.</p>
            ) : !isOpen && !status ? (
              <p className="b2-compare__note">This item has already been returned or closed.</p>
            ) : !mayClaim ? null : mode === 'not' ? (
              <div className="b2-compare__status b2-compare__status--pending" role="status">
                <span className="b2-label"><Check size={13} /> Noted</span>
                <p>Got it. We&rsquo;ll keep looking. <button className="b2-compare__undo" onClick={() => setMode('idle')}>Undo</button></p>
              </div>
            ) : mode === 'claiming' ? (
              <div className="b2-compare__form">
                <div className="b2-field" data-invalid={proofMissing ? 'true' : undefined}>
                  <label className="b2-field__label" htmlFor="claim-proof">
                    Proof of ownership <span className="b2-field__hint">Required</span>
                  </label>
                  <textarea id="claim-proof" value={proofText}
                            onChange={(e) => { setProofText(e.target.value); if (e.target.value.trim()) setProofMissing(false); }}
                            placeholder="Describe something only the owner would know: a scratch, a sticker, the lock-screen photo, a serial number…" />
                  {proofMissing && <span className="b2-field__error">Describe something only the owner would know.</span>}
                </div>
                {claimError && (
                  <div className="b2-alert" role="alert">
                    <div>
                      <strong>{claimError.text}</strong>
                      {claimError.needsLogin && <Link href="/login" className="b2-link" style={{ backgroundSize: '100% 1px', width: 'fit-content' }}>Log in, then submit again</Link>}
                    </div>
                  </div>
                )}
                <div className="b2-compare__actions">
                  <B2Button onClick={submitClaim} disabled={submitting}
                            icon={submitting ? <span className="b2-spinner" /> : undefined}>
                    {submitting ? 'Submitting' : 'Submit claim'}
                  </B2Button>
                  <B2Button variant="ghost" onClick={() => { setMode('idle'); setClaimError(null); setProofMissing(false); }}>Cancel</B2Button>
                </div>
              </div>
            ) : (
              <>
                <p className="b2-compare__question">Does this look like your item?</p>
                <div className="b2-compare__actions">
                  <B2Button onClick={() => setMode('claiming')}>{status ? 'Submit a new claim' : 'This might be mine'}</B2Button>
                  <B2Button variant="ghost" onClick={() => setMode('not')}>Not my item</B2Button>
                </div>
              </>
            )}
          </div>

        </div>
      </section>
    </div>
  );
}
