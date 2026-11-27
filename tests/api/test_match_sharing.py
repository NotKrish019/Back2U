"""Matched lost owners see the real found photo and the finder's email; nobody else new does."""
import uuid

import pytest

from src.api import models
from src.api.auth import get_optional_user
from src.api.config import settings
from src.api.database import SessionLocal
from src.api.main import app

API = settings.API_V1_STR
PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


@pytest.fixture
def world():
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    users = {k: models.User(id=f"usr_{k}_{tag}", firebase_uid=f"{k}_{tag}", email=f"{k}_{tag}@example.com",
                            display_name=k.title()) for k in ("finder", "owner", "stranger")}
    db.add_all(users.values())
    found = models.Report(report_id=f"FR_{tag}", report_type="found", description="laptop",
                          user_id=users["finder"].id, image_reference=PNG)
    lost = models.Report(report_id=f"LR_{tag}", report_type="lost", description="my laptop",
                         user_id=users["owner"].id, image_reference=PNG)
    stranger_lost = models.Report(report_id=f"SL_{tag}", report_type="lost", description="a laptop",
                                  user_id=users["stranger"].id)
    db.add_all([found, lost, stranger_lost])
    db.flush()
    match = models.CandidateMatch(match_id=f"M_{tag}", lost_report_id=lost.report_id,
                                  found_report_id=found.report_id, similarity_score=0.15, status="pending")
    db.add(match)
    db.commit()
    ids = {k: u.id for k, u in users.items()} | {"found": found.report_id, "lost": lost.report_id,
                                                  "match": match.match_id, "finder_email": users["finder"].email}
    db.close()
    yield ids
    app.dependency_overrides.pop(get_optional_user, None)


def _view_as(user_id):
    def dep():
        if user_id is None:
            return None
        db = SessionLocal()
        try:
            return db.query(models.User).filter(models.User.id == user_id).first()
        finally:
            db.close()
    app.dependency_overrides[get_optional_user] = dep


def test_matched_owner_sees_original_photo_but_never_the_finder_email(client, world):
    # A system match shows the matched owner the real photo, but NOT the finder's account details:
    # those reach a claimant only as consented, claim-specific details (GET /claims/{id}/contact).
    _view_as(world["owner"])
    body = client.get(f"{API}/reports/{world['found']}").json()
    assert body["image_blurred"] is False
    assert body["image_reference"] == PNG
    assert body["finder_email"] is None and body["finder_name"] is None
    assert world["finder_email"] not in str(body)
    assert body["viewer_lost_report_id"] == world["lost"]


@pytest.mark.parametrize("who", ["stranger", None])
@pytest.mark.usefixtures("found_photo_blur_on")
def test_unmatched_viewers_get_blur_and_no_email(client, world, who):
    _view_as(world[who] if who else None)
    body = client.get(f"{API}/reports/{world['found']}").json()
    assert body["image_blurred"] is True
    assert body["image_reference"] != PNG
    assert body["finder_email"] is None
    assert body["viewer_lost_report_id"] is None


def test_finder_does_not_get_own_email_echoed(client, world):
    _view_as(world["finder"])
    body = client.get(f"{API}/reports/{world['found']}").json()
    assert body["image_blurred"] is False  # the finder always sees their own photo
    assert body["finder_email"] is None


@pytest.mark.usefixtures("found_photo_blur_on")
def test_rejected_match_stops_sharing(client, world):
    db = SessionLocal()
    db.query(models.CandidateMatch).filter(models.CandidateMatch.match_id == world["match"]).update({"status": "rejected"})
    db.commit()
    db.close()
    _view_as(world["owner"])
    body = client.get(f"{API}/reports/{world['found']}").json()
    assert body["image_blurred"] is True
    assert body["finder_email"] is None
