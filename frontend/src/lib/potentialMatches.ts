/** Copy and error handling for the potential-matches panel (pure, unit-tested). */

export function potentialMatchesCopy(reportType: 'lost' | 'found') {
  if (reportType === 'found') {
    return {
      eyebrow: 'Potential lost-item matches',
      title: 'Could this belong to someone who reported it lost?',
      lead: 'We found some lost-item reports that may correspond to the item you reported. Best match first.',
      empty: 'No lost-item reports match this item yet. Your report stays open, and new lost reports are compared with it as they come in.',
      otherSide: 'lost-item',
      note: 'These are potential matches, not verified ownership. The owner has to claim the item and staff verify the claim before anything is handed over. Owners’ contact details are never shown here.',
    };
  }
  return {
    eyebrow: 'Potential found-item matches',
    title: 'Has someone found it?',
    lead: 'These found-item reports may be your item. Best match first.',
    empty: 'No strong matches found yet. Your report is saved, and you can check again as new items are reported.',
    otherSide: 'found-item',
    note: 'These are potential matches, not verified. Open one and make a claim; staff check it before anything is handed over.',
  };
}

export function potentialMatchesFailure(err: unknown): { title: string; body: string; retry: boolean } {
  // ApiError (lib/reportLoadError) carries the HTTP status; 0 = no response at all.
  const status = err instanceof Error && typeof (err as { status?: unknown }).status === 'number'
    ? (err as unknown as { status: number }).status : null;
  if (status === 401) return { title: 'Log in to see matches.', body: 'Your session has expired.', retry: false };
  if (status === 403) return { title: 'Not your report.', body: 'You can only see matches for your own reports.', retry: false };
  if (status === 404) return { title: 'Report not found.', body: "This report doesn't exist, or it has been removed.", retry: false };
  // 503 ML_UNAVAILABLE, network failure, anything else: matching did not run. Never "no matches".
  return {
    title: 'Matching couldn’t be completed right now.',
    body: 'Your report is saved. This does not mean there are no matches; try again in a moment.',
    retry: true,
  };
}
