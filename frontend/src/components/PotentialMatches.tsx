'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AlertCircle, ShieldCheck } from 'lucide-react';
import { ResultCard } from '@/components/ResultCard';
import { B2Button } from '@/components/brand/primitives';
import { api, RetrievalResult } from '@/services/api';
import { displayableMatches } from '@/lib/matchResults';
import { potentialMatchesCopy, potentialMatchesFailure } from '@/lib/potentialMatches';

/**
 * Potential matches for one of the signed-in user's own reports, in either direction:
 * a found report lists open LOST reports, a lost report lists open FOUND reports.
 * Recomputed by the backend from the saved report (GET /reports/{id}/potential-matches), so it
 * is the same after a refresh or on My Reports. Nothing here is a verified match.
 */
export default function PotentialMatches({ reportId, reportType }: { reportId: string; reportType: 'lost' | 'found' }) {
  const router = useRouter();
  const [result, setResult] = useState<RetrievalResult | null>(null);
  const [failure, setFailure] = useState<ReturnType<typeof potentialMatchesFailure> | null>(null);
  const [attempt, setAttempt] = useState(0);
  const copy = potentialMatchesCopy(reportType);

  useEffect(() => {
    let cancelled = false;
    setResult(null);
    setFailure(null);
    api.getPotentialMatches(reportId)
      .then((r) => { if (!cancelled) setResult(r); })
      .catch((err) => { if (!cancelled) setFailure(potentialMatchesFailure(err)); });
    return () => { cancelled = true; };
  }, [reportId, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  const items = displayableMatches(result?.results);

  return (
    <section className="b2-container b2-potential" aria-labelledby={`pm-${reportId}`} aria-busy={!result && !failure}>
      <span className="b2-label">{copy.eyebrow}</span>
      <h2 id={`pm-${reportId}`} className="b2-display b2-d3">{copy.title}</h2>

      {!result && !failure && <p className="b2-body" role="status">Checking open {copy.otherSide} reports…</p>}

      {failure && (
        <div className="b2-alert" role="alert">
          <AlertCircle size={18} />
          <div>
            <b>{failure.title}</b>
            <span>{failure.body}</span>
            {failure.retry && <B2Button size="sm" variant="ghost" onClick={retry}>Try again</B2Button>}
          </div>
        </div>
      )}

      {result && items.length === 0 && (
        <div className="b2-empty">
          <p className="b2-body">{result.status === 'REPORT_CLOSED' || result.status === 'NO_QUERY'
            ? result.message : copy.empty}</p>
        </div>
      )}

      {items.length > 0 && (
        <>
          <p className="b2-body">{copy.lead}</p>
          <ol className="b2-results__list">
            {items.map((item, i) => (
              <li key={item.report_id || item.item_instance_id}>
                <ResultCard item={item} primary={i === 0} index={i}
                  onClick={() => router.push(`/item/${item.report_id}`)} />
              </li>
            ))}
          </ol>
        </>
      )}

      <p className="b2-potential__note"><ShieldCheck size={16} />{copy.note}</p>
    </section>
  );
}
