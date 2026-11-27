"""Deleting a report removes it completely; nothing about it is shown afterwards."""
import uuid

import pytest

from src.api import models
from src.api.auth import get_current_user
from src.api.config import settings
from src.api.database import SessionLocal
from src.api.main import app
from src.api.routers import retrieval
from src.api.services.report_cleanup import purge_orphans
from src.api.services.retrieval_service import MockRetrievalService

API = settings.API_V1_STR


def _user(db, uid):
    u = db.query(models.User).filter(models.User.firebase_uid == uid).first()
    if not u:
        u = models.User(id=f"usr_{uid}", firebase_uid=uid, email=f"{uid}@example.com")
        db.add(u)
        db.commit()
    return u


@pytest.fixture
def scenario():
    """owner's found report <-> other user's lost report, with a match, a claim and an embedding."""
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    owner, other = _user(db, f"owner_{tag}"), _user(db, f"other_{tag}")
    inst = models.ItemInstance(item_instance_id=f"item_{tag}")
    found = models.Report(report_id=f"FR_{tag}", report_type="found", description="found phone",
                          user_id=owner.id, item_instance_id=inst.item_instance_id)
    lost = models.Report(report_id=f"LR_{tag}", report_type="lost", description="lost phone", user_id=other.id)
    db.add_all([inst, found, lost])
    db.flush()
    db.add_all([
        models.CandidateMatch(match_id=f"M_{tag}", lost_report_id=lost.report_id,
                              found_report_id=found.report_id, similarity_score=0.95),
        models.Claim(claim_id=f"C_{tag}", report_id=found.report_id, claimer_user_id=other.id, proof_text="mine"),
        models.ReportEmbedding(embedding_id=f"E_{tag}", report_id=found.report_id, model_version="test"),
    ])
    db.commit()
    ids = dict(owner=owner.id, other=other.id, found=found.report_id, lost=lost.report_id,
               match=f"M_{tag}", claim=f"C_{tag}", emb=f"E_{tag}", inst=inst.item_instance_id)
    db.close()
    previous = retrieval.get_retrieval_service()
    retrieval.set_retrieval_service(MockRetrievalService())
    yield ids
    retrieval.set_retrieval_service(previous)
    app.dependency_overrides.pop(get_current_user, None)


def _as(user_id):
    def dep():
        db = SessionLocal()
        try:
            return db.query(models.User).filter(models.User.id == user_id).first()
        finally:
            db.close()
    app.dependency_overrides[get_current_user] = dep


def test_owner_delete_removes_report_and_everything_tied_to_it(client, scenario):
    _as(scenario["owner"])
    assert client.delete(f"{API}/reports/{scenario['found']}").status_code == 204

    db = SessionLocal()
    try:
        assert db.get(models.Report, scenario["found"]) is None
        assert db.get(models.CandidateMatch, scenario["match"]) is None
        assert db.get(models.Claim, scenario["claim"]) is None
        assert db.get(models.ReportEmbedding, scenario["emb"]) is None
        assert db.get(models.ItemInstance, scenario["inst"]) is None
        assert db.get(models.Report, scenario["lost"]) is not None  # the other side is untouched
    finally:
        db.close()

    # the other user's matches list no longer mentions the deleted report at all
    _as(scenario["other"])
    resp = client.get(f"{API}/reports/{scenario['lost']}/matches")
    assert resp.status_code == 200
    assert resp.json() == []
    assert "deleted" not in resp.text.lower()

    # and it is gone from the public list (what the Browse page shows)
    listed = client.get(f"{API}/reports").json()
    assert scenario["found"] not in {r["report_id"] for r in listed}


def test_non_owner_cannot_delete(client, scenario):
    _as(scenario["other"])
    assert client.delete(f"{API}/reports/{scenario['found']}").status_code == 403


def test_purge_orphans_removes_leftovers_from_old_deletions(scenario):
    db = SessionLocal()
    try:
        # simulate the old behaviour: report row deleted, dependents left behind (FKs not enforced)
        db.query(models.Report).filter(models.Report.report_id == scenario["found"]).delete()
        db.query(models.CandidateMatch).filter(models.CandidateMatch.match_id == scenario["match"]).update(
            {"found_report_id": None})
        db.commit()
        counts = purge_orphans(db)
        db.commit()
        assert counts["candidate_matches"] >= 1
        assert db.get(models.CandidateMatch, scenario["match"]) is None
        assert db.get(models.Claim, scenario["claim"]) is None
        assert db.get(models.ReportEmbedding, scenario["emb"]) is None
        assert db.get(models.ItemInstance, scenario["inst"]) is None
    finally:
        db.close()
