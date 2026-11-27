"""Two-account lost/found scenario through the real HTTP API and real Firebase-token verification.

Account A files a lost wallet, account B files a found wallet with a DIFFERENT photo, and B must
be able to see A's lost report as a potential match (and A must see B's found report), persisted
across reloads, without private data, without automatic ownership.

The ML service is scripted (tests.api.test_match_filtering.Scripted): each test states the image
probability the model returns for a pair. Real-photo, different-angle matching quality is NOT
tested here (that needs real same-object photos; see the final report). Everything after the ML
score is production code: report creation, indexing call, auto-match, eligibility, the candidate
rule, privacy, claims.
"""
import base64
import io
import json
import uuid

import pytest
from PIL import Image

from src.api import models
from src.api.config import settings
from src.api.database import SessionLocal
from src.api.routers import retrieval as retrieval_router
from tests.api.test_auth_tokens import _bearer, _claims, _signed, firebase_env  # noqa: F401
from tests.api.test_match_filtering import Scripted

pytestmark = pytest.mark.usefixtures("firebase_env")
API = settings.API_V1_STR


def _photo(colour):
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), colour).save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


PHOTO_A, PHOTO_B = _photo((20, 20, 20)), _photo((60, 40, 30))   # two different images


class Recording(Scripted):
    """Scripted scores keyed by item id; records index calls and searches."""

    def __init__(self, scores=None, **kw):
        super().__init__([], **kw)
        self.scores, self.indexed = scores or {}, []

    def search(self, query, allowed_ids=None):
        self.rows = list(self.scores.items())
        return super().search(query, allowed_ids)

    def index_report(self, report, image, replace=False):
        self.indexed.append(report.report_id)
        return super().index_report(report, image, replace)

    def remove_report(self, item_instance_id):
        return {"status": "success", "item_id": item_instance_id, "model_version": self.model_version}


@pytest.fixture
def ml(monkeypatch):
    svc = Recording(category="wallet")
    monkeypatch.setattr(retrieval_router, "_retrieval_service", svc)
    return svc


@pytest.fixture
def people():
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    staff = models.User(id=f"usr_st_{tag}", firebase_uid=f"staff_{tag}", email=f"staff_{tag}@example.com",
                        is_admin="true")
    db.add(staff)
    db.commit()
    db.close()
    owner = f"ownerA_{tag}"
    return {"A": _bearer(_signed(_claims(owner, email=f"{owner}@example.com"))),
            "B": _bearer(_signed(_claims(f"finderB_{tag}"))),
            "C": _bearer(_signed(_claims(f"other_{tag}"))),
            "S": _bearer(_signed(_claims(f"staff_{tag}"))),
            "owner_email": f"{owner}@example.com"}


def _file(client, who, kind, category, photo, description):
    r = client.post(f"{API}/reports", headers=who, json={
        "report_type": kind, "item_category": category, "description": description,
        "image_reference": photo, "location": "Library (27/11/2026, 10:00:00)",
        "attributes": {"place": "Library"}})
    assert r.status_code == 201, r.text
    return r.json()


def _item(report_id):
    db = SessionLocal()
    try:
        return db.query(models.Report).filter(models.Report.report_id == report_id).first().item_instance_id
    finally:
        db.close()


def _owner(report_id):
    db = SessionLocal()
    try:
        return db.query(models.Report).filter(models.Report.report_id == report_id).first().user_id
    finally:
        db.close()


def _potential(client, who, report_id):
    return client.get(f"{API}/reports/{report_id}/potential-matches", headers=who)


# A + B + H ---------------------------------------------------------------------------------
def test_finder_sees_the_owners_lost_wallet_and_the_owner_sees_the_found_one(client, ml, people):
    lost = _file(client, people["A"], "lost", "wallet", PHOTO_A, "Black leather wallet with a small metal logo")
    assert lost["status"] == "open"
    ml.scores = {_item(lost["report_id"]): 0.64}           # model score for photo B vs photo A
    found = _file(client, people["B"], "found", "wallet", PHOTO_B,
                  "Black wallet with a metal logo found near the library")
    assert "user_id" not in found and "user_id" not in lost   # account ids are never sent out
    assert _owner(found["report_id"]) != _owner(lost["report_id"])   # two different accounts
    assert found["report_id"] in ml.indexed                  # indexed at creation, no manual reindex

    r = _potential(client, people["B"], found["report_id"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert [x["report_id"] for x in body["results"]] == [lost["report_id"]]
    hit = body["results"][0]
    assert hit["report_type"] == "lost" and hit["item_category"] == "wallet"
    assert hit["similarity_score"] >= 0.64 and hit["match_basis"] == "photo_and_description"
    # privacy: nothing about account A beyond the published lost report
    raw = r.text
    assert people["owner_email"] not in raw and "user_id" not in hit
    assert hit["finder_email"] is None and "suggestion_score" not in hit

    # the owner sees the finder's report through the same rules, photo blurred unless a staff
    # suggestion links them (privacy.viewer_match)
    ml.scores = {_item(found["report_id"]): 0.64}         # photo A vs photo B, other direction
    back = _potential(client, people["A"], lost["report_id"]).json()["results"]
    assert [x["report_id"] for x in back] == [found["report_id"]]
    if not back[0]["staff_suggested"]:
        assert back[0]["image_blurred"] is True and back[0]["finder_email"] is None

    # nothing was resolved or claimed automatically
    for rid in (lost["report_id"], found["report_id"]):
        assert client.get(f"{API}/reports/{rid}").json()["status"] == "open"
    assert client.get(f"{API}/claims", headers=people["A"]).json() == []


def test_only_the_report_owner_can_list_its_potential_matches(client, ml, people):
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "black wallet")
    assert _potential(client, people["C"], found["report_id"]).status_code == 403
    assert client.get(f"{API}/reports/{found['report_id']}/potential-matches").status_code == 401
    assert _potential(client, people["B"], "rep_does_not_exist").status_code == 404


# C + D + E -----------------------------------------------------------------------------------
def test_no_lost_wallet_gives_a_clear_empty_state(client, ml, people):
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "black wallet")
    ml.scores = {}
    body = _potential(client, people["B"], found["report_id"]).json()
    assert body["results"] == [] and body["status"] in ("OK", "NO_ELIGIBLE_ITEMS")


def test_unrelated_lost_reports_never_appear_for_a_found_wallet(client, ml, people):
    laptop = _file(client, people["A"], "lost", "laptop", PHOTO_A, "silver laptop")
    phone = _file(client, people["A"], "lost", "phone", PHOTO_A, "blue phone")
    bottle = _file(client, people["A"], "lost", "water bottle", PHOTO_A, "steel bottle")  # unknown kind
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "black wallet")
    # realistic cross-category image probabilities (~0.01-0.02)
    ml.scores = {_item(laptop["report_id"]): 0.02, _item(phone["report_id"]): 0.0,
                 _item(bottle["report_id"]): 0.01}
    assert _potential(client, people["B"], found["report_id"]).json()["results"] == []


def test_several_lost_wallets_are_ranked_by_score(client, ml, people):
    w = [_file(client, people["A"], "lost", "wallet", PHOTO_A, d)
         for d in ("brown wallet", "leather wallet", "wallet with zip", "small wallet")]
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "wallet found in hall")
    ml.scores = {_item(w[0]["report_id"]): 0.30, _item(w[1]["report_id"]): 0.71,
                 _item(w[2]["report_id"]): 0.05, _item(w[3]["report_id"]): 0.52}
    res = _potential(client, people["B"], found["report_id"]).json()["results"]
    ids = [x["report_id"] for x in res]
    assert ids[:3] == [w[1]["report_id"], w[3]["report_id"], w[0]["report_id"]]
    assert w[2]["report_id"] not in ids                    # below the reject line
    assert [x["rank"] for x in res] == list(range(1, len(res) + 1))


# F -------------------------------------------------------------------------------------------
def test_lost_to_found_still_works(client, ml, people):
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "black wallet")
    laptop = _file(client, people["B"], "found", "laptop", PHOTO_B, "laptop")
    lost = _file(client, people["A"], "lost", "wallet", PHOTO_A, "black wallet")
    ml.scores = {_item(found["report_id"]): 0.6, _item(laptop["report_id"]): 0.01}
    via_report = _potential(client, people["A"], lost["report_id"]).json()["results"]
    assert [x["report_id"] for x in via_report] == [found["report_id"]]
    via_search = client.post(f"{API}/retrieval/search", headers=people["A"], json={
        "image": PHOTO_A, "text": "black wallet", "item_category": "wallet", "query_type": "lost"}).json()
    assert found["report_id"] in [x["report_id"] for x in via_search["results"]]
    assert laptop["report_id"] not in [x["report_id"] for x in via_search["results"]]


# G -------------------------------------------------------------------------------------------
def test_results_persist_and_viewing_never_duplicates_suggestions(client, ml, people):
    lost = _file(client, people["A"], "lost", "wallet", PHOTO_A, "black leather wallet metal logo")
    ml.scores = {_item(lost["report_id"]): 0.9}             # strong enough for a staff suggestion
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "black leather wallet metal logo")
    db = SessionLocal()
    count = lambda: db.query(models.CandidateMatch).filter(  # noqa: E731
        models.CandidateMatch.found_report_id == found["report_id"]).count()
    assert count() == 1
    first = _potential(client, people["B"], found["report_id"]).json()
    for _ in range(3):                                       # refresh / navigate back
        again = _potential(client, people["B"], found["report_id"]).json()
        assert again["results"] == first["results"]
    assert count() == 1
    assert first["results"][0]["staff_suggested"] is True
    db.close()


# I -------------------------------------------------------------------------------------------
def test_claim_and_staff_approval_are_still_required(client, ml, people):
    lost = _file(client, people["A"], "lost", "wallet", PHOTO_A, "black wallet")
    ml.scores = {_item(lost["report_id"]): 0.66}
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "black wallet")
    assert _potential(client, people["B"], found["report_id"]).json()["results"]
    # the finder cannot claim their own report, nor decide claims
    own = client.post(f"{API}/claims", headers=people["B"],
                      json={"report_id": found["report_id"], "proof_text": "it is mine"})
    assert own.status_code in (400, 403)
    claim = client.post(f"{API}/claims", headers=people["A"],
                        json={"report_id": found["report_id"], "proof_text": "Scratch under the logo"})
    assert claim.status_code == 201 and claim.json()["status"] == "pending_finder"   # goes to the finder first
    cid = claim.json()["claim_id"]
    for who in ("A", "B"):
        assert client.patch(f"{API}/admin/claims/{cid}", headers=people[who],
                            json={"status": "approved"}).status_code == 403
    assert client.get(f"{API}/reports/{found['report_id']}").json()["status"] == "open"
    assert client.patch(f"{API}/admin/claims/{cid}", headers=people["S"],
                        json={"status": "approved"}).status_code == 200
    assert client.get(f"{API}/reports/{found['report_id']}").json()["status"] == "resolved"
    closed = _potential(client, people["B"], found["report_id"]).json()
    assert closed["status"] == "REPORT_CLOSED" and closed["results"] == []


# J -------------------------------------------------------------------------------------------
def test_matching_unavailable_is_not_reported_as_no_matches(client, ml, people, monkeypatch):
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "black wallet")

    def down(query, allowed_ids=None):
        raise RuntimeError("ML service down")

    monkeypatch.setattr(ml, "search", down)
    r = _potential(client, people["B"], found["report_id"])
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ML_UNAVAILABLE"


def test_report_without_photo_or_description(client, ml, people):
    r = client.post(f"{API}/reports", headers=people["B"], json={
        "report_type": "found", "item_category": "wallet", "location": "Library"})
    body = _potential(client, people["B"], r.json()["report_id"]).json()
    assert body["status"] == "NO_QUERY" and body["results"] == []


# Match results show signed-in users the original photo (MATCH_RESULTS_ORIGINAL_PHOTOS) ----------
@pytest.mark.usefixtures("found_photo_blur_on")
def test_match_results_show_the_original_photo_to_signed_in_users(client, ml, people, monkeypatch):
    found = _file(client, people["B"], "found", "wallet", PHOTO_B, "wallet")
    lost = _file(client, people["A"], "lost", "wallet", PHOTO_A, "wallet")
    ml.scores = {_item(found["report_id"]): 0.6}
    query = {"image": PHOTO_A, "item_category": "wallet", "query_type": "lost"}
    assert client.get(f"{API}/users/me", headers=people["C"]).status_code == 200   # log in (creates the account)

    signed_in = client.post(f"{API}/retrieval/search", headers=people["C"], json=query).json()["results"]
    hit = next(x for x in signed_in if x["report_id"] == found["report_id"])
    assert hit["image_blurred"] is False and not hit["image_reference"].startswith("BLURRED_")
    mine = _potential(client, people["A"], lost["report_id"]).json()["results"]
    assert mine[0]["image_blurred"] is False
    assert mine[0]["finder_email"] is None                      # contact details still private

    anonymous = client.post(f"{API}/retrieval/search", json=query).json()["results"]
    hit = next(x for x in anonymous if x["report_id"] == found["report_id"])
    assert hit["image_blurred"] is True and hit["image_reference"].startswith("BLURRED_")
    # the item page keeps the full privacy rule
    assert client.get(f"{API}/reports/{found['report_id']}", headers=people["C"]).json()["image_blurred"] is True

    from src.api.config import settings
    monkeypatch.setattr(settings, "MATCH_RESULTS_ORIGINAL_PHOTOS", False)
    again = client.post(f"{API}/retrieval/search", headers=people["C"], json=query).json()["results"]
    assert next(x for x in again if x["report_id"] == found["report_id"])["image_blurred"] is True
