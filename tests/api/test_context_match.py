"""Location + time context in matching (src/api/services/context_match.py).

Unit tests for parsing and scoring, then end-to-end through run_search / auto-matching with a
scripted fake ML service (never the live one) to show that place and time change the ranking
and the automatic suggestions, and that nothing changes when there is no context.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from src.api import models
from src.api.auth import get_current_user
from src.api.config import settings
from src.api.database import SessionLocal
from src.api.main import app
from src.api.routers import retrieval
from src.api.routers.retrieval import run_search
from src.api.schemas import RetrievalQuery, RetrievalResult, RetrievalResultItem
from src.api.services import context_match as C
from tests.api.fakes import MockRetrievalService

API = settings.API_V1_STR
UTC = timezone.utc
PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


# ----------------------------------------------------------------------------- parsing
def test_place_is_split_from_the_old_date_suffix():
    assert C.split_place("Labs 5th floor (11/22/2026, 1:35:00 PM)") == ("Labs 5th floor", "11/22/2026, 1:35:00 PM")
    assert C.split_place("Block C (east)") == ("Block C (east)", None)   # no digits: part of the place
    assert C.place_tokens("Lab 03, 5th Floor") == {"lab", "3", "5th", "floor"}
    assert C.place_tokens("near the library") == {"library"}


def test_legacy_dates_are_read_only_when_unambiguous():
    us = C.parse_legacy_when("11/22/2026, 1:35:00 PM", None)          # month 22 impossible → one reading
    assert us is not None and us.astimezone().hour == 13
    filed = datetime(2026, 10, 5, 6, 25, tzinfo=UTC)
    d = C.parse_legacy_when("05/10/2026, 09:55:00", filed)            # 5 Oct (May 10 is also before filing → latest wins)
    assert d is not None and d.astimezone().month == 10 and d.astimezone().day == 5
    assert C.parse_legacy_when("05/10/2026, 09:55:00", None) is None  # ambiguous without the filing time
    assert C.parse_legacy_when("no date here", filed) is None


def test_structured_event_time_wins_over_the_location_text():
    ctx = C.context_of("Library (01/01/2026, 10:00:00)", {"event_at": "2026-11-27T04:00:00Z"}, None)
    assert ctx.when == datetime(2026, 11, 27, 4, 0, tzinfo=UTC) and ctx.when_source == "structured"
    assert ctx.tokens == {"library"}


# ----------------------------------------------------------------------------- scoring
def _ctx(place, when):
    return C.Context(place=place, tokens=C.place_tokens(place), when=when,
                     when_source="structured" if when else "unknown")


T0 = datetime(2026, 11, 22, 8, 0, tzinfo=UTC)


def test_same_place_soon_after_is_supporting_evidence():
    s = C.compare(_ctx("Labs 5th floor", T0), _ctx("Lab 03, 5th Floor", T0 + timedelta(minutes=50)))
    assert s.relation == "close" and s.place_overlap == 1.0 and s.logit > 1
    assert any("same place" in e for e in s.evidence) and any("50 min after" in e for e in s.evidence)


def test_found_before_lost_is_impossible():
    s = C.compare(_ctx("Library", T0), _ctx("Library", T0 - timedelta(days=2)))
    assert s.relation == "impossible" and s.logit < -1.5
    assert any("before it was lost" in e for e in s.evidence)
    # within the tolerance (people guess times) it is not treated as impossible
    assert C.compare(_ctx("Library", T0), _ctx("Library", T0 - timedelta(hours=3))).relation == "close"


def test_different_place_is_only_a_weak_penalty_and_unknowns_are_neutral():
    s = C.compare(_ctx("EB-401", T0), _ctx("Sports complex", T0 + timedelta(days=10)))
    assert s.relation == "consistent" and -0.5 < s.logit < 0
    assert C.compare(_ctx("", None), _ctx("Library", T0)) is None       # nothing known on one side
    only_time = C.compare(_ctx("", T0), _ctx("", T0 + timedelta(hours=1)))
    assert only_time.place_overlap is None and only_time.relation == "close"
    stale = C.compare(_ctx("", T0), _ctx("", T0 + timedelta(days=90)))
    assert stale.relation == "stale" and stale.logit < 0


def test_direction_and_fusion():
    lost, found = _ctx("Library", T0), _ctx("Library", T0 + timedelta(hours=2))
    assert C.compare_query("lost", lost, found).relation == "close"
    assert C.compare_query("found", found, lost).relation == "close"   # a found query is oriented correctly
    assert C.fuse(0.6, None) == 0.6
    assert C.fuse(0.6, C.compare(lost, found)) > 0.6
    assert C.fuse(0.6, C.compare(lost, _ctx("Library", T0 - timedelta(days=3)))) < 0.3


# ----------------------------------------------------------------------------- end to end
class ScriptedML(MockRetrievalService):
    """Every eligible item gets the same image score, so only context can separate them."""
    score = 0.75

    def search(self, query, allowed_ids=None):
        results = [RetrievalResultItem(item_instance_id=i, similarity_score=self.score, rank=n + 1,
                                       decision="candidate") for n, i in enumerate(sorted(allowed_ids or []))]
        return RetrievalResult(model_version="mock", results=results, status="OK",
                               mode="image" if query.image else "text_only",
                               perception={"decision": "SUPPORTED"} if query.image else None)


@pytest.fixture
def world(monkeypatch):
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6]
    owner = models.User(firebase_uid=f"ctx-owner-{tag}", email=f"o{tag}@example.com", is_admin="false")
    finder = models.User(firebase_uid=f"ctx-finder-{tag}", email=f"f{tag}@example.com", is_admin="false")
    db.add_all([owner, finder]); db.commit()
    # close every other open report so only this test's items are eligible
    others = db.query(models.Report).filter(models.Report.status == "open").all()
    for r in others:
        r.status = "closed"
    db.commit()

    def found(place, when, desc="black wallet"):
        inst = models.ItemInstance(); db.add(inst); db.flush()
        r = models.Report(report_type="found", item_instance_id=inst.item_instance_id, item_category="wallet",
                          description=desc, location=place, image_reference=PNG, user_id=finder.id,
                          attributes=json.dumps({"event_at": when.isoformat()}) if when else None)
        db.add(r); db.commit(); return r.report_id

    previous = retrieval.get_retrieval_service()
    retrieval.set_retrieval_service(ScriptedML())
    yield {"db": db, "owner": owner, "found": found}
    retrieval.set_retrieval_service(previous)
    for r in others:
        r.status = "open"
    db.commit()
    db.close()


def _search(db, **ctx):
    q = RetrievalQuery(image=PNG, text="black wallet", query_type="lost", top_k=10, **ctx)
    return {r.report_id: r for r in run_search(q, retrieval.get_retrieval_service(), db).results}


def test_place_and_time_reorder_equal_image_matches(world):
    lost_at = datetime(2026, 11, 22, 8, 0, tzinfo=UTC)
    right = world["found"]("Lab 03, 5th Floor", lost_at + timedelta(hours=1))
    impossible = world["found"]("Lab 03, 5th Floor", lost_at - timedelta(days=2))
    elsewhere = world["found"]("Sports complex", lost_at + timedelta(days=5))
    res = _search(world["db"], location="Labs 5th floor", event_at=lost_at.isoformat())
    assert res[right].similarity_score > res[elsewhere].similarity_score > res[impossible].similarity_score
    assert res[right].rank == 1
    assert any("same place" in e for e in res[right].context_evidence)
    assert any("before it was lost" in e for e in res[impossible].context_evidence)
    assert res[impossible].decision != "candidate"

    # no context in the query → identical to before this feature: the description term (same
    # text for every item here) lifts all of them equally and nothing separates them
    plain = _search(world["db"])
    assert len({r.similarity_score for r in plain.values()}) == 1
    assert all(r.context_evidence is None for r in plain.values())


def test_context_fusion_can_be_switched_off(world, monkeypatch):
    lost_at = datetime(2026, 11, 22, 8, 0, tzinfo=UTC)
    world["found"]("Lab 03, 5th Floor", lost_at - timedelta(days=2))
    monkeypatch.setenv("CONTEXT_FUSION", "0")
    res = _search(world["db"], location="Labs 5th floor", event_at=lost_at.isoformat())
    assert len({r.similarity_score for r in res.values()}) == 1      # context ignored
    assert all(r.context_evidence is None for r in res.values())


def test_auto_matching_uses_the_new_reports_place_and_time(client, world):
    owner = world["owner"]
    lost_at = datetime(2026, 11, 22, 8, 0, tzinfo=UTC)
    right = world["found"]("Lab 03, 5th Floor", lost_at + timedelta(hours=1))
    impossible = world["found"]("Lab 03, 5th Floor", lost_at - timedelta(days=2))
    app.dependency_overrides[get_current_user] = lambda: owner
    try:
        r = client.post(f"{API}/reports", json={
            "report_type": "lost", "item_category": "wallet", "description": "black wallet",
            "image_reference": PNG, "location": "Labs 5th floor",
            "attributes": {"event_at": lost_at.isoformat(), "place": "Labs 5th floor"}})
        assert r.status_code == 201, r.text
        lost_id = r.json()["report_id"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    db = world["db"]
    matched = {m.found_report_id for m in db.query(models.CandidateMatch).filter(
        models.CandidateMatch.lost_report_id == lost_id)}
    assert right in matched              # image 0.75 + same place, 1 h later → suggested to staff
    assert impossible not in matched     # same image score, but found before it was lost → not suggested
