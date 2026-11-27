"""In-app notifications for the signed-in user, and the configured university Lost & Found contact."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from src.api import models
from src.api.auth import get_current_user
from src.api.database import get_db
from src.api.services.mailer import utcnow
from src.api.services.notify import support_contact

router = APIRouter()


def _out(n: models.Notification) -> dict:
    return {"notification_id": n.notification_id, "kind": n.kind, "title": n.title, "body": n.body,
            "link": n.link, "claim_id": n.claim_id, "report_id": n.report_id,
            "created_at": n.created_at, "read": n.read_at is not None}


@router.get("/notifications")
def my_notifications(limit: int = 50, db: Session = Depends(get_db),
                     current_user: models.User = Depends(get_current_user)):
    q = db.query(models.Notification).filter(models.Notification.user_id == current_user.id)
    unread = q.filter(models.Notification.read_at.is_(None)).count()
    items = q.order_by(models.Notification.created_at.desc()).limit(max(1, min(limit, 200))).all()
    return {"unread": unread, "items": [_out(n) for n in items]}


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: str, db: Session = Depends(get_db),
              current_user: models.User = Depends(get_current_user)):
    n = db.query(models.Notification).filter(models.Notification.notification_id == notification_id,
                                             models.Notification.user_id == current_user.id).first()
    if n is None:
        raise HTTPException(status_code=404, detail={"code": "NOTIFICATION_NOT_FOUND",
                                                     "message": "Notification not found."})
    if n.read_at is None:
        n.read_at = utcnow()
        db.commit()
    return _out(n)


@router.post("/notifications/read-all")
def mark_all_read(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    n = db.query(models.Notification).filter(models.Notification.user_id == current_user.id,
                                             models.Notification.read_at.is_(None)) \
        .update({"read_at": utcnow()}, synchronize_session=False)
    db.commit()
    return {"marked": n}


@router.get("/support-contact")
def university_contact():
    """The university Lost & Found office as configured (all null until configured; never invented)."""
    return support_contact()
