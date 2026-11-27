/**
 * Finder contact-sharing form: the consent statement and client-side checks. The backend
 * (src/api/services/claim_flow.py) applies the same rules and is the authority.
 */
export const CONSENT_TEXT = 'I agree to share the contact details entered above with the person who submitted this claim.';

export interface ContactDraft { name: string; email: string; phone: string; instructions: string; consent: boolean }

const EMAIL = /^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$/;
const PHONE = /^\+?[0-9][0-9 ()-]{5,24}$/;

/** field -> message; empty object = valid. */
export function validateContact(d: ContactDraft): Partial<Record<keyof ContactDraft, string>> {
  const e: Partial<Record<keyof ContactDraft, string>> = {};
  const name = d.name.trim(), email = d.email.trim(), phone = d.phone.trim();
  if (!name || name.length > 80) e.name = 'Enter the name the owner should ask for.';
  if (!email && !phone) e.email = 'Give at least an email address or a phone number.';
  if (email && !EMAIL.test(email)) e.email = "That email address doesn't look right.";
  if (phone && !PHONE.test(phone)) e.phone = "That phone number doesn't look right.";
  if (d.instructions.trim().length > 500) e.instructions = 'Keep the instructions under 500 characters.';
  if (!d.consent) e.consent = 'Tick the box to agree to share these details.';
  return e;
}
