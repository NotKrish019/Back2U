'use client';

import { useEffect, useState } from 'react';
import { Mail, Phone } from 'lucide-react';
import { api, SharedContact } from '@/services/api';

/**
 * The contact details a finder explicitly chose to share for ONE accepted claim
 * (GET /claims/{id}/contact). The backend returns them only to that claimant (after the finder
 * consented), to the finder and to staff; nothing here comes from anyone's account profile.
 * Only the fields the finder actually filled in are shown.
 */
export default function SharedContactCard({ claimId, note }: { claimId: string; note?: string }) {
  const [c, setC] = useState<SharedContact | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    setC(null); setFailed(false);
    api.getSharedContact(claimId).then((v) => { if (alive) setC(v); }).catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; };
  }, [claimId]);
  if (failed) return <p className="b2-body">The contact details could not be loaded. Reload to try again.</p>;
  if (!c) return <p className="b2-body" role="status">Loading contact details…</p>;
  return (
    <div className="b2-claimcard__contact">
      <span className="b2-label">Finder contact details</span>
      <dl className="b2-claimcard__fields">
        {c.name && <div><dt>Name</dt><dd>{c.name}</dd></div>}
        {c.email && <div><dt>Email</dt><dd><a className="b2-link" href={`mailto:${c.email}`}><Mail size={14} /> {c.email}</a></dd></div>}
        {c.phone && <div><dt>Phone</dt><dd><a className="b2-link" href={`tel:${c.phone.replace(/[^+0-9]/g, '')}`}><Phone size={14} /> {c.phone}</a></dd></div>}
        {c.instructions && <div><dt>Instructions</dt><dd>{c.instructions}</dd></div>}
      </dl>
      {note && <p>{note}</p>}
    </div>
  );
}
