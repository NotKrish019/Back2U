'use client';
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { api, ReportOut } from "@/services/api";
import PotentialMatches from "@/components/PotentialMatches";
import { B2Button, Eyebrow, prettyName } from "@/components/brand/primitives";
import { reportLoadFailure } from "@/lib/reportLoadError";

/** Potential matches for one of my reports (My reports → View potential matches). Both directions. */
function MatchesContent() {
  const reportId = useSearchParams().get("report_id");
  const [report, setReport] = useState<ReportOut | null>(null);
  const [error, setError] = useState<string | null>(reportId ? null : "No report was selected.");

  useEffect(() => {
    if (!reportId) return;
    let cancelled = false;
    api.getReport(reportId)
      .then((r) => { if (!cancelled) setReport(r); })
      .catch((err) => { if (!cancelled) setError(reportLoadFailure(err).body); });
    return () => { cancelled = true; };
  }, [reportId]);

  return (
    <div className="b2-page">
      <header className="b2-container b2-pagehead">
        <B2Button href="/reports" variant="ghost" size="sm" icon={<ArrowLeft size={15} />}>My reports</B2Button>
        <Eyebrow>{report ? `Your ${report.report_type} report` : "Your report"}</Eyebrow>
        <h1 className="b2-display b2-d2 mt-4" style={{ textTransform: "capitalize" }}>
          {report ? prettyName(report.item_category) : "Potential matches"}
        </h1>
        {report && <p className="b2-num" style={{ color: "var(--b2-mute)" }}>{report.report_id}</p>}
      </header>
      {error && <div className="b2-container"><div className="b2-alert" role="alert"><span>{error}</span></div></div>}
      {report && reportId && (
        <PotentialMatches reportId={reportId} reportType={report.report_type} />
      )}
    </div>
  );
}

export default function MatchesPage() {
  return (
    <Suspense fallback={<div className="b2-page" />}>
      <MatchesContent />
    </Suspense>
  );
}
