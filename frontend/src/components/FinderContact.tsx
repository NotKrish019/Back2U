import { Mail } from 'lucide-react';

/**
 * The finder's ACCOUNT contact. The backend sends it to university staff only
 * (src/api/services/privacy.py finder_contact); for everyone else it renders nothing. Claimants
 * see only what the finder chose to share for their accepted claim (SharedContactCard).
 */
export default function FinderContact({ email, name, item }: { email?: string | null; name?: string | null; item?: string }) {
  if (!email) return null;
  const subject = encodeURIComponent(`Back2U: the ${item || 'item'} you reported found`);
  return (
    <div className="b2-finder" style={{ display: 'grid', gap: 6, padding: '14px 16px', border: '1px solid var(--b2-line, rgba(0,0,0,.12))', borderRadius: 14 }}>
      <span className="b2-label">Finder account{name ? ` · ${name}` : ''} · staff only</span>
      <a href={`mailto:${email}?subject=${subject}`}
         style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 600, textDecoration: 'underline', textUnderlineOffset: 3, wordBreak: 'break-all' }}>
        <Mail size={16} aria-hidden="true" />{email}
      </a>
      <span style={{ fontSize: '0.8rem', opacity: 0.7 }}>Finder&rsquo;s account details, visible to staff only.</span>
    </div>
  );
}
