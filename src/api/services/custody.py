"""Campus Staff Reporter role + physical custody of found items (Milestone 2).

Roles
- **Student**: every signed-in user. Can file lost and found reports, search, claim.
- **Campus staff reporter** (``campus_staff``): an employee (cleaner, janitor, security, faculty …)
  whose account a moderator has authorised. Same report rights as a student plus the campus
  found-item form (discovery time, custody at submission). No moderation rights.
- **Moderator**: the existing staff authority, ``User.is_admin == "true"``. Reviews matches,
  decides claims, confirms custody receipt and physical return, grants the campus staff role.
  Never granted through this module.

Custody states (separate from ``Report.status``)::

    WITH_FINDER ──finder: hand over──▶ HANDED_OVER ──moderator: confirm receipt──▶ RECEIVED_BY_OFFICE
         ▲  │                              │                                            │
         │  └────moderator: received directly at the desk─────────────────────────────▶│
         └──finder: retract / moderator: not received (note required)──┘                │
                                                     moderator, approved claim only ──▶ RETURNED_TO_OWNER (final)

A handover declared by the finder is a claim, not proof: only a moderator moves an item to
RECEIVED_BY_OFFICE, and the record keeps who received it and when.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from src.api import models
from src.api.auth import get_current_user
from src.api.database import get_db

CAMPUS_STAFF = "campus_staff"
ROLE_STUDENT, ROLE_MODERATOR = "student", "moderator"

WITH_FINDER = "WITH_FINDER"
HANDED_OVER = "HANDED_OVER"
RECEIVED_BY_OFFICE = "RECEIVED_BY_OFFICE"
RETURNED_TO_OWNER = "RETURNED_TO_OWNER"
STATES = (WITH_FINDER, HANDED_OVER, RECEIVED_BY_OFFICE, RETURNED_TO_OWNER)
INITIAL_STATES = (WITH_FINDER, HANDED_OVER)  # what a finder may declare when filing

FINDER, MODERATOR = "finder", "moderator"


@dataclass(frozen=True)
class Rule:
    actors: frozenset           # who may make this move: {"finder", "moderator"}
    note_required_for: frozenset = frozenset()
    needs_approved_claim: bool = False


TRANSITIONS: dict[tuple[str, str], Rule] = {
    (WITH_FINDER, HANDED_OVER): Rule(frozenset({FINDER})),
    (HANDED_OVER, WITH_FINDER): Rule(frozenset({FINDER, MODERATOR}), note_required_for=frozenset({MODERATOR})),
    (HANDED_OVER, RECEIVED_BY_OFFICE): Rule(frozenset({MODERATOR})),
    (WITH_FINDER, RECEIVED_BY_OFFICE): Rule(frozenset({MODERATOR})),
    (RECEIVED_BY_OFFICE, RETURNED_TO_OWNER): Rule(frozenset({MODERATOR}), needs_approved_claim=True),
}

MAX_NOTE = 500
MAX_OFFICE = 120

TABLES = ("user_roles", "custody_records", "custody_events")


# --------------------------------------------------------------------------- schema readiness
def schema_ready(db: Session) -> bool:
    """True once the Milestone 2 tables exist (alembic b7c1a2e9f0d3 applied).

    Checked live (cheap) so the feature switches on after a migration without code changes, and
    the rest of the app keeps working on a database that has not been migrated yet.
    """
    try:
        names = set(inspect(db.get_bind()).get_table_names())
    except Exception:
        return False
    return all(t in names for t in TABLES)


def require_schema(db: Session) -> None:
    if not schema_ready(db):
        raise HTTPException(status_code=503, detail={
            "code": "MIGRATION_REQUIRED",
            "message": "Campus staff reporting and custody tracking are not enabled on this database yet."})


# --------------------------------------------------------------------------- roles
def is_moderator(user: Optional[models.User]) -> bool:
    return user is not None and user.is_admin == "true"


def is_campus_staff(db: Session, user: Optional[models.User]) -> bool:
    if user is None or not schema_ready(db):
        return False
    return db.query(models.UserRole).filter(
        models.UserRole.user_id == user.id, models.UserRole.role == CAMPUS_STAFF,
        models.UserRole.revoked_at.is_(None)).first() is not None


def reporter_role(db: Session, user: models.User) -> str:
    if is_moderator(user):
        return ROLE_MODERATOR
    return CAMPUS_STAFF if is_campus_staff(db, user) else ROLE_STUDENT


def get_campus_reporter(db: Session = Depends(get_db),
                        current_user: models.User = Depends(get_current_user)) -> models.User:
    """Campus staff reporters (and moderators). Authorisation is read from the database only."""
    require_schema(db)
    if not (is_moderator(current_user) or is_campus_staff(db, current_user)):
        raise HTTPException(status_code=403, detail={
            "code": "CAMPUS_STAFF_ONLY",
            "message": "Only authorised campus staff can use this form. Ask the Lost & Found office to enable your account."})
    return current_user


# --------------------------------------------------------------------------- custody
def _clean(text: Optional[str], limit: int) -> Optional[str]:
    text = (text or "").strip()
    if len(text) > limit:
        raise HTTPException(status_code=400, detail={"code": "TEXT_TOO_LONG",
                                                     "message": f"Keep it under {limit} characters."})
    return text or None


def start_custody(db: Session, report: models.Report, user: models.User, *, state: str = WITH_FINDER,
                  discovered_at: Optional[datetime] = None, note: Optional[str] = None,
                  office: Optional[str] = None) -> Optional[models.CustodyRecord]:
    """Open the custody record for a new found report (does not commit).

    No-op (returns None) for lost reports or before the migration, so report filing never breaks.
    The first event records who found it; a handover declared at filing is a second event.
    """
    if report.report_type != "found" or not schema_ready(db):
        return None
    if state not in INITIAL_STATES:
        raise HTTPException(status_code=400, detail={
            "code": "INVALID_INITIAL_CUSTODY",
            "message": "When filing, the item is either still with you or handed to Lost & Found."})
    note, office = _clean(note, MAX_NOTE), _clean(office, MAX_OFFICE)
    t0 = datetime.now(timezone.utc)  # explicit, µs-precise timestamps keep the audit order exact
    record = models.CustodyRecord(report_id=report.report_id, reporter_user_id=user.id,
                                  reporter_role=reporter_role(db, user), discovered_at=discovered_at,
                                  state=WITH_FINDER)
    db.add(record)
    db.add(models.CustodyEvent(report_id=report.report_id, from_state=None, to_state=WITH_FINDER,
                               actor_user_id=user.id, actor_role=FINDER, created_at=t0,
                               note=None if state == HANDED_OVER else note))
    if state == HANDED_OVER:
        record.state, record.office = HANDED_OVER, office
        db.add(models.CustodyEvent(report_id=report.report_id, from_state=WITH_FINDER, to_state=HANDED_OVER,
                                   actor_user_id=user.id, actor_role=FINDER, note=note, office=office,
                                   created_at=t0 + timedelta(microseconds=1)))
    return record


def _has_approved_claim(db: Session, report_id: str) -> bool:
    return db.query(models.Claim).filter(models.Claim.report_id == report_id,
                                         models.Claim.status == "approved").first() is not None


def transition(db: Session, report: models.Report, actor: models.User, to_state: str,
               note: Optional[str] = None, office: Optional[str] = None) -> models.CustodyRecord:
    """Apply one custody move after checking who may make it. Commits."""
    require_schema(db)
    record = db.query(models.CustodyRecord).filter(models.CustodyRecord.report_id == report.report_id).first()
    if record is None:
        raise HTTPException(status_code=404, detail={
            "code": "CUSTODY_NOT_TRACKED",
            "message": "Custody is not tracked for this report (it was filed before custody tracking existed)."})
    if to_state not in STATES:
        raise HTTPException(status_code=400, detail={"code": "UNKNOWN_CUSTODY_STATE",
                                                     "message": f"Unknown custody state '{to_state}'."})
    rule = TRANSITIONS.get((record.state, to_state))
    if rule is None:
        raise HTTPException(status_code=409, detail={
            "code": "INVALID_CUSTODY_TRANSITION",
            "message": f"Custody cannot move from {record.state} to {to_state}.",
            "allowed": sorted(t for (f, t) in TRANSITIONS if f == record.state)})

    is_finder = report.user_id is not None and report.user_id == actor.id
    # A moderator acting on an item uses moderator authority; the finder role only covers their own item.
    acting = MODERATOR if (is_moderator(actor) and MODERATOR in rule.actors) else (
        FINDER if (is_finder and FINDER in rule.actors) else None)
    if acting is None:
        raise HTTPException(status_code=403, detail={
            "code": "CUSTODY_FORBIDDEN",
            "message": "Only the Lost & Found office can confirm this step." if rule.actors == {MODERATOR}
                       else "Only the person who reported this item (or the Lost & Found office) can do this."})

    note, office = _clean(note, MAX_NOTE), _clean(office, MAX_OFFICE)
    if acting in rule.note_required_for and not note:
        raise HTTPException(status_code=400, detail={"code": "NOTE_REQUIRED",
                                                     "message": "Add a short note explaining this change."})
    if rule.needs_approved_claim and not _has_approved_claim(db, report.report_id):
        raise HTTPException(status_code=409, detail={
            "code": "OWNERSHIP_NOT_VERIFIED",
            "message": "Approve the owner's claim before recording the item as returned."})

    now = datetime.now(timezone.utc)
    previous = record.state
    record.state = to_state
    if to_state == HANDED_OVER:
        record.office = office or record.office
    elif to_state == RECEIVED_BY_OFFICE:
        record.office = office or record.office
        record.received_by_user_id, record.received_at = actor.id, now
    elif to_state == RETURNED_TO_OWNER:
        record.returned_by_user_id, record.returned_at = actor.id, now
    elif to_state == WITH_FINDER:
        record.office = None
    if previous == WITH_FINDER and to_state != WITH_FINDER:
        # No longer in the finder's hands: the 14-day "please hand it in" reminder is moot.
        from src.api.services import reminders
        reminders.cancel(db, report.report_id, f"custody_{to_state.lower()}", now)
    db.add(models.CustodyEvent(report_id=report.report_id, from_state=previous, to_state=to_state,
                               actor_user_id=actor.id, actor_role=acting, note=note, created_at=now,
                               office=office if to_state in (HANDED_OVER, RECEIVED_BY_OFFICE) else None))
    db.commit()
    db.refresh(record)
    return record


def can_view_custody(report: models.Report, viewer: models.User) -> bool:
    """Full custody history: the person who reported the item and moderators only."""
    return is_moderator(viewer) or (report.user_id is not None and report.user_id == viewer.id)


def allowed_moves(record: models.CustodyRecord, report: models.Report, viewer: models.User) -> list[str]:
    """Moves this viewer may attempt from the current state (claim check happens on submit)."""
    is_finder = report.user_id is not None and report.user_id == viewer.id
    out = []
    for (frm, to), rule in TRANSITIONS.items():
        if frm != record.state:
            continue
        if (MODERATOR in rule.actors and is_moderator(viewer)) or (FINDER in rule.actors and is_finder):
            out.append(to)
    return out


def serialize(db: Session, record: models.CustodyRecord, report: models.Report, viewer: models.User,
              *, with_history: bool = True) -> dict:
    """Custody view for the finder or a moderator. Actor user IDs are shown to moderators only."""
    mod = is_moderator(viewer)
    out = {
        "report_id": record.report_id,
        "state": record.state,
        "reporter_role": record.reporter_role,
        "discovered_at": record.discovered_at,
        "office": record.office,
        "received_at": record.received_at,
        "returned_at": record.returned_at,
        "updated_at": record.updated_at,
        "allowed_moves": allowed_moves(record, report, viewer),
        "has_approved_claim": _has_approved_claim(db, report.report_id) if mod else None,
    }
    if mod:
        out["received_by_user_id"] = record.received_by_user_id
        out["reporter_user_id"] = record.reporter_user_id
    if with_history:
        events = db.query(models.CustodyEvent).filter(models.CustodyEvent.report_id == record.report_id) \
            .order_by(models.CustodyEvent.created_at, models.CustodyEvent.event_id).all()
        out["history"] = [{
            "from_state": e.from_state, "to_state": e.to_state, "actor_role": e.actor_role,
            "note": e.note, "office": e.office, "created_at": e.created_at,
            **({"actor_user_id": e.actor_user_id} if mod else {}),
        } for e in events]
    return out
