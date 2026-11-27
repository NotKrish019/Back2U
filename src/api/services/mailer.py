"""Email delivery from the transactional outbox (models.EmailOutbox).

Emails are *written* by the code that causes them, in the same database transaction (see
services/notify.py), so a claim decision and its email are committed together or not at all.
This module *delivers* them:

- ``deliver_due`` atomically leases each due row (UPDATE ... WHERE status/lease allow it), so two
  workers or processes never send the same row at the same time.
- A row becomes ``sent`` only after the mail server accepted the message. Failures are retried
  with backoff (``attempts``/``next_attempt_at``) and marked ``failed`` after MAX_ATTEMPTS.
- A worker that crashes mid-send leaves the row leased; when the lease expires it is retried.
  That is the one case where a message can be delivered twice (at-least-once after a crash);
  a message is never lost.
- No transport configured (SMTP_HOST unset) -> rows stay ``queued``; nothing is pretended.
Logs carry email ids and kinds only: never addresses, names, phone numbers or content.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Callable, Optional, Protocol

from sqlalchemy import and_, or_, update
from sqlalchemy.orm import Session

from src.api import models
from src.api.config import settings

log = logging.getLogger("back2u.mail")
MAX_ATTEMPTS = 8
LEASE = timedelta(minutes=10)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite returns naive datetimes; everything here is UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Transport(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpTransport:
    def __init__(self):
        self.host, self.port = settings.SMTP_HOST, settings.SMTP_PORT

    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"] = settings.SMTP_FROM or settings.SMTP_USERNAME
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        ctx = ssl.create_default_context()
        if settings.SMTP_SSL:
            server = smtplib.SMTP_SSL(self.host, self.port, timeout=30, context=ctx)
        else:
            server = smtplib.SMTP(self.host, self.port, timeout=30)
        with server:
            if not settings.SMTP_SSL and settings.SMTP_STARTTLS:
                server.starttls(context=ctx)
            if settings.SMTP_USERNAME:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
            server.send_message(msg)   # raises unless the server accepted the message


_transport_override: Optional[Transport] = None


def set_transport(t: Optional[Transport]) -> None:
    """Tests install a recording transport here; production leaves it unset (SMTP)."""
    global _transport_override
    _transport_override = t


def get_transport() -> Optional[Transport]:
    if _transport_override is not None:
        return _transport_override
    if settings.SMTP_HOST and (settings.SMTP_FROM or settings.SMTP_USERNAME):
        return SmtpTransport()
    return None


def _backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(60 * 2 ** max(attempts - 1, 0), 6 * 3600))


def deliver_due(session_factory: Callable[[], Session], now: Optional[datetime] = None,
                transport: Optional[Transport] = None, worker_id: str = "worker", limit: int = 50) -> dict:
    now = now or utcnow()
    transport = transport or get_transport()
    stats = {"sent": 0, "retry": 0, "failed": 0, "skipped_no_transport": 0}
    db = session_factory()
    try:
        due = db.query(models.EmailOutbox.email_id).filter(or_(
            and_(models.EmailOutbox.status == "queued", models.EmailOutbox.next_attempt_at <= now),
            and_(models.EmailOutbox.status == "sending", models.EmailOutbox.locked_until <= now),
        )).order_by(models.EmailOutbox.next_attempt_at).limit(limit).all()
        if due and transport is None:
            stats["skipped_no_transport"] = len(due)
            log.warning("%d email(s) queued but no email transport is configured (SMTP_HOST)", len(due))
            return stats
        for (email_id,) in due:
            leased = db.execute(update(models.EmailOutbox).where(
                models.EmailOutbox.email_id == email_id,
                or_(and_(models.EmailOutbox.status == "queued", models.EmailOutbox.next_attempt_at <= now),
                    and_(models.EmailOutbox.status == "sending", models.EmailOutbox.locked_until <= now)),
            ).values(status="sending", locked_by=worker_id, locked_until=now + LEASE)).rowcount
            db.commit()
            if leased != 1:
                continue  # another worker took it
            row = db.get(models.EmailOutbox, email_id)
            try:
                transport.send(row.to_address, row.subject, row.body_text)
            except Exception as e:  # transient or permanent: retry with backoff, then give up
                row.attempts = (row.attempts or 0) + 1
                row.last_error = type(e).__name__
                row.locked_by = row.locked_until = None
                if row.attempts >= MAX_ATTEMPTS:
                    row.status = "failed"
                    stats["failed"] += 1
                else:
                    row.status = "queued"
                    row.next_attempt_at = now + _backoff(row.attempts)
                    stats["retry"] += 1
                db.commit()
                log.warning("email %s (%s) attempt %d failed: %s", email_id, row.kind, row.attempts, row.last_error)
                continue
            row.status, row.sent_at = "sent", now
            row.attempts = (row.attempts or 0) + 1
            row.locked_by = row.locked_until = None
            row.last_error = None
            db.commit()
            stats["sent"] += 1
            log.info("email %s (%s) sent", email_id, row.kind)
        return stats
    finally:
        db.close()
