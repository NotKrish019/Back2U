"""Finder-first ownership claims: states, who may move them, audit trail, notifications.

    claimant submits ─▶ pending_finder ──finder accepts──▶ finder_accepted ──finder shares contact
                             │                                               details + consent──▶ contact_shared
                             └──finder rejects──▶ finder_rejected ──claimant asks staff──▶ staff_review
    staff (any active or rejected state) ─▶ approved | denied      (approval = item returned/resolved)
    "pending": staff-first claim (made before finder review existed, or no finder account).

Nothing here resolves a report: accepting a claim and sharing contact details is not a return.
Every move is one conditional UPDATE (WHERE status = <expected>), so a double click or two
simultaneous requests cannot both succeed, and the partial unique index on claims lets only one
claim per found report be finder-accepted at a time. Each move writes a ClaimEvent (who, role,
when, from, to, note) and its notifications/emails in the same transaction.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.api import models
from src.api.services.mailer import utcnow
from src.api.services.notify import notify, office_lines

LEGACY_PENDING = "pending"
PENDING_FINDER = "pending_finder"
FINDER_ACCEPTED = "finder_accepted"
CONTACT_SHARED = "contact_shared"
FINDER_REJECTED = "finder_rejected"
STAFF_REVIEW = "staff_review"
APPROVED, DENIED = "approved", "denied"

# A claim in one of these blocks a second claim by the same person on the same report.
ACTIVE = (LEGACY_PENDING, PENDING_FINDER, FINDER_ACCEPTED, CONTACT_SHARED, STAFF_REVIEW, APPROVED)
# Still undecided: counts as "claim in progress" for reminders and is closed when staff approve another.
OPEN = (LEGACY_PENDING, PENDING_FINDER, FINDER_ACCEPTED, CONTACT_SHARED, STAFF_REVIEW)
# Staff may give the final decision from any of these (including overriding a finder rejection).
STAFF_DECIDABLE = OPEN + (FINDER_REJECTED,)

CONSENT_TEXT = "I agree to share the contact details entered above with the person who submitted this claim."
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9 ()\-]{5,24}$")


def _err(status: int, code: str, message: str):
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


def item_name(report: Optional[models.Report]) -> str:
    cat = (report.item_category if report else None) or "item"
    return cat.replace("_", " ")


def record(db: Session, claim: models.Claim, from_status: Optional[str], to_status: str,
           actor: Optional[models.User], role: str, note: Optional[str] = None,
           now: Optional[datetime] = None) -> None:
    db.add(models.ClaimEvent(claim_id=claim.claim_id, from_status=from_status, to_status=to_status,
                             actor_user_id=actor.id if actor else None, actor_role=role,
                             note=(note or None), created_at=now or utcnow()))


def move(db: Session, claim: models.Claim, expected: tuple, to_status: str, actor, role: str,
         note: Optional[str] = None, now: Optional[datetime] = None) -> str:
    """Atomically move ``claim`` from one of ``expected`` to ``to_status``; 409 if it already moved."""
    now = now or utcnow()
    current = claim.status
    if current not in expected:
        _err(409, "INVALID_STATUS_TRANSITION",
             f"This claim is '{current}' and can no longer be moved to '{to_status}'.")
    try:
        moved = db.execute(update(models.Claim).where(
            models.Claim.claim_id == claim.claim_id, models.Claim.status == current,
        ).values(status=to_status, updated_at=now)).rowcount
        db.flush()
    except IntegrityError:
        db.rollback()
        _err(409, "ANOTHER_CLAIM_ACCEPTED",
             "You have already accepted another claim for this item. Staff can help if that was a mistake.")
    if moved != 1:
        db.rollback()
        _err(409, "INVALID_STATUS_TRANSITION", "This claim was updated by someone else. Reload and try again.")
    record(db, claim, current, to_status, actor, role, note, now)
    db.expire(claim, ["status", "updated_at"])
    return current


# --------------------------------------------------------------------------- submission
def start(db: Session, claim: models.Claim, report: models.Report, claimant: models.User,
          now: Optional[datetime] = None) -> None:
    """Route a new claim: to the finder when the found report has a finder account, else to staff."""
    now = now or utcnow()
    finder = db.get(models.User, report.user_id) if report.user_id else None
    if finder is not None and finder.id != claimant.id:
        claim.finder_user_id = finder.id
        claim.status = PENDING_FINDER
    else:
        claim.status = LEGACY_PENDING
    claim.updated_at = now
    db.add(claim)
    db.flush()
    record(db, claim, None, claim.status, claimant, "claimant", now=now)
    name = item_name(report)
    if claim.status == PENDING_FINDER:
        notify(db, finder, key=f"claim:{claim.claim_id}:submitted", kind="claim_submitted",
               title="Someone has claimed an item you reported finding.",
               body=f"A user has submitted a claim for the {name} you reported. Please review the "
                    "ownership information they gave and decide whether the claim appears correct.",
               link_path=f"/claims?claim={claim.claim_id}", claim_id=claim.claim_id, report_id=report.report_id,
               email_subject="BACK2U — Someone has claimed an item you reported finding",
               email_body=f"Hello,\n\nA user has submitted a claim for the {name} you reported finding "
                          f"(report {report.report_id}).\n\nPlease sign in to BACK2U to review the "
                          "ownership information they gave and accept or reject the claim.", now=now)
    else:
        for admin in db.query(models.User).filter(models.User.is_admin == "true"):
            notify(db, admin, key=f"claim:{claim.claim_id}:staff:{admin.id}", kind="claim_for_staff",
                   title="A claim needs staff review.", body=f"A claim on a {name} (report {report.report_id}) "
                   "has no finder account to review it.", link_path="/staff", claim_id=claim.claim_id,
                   report_id=report.report_id, now=now)


# --------------------------------------------------------------------------- finder actions
def accept(db: Session, claim: models.Claim, finder: models.User, now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    move(db, claim, (PENDING_FINDER,), FINDER_ACCEPTED, finder, "finder", now=now)


def reject(db: Session, claim: models.Claim, finder: models.User, reason: Optional[str],
           now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    move(db, claim, (PENDING_FINDER,), FINDER_REJECTED, finder, "finder", note=reason, now=now)
    report, claimant = claim.report, db.get(models.User, claim.claimer_user_id)
    name = item_name(report)
    notify(db, claimant, key=f"claim:{claim.claim_id}:rejected", kind="claim_rejected",
           title="Your claim was not accepted by the finder.",
           body="The person who reported finding the item did not recognise your claim as a match. If you "
                "still believe the item belongs to you, please contact the university's Lost and Found "
                "staff for further assistance and review.",
           link_path=f"/claims?claim={claim.claim_id}", claim_id=claim.claim_id,
           report_id=claim.report_id,
           email_subject="BACK2U — Your claim was not accepted by the finder",
           email_body=f"Hello,\n\nThe person who reported finding the {name} (report {claim.report_id}) did "
                      "not recognise your claim as a match.\n\nIf you still believe the item belongs to "
                      "you, please contact the university's Lost and Found staff for further assistance "
                      f"and review. You can also ask staff to review the claim in BACK2U.\n\n{office_lines()}",
           now=now)


def validate_contact(name: str, email: Optional[str], phone: Optional[str], instructions: Optional[str]) -> dict:
    name = (name or "").strip()
    email = (email or "").strip() or None
    phone = (phone or "").strip() or None
    instructions = (instructions or "").strip() or None
    if not 1 <= len(name) <= 80:
        _err(422, "CONTACT_NAME_REQUIRED", "Enter the name the owner should ask for (up to 80 characters).")
    if not email and not phone:
        _err(422, "CONTACT_METHOD_REQUIRED", "Give at least an email address or a phone number.")
    if email and (len(email) > 254 or not EMAIL_RE.match(email)):
        _err(422, "CONTACT_EMAIL_INVALID", "That email address doesn't look right.")
    if phone and not PHONE_RE.match(phone):
        _err(422, "CONTACT_PHONE_INVALID", "That phone number doesn't look right.")
    if instructions and len(instructions) > 500:
        _err(422, "INSTRUCTIONS_TOO_LONG", "Keep the instructions under 500 characters.")
    return {"contact_name": name, "contact_email": email, "contact_phone": phone, "instructions": instructions}


def share_contact(db: Session, claim: models.Claim, finder: models.User, details: dict, consent: bool,
                  now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    if consent is not True:
        _err(422, "CONSENT_REQUIRED", "Tick the box to agree to share these details with the claimant.")
    clean = validate_contact(details.get("name"), details.get("email"), details.get("phone"),
                             details.get("instructions"))
    if db.get(models.ClaimContact, claim.claim_id) is not None:
        _err(409, "CONTACT_ALREADY_SHARED", "Contact details were already shared for this claim.")
    move(db, claim, (FINDER_ACCEPTED,), CONTACT_SHARED, finder, "finder", now=now)
    db.add(models.ClaimContact(claim_id=claim.claim_id, finder_user_id=finder.id, consent_text=CONSENT_TEXT,
                               consented_at=now, **clean))
    claimant = db.get(models.User, claim.claimer_user_id)
    name = item_name(claim.report)
    notify(db, claimant, key=f"claim:{claim.claim_id}:accepted", kind="claim_accepted",
           title="Good news! Your claim has been accepted.",
           body="The person who reported finding this item has reviewed your claim and accepted it. You can "
                "now contact them to coordinate the next steps for recovering your item.",
           link_path=f"/claims?claim={claim.claim_id}", claim_id=claim.claim_id, report_id=claim.report_id,
           email_subject="BACK2U — Good news! Your claim has been accepted",
           email_body=f"Hello,\n\nThe person who reported finding the {name} (report {claim.report_id}) has "
                      "reviewed your claim and accepted it. Sign in to BACK2U to see the contact details they "
                      "agreed to share, and arrange the return of your item.", now=now)


# --------------------------------------------------------------------------- claimant / staff
def ask_staff(db: Session, claim: models.Claim, claimant: models.User, message: Optional[str],
              now: Optional[datetime] = None) -> None:
    now = now or utcnow()
    move(db, claim, (FINDER_REJECTED,), STAFF_REVIEW, claimant, "claimant", note=message, now=now)
    for admin in db.query(models.User).filter(models.User.is_admin == "true"):
        notify(db, admin, key=f"claim:{claim.claim_id}:staff_review:{admin.id}", kind="claim_for_staff",
               title="A claimant disputes a finder's rejection.",
               body=f"Claim on a {item_name(claim.report)} (report {claim.report_id}) was rejected by the finder; "
                    "the claimant asked staff to review it.",
               link_path="/staff", claim_id=claim.claim_id, report_id=claim.report_id, now=now)


def staff_decided(db: Session, claim: models.Claim, staff: models.User, decision: str,
                  now: Optional[datetime] = None) -> None:
    """Notify the claimant of a staff decision (the move itself is done by the admin router)."""
    claimant = db.get(models.User, claim.claimer_user_id)
    if decision == APPROVED:
        title, body = ("Your claim was approved by staff.",
                       "University staff verified your claim and recorded the item as returned to you.")
    else:
        title, body = ("Your claim was not approved by staff.",
                       "University staff reviewed your claim and could not verify ownership.")
    notify(db, claimant, key=f"claim:{claim.claim_id}:staff:{decision}", kind=f"claim_{decision}",
           title=title, body=body, link_path=f"/claims?claim={claim.claim_id}", claim_id=claim.claim_id,
           report_id=claim.report_id, email_subject=f"BACK2U — {title}", now=now)


# --------------------------------------------------------------------------- existing claims
def adopt_legacy_claims(db: Session, now: Optional[datetime] = None) -> int:
    """Move every undecided staff-first claim ("pending") into finder review, when its found report
    has a finder account. Runs at API startup; idempotent. Decided claims (approved / denied) and
    claims on reports with no finder account are left as they are. Each move is audited
    (actor "system") and the finder is notified like for a new claim. Does not commit."""
    now = now or utcnow()
    moved = 0
    for claim in db.query(models.Claim).filter(models.Claim.status == LEGACY_PENDING).all():
        report = claim.report
        finder = db.get(models.User, report.user_id) if report is not None and report.user_id else None
        if finder is None or finder.id == claim.claimer_user_id or report.status != "open":
            continue
        done = db.execute(update(models.Claim).where(
            models.Claim.claim_id == claim.claim_id, models.Claim.status == LEGACY_PENDING,
        ).values(status=PENDING_FINDER, finder_user_id=finder.id, updated_at=now)).rowcount
        if done != 1:
            continue
        record(db, claim, LEGACY_PENDING, PENDING_FINDER, None, "system",
               note="Existing claim moved to finder review.", now=now)
        name = item_name(report)
        notify(db, finder, key=f"claim:{claim.claim_id}:submitted", kind="claim_submitted",
               title="Someone has claimed an item you reported finding.",
               body=f"A user has submitted a claim for the {name} you reported. Please review the "
                    "ownership information they gave and decide whether the claim appears correct.",
               link_path=f"/claims?claim={claim.claim_id}", claim_id=claim.claim_id, report_id=report.report_id,
               email_subject="BACK2U — Someone has claimed an item you reported finding",
               email_body=f"Hello,\n\nA user has submitted a claim for the {name} you reported finding "
                          f"(report {report.report_id}).\n\nPlease sign in to BACK2U to review the "
                          "ownership information they gave and accept or reject the claim.", now=now)
        moved += 1
    return moved
