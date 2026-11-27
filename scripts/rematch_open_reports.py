"""Re-run automatic matching for every open report with the current scorer and thresholds.

    python scripts/rematch_open_reports.py            # dry run: print what each report would match
    python scripts/rematch_open_reports.py --apply    # back up app.db, then create CandidateMatches

Uses the same code path as report creation (``index_and_auto_match``), so the scores stored
are exactly what the live ML service gives. Needs the ML service running. Existing matches
are never duplicated or overwritten.
"""
import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.api import models  # noqa: E402
from src.api.database import SessionLocal  # noqa: E402
from src.api.routers.reports import index_and_auto_match  # noqa: E402
from src.api.routers.retrieval import get_retrieval_service, run_search  # noqa: E402
from src.api.schemas import RetrievalQuery  # noqa: E402
from src.api.services.matching import AutoMatchPolicy, should_auto_match  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    policy = AutoMatchPolicy.load()
    print(f"auto-match threshold {policy.min_score} ({policy.source})")

    if args.apply:
        db_path = ROOT / "app.db"
        backup = db_path.with_name(f"app.db.bak-{datetime.now():%Y%m%d-%H%M%S}")
        shutil.copy2(db_path, backup)
        print(f"backed up {db_path.name} -> {backup.name}")

    db = SessionLocal()
    service = get_retrieval_service()
    try:
        reports = (db.query(models.Report).filter(models.Report.status == "open")
                   .order_by(models.Report.created_at).all())
        for r in reports:
            if args.apply:
                out = index_and_auto_match(db, r)
                print(f"{r.report_id} ({r.report_type}): status={out['status']} new matches={out['matches_created']}")
                continue
            has_img = bool(r.image_reference and r.image_reference.startswith("data:image"))
            if not has_img and not r.description:
                continue
            res = run_search(RetrievalQuery(image=r.image_reference if has_img else None, text=r.description,
                                            top_k=5, query_type=r.report_type, exclude_report_id=r.report_id),
                             service, db)
            gate = (res.perception or {}).get("decision")
            for it in res.results:
                auto = should_auto_match(it.similarity_score, it.decision, res.mode or "image", gate, policy)
                print(f"{r.report_id} -> {it.report_id}: {it.similarity_score:.3f} {it.decision}"
                      f"{'  [AUTO-MATCH]' if auto else ''}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
