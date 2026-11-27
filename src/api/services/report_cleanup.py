"""Hard deletion of reports and everything that only exists because of them.

SQLite runs without foreign-key enforcement here, and CandidateMatch uses ``ON DELETE SET
NULL``, so deleting just the report row used to leave half-empty matches (rendered in the UI
as "Deleted Report" cards), orphaned embeddings and orphaned item instances. Everything goes
through ``purge_report`` so a deleted report leaves nothing behind.
"""
from sqlalchemy import or_
from sqlalchemy.orm import Session

from src.api import models


def purge_report(db: Session, report: models.Report) -> None:
    """Delete ``report`` and its matches, claims, embeddings and (if now unused) item instance.

    Does not commit; the caller owns the transaction. The ML gallery entry is removed by the
    caller (it lives outside the database).
    """
    rid = report.report_id
    instance_id = report.item_instance_id

    db.query(models.CandidateMatch).filter(
        or_(models.CandidateMatch.lost_report_id == rid, models.CandidateMatch.found_report_id == rid)
    ).delete(synchronize_session=False)
    claim_ids = db.query(models.Claim.claim_id).filter(
        or_(models.Claim.report_id == rid, models.Claim.lost_report_id == rid))
    db.query(models.ClaimEvent).filter(models.ClaimEvent.claim_id.in_(claim_ids)).delete(synchronize_session=False)
    db.query(models.ClaimContact).filter(models.ClaimContact.claim_id.in_(claim_ids)).delete(synchronize_session=False)
    # a claim that only pointed at this report as the claimant's lost report keeps existing
    db.query(models.Claim).filter(models.Claim.lost_report_id == rid, models.Claim.report_id != rid).update(
        {"lost_report_id": None}, synchronize_session=False)
    db.query(models.Claim).filter(models.Claim.report_id == rid).delete(synchronize_session=False)
    db.query(models.ReportReminder).filter(models.ReportReminder.report_id == rid).delete(synchronize_session=False)
    db.query(models.Notification).filter(models.Notification.report_id == rid).delete(synchronize_session=False)
    db.query(models.EmailOutbox).filter(models.EmailOutbox.report_id == rid,
                                        models.EmailOutbox.status.in_(("queued", "sending"))).update(
        {"status": "cancelled"}, synchronize_session=False)
    db.query(models.ReportEmbedding).filter(models.ReportEmbedding.report_id == rid).delete(synchronize_session=False)
    from src.api.services.custody import schema_ready
    if schema_ready(db):  # Milestone 2 tables (absent on a database that has not been migrated)
        db.query(models.CustodyEvent).filter(models.CustodyEvent.report_id == rid).delete(synchronize_session=False)
        db.query(models.CustodyRecord).filter(models.CustodyRecord.report_id == rid).delete(synchronize_session=False)

    # the bulk deletes bypassed the session; drop any stale related objects before deleting
    db.expire(report)
    db.delete(report)
    db.flush()

    if instance_id and not db.query(models.Report).filter(models.Report.item_instance_id == instance_id).first():
        db.query(models.ItemInstance).filter(models.ItemInstance.item_instance_id == instance_id).delete(
            synchronize_session=False
        )


def purge_orphans(db: Session) -> dict:
    """Remove rows left behind by earlier deletions. Returns counts per table. Does not commit."""
    report_ids = db.query(models.Report.report_id)
    instance_ids = db.query(models.Report.item_instance_id).filter(models.Report.item_instance_id.isnot(None))
    counts = {
        "candidate_matches": db.query(models.CandidateMatch).filter(
            or_(
                models.CandidateMatch.lost_report_id.is_(None),
                models.CandidateMatch.found_report_id.is_(None),
                models.CandidateMatch.lost_report_id.notin_(report_ids),
                models.CandidateMatch.found_report_id.notin_(report_ids),
            )
        ).delete(synchronize_session=False),
        "claims": db.query(models.Claim).filter(models.Claim.report_id.notin_(report_ids)).delete(
            synchronize_session=False
        ),
        "report_embeddings": db.query(models.ReportEmbedding).filter(
            models.ReportEmbedding.report_id.notin_(report_ids)
        ).delete(synchronize_session=False),
        "item_instances": db.query(models.ItemInstance).filter(
            models.ItemInstance.item_instance_id.notin_(instance_ids)
        ).delete(synchronize_session=False),
    }
    return counts
