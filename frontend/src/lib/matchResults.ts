/**
 * Defensive client-side pass over search results. The backend decides what is a match
 * (src/api/services/matching.py: score floor, category compatibility, "reject" decisions);
 * this only refuses to draw rows that are malformed, and keeps the backend's best-first order.
 */
export type ScoredResult = { similarity_score: unknown; decision?: string | null };

/** A usable similarity score: a finite probability above 0 and at most 1. */
export function isUsableScore(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v) && v > 0 && v <= 1;
}

/** Rows safe to show as matches, highest score first. Never adds or rescores anything. */
export function displayableMatches<T extends ScoredResult>(results: readonly T[] | null | undefined): T[] {
  return (results ?? [])
    .filter((r) => isUsableScore(r.similarity_score) && r.decision !== 'reject')
    .map((r, i) => ({ r, i }))
    // stable: equal scores keep the backend's order
    .sort((a, b) => (b.r.similarity_score as number) - (a.r.similarity_score as number) || a.i - b.i)
    .map(({ r }) => r);
}

export const NO_MATCH_COPY = {
  label: 'No matches yet',
  title: 'No strong matches found yet.',
  body: 'Your report is saved, and you can check again as new items are reported.',
} as const;

/** What a result rests on, in words. Every result is a potential match until staff verify a claim. */
export function matchBasisNote(item: { match_basis?: string | null; category_check?: string | null }): string {
  const parts: string[] = [];
  if (item.match_basis === 'photo') parts.push('Potential match based on photo similarity');
  else if (item.match_basis === 'photo_and_description') parts.push('Potential match: photo and shared details');
  else if (item.match_basis === 'description') parts.push('Potential match based on the description only');
  else parts.push('Potential match');
  if (item.category_check === 'conflict') parts.push('filed under a different item type, so check the details');
  parts.push('not verified');
  return parts.join(' · ');
}
