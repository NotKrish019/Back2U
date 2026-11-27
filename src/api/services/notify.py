"""In-app notifications + queued emails, written in the caller's transaction (never commits).

Both are idempotent: the same ``key`` never creates a second notification or email, so a retried
request or a re-run job cannot notify twice. Email bodies name the item category and report
reference only; never the other person's identity, contact details or claim proof.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from src.api import models
from src.api.config import settings
from src.api.services.mailer import utcnow

SIGNATURE = "\n\nBACK2U Team"


def app_link(path: str) -> str:
    return settings.PUBLIC_APP_URL.rstrip("/") + path


def office_lines() -> str:
    """The configured university Lost & Found contact, or an honest 'ask the university' line."""
    parts = [x for x in (settings.LOST_FOUND_OFFICE_NAME, settings.LOST_FOUND_EMAIL,
                         settings.LOST_FOUND_PHONE, settings.LOST_FOUND_URL) if x]
    lines = []
    if parts:
        lines.append("University Lost and Found: " + " · ".join(parts))
    if settings.LOST_FOUND_HANDOVER_INSTRUCTIONS:
        lines.append(settings.LOST_FOUND_HANDOVER_INSTRUCTIONS)
    if not lines:
        lines.append("Please contact your university's designated Lost and Found office.")
    return "\n".join(lines)


def support_contact() -> dict:
    return {"office_name": settings.LOST_FOUND_OFFICE_NAME, "email": settings.LOST_FOUND_EMAIL,
            "phone": settings.LOST_FOUND_PHONE, "url": settings.LOST_FOUND_URL,
            "handover_instructions": settings.LOST_FOUND_HANDOVER_INSTRUCTIONS,
            "configured": bool(settings.LOST_FOUND_OFFICE_NAME or settings.LOST_FOUND_EMAIL
                               or settings.LOST_FOUND_PHONE or settings.LOST_FOUND_URL)}


def notify(db: Session, user: Optional[models.User], *, key: str, kind: str, title: str, body: str,
           link_path: Optional[str] = None, claim_id: Optional[str] = None, report_id: Optional[str] = None,
           email_subject: Optional[str] = None, email_body: Optional[str] = None,
           now: Optional[datetime] = None) -> None:
    if user is None:
        return
    now = now or utcnow()
    if not db.query(models.Notification).filter(models.Notification.dedupe_key == key).first():
        db.add(models.Notification(user_id=user.id, kind=kind, title=title, body=body, link=link_path,
                                   claim_id=claim_id, report_id=report_id, dedupe_key=key, created_at=now))
    if user.email and email_subject:
        ekey = "email:" + key
        if not db.query(models.EmailOutbox).filter(models.EmailOutbox.dedupe_key == ekey).first():
            text = (email_body or body)
            if link_path:
                text += f"\n\nOpen BACK2U (sign in required): {app_link(link_path)}"
            db.add(models.EmailOutbox(
                to_user_id=user.id, to_address=user.email, subject=email_subject, body_text=text + SIGNATURE,
                kind=kind, report_id=report_id, claim_id=claim_id, dedupe_key=ekey, status="queued",
                attempts=0, next_attempt_at=now, created_at=now))
    db.flush()
