from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional
import json
from src.api import models, schemas
from src.api.database import get_db
from src.api.auth import get_current_user
from src.categories import normalize_category
from src.api.services.retrieval_service import to_browser_image
from src.api.schemas import RetrievalQuery
from src.api.auth import get_optional_user
from src.api.services.privacy import finder_contact, image_for_viewer, viewer_match
from src.api.services.report_cleanup import purge_report
from src.api.services import custody
import logging

log = logging.getLogger(__name__)
router = APIRouter()


def _public_report(report: models.Report, viewer, db: Session) -> schemas.ReportOut:
    """ReportOut with the found-photo privacy rule applied for this viewer."""
    out = schemas.ReportOut.model_validate(report)
    out.image_reference, out.image_blurred = image_for_viewer(report, viewer, db)
    contact = finder_contact(report, viewer, db)
    if contact:
        out.finder_email, out.finder_name = contact["email"], contact["name"]
    match = viewer_match(report, viewer, db)
    if match:
        out.viewer_lost_report_id = match.lost_report_id
    return out


def _normalized_category_and_attributes(raw_category, attributes):
    """Canonical category (or None) + attributes that keep the user's original wording."""
    canonical = normalize_category(raw_category)
    attrs = dict(attributes or {})
    raw = (raw_category or "").strip()
    if raw and raw.lower().replace(" ", "_").replace("-", "_") != canonical:
        attrs["item_name"] = raw
    return canonical, (json.dumps(attrs) if attrs else None)

@router.post("", response_model=schemas.ReportOut, status_code=201)
def create_report(
    report: schemas.ReportCreate, 
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_current_user)
):
    if report.report_type not in ["lost", "found"]:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_REPORT_TYPE",
                "message": "Report type must be 'lost' or 'found'."
            }
        )
    
    db_report = insert_report(db, report, current_user)
    # Found items start their physical-custody record with the finder (no-op before migration).
    custody.start_custody(db, db_report, current_user)
    db.commit()
    db.refresh(db_report)

    index_and_auto_match(db, db_report)
    return db_report


def insert_report(db: Session, report: schemas.ReportCreate, user: models.User) -> models.Report:
    """Add a report (and its new ItemInstance) to the session and flush. Does not commit.

    The single way reports are created, shared by the student form (POST /reports) and the campus
    staff form (POST /campus/found-reports), so both feed the same indexing and matching.
    """
    # Architecture: Always create a new ItemInstance when a new Report is filed.
    db_item = models.ItemInstance()
    db.add(db_item)
    db.flush() # flush to get the item_instance_id

    report.image_reference = to_browser_image(report.image_reference)
    category, attributes = _normalized_category_and_attributes(report.item_category, report.attributes)
    db_report = models.Report(
        report_type=report.report_type,
        item_instance_id=db_item.item_instance_id,
        item_category=category,
        description=report.description,
        image_reference=report.image_reference,
        attributes=attributes,
        location=report.location,
        user_id=user.id
    )
    db.add(db_report)
    db.flush()
    if db_report.report_type == "found":
        # Durable 14-day "hand it to university staff" check (services/reminders.py).
        from src.api.services import reminders
        reminders.schedule(db, db_report)
    return db_report


def report_query(report: models.Report, top_k: int = 5) -> Optional[RetrievalQuery]:
    """The search a saved report runs: its photo, description, category, place and time, against
    the opposite report type. Used by auto-match on creation AND by GET /{id}/potential-matches,
    so a report's potential matches are always computed the same way, in both directions.
    None when the report has neither a usable photo nor a description."""
    from src.api.services.context_match import report_context
    image = report.image_reference
    has_image = bool(image and image.startswith("data:image"))
    if not has_image and not report.description:
        return None
    ctx = report_context(report)  # where + when it was lost / found
    return RetrievalQuery(image=image if has_image else None, text=report.description, top_k=top_k,
                          query_type=report.report_type, item_category=report.item_category,
                          exclude_report_id=report.report_id, location=ctx.place or None,
                          event_at=ctx.when.isoformat() if ctx.when else None)


def index_and_auto_match(db: Session, db_report: models.Report) -> dict:
    """Index the new report's photo, then suggest matches in the correct direction.

    lost report  → compared with OPEN FOUND reports only
    found report → compared with OPEN LOST reports only
    A CandidateMatch is created only when ``matching.should_auto_match`` agrees (calibrated
    score threshold, ML decision "candidate", supported item, image query). Matches are
    suggestions for staff review, never proof of ownership. ML failures never fail the report.
    """
    from src.api.routers.retrieval import get_retrieval_service, run_search
    from src.api.services.index_sync import record_indexed
    from src.api.services.matching import AutoMatchPolicy, should_auto_match

    outcome = {"indexed": False, "matches_created": 0, "status": None}
    service = get_retrieval_service()
    image = db_report.image_reference
    has_image = bool(image and image.startswith("data:image"))
    try:
        if has_image:
            record_indexed(db, db_report, service.index_report(db_report, image))
            db.commit()
            outcome["indexed"] = True
    except Exception:
        log.exception("Indexing report %s failed; the startup/reindex sync will retry", db_report.report_id)

    query = report_query(db_report, top_k=5)
    if query is None:
        return outcome
    try:
        result = run_search(query, service, db)
    except Exception:
        log.exception("Auto-match search for report %s failed", db_report.report_id)
        return outcome
    outcome["status"] = result.status
    policy = AutoMatchPolicy.load()
    perception_decision = (result.perception or {}).get("decision")
    for item in result.results:
        # Staff suggestions use the conservative score (unchanged formula and threshold), not the
        # evidence-aware ranking score people see.
        s_score = item.suggestion_score if item.suggestion_score is not None else item.similarity_score
        s_decision = item.suggestion_decision if item.suggestion_score is not None else item.decision
        if not should_auto_match(s_score, s_decision, result.mode or "image",
                                 perception_decision, policy):
            continue
        lost_id, found_id = ((db_report.report_id, item.report_id) if db_report.report_type == "lost"
                             else (item.report_id, db_report.report_id))
        exists = db.query(models.CandidateMatch).filter(
            models.CandidateMatch.lost_report_id == lost_id,
            models.CandidateMatch.found_report_id == found_id).first()
        if not exists:
            db.add(models.CandidateMatch(lost_report_id=lost_id, found_report_id=found_id,
                                         similarity_score=s_score, status="pending"))
            outcome["matches_created"] += 1
    db.commit()
    return outcome


@router.get("", response_model=List[schemas.ReportOut])
def list_reports(
    report_type: Optional[str] = Query(None, description="Filter by 'lost' or 'found'"),
    status: Optional[str] = Query(None, description="Filter by status e.g. 'open'"),
    db: Session = Depends(get_db),
    viewer: Optional[models.User] = Depends(get_optional_user),
):
    """
    Public listing of reports (with pagination/filters).
    IMPORTANT: We do not expose private user details here.
    """
    query = db.query(models.Report)
    if report_type:
        query = query.filter(models.Report.report_type == report_type)
    if status:
        query = query.filter(models.Report.status == status)

    return [_public_report(r, viewer, db) for r in query.all()]

@router.get("/{report_id}", response_model=schemas.ReportOut)
def get_report(report_id: str, db: Session = Depends(get_db),
               viewer: Optional[models.User] = Depends(get_optional_user)):
    report = db.query(models.Report).filter(models.Report.report_id == report_id).first()
    if not report:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "REPORT_NOT_FOUND",
                "message": "The requested report was not found."
            }
        )
    return _public_report(report, viewer, db)

@router.put("/{report_id}", response_model=schemas.ReportOut)
def update_report(
    report_id: str, 
    update_data: schemas.ReportCreate, 
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    report = db.query(models.Report).filter(models.Report.report_id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
        
    if report.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to modify this report")
        
    if update_data.report_type not in ["lost", "found"]:
        raise HTTPException(status_code=400, detail="Invalid report_type")
        
    existing_attrs = json.loads(report.attributes) if report.attributes else {}
    merged_attrs = {**existing_attrs, **(update_data.attributes or {})}
    merged_attrs.pop("item_name", None)  # recomputed from the new category text
    category, attributes = _normalized_category_and_attributes(update_data.item_category, merged_attrs)
    report.report_type = update_data.report_type
    report.item_category = category
    report.description = update_data.description
    report.image_reference = to_browser_image(update_data.image_reference)
    report.location = update_data.location
    report.attributes = attributes

    db.commit()
    db.refresh(report)
    _reindex_after_update(db, report)
    return report


def _reindex_after_update(db: Session, report: models.Report):
    """Keep the gallery in step with an edited report (new photo → replace stored content)."""
    from src.api.routers.retrieval import get_retrieval_service
    from src.api.services.index_sync import record_indexed
    from src.api.services.matching import is_index_eligible
    service = get_retrieval_service()
    try:
        if is_index_eligible(report) and report.image_reference and report.image_reference.startswith("data:image"):
            record_indexed(db, report, service.index_report(report, report.image_reference, replace=True))
            db.commit()
        elif report.item_instance_id:
            service.remove_report(report.item_instance_id)
    except Exception:
        log.exception("Re-indexing report %s after update failed; reindex sync will repair it", report.report_id)

@router.delete("/{report_id}", status_code=204)
def delete_report(
    report_id: str, 
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    report = db.query(models.Report).filter(models.Report.report_id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
        
    if report.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to modify this report")

    if report.item_instance_id:
        try:
            from src.api.routers.retrieval import get_retrieval_service
            retrieval_service = get_retrieval_service()
            retrieval_service.remove_report(report.item_instance_id)
        except Exception:
            log.exception("Failed to remove %s from gallery store", report.item_instance_id)

    # hard delete: the report plus its matches, claims, embeddings and unused item instance
    purge_report(db, report)
    db.commit()
    return None

@router.get("/{report_id}/potential-matches", response_model=schemas.RetrievalResult)
def get_potential_matches(
    report_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Potential matches for one of the caller's own reports, in either direction.

    found report -> open LOST reports (what a finder sees); lost report -> open FOUND reports.
    Recomputed from the saved report with the same run_search as auto-match and /retrieval/search,
    so results survive navigation and refresh, always reflect which reports are still open, and
    viewing them never writes anything (no duplicate suggestions).

    Deliberately NOT stored as CandidateMatch rows: a CandidateMatch is a staff suggestion and
    grants the lost owner the original found photo and the finder's email
    (services/privacy.py). A potential match grants nothing; privacy is applied per viewer.
    Each result says whether a staff suggestion exists for the pair (``staff_suggested``).
    A potential match is never ownership; ownership is the claim + staff approval process.
    """
    from src.api.routers.retrieval import get_retrieval_service, run_search

    report = db.query(models.Report).filter(models.Report.report_id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail={"code": "REPORT_NOT_FOUND",
                                                     "message": "The requested report was not found."})
    if report.user_id != current_user.id:
        raise HTTPException(status_code=403, detail={"code": "NOT_REPORT_OWNER",
                                                     "message": "You can only see matches for your own reports."})
    service = get_retrieval_service()
    if report.status != "open":
        return schemas.RetrievalResult(model_version=service.model_version, results=[],
                                       status="REPORT_CLOSED",
                                       message="This report is no longer open, so it is not being matched.")
    query = report_query(report, top_k=10)
    if query is None:
        return schemas.RetrievalResult(model_version=service.model_version, results=[], status="NO_QUERY",
                                       message="Add a photo or a description so this report can be matched.")
    # ML unavailable -> run_search raises 503 ML_UNAVAILABLE: "could not be completed", never "no matches".
    result = run_search(query, service, db, viewer=current_user)
    if result.results:
        mine = (models.CandidateMatch.found_report_id if report.report_type == "found"
                else models.CandidateMatch.lost_report_id)
        other = (models.CandidateMatch.lost_report_id if report.report_type == "found"
                 else models.CandidateMatch.found_report_id)
        suggested = {row[0] for row in db.query(other).filter(
            mine == report.report_id, models.CandidateMatch.status.in_(("pending", "accepted"))).all()}
        for r in result.results:
            r.staff_suggested = r.report_id in suggested
    return result


@router.get("/{report_id}/matches")
def get_report_matches(
    report_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    report = db.query(models.Report).filter(models.Report.report_id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
        
    if report.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to view matches for this report")
        
    if report.report_type == "lost":
        matches = db.query(models.CandidateMatch).filter(models.CandidateMatch.lost_report_id == report_id, models.CandidateMatch.status == "pending").all()
        # enrich with found report details
        results = []
        for m in matches:
            fr = m.found_report
            if fr:
                results.append({
                    "match_id": m.match_id,
                    "similarity_score": m.similarity_score,
                    "report": {
                        "report_id": fr.report_id,
                        "item_category": fr.item_category,
                        "description": fr.description,
                        "location": fr.location,
                        "image_reference": image_for_viewer(fr, current_user, db)[0],
                        "created_at": fr.created_at,
                        "finder_email": (finder_contact(fr, current_user, db) or {}).get("email"),
                    }
                })
            # a match whose found report no longer exists is never shown
        return results
    else:
        matches = db.query(models.CandidateMatch).filter(models.CandidateMatch.found_report_id == report_id, models.CandidateMatch.status == "pending").all()
        # enrich with lost report details
        results = []
        for m in matches:
            lr = m.lost_report
            if lr:
                results.append({
                    "match_id": m.match_id,
                    "similarity_score": m.similarity_score,
                    "report": {
                        "report_id": lr.report_id,
                        "item_category": lr.item_category,
                        "description": lr.description,
                        "location": lr.location,
                        "image_reference": lr.image_reference,
                        "created_at": lr.created_at
                    }
                })
            # a match whose lost report no longer exists is never shown
        return results
