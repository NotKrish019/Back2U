"""Ownership claims (finder-first review; see src/api/services/claim_flow.py for the states).

Authorization is checked here, per claim, against the relationship between the signed-in account,
the claim and the found report:
- claimant  = claims.claimer_user_id      -> sees their claim, its status, shared contact details
- finder    = claims.finder_user_id AND the found report's user_id -> reviews, accepts/rejects, shares
- staff     = users.is_admin == "true"     -> sees everything (admin router decides finally)
Anyone else gets 404 (the claim's existence is not revealed). Claimant identity is never shown to
the finder; finder contact details only reach the claimant after the finder explicitly shares them.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.api import models
from src.api.auth import get_current_user
from src.api.database import get_db
from src.api.models import Claim, Report, User
from src.api.services import claim_flow as flow

router = APIRouter()

MAX_PROOF = 2000


class ClaimCreate(BaseModel):
    report_id: str
    proof_text: str
    lost_report_id: Optional[str] = None   # the claimant's own lost report, when they have one


class ClaimOut(BaseModel):
    claim_id: str
    report_id: str
    status: str
    proof_text: str

    class Config:
        from_attributes = True


class RejectBody(BaseModel):
    confirm: bool = False
    reason: Optional[str] = Field(None, max_length=300)


class ContactBody(BaseModel):
    name: str = Field("", max_length=200)
    email: Optional[str] = Field(None, max_length=300)
    phone: Optional[str] = Field(None, max_length=40)
    instructions: Optional[str] = Field(None, max_length=1000)
    consent: bool = False


class StaffReviewBody(BaseModel):
    message: Optional[str] = Field(None, max_length=500)


def _is_staff(user: User) -> bool:
    return user.is_admin == "true"


def _is_finder(claim: Claim, user: User) -> bool:
    report = claim.report
    return bool(claim.finder_user_id and claim.finder_user_id == user.id
                and report is not None and report.user_id == user.id)


def _load(db: Session, claim_id: str, user: User) -> tuple[Claim, str]:
    """(claim, viewer role) or 404 for anyone who is not claimant, finder or staff."""
    claim = db.query(Claim).filter(Claim.claim_id == claim_id).first()
    if claim is not None:
        if claim.claimer_user_id == user.id:
            return claim, "claimant"
        if _is_finder(claim, user):
            return claim, "finder"
        if _is_staff(user):
            return claim, "staff"
    raise HTTPException(status_code=404, detail={"code": "CLAIM_NOT_FOUND", "message": "Claim not found."})


def _report_summary(r: Optional[Report], include_image: bool) -> Optional[dict]:
    if r is None:
        return None
    out = {"report_id": r.report_id, "report_type": r.report_type, "item_category": r.item_category,
           "description": r.description, "location": r.location, "status": r.status,
           "created_at": r.created_at}
    if include_image:
        out["image_reference"] = r.image_reference
    return out


def _last_note(db: Session, claim: Claim, to_status: str) -> Optional[str]:
    ev = db.query(models.ClaimEvent).filter(models.ClaimEvent.claim_id == claim.claim_id,
                                            models.ClaimEvent.to_status == to_status) \
        .order_by(models.ClaimEvent.created_at.desc()).first()
    return ev.note if ev else None


def _view(db: Session, claim: Claim, role: str) -> dict:
    """What this viewer may see of the claim. The claimant's identity is never included."""
    found = claim.report
    lost = db.get(Report, claim.lost_report_id) if claim.lost_report_id else None
    contact = db.get(models.ClaimContact, claim.claim_id)
    out = {
        "claim_id": claim.claim_id, "report_id": claim.report_id, "status": claim.status,
        "proof_text": claim.proof_text, "created_at": claim.created_at, "updated_at": claim.updated_at,
        "viewer_role": role, "item_category": found.item_category if found else None,
        "report_status": found.status if found else None,
        "contact_shared": contact is not None,
        "finder_reason": _last_note(db, claim, flow.FINDER_REJECTED),
        "lost_report": _report_summary(lost, include_image=True),   # lost photos are public by design
    }
    if role in ("finder", "staff"):
        out["found_report"] = _report_summary(found, include_image=True)   # finder's own report / staff
        out["can_decide"] = role == "finder" and claim.status == flow.PENDING_FINDER
        out["needs_contact"] = role == "finder" and claim.status == flow.FINDER_ACCEPTED
    else:
        out["found_report"] = _report_summary(found, include_image=False)
        out["can_ask_staff"] = claim.status == flow.FINDER_REJECTED
    return out


# --------------------------------------------------------------------------- claimant
@router.post("", response_model=ClaimOut, status_code=201)
def create_claim(claim_data: ClaimCreate, db: Session = Depends(get_db),
                 current_user: User = Depends(get_current_user)):
    report = db.query(Report).filter(Report.report_id == claim_data.report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail={"code": "REPORT_NOT_FOUND",
                                                     "message": "Target report not found."})
    if report.report_type != "found":
        raise HTTPException(status_code=400, detail={"code": "NOT_A_FOUND_REPORT",
                                                     "message": "You can only claim 'found' reports."})
    if report.user_id == current_user.id:
        raise HTTPException(status_code=400, detail={"code": "OWN_REPORT",
                                                     "message": "You cannot claim your own found report."})
    if report.status != "open":
        raise HTTPException(status_code=409, detail={"code": "REPORT_NOT_OPEN",
                                                     "message": "This item has already been returned or closed."})
    proof = (claim_data.proof_text or "").strip()
    if not proof:
        raise HTTPException(status_code=400, detail={"code": "PROOF_REQUIRED",
                                                     "message": "Describe something only the owner would know."})
    if len(proof) > MAX_PROOF:
        raise HTTPException(status_code=400, detail={"code": "PROOF_TOO_LONG",
                                                     "message": f"Keep the proof under {MAX_PROOF} characters."})
    mine = db.query(Claim).filter(Claim.report_id == claim_data.report_id,
                                  Claim.claimer_user_id == current_user.id)
    if mine.filter(Claim.status.in_(flow.ACTIVE)).first():
        raise HTTPException(status_code=409, detail={"code": "DUPLICATE_CLAIM",
                                                     "message": "You already have a claim for this report."})
    if mine.filter(Claim.status.in_((flow.FINDER_REJECTED,))).first():
        raise HTTPException(status_code=409, detail={
            "code": "REJECTED_BY_FINDER",
            "message": "The finder didn't accept your earlier claim. Ask university staff to review it instead."})
    lost_id = claim_data.lost_report_id
    if lost_id:
        lost = db.get(Report, lost_id)
        if lost is None or lost.user_id != current_user.id or lost.report_type != "lost":
            raise HTTPException(status_code=400, detail={"code": "INVALID_LOST_REPORT",
                                                         "message": "That lost report isn't one of yours."})
    claim = Claim(report_id=report.report_id, claimer_user_id=current_user.id, proof_text=proof,
                  lost_report_id=lost_id)
    flow.start(db, claim, report, current_user)
    db.commit()
    db.refresh(claim)
    return claim


@router.get("")
def get_my_claims(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Claims I made (as the claimant), newest first."""
    claims = db.query(Claim).filter(Claim.claimer_user_id == current_user.id) \
        .order_by(Claim.created_at.desc()).all()
    return [_view(db, c, "claimant") for c in claims]


@router.get("/incoming")
def get_incoming_claims(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Claims on found items I reported (as the finder), newest first."""
    claims = db.query(Claim).join(Report, Report.report_id == Claim.report_id).filter(
        Claim.finder_user_id == current_user.id, Report.user_id == current_user.id,
    ).order_by(Claim.created_at.desc()).all()
    return [_view(db, c, "finder") for c in claims]


@router.get("/{claim_id}")
def get_claim(claim_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    claim, role = _load(db, claim_id, current_user)
    return _view(db, claim, role)


@router.post("/{claim_id}/staff-review")
def ask_staff_to_review(claim_id: str, body: StaffReviewBody, db: Session = Depends(get_db),
                        current_user: User = Depends(get_current_user)):
    claim, role = _load(db, claim_id, current_user)
    if role != "claimant":
        raise HTTPException(status_code=403, detail={"code": "NOT_CLAIMANT",
                                                     "message": "Only the person who made the claim can ask for this."})
    flow.ask_staff(db, claim, current_user, (body.message or "").strip() or None)
    db.commit()
    return _view(db, db.get(Claim, claim_id), role)


# --------------------------------------------------------------------------- finder
def _require_finder(db: Session, claim_id: str, user: User) -> Claim:
    claim, role = _load(db, claim_id, user)
    if role != "finder":
        raise HTTPException(status_code=403, detail={"code": "NOT_FINDER",
                                                     "message": "Only the person who reported finding this item can do this."})
    if claim.report is None or claim.report.status != "open":
        raise HTTPException(status_code=409, detail={"code": "REPORT_NOT_OPEN",
                                                     "message": "This item has already been returned or closed."})
    return claim


@router.post("/{claim_id}/accept")
def accept_claim(claim_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    claim = _require_finder(db, claim_id, current_user)
    flow.accept(db, claim, current_user)
    db.commit()
    return _view(db, db.get(Claim, claim_id), "finder")


@router.post("/{claim_id}/reject")
def reject_claim(claim_id: str, body: RejectBody, db: Session = Depends(get_db),
                 current_user: User = Depends(get_current_user)):
    claim = _require_finder(db, claim_id, current_user)
    if body.confirm is not True:
        raise HTTPException(status_code=422, detail={"code": "CONFIRM_REQUIRED",
                                                     "message": "Confirm that you want to reject this claim."})
    flow.reject(db, claim, current_user, (body.reason or "").strip() or None)
    db.commit()
    return _view(db, db.get(Claim, claim_id), "finder")


@router.post("/{claim_id}/contact")
def share_contact_details(claim_id: str, body: ContactBody, db: Session = Depends(get_db),
                          current_user: User = Depends(get_current_user)):
    claim = _require_finder(db, claim_id, current_user)
    flow.share_contact(db, claim, current_user, body.model_dump(), body.consent)
    db.commit()
    return _view(db, db.get(Claim, claim_id), "finder")


@router.get("/{claim_id}/contact")
def get_shared_contact(claim_id: str, db: Session = Depends(get_db),
                       current_user: User = Depends(get_current_user)):
    """The contact details the finder agreed to share: claimant (after sharing), finder, staff only."""
    claim, role = _load(db, claim_id, current_user)
    contact = db.get(models.ClaimContact, claim.claim_id)
    if contact is None or (role == "claimant" and claim.status not in (flow.CONTACT_SHARED, flow.APPROVED)):
        raise HTTPException(status_code=404, detail={"code": "CONTACT_NOT_SHARED",
                                                     "message": "The finder has not shared contact details."})
    return {"name": contact.contact_name, "email": contact.contact_email, "phone": contact.contact_phone,
            "instructions": contact.instructions, "consented_at": contact.consented_at,
            "consent_text": contact.consent_text}
