"""Which ranked results are shown as matches (and may become staff suggestions).

Regression for: a lost wallet showed found laptops / phones / headphones scored ~0.00, because
nothing dropped results the matcher itself had rejected. Rules: src/api/services/matching.py.

The retrieval service here is scripted: each test states the score the ML service returns for
each item, then checks what the backend does with it. Scores are test inputs only; the running
app always uses RealRetrievalService.
"""
import math
import uuid

import pytest

from src.api import models
from src.api.database import SessionLocal
from src.api.routers import retrieval as retrieval_router
from src.api.routers.reports import index_and_auto_match
from src.api.routers.retrieval import run_search
from src.api.schemas import RetrievalQuery, RetrievalResult, RetrievalResultItem
from src.api.services import matching
from src.api.services.description_match import reject_below
from src.api.services.retrieval_service import RealRetrievalService, RetrievalService

FLOOR = reject_below()  # the matcher's reject line, from configs/instance_score.json
AUTO = matching.AutoMatchPolicy.load().min_score
IMG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def _decision(score):
    """What the ML service itself labels a score (scripts/run_inference.py)."""
    if not isinstance(score, (int, float)) or not math.isfinite(score):
        return "review"
    return "candidate" if score >= 0.65 else ("reject" if score < FLOOR else "review")


class Scripted(RetrievalService):
    """Returns the given (item_id, score) rows, restricted to allowed_ids like the real service."""
    model_version = "scripted-test"

    def __init__(self, rows, category="wallet", decision="SUPPORTED", mode="image"):
        self.rows, self.allowed, self.calls = rows, None, 0
        self.perception = {"decision": decision, "category": category}
        self.mode = mode

    def search(self, query, allowed_ids=None):
        self.calls += 1
        self.allowed = set(allowed_ids or [])
        out = []
        for item_id, score in self.rows:
            if allowed_ids is not None and item_id not in self.allowed:
                continue
            # model_construct: lets a test hand over NaN / None / strings exactly as a broken
            # upstream could, without pydantic rejecting them first.
            out.append(RetrievalResultItem.model_construct(
                item_instance_id=item_id, similarity_score=score, rank=len(out) + 1,
                decision=_decision(score), visual_score=None, text_score=None))
        return RetrievalResult(model_version=self.model_version, results=out, status="OK",
                               mode=self.mode, perception=self.perception)

    def index_report(self, report, image, replace=False):
        return {"status": "added", "duplicate_of": [], "model_version": self.model_version}

    def health(self):
        return {"status": "ready", "model_version": self.model_version}


@pytest.fixture
def world():
    """A fresh owner + finder and a helper that files reports straight into the test DB."""
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    owner = models.User(id=f"usr_o_{tag}", firebase_uid=f"o_{tag}", email=f"o_{tag}@example.com")
    finder = models.User(id=f"usr_f_{tag}", firebase_uid=f"f_{tag}", email=f"f_{tag}@example.com")
    db.add_all([owner, finder])
    db.commit()

    def report(kind, category, status="open", user=None, description=None):
        item = models.ItemInstance(item_instance_id=f"item_{uuid.uuid4().hex[:10]}")
        db.add(item)
        db.flush()
        r = models.Report(report_id=f"rep_{uuid.uuid4().hex[:10]}", report_type=kind,
                          item_category=category, status=status, image_reference=IMG,
                          description=description,
                          user_id=(user or (owner if kind == "lost" else finder)).id,
                          item_instance_id=item.item_instance_id)
        db.add(r)
        db.commit()
        return r

    yield {"db": db, "report": report, "owner": owner, "finder": finder}
    db.close()


def _search(db, service, **q):
    q.setdefault("image", IMG)
    q.setdefault("top_k", 10)
    return run_search(RetrievalQuery(**q), service, db)


def _ids(result):
    return [r.report_id for r in result.results]


# 1 ------------------------------------------------------------------------------------------
def test_lost_wallet_never_shows_laptop_phone_or_headphones(world):
    rep, db = world["report"], world["db"]
    lost = rep("lost", "wallet")
    wallet_a, wallet_b = rep("found", "wallet"), rep("found", "wallet")
    laptop, phone, phones = rep("found", "laptop"), rep("found", "mobile_phone"), rep("found", "headphones")
    svc = Scripted([(wallet_a.item_instance_id, 0.91), (wallet_b.item_instance_id, 0.84),
                    (laptop.item_instance_id, 0.0), (phone.item_instance_id, 0.0),
                    (phones.item_instance_id, 0.0)])
    res = _search(db, svc, item_category="wallet", exclude_report_id=lost.report_id)
    assert _ids(res) == [wallet_a.report_id, wallet_b.report_id]
    assert all(r.similarity_score > 0 for r in res.results)


def test_recognised_photo_category_excludes_other_kinds_without_a_declared_category(world):
    """No category typed: the gate's SUPPORTED 'wallet' rules out a found laptop at a realistic
    cross-category image score (other kinds score ~0.01-0.02, configs/instance_score.json)."""
    rep, db = world["report"], world["db"]
    wallet, laptop = rep("found", "wallet"), rep("found", "laptop")
    svc = Scripted([(laptop.item_instance_id, 0.02), (wallet.item_instance_id, 0.70)], category="wallet")
    assert _ids(_search(db, svc)) == [wallet.report_id]


def test_uncertain_photo_category_asserts_nothing(world):
    """UNCERTAIN gate + no declared kind: nothing is excluded by kind; the score floor still applies."""
    rep, db = world["report"], world["db"]
    wallet, laptop = rep("found", "wallet"), rep("found", "laptop")
    svc = Scripted([(laptop.item_instance_id, 0.40), (wallet.item_instance_id, 0.05)],
                   category="laptop", decision="UNCERTAIN")
    assert _ids(_search(db, svc)) == [laptop.report_id]


def test_unknown_candidate_category_is_not_excluded_by_kind(world):
    rep, db = world["report"], world["db"]
    other = rep("found", None)  # filed as "other": no canonical kind
    svc = Scripted([(other.item_instance_id, 0.50)])
    assert _ids(_search(db, svc, item_category="wallet")) == [other.report_id]


# 2 ------------------------------------------------------------------------------------------
def test_several_wallets_are_sorted_by_score(world):
    rep, db = world["report"], world["db"]
    w = [rep("found", "wallet") for _ in range(4)]
    scores = [0.31, 0.88, 0.16, 0.67]
    svc = Scripted([(r.item_instance_id, s) for r, s in zip(w, scores)])
    res = _search(db, svc, item_category="black leather wallet")
    got = [r.similarity_score for r in res.results]
    assert got == sorted(scores, reverse=True)
    assert [r.rank for r in res.results] == [1, 2, 3, 4]
    assert res.results[0].report_id == w[1].report_id


# 3 ------------------------------------------------------------------------------------------
def test_nothing_qualifies_gives_an_empty_list(world):
    rep, db = world["report"], world["db"]
    wallet, laptop = rep("found", "wallet"), rep("found", "laptop")
    svc = Scripted([(laptop.item_instance_id, 0.0), (wallet.item_instance_id, 0.0)])
    res = _search(db, svc, item_category="wallet")
    assert res.results == []


# 4 ------------------------------------------------------------------------------------------
def test_wallet_below_the_reject_line_is_not_shown(world):
    rep, db = world["report"], world["db"]
    weak, edge = rep("found", "wallet"), rep("found", "wallet")
    svc = Scripted([(weak.item_instance_id, round(FLOOR - 0.01, 4)), (edge.item_instance_id, FLOOR)])
    assert _ids(_search(db, svc, item_category="wallet")) == [edge.report_id]


# 5 + 6 --------------------------------------------------------------------------------------
@pytest.mark.parametrize("category,score", [("wallet", 0.74), ("laptop", 0.79), ("laptop", 0.43)])
def test_same_object_photographed_differently_stays_eligible(world, category, score):
    """Genuine same-object pairs (different angle / light) keep their real score and rank first.
    0.74 / 0.79: the HP-laptop pairs from configs/matching_thresholds.json; 0.43: the wallet pair
    measured live on 2026-11-27 (a 'review'-level match, still shown)."""
    rep, db = world["report"], world["db"]
    same, other = rep("found", category), rep("found", "keys")
    svc = Scripted([(same.item_instance_id, score), (other.item_instance_id, 0.01)], category=category)
    res = _search(db, svc, item_category=category)
    assert _ids(res) == [same.report_id]
    assert res.results[0].similarity_score == score


# 7 ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [None, 0, 0.0, -0.2, float("nan"), float("inf"), -float("inf"),
                                 1.5, "0.9", "abc", True])
def test_invalid_scores_are_dropped_safely(world, bad):
    rep, db = world["report"], world["db"]
    good, broken = rep("found", "wallet"), rep("found", "wallet")
    svc = Scripted([(broken.item_instance_id, bad), (good.item_instance_id, 0.6)])
    assert _ids(_search(db, svc, item_category="wallet")) == [good.report_id]


@pytest.mark.parametrize("value,ok", [(0.5, True), (1, True), (0.0, True), (None, False), (-0.01, False),
                                      (1.0001, False), (float("nan"), False), ("0.5", False), (False, False)])
def test_valid_score(value, ok):
    assert (matching.valid_score(value) is not None) is ok


def test_display_rule_unit():
    assert not matching.is_displayable(0.0, "review", 0.15)
    assert not matching.is_displayable(0.9, "reject", 0.15)          # matcher rejected it
    assert not matching.is_displayable(0.1499, None, 0.15)
    assert matching.is_displayable(0.15, "review", 0.15)
    assert matching.is_displayable(0.9, "candidate", 0.15)
    assert matching.display_min_score() == FLOOR


class _Resp:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload

    def raise_for_status(self):
        pass


class _Http:
    def __init__(self, payload):
        self.payload = payload

    def post(self, *a, **k):
        return _Resp(self.payload)


def test_malformed_ml_rows_are_dropped_not_zeroed_and_do_not_fail_the_search():
    payload = {"model_version": "v", "status": "OK", "mode": "image", "results": [
        {"item_instance_id": "a", "similarity_score": 0.8, "rank": 1, "decision": "candidate"},
        {"item_instance_id": "b", "rank": 2},                                   # score missing
        {"item_instance_id": "c", "similarity_score": None, "rank": 3},
        {"item_instance_id": "d", "similarity_score": "n/a", "rank": 4},
        {"item_instance_id": "e", "similarity_score": float("nan"), "rank": 5},
        {"similarity_score": 0.7, "rank": 6},                                    # id missing
    ]}
    svc = RealRetrievalService(ml_url="http://ml", http=_Http(payload))
    res = svc.search(RetrievalQuery(text="black wallet"), allowed_ids=["a", "b", "c", "d", "e"])
    assert [r.item_instance_id for r in res.results] == ["a"]


# 8 ------------------------------------------------------------------------------------------
def test_existing_safeguards_still_exclude(world):
    rep, db = world["report"], world["db"]
    lost = rep("lost", "wallet")
    resolved = rep("found", "wallet", status="resolved")
    closed = rep("found", "wallet", status="closed")
    same_type = rep("lost", "wallet")
    deleted = rep("found", "wallet")
    deleted_item = deleted.item_instance_id
    db.delete(deleted)
    db.commit()
    open_one = rep("found", "wallet")
    rows = [(x, 0.95) for x in (resolved.item_instance_id, closed.item_instance_id,
                                same_type.item_instance_id, deleted_item, lost.item_instance_id,
                                open_one.item_instance_id)]
    res = _search(db, Scripted(rows), item_category="wallet", exclude_report_id=lost.report_id)
    assert _ids(res) == [open_one.report_id]


def test_unsupported_photo_still_returns_no_results(world):
    rep, db = world["report"], world["db"]
    wallet = rep("found", "wallet")

    class Unsupported(Scripted):
        def search(self, query, allowed_ids=None):
            return RetrievalResult(model_version="x", results=[], status="UNSUPPORTED_ITEM",
                                   mode="image", perception={"decision": "UNSUPPORTED_ITEM"})

    res = _search(db, Unsupported([(wallet.item_instance_id, 0.99)]), item_category="wallet")
    assert res.status == "UNSUPPORTED_ITEM" and res.results == []


def test_typed_category_never_removes_reports_before_ranking(world):
    """A mislabelled report must reach the image model; kind is judged after ranking."""
    rep, db = world["report"], world["db"]
    keys, laptop, other = rep("found", "keys"), rep("found", "laptop"), rep("found", None)
    svc = Scripted([])
    _search(db, svc, item_category="car keys")
    assert {keys.item_instance_id, laptop.item_instance_id, other.item_instance_id} <= svc.allowed


# 9 ------------------------------------------------------------------------------------------
def test_found_report_direction_uses_the_same_rules(world):
    rep, db = world["report"], world["db"]
    found = rep("found", "laptop")
    lost_laptop, lost_wallet, lost_weak = rep("lost", "laptop"), rep("lost", "wallet"), rep("lost", "laptop")
    other_found = rep("found", "laptop")
    svc = Scripted([(lost_wallet.item_instance_id, 0.0), (lost_laptop.item_instance_id, 0.77),
                    (lost_weak.item_instance_id, 0.05), (other_found.item_instance_id, 0.99)],
                   category="laptop")
    res = _search(db, svc, query_type="found", item_category="laptop", exclude_report_id=found.report_id)
    assert _ids(res) == [lost_laptop.report_id]
    assert all(r.report_type == "lost" for r in res.results)


# 10 -----------------------------------------------------------------------------------------
def test_auto_match_threshold_and_rules_unchanged(world, monkeypatch):
    """Staff suggestions: same threshold as before, created only for compatible candidates."""
    assert AUTO == 0.7  # configs/matching_thresholds.json, untouched by this change
    rep, db = world["report"], world["db"]
    strong, review, laptop = rep("found", "wallet"), rep("found", "wallet"), rep("found", "laptop")
    lost = rep("lost", "wallet")
    svc = Scripted([(strong.item_instance_id, 0.82), (review.item_instance_id, 0.55),
                    (laptop.item_instance_id, 0.95)], category="wallet")
    monkeypatch.setattr(retrieval_router, "_retrieval_service", svc)
    outcome = index_and_auto_match(db, lost)
    pairs = {m.found_report_id: (m.status, m.similarity_score) for m in db.query(models.CandidateMatch)
             .filter(models.CandidateMatch.lost_report_id == lost.report_id)}
    assert pairs == {strong.report_id: ("pending", 0.82)}   # pending = still needs staff review
    assert outcome["matches_created"] == 1
    # the rule itself is unchanged
    assert matching.should_auto_match(0.70, "candidate", "image", "SUPPORTED")
    assert not matching.should_auto_match(0.69, "candidate", "image", "SUPPORTED")
    assert not matching.should_auto_match(0.95, "candidate", "text_only", None)
    assert not matching.should_auto_match(0.95, "review", "image", "SUPPORTED")
    assert not matching.should_auto_match(0.95, "candidate", "image", "UNCERTAIN")
