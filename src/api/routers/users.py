from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from src.api import models, schemas
from src.api.database import get_db
from src.api.auth import get_current_user
from src.api.services import custody

router = APIRouter()

@router.get("/me")
def get_current_user_profile(current_user: models.User = Depends(get_current_user),
                             db: Session = Depends(get_db)):
    """Retrieve the currently authenticated user's profile."""
    return {
        "id": current_user.id,
        "firebase_uid": current_user.firebase_uid,
        "email": current_user.email,
        "display_name": current_user.display_name,
        # the staff area (frontend AuthContext) decides whether to show the dashboard from this
        "is_admin": current_user.is_admin,
        # Server-side roles, for what the frontend shows. Every endpoint re-checks them itself.
        "roles": {
            "moderator": custody.is_moderator(current_user),
            "campus_staff": custody.is_campus_staff(db, current_user),
        },
        "created_at": current_user.created_at
    }

@router.get("/me/reports", response_model=List[schemas.ReportOut])
def get_user_reports(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Retrieve all reports owned by the currently authenticated user."""
    reports = db.query(models.Report).filter(models.Report.user_id == current_user.id).all()
    for r in reports:
        if r.report_type == 'lost':
            r.match_count = len([m for m in r.lost_matches if m.status == 'pending'])
        else:
            r.match_count = len([m for m in r.found_matches if m.status == 'pending'])
    return reports
