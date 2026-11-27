"""Campus Staff Reporter form, physical custody tracking, and campus-staff role management.

Authorisation is always decided here on the server (``get_current_user`` / ``get_admin_user`` /
``custody.get_campus_reporter``); the frontend only decides what to render.
"""
from datetime import datetime, timedelta, timezone
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from src.api import models, schemas
from src.api.auth import get_admin_user, get_current_user
from src.api.categories_public import CAMPUS_CATEGORIES
from src.api.database import get_db
from src.api.services import custody
from src.api.services.privacy import image_for_viewer

router = APIRouter(tags=["campus-custody"])


# --------------------------------------------------------------------------- campus found reports
class CampusFoundReportCreate(BaseModel):
    item_category: str = Field(..., description="one of the supported categories, or 'other'")
    item_name: Optional[str] = Field(None, max_length=80, description="required when item_category is 'other'")
    description: str = Field(..., min_length=3, max_length=1000)
    image_reference: Optional[str] = None
    location: str = Field(..., min_length=2, max_length=160)
    discovered_at: datetime
    custody_state: Literal["WITH_FINDER", "HANDED_OVER"] = "WITH_FINDER"
    office: Optional[str] = Field(None, max_length=custody.MAX_OFFICE)
    handover_note: Optional[str] = Field(None, max_length=custody.MAX_NOTE)


def _bad(code: str, message: str, status: int = 400):
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


@router.post("/campus/found-reports", response_model=schemas.ReportOut, status_code=201)
def create_campus_found_report(body: CampusFoundReportCreate, db: Session = Depends(get_db),
                               reporter: models.User = Depends(custody.get_campus_reporter)):
    """A found item reported by an authorised campus employee.

    Goes through the same report creation, photo indexing, open-set gate and opposite-direction
    matching as every other found report (``reports.insert_report`` + ``index_and_auto_match``).
    """
    from src.api.routers.reports import index_and_auto_match, insert_report

    category = body.item_category.strip().lower()
    if category not in CAMPUS_CATEGORIES:
        _bad("UNSUPPORTED_CATEGORY", "Choose one of the listed item types, or 'Other'.")
    if category == "other" and not (body.item_name or "").strip():
        _bad("ITEM_NAME_REQUIRED", "Say what the item is.")
    discovered = body.discovered_at if body.discovered_at.tzinfo else body.discovered_at.replace(tzinfo=timezone.utc)
    if discovered > datetime.now(timezone.utc) + timedelta(minutes=5):
        _bad("DISCOVERED_IN_FUTURE", "The discovery time can't be in the future.")
    if not body.description.strip() or not body.location.strip():
        _bad("FIELDS_REQUIRED", "Add a description and where the item was found.")

    report_in = schemas.ReportCreate(
        report_type="found",
        # 'other' keeps the employee's wording as the item name; the category stays unset, exactly
        # like a free-text item on the student form. Unsupported photos are still rejected by the ML gate.
        item_category=(body.item_name.strip() if category == "other" else category),
        description=body.description.strip(),
        image_reference=body.image_reference,
        location=body.location.strip(),
        # structured where/when, used by context matching (context_match.py)
        attributes={"event_at": discovered.isoformat(), "place": body.location.strip()},
    )
    report = insert_report(db, report_in, reporter)
    custody.start_custody(db, report, reporter, state=body.custody_state, discovered_at=discovered,
                          note=body.handover_note, office=body.office)
    db.commit()
    db.refresh(report)
    index_and_auto_match(db, report)
    return report


# --------------------------------------------------------------------------- finder views
def _report_or_404(db: Session, report_id: str) -> models.Report:
    report = db.query(models.Report).filter(models.Report.report_id == report_id).first()
    if report is None:
        _bad("REPORT_NOT_FOUND", "The requested report was not found.", 404)
    return report


def _summary(report: models.Report, viewer: models.User, db: Session) -> dict:
    image, blurred = image_for_viewer(report, viewer, db)
    return {"report_id": report.report_id, "item_category": report.item_category,
            "description": report.description, "location": report.location,
            "status": report.status, "created_at": report.created_at,
            "image_reference": image, "image_blurred": blurred}


@router.get("/custody/mine")
def my_custody(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The signed-in user's own found reports with their custody status (any role)."""
    custody.require_schema(db)
    rows = db.query(models.Report, models.CustodyRecord).outerjoin(
        models.CustodyRecord, models.CustodyRecord.report_id == models.Report.report_id).filter(
        models.Report.user_id == current_user.id, models.Report.report_type == "found").order_by(
        desc(models.Report.created_at)).all()
    return [{"report": _summary(r, current_user, db),
             "custody": custody.serialize(db, rec, r, current_user) if rec else None} for r, rec in rows]


@router.get("/custody/{report_id}")
def get_custody(report_id: str, db: Session = Depends(get_db),
                current_user: models.User = Depends(get_current_user)):
    custody.require_schema(db)
    report = _report_or_404(db, report_id)
    if not custody.can_view_custody(report, current_user):
        _bad("CUSTODY_FORBIDDEN", "Only the person who reported this item and Lost & Found staff can see its custody.", 403)
    record = db.query(models.CustodyRecord).filter(models.CustodyRecord.report_id == report_id).first()
    if record is None:
        _bad("CUSTODY_NOT_TRACKED", "Custody is not tracked for this report.", 404)
    return custody.serialize(db, record, report, current_user)


class CustodyMove(BaseModel):
    to_state: str
    note: Optional[str] = Field(None, max_length=custody.MAX_NOTE)
    office: Optional[str] = Field(None, max_length=custody.MAX_OFFICE)


@router.post("/custody/{report_id}/transitions")
def move_custody(report_id: str, move: CustodyMove, db: Session = Depends(get_db),
                 current_user: models.User = Depends(get_current_user)):
    """Finder: hand over / retract. Moderator: confirm receipt, reject a handover, record return."""
    custody.require_schema(db)
    report = _report_or_404(db, report_id)
    record = custody.transition(db, report, current_user, move.to_state, note=move.note, office=move.office)
    return custody.serialize(db, record, report, current_user)


# --------------------------------------------------------------------------- moderator
@router.get("/admin/custody")
def admin_custody(state: Optional[str] = None, db: Session = Depends(get_db),
                  moderator: models.User = Depends(get_admin_user)):
    """Custody queue for the Lost & Found office, newest change first."""
    custody.require_schema(db)
    q = db.query(models.CustodyRecord, models.Report).join(
        models.Report, models.Report.report_id == models.CustodyRecord.report_id)
    if state:
        if state not in custody.STATES:
            _bad("UNKNOWN_CUSTODY_STATE", f"Unknown custody state '{state}'.")
        q = q.filter(models.CustodyRecord.state == state)
    rows = q.order_by(desc(models.CustodyRecord.updated_at)).all()
    return [{"report": _summary(rep, moderator, db),
             "custody": custody.serialize(db, rec, rep, moderator, with_history=False)} for rec, rep in rows]


class CampusStaffGrant(BaseModel):
    email: Optional[str] = Field(None, max_length=254)
    user_id: Optional[str] = Field(None, max_length=40)
    verification_note: str = Field(..., min_length=3, max_length=300)


def _role_out(role: models.UserRole, user: Optional[models.User]) -> dict:
    return {"user_id": role.user_id, "email": user.email if user else None,
            "display_name": user.display_name if user else None, "granted_at": role.granted_at,
            "granted_by_user_id": role.granted_by_user_id, "verification_note": role.verification_note}


@router.get("/admin/campus-staff")
def list_campus_staff(db: Session = Depends(get_db), moderator: models.User = Depends(get_admin_user)):
    custody.require_schema(db)
    roles = db.query(models.UserRole).filter(models.UserRole.role == custody.CAMPUS_STAFF,
                                             models.UserRole.revoked_at.is_(None)).order_by(
        desc(models.UserRole.granted_at)).all()
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_([r.user_id for r in roles])).all()}
    return [_role_out(r, users.get(r.user_id)) for r in roles]


@router.post("/admin/campus-staff", status_code=201)
def grant_campus_staff(body: CampusStaffGrant, db: Session = Depends(get_db),
                       moderator: models.User = Depends(get_admin_user)):
    """Authorise an existing account (the employee signs in once first) as a campus staff reporter.

    Only moderators reach this endpoint; there is no self-service path. Grants only the
    campus_staff role: moderator rights (is_admin) are never changed through the API.
    """
    custody.require_schema(db)
    if bool(body.email) == bool(body.user_id):
        _bad("ONE_IDENTIFIER", "Give the employee's account email or user ID (one of them).")
    q = db.query(models.User)
    user = (q.filter(models.User.id == body.user_id) if body.user_id else
            q.filter(models.User.email == body.email.strip().lower())).first()
    if user is None and body.email:  # emails from Firebase may keep their original case
        user = db.query(models.User).filter(models.User.email == body.email.strip()).first()
    if user is None:
        _bad("USER_NOT_FOUND", "No account found. Ask the employee to sign in to Back2U once, then try again.", 404)
    if custody.is_campus_staff(db, user):
        _bad("ALREADY_CAMPUS_STAFF", "This account is already a campus staff reporter.", 409)
    role = models.UserRole(user_id=user.id, role=custody.CAMPUS_STAFF, granted_by_user_id=moderator.id,
                           verification_note=body.verification_note.strip())
    db.add(role)
    db.commit()
    db.refresh(role)
    return _role_out(role, user)


@router.delete("/admin/campus-staff/{user_id}")
def revoke_campus_staff(user_id: str, db: Session = Depends(get_db),
                        moderator: models.User = Depends(get_admin_user)):
    custody.require_schema(db)
    roles = db.query(models.UserRole).filter(models.UserRole.user_id == user_id,
                                             models.UserRole.role == custody.CAMPUS_STAFF,
                                             models.UserRole.revoked_at.is_(None)).all()
    if not roles:
        _bad("NOT_CAMPUS_STAFF", "This account is not a campus staff reporter.", 404)
    now = datetime.now(timezone.utc)
    for r in roles:
        r.revoked_at, r.revoked_by_user_id = now, moderator.id
    db.commit()
    return {"user_id": user_id, "revoked": len(roles)}


@router.get("/campus/categories")
def campus_categories() -> List[str]:
    """Item types offered on the campus form (the ML-supported categories plus 'other')."""
    return list(CAMPUS_CATEGORIES)
