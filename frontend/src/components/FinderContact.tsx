import { Mail } from 'lucide-react';

/**
 * The finder's contact, shown only when the backend sends it (matched lost owners, approved
 * claimants and staff). Renders nothing otherwise, so plain searchers never see an email.
 */
export default function FinderContact({ email, name, item }: { email?: string | null; name?: string | null; item?: string }) {
  if (!email) return null;
  const subject = encodeURIComponent(`Back2U: about the ${item || 'item'} you found`);
  const body = encodeURIComponent(
    `Hi${name ? ` ${name}` : ''},\n\nBack2U matched my lost-item report with the ${item || 'item'} you reported found. ` +
    `I think it may be mine. Could we arrange a time to check it?\n\nThanks!`);
  return (
    <div className="b2-finder" style={{ display: 'grid', gap: 6, padding: '14px 16px', border: '1px solid var(--b2-line, rgba(0,0,0,.12))', borderRadius: 14 }}>
      <span className="b2-label">Found by{name ? ` · ${name}` : ''}</span>
      <a href={`mailto:${email}?subject=${subject}&body=${body}`}
         style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 600, textDecoration: 'underline', textUnderlineOffset: 3, wordBreak: 'break-all' }}>
        <Mail size={16} aria-hidden="true" />{email}
      </a>
      <span style={{ fontSize: '0.8rem', opacity: 0.7 }}>Shared because the system matched this item to your lost report.</span>
    </div>
  );
}
