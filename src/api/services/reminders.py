"""The 14-day "please hand the item to university staff" reminder for found reports.

Durable by design: the deadline is a row in ``report_reminders`` written in the same transaction
as the found report. A periodic worker (``process_due``, run inside the API and by
scripts/process_notifications.py) picks up due rows after any restart. Nothing waits in memory.

At the deadline the CURRENT state is re-checked, using the same matching code as everywhere else:
- report deleted / not open, or no longer WITH_FINDER (handed over, at the office, returned)  -> cancelled
- an undecided claim, a live staff suggestion, or a qualifying potential match   -> deferred (recheck daily)
- matching could not run (ML service down)                                       -> deferred (recheck soon);
  an unavailable matcher is never read as "no match"
- otherwise                                                                      -> one email to the finder
Rows are leased atomically (UPDATE ... WHERE status/lease allow it), so two workers cannot handle
the same reminder; the email's dedupe key makes a second email impossible even then.
Reports filed before this feature have no row and never get a retroactive reminder.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Callable, Optional

from sqlalchemy import and_, or_, update
from sqlalchemy.orm import Session

from src.api import models
from src.api.config import settings
from src.api.services import claim_flow
from src.api.services.mailer import _aware, utcnow
from src.api.services.notify import notify, office_lines

log = logging.getLogger("back2u.reminders")
KIND = "return_to_staff_14d"
LEASE = timedelta(minutes=15)
RECHECK_AFTER_MATCH = timedelta(days=1)
RECHECK_AFTER_FAILURE = timedelta(hours=1)
DUE_STATES = ("scheduled", "deferred")


def schedule(db: Session, report: models.Report, now: Optional[datetime] = None) -> None:
    """Called when a found report is created (same transaction). Idempotent."""
    if report.report_type != "found":
        return
    now = now or utcnow()
    if db.query(models.ReportReminder).filter(models.ReportReminder.report_id == report.report_id,
                                              models.ReportReminder.kind == KIND).first():
        return
    created = _aware(report.created_at) or now
    db.add(models.ReportReminder(report_id=report.report_id, kind=KIND, status="scheduled",
                                 due_at=created + timedelta(days=settings.FOUND_REMINDER_DAYS),
                                 created_at=now, checks=0))


def cancel(db: Session, report_id: str, reason: str, now: Optional[datetime] = None) -> None:
    """Cancel a not-yet-emailed reminder (handover, resolution). Does not commit."""
    db.query(models.ReportReminder).filter(
        models.ReportReminder.report_id == report_id,
        models.ReportReminder.status.in_(DUE_STATES + ("processing",)),
    ).update({"status": "cancelled", "reason": reason, "updated_at": now or utcnow(),
              "locked_by": None, "locked_until": None}, synchronize_session=False)


def _qualifying_matches(db: Session, report: models.Report, service) -> int:
    """Open lost reports the matcher would show for this found report, minus pairs staff rejected.
    Raises when matching cannot run (the caller defers)."""
    from src.api.routers.reports import report_query
    from src.api.routers.retrieval import run_search
    query = report_query(report, top_k=10)
    if query is None:
        return 0
    result = run_search(query, service, db)
    if result.status == "UNSUPPORTED_ITEM":
        return 0
    rejected = {lid for (lid,) in db.query(models.CandidateMatch.lost_report_id).filter(
        models.CandidateMatch.found_report_id == report.report_id,
        models.CandidateMatch.status == "rejected")}
    return sum(1 for r in result.results if r.report_id not in rejected)


def _decide(db: Session, rem: models.ReportReminder, service, now: datetime) -> tuple[str, str, Optional[datetime]]:
    """(status, reason, next due_at) for one leased reminder."""
    report = db.get(models.Report, rem.report_id)
    if report is None:
        return "cancelled", "report_deleted", None
    if report.status != "open":
        return "cancelled", f"report_{report.status}", None
    custody = db.get(models.CustodyRecord, report.report_id)
    if custody is not None and custody.state != "WITH_FINDER":
        return "cancelled", f"custody_{custody.state.lower()}", None
    if db.query(models.Claim).filter(models.Claim.report_id == report.report_id,
                                     models.Claim.status.in_(claim_flow.OPEN)).first():
        return "deferred", "claim_in_progress", now + RECHECK_AFTER_MATCH
    if db.query(models.CandidateMatch).filter(models.CandidateMatch.found_report_id == report.report_id,
                                              models.CandidateMatch.status.in_(("pending", "accepted"))).first():
        return "deferred", "staff_suggestion", now + RECHECK_AFTER_MATCH
    try:
        n = _qualifying_matches(db, report, service)
    except Exception as e:
        log.warning("reminder %s: matching unavailable (%s); will recheck", rem.reminder_id, type(e).__name__)
        return "deferred", "matching_unavailable", now + RECHECK_AFTER_FAILURE
    if n:
        return "deferred", "potential_match", now + RECHECK_AFTER_MATCH
    finder = db.get(models.User, report.user_id) if report.user_id else None
    if finder is None or not finder.email:
        return "cancelled", "no_finder_email", None
    submitted = (_aware(report.created_at) or now).strftime("%d %B %Y")
    category = claim_flow.item_name(report)
    notify(db, finder, key=f"reminder:{KIND}:{report.report_id}", kind="found_reminder",
           title="Please return the found item to university staff.",
           body=f"No potential owner has been identified for the {category} you reported "
                f"{settings.FOUND_REMINDER_DAYS} days ago. Please hand it over to the university's Lost and "
                "Found staff so it can be held safely.",
           link_path="/custody", report_id=report.report_id,
           email_subject="BACK2U — Reminder: Please return the found item to university staff",
           email_body=(
               f"Hello,\n\nYou reported finding an item through BACK2U {settings.FOUND_REMINDER_DAYS} days ago.\n\n"
               "Our system has not identified a qualifying potential owner for this report.\n\n"
               "As the item is still awaiting resolution, please arrange to hand it over to the university's "
               "Lost and Found staff so it can be safely held and returned if its owner comes forward.\n\n"
               f"Item: {category}\nReport reference: {report.report_id}\nSubmitted: {submitted}\n\n"
               f"{office_lines()}\n\nThank you for helping return lost belongings."), now=now)
    email = db.query(models.EmailOutbox).filter(
        models.EmailOutbox.dedupe_key == f"email:reminder:{KIND}:{report.report_id}").first()
    rem.email_id = email.email_id if email else None
    return "emailed", "no_qualifying_match", None


def process_due(session_factory: Callable[[], Session], now: Optional[datetime] = None, service=None,
                worker_id: str = "worker", limit: int = 20) -> dict:
    now = now or utcnow()
    if service is None:
        from src.api.routers.retrieval import get_retrieval_service
        service = get_retrieval_service()
    stats: dict = {}
    db = session_factory()
    try:
        due = db.query(models.ReportReminder.reminder_id).filter(or_(
            and_(models.ReportReminder.status.in_(DUE_STATES), models.ReportReminder.due_at <= now),
            and_(models.ReportReminder.status == "processing", models.ReportReminder.locked_until <= now),
        )).order_by(models.ReportReminder.due_at).limit(limit).all()
        for (rid,) in due:
            leased = db.execute(update(models.ReportReminder).where(
                models.ReportReminder.reminder_id == rid,
                or_(and_(models.ReportReminder.status.in_(DUE_STATES), models.ReportReminder.due_at <= now),
                    and_(models.ReportReminder.status == "processing", models.ReportReminder.locked_until <= now)),
            ).values(status="processing", locked_by=worker_id, locked_until=now + LEASE)).rowcount
            db.commit()
            if leased != 1:
                continue
            rem = db.get(models.ReportReminder, rid)
            try:
                status, reason, next_due = _decide(db, rem, service, now)
            except Exception as e:  # never lose the reminder: put it back for a later check
                db.rollback()
                rem = db.get(models.ReportReminder, rid)
                status, reason, next_due = "deferred", f"error_{type(e).__name__}", now + RECHECK_AFTER_FAILURE
            rem.status, rem.reason, rem.updated_at = status, reason, now
            rem.checks = (rem.checks or 0) + 1
            rem.locked_by = rem.locked_until = None
            if next_due:
                rem.due_at = next_due
            db.commit()
            stats[reason] = stats.get(reason, 0) + 1
            log.info("reminder %s -> %s (%s)", rid, status, reason)
        return stats
    finally:
        db.close()
