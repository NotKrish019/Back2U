"""Milestone 2: campus staff reporter role, physical custody tracking and its audit trail.

Uses the real Firebase verifier (tokens signed by a throwaway local key, as in
test_auth_tokens.py) so every permission check goes through the production dependencies, and a
recording fake ML service so nothing reaches the live ML service or its gallery.
"""
import os
import sqlite3
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from google.auth import crypt
from google.auth import jwt as google_jwt

from src.api import auth, models
from src.api.auth import get_current_user, get_optional_user
from src.api.config import settings
from src.api.database import SessionLocal
from src.api.main import app
from src.api.routers import retrieval
from src.api.schemas import RetrievalResult, RetrievalResultItem
from src.api.services import custody
from tests.api.fakes import MockRetrievalService

API = settings.API_V1_STR
PROJECT = "liveproject-12091"
KID = "custody-test-key"
PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
ROOT = Path(__file__).resolve().parents[2]

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIVATE = _KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption())
_PUBLIC = _KEY.public_key().public_bytes(serialization.Encoding.PEM,
                                         serialization.PublicFormat.SubjectPublicKeyInfo).decode()


class RecordingML(MockRetrievalService):
    """Fake ML service: records calls; search answers what the test scripts (direction-aware)."""

    def __init__(self):
        self.indexed, self.searches = [], []
        self.unsupported = False
        self.score = 0.92

    def index_report(self, report, image, replace: bool = False) -> dict:
        self.indexed.append(report.report_id)
        return super().index_report(report, image, replace)

    def search(self, query, allowed_ids=None):
        self.searches.append((query.query_type, sorted(allowed_ids or [])))
        if self.unsupported and query.image:
            return RetrievalResult(model_version="mock", results=[], status="UNSUPPORTED_ITEM", mode="image",
                                   perception={"decision": "UNSUPPORTED_ITEM"})
        results = [RetrievalResultItem(item_instance_id=i, similarity_score=self.score, rank=n + 1,
                                       decision="candidate") for n, i in enumerate(sorted(allowed_ids or []))]
        return RetrievalResult(model_version="mock", results=results, status="OK",
                               mode="image_text" if query.image else "text_only",
                               perception={"decision": "SUPPORTED", "category": "headphones"} if query.image else None)


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("FIREBASE_PROJECT_ID", PROJECT)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth, "_firebase_certs", lambda: {KID: _PUBLIC})
    saved = {d: app.dependency_overrides.pop(d) for d in (get_current_user, get_optional_user)
             if d in app.dependency_overrides}
    previous = retrieval.get_retrieval_service()
    ml = RecordingML()
    retrieval.set_retrieval_service(ml)
    yield ml
    retrieval.set_retrieval_service(previous)
    app.dependency_overrides.update(saved)


def _token(uid):
    now = int(time.time())
    claims = {"iss": f"https://securetoken.google.com/{PROJECT}", "aud": PROJECT, "sub": uid, "user_id": uid,
              "iat": now - 10, "exp": now + 3600, "email": f"{uid}@example.com"}
    return {"Authorization": "Bearer " + google_jwt.encode(crypt.RSASigner.from_string(_PRIVATE, KID), claims).decode()}


def _user(client, label, admin=False):
    """A real account: signs in once (auto-created by get_current_user), optionally made staff."""
    uid = f"{label}-{uuid.uuid4().hex[:8]}"
    h = _token(uid)
    me = client.get(f"{API}/users/me", headers=h)
    assert me.status_code == 200, me.text
    if admin:
        db = SessionLocal()
        db.query(models.User).filter(models.User.firebase_uid == uid).update({"is_admin": "true"})
        db.commit()
        db.close()
    return {"h": h, "id": me.json()["id"], "email": f"{uid}@example.com"}


@pytest.fixture
def people(client):
    mod = _user(client, "mod", admin=True)
    janitor = _user(client, "janitor")
    student = _user(client, "student")
    other = _user(client, "other")
    r = client.post(f"{API}/admin/campus-staff", headers=mod["h"],
                    json={"email": janitor["email"], "verification_note": "Checked staff ID card at the L&F desk"})
    assert r.status_code == 201, r.text
    return {"mod": mod, "janitor": janitor, "student": student, "other": other}


def _campus_body(**over):
    body = {"item_category": "headphones", "description": "Black JBL over-ear headphones with circular earcups",
            "image_reference": PNG, "location": "Block C corridor, 2nd floor",
            "discovered_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            "custody_state": "WITH_FINDER"}
    body.update(over)
    return body


def _campus_report(client, who, **over):
    r = client.post(f"{API}/campus/found-reports", headers=who["h"], json=_campus_body(**over))
    assert r.status_code == 201, r.text
    return r.json()["report_id"]


def _move(client, who, rid, to, **extra):
    return client.post(f"{API}/custody/{rid}/transitions", headers=who["h"], json={"to_state": to, **extra})


def _events(rid):
    db = SessionLocal()
    try:
        return [(e.from_state, e.to_state, e.actor_role, e.actor_user_id) for e in
                db.query(models.CustodyEvent).filter(models.CustodyEvent.report_id == rid)
                .order_by(models.CustodyEvent.created_at).all()]
    finally:
        db.close()


# ----------------------------------------------------------------------------- roles + reporting
def test_student_found_report_starts_custody_with_the_finder(client, people):
    s = people["student"]
    r = client.post(f"{API}/reports", headers=s["h"], json={"report_type": "found", "item_category": "wallet",
                                                            "description": "Brown wallet", "location": "Library"})
    assert r.status_code == 201, r.text
    rid = r.json()["report_id"]
    c = client.get(f"{API}/custody/{rid}", headers=s["h"]).json()
    assert c["state"] == "WITH_FINDER" and c["reporter_role"] == "student"
    assert c["allowed_moves"] == ["HANDED_OVER"]
    assert _events(rid) == [(None, "WITH_FINDER", "finder", s["id"])]
    lost = client.post(f"{API}/reports", headers=s["h"], json={"report_type": "lost", "item_category": "keys",
                                                               "location": "Gym"}).json()["report_id"]
    assert client.get(f"{API}/custody/{lost}", headers=s["h"]).status_code == 404  # lost reports have no custody


def test_campus_staff_reporter_files_through_the_existing_pipeline(client, people, env):
    j = people["janitor"]
    me = client.get(f"{API}/users/me", headers=j["h"]).json()
    assert me["roles"] == {"moderator": False, "campus_staff": True} and me["is_admin"] == "false"
    rid = _campus_report(client, j, custody_state="HANDED_OVER", office="Main L&F office",
                         handover_note="Left at the front desk")
    assert rid in env.indexed                                   # same photo indexing as every report
    assert env.searches and env.searches[-1][0] == "found"      # matched against LOST reports
    c = client.get(f"{API}/custody/{rid}", headers=j["h"]).json()
    assert c["state"] == "HANDED_OVER" and c["reporter_role"] == "campus_staff" and c["office"] == "Main L&F office"
    assert c["discovered_at"] is not None
    assert [(e["from_state"], e["to_state"]) for e in c["history"]] == [(None, "WITH_FINDER"), ("WITH_FINDER", "HANDED_OVER")]
    assert "actor_user_id" not in c["history"][0]               # actor IDs are for moderators only
    report = client.get(f"{API}/reports/{rid}").json()
    assert report["report_type"] == "found" and report["status"] == "open" and report["item_category"] == "headphones"


def test_campus_form_is_for_authorised_staff_only(client, people):
    assert client.post(f"{API}/campus/found-reports", json=_campus_body()).status_code == 401
    r = client.post(f"{API}/campus/found-reports", headers=people["student"]["h"], json=_campus_body())
    assert r.status_code == 403 and r.json()["detail"]["code"] == "CAMPUS_STAFF_ONLY"
    assert _campus_report(client, people["mod"])  # moderators may use it too


def test_campus_form_validation(client, people):
    j = people["janitor"]
    post = lambda **o: client.post(f"{API}/campus/found-reports", headers=j["h"], json=_campus_body(**o))
    assert post(item_category="water_bottle").json()["detail"]["code"] == "UNSUPPORTED_CATEGORY"
    assert post(item_category="other").json()["detail"]["code"] == "ITEM_NAME_REQUIRED"
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert post(discovered_at=future).json()["detail"]["code"] == "DISCOVERED_IN_FUTURE"
    assert post(custody_state="RECEIVED_BY_OFFICE").status_code == 422   # only the office confirms receipt
    assert post(custody_state="RETURNED_TO_OWNER").status_code == 422
    ok = post(item_category="other", item_name="Umbrella")
    assert ok.status_code == 201 and ok.json()["item_category"] is None   # same as a free-text student item


def test_roles_cannot_be_self_assigned_or_escalated(client, people):
    for who in ("student", "janitor"):
        r = client.post(f"{API}/admin/campus-staff", headers=people[who]["h"],
                        json={"email": people["other"]["email"], "verification_note": "self service"})
        assert r.status_code == 403
        assert client.delete(f"{API}/admin/campus-staff/{people['janitor']['id']}", headers=people[who]["h"]).status_code == 403
        assert client.get(f"{API}/admin/campus-staff", headers=people[who]["h"]).status_code == 403
    db = SessionLocal()
    try:
        janitor = db.query(models.User).filter(models.User.id == people["janitor"]["id"]).first()
        assert janitor.is_admin == "false"   # the campus role never grants moderator rights
    finally:
        db.close()
    dup = client.post(f"{API}/admin/campus-staff", headers=people["mod"]["h"],
                      json={"email": people["janitor"]["email"], "verification_note": "again"})
    assert dup.status_code == 409
    missing = client.post(f"{API}/admin/campus-staff", headers=people["mod"]["h"],
                          json={"email": "nobody@example.com", "verification_note": "x" * 5})
    assert missing.status_code == 404


def test_campus_staff_cannot_moderate(client, people):
    j, s, mod = people["janitor"], people["student"], people["mod"]
    rid = _campus_report(client, j)
    claim = client.post(f"{API}/claims", headers=s["h"], json={"report_id": rid, "proof_text": "JBL with a scratch"})
    assert claim.status_code == 201
    cid = claim.json()["claim_id"]
    for status in ("approved", "denied"):
        assert client.patch(f"{API}/admin/claims/{cid}", headers=j["h"], json={"status": status}).status_code == 403
    for path in ("/admin/overview", "/admin/claims", "/admin/candidates", "/admin/custody"):
        assert client.get(f"{API}{path}", headers=j["h"]).status_code == 403
    assert client.patch(f"{API}/admin/candidates/match_x", headers=j["h"], json={"status": "accepted"}).status_code == 403
    db = SessionLocal()
    try:
        assert db.query(models.Claim).filter(models.Claim.claim_id == cid).first().status == "pending_finder"
    finally:
        db.close()


def test_revoked_campus_staff_lose_the_form(client, people):
    j, mod = people["janitor"], people["mod"]
    assert client.delete(f"{API}/admin/campus-staff/{j['id']}", headers=mod["h"]).status_code == 200
    assert client.post(f"{API}/campus/found-reports", headers=j["h"], json=_campus_body()).status_code == 403
    assert client.get(f"{API}/users/me", headers=j["h"]).json()["roles"]["campus_staff"] is False


# ----------------------------------------------------------------------------- custody workflow
def test_full_custody_lifecycle_with_audit_trail(client, people):
    j, mod, owner = people["janitor"], people["mod"], people["student"]
    rid = _campus_report(client, j)

    r = _move(client, j, rid, "HANDED_OVER", office="Main L&F office", note="Gave it to the desk")
    assert r.status_code == 200 and r.json()["state"] == "HANDED_OVER"

    r = _move(client, mod, rid, "RECEIVED_BY_OFFICE", office="Main L&F office", note="Shelf B-12")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["state"] == "RECEIVED_BY_OFFICE" and body["received_by_user_id"] == mod["id"] and body["received_at"]

    # physical return needs verified ownership first (the existing claim workflow, unchanged)
    blocked = _move(client, mod, rid, "RETURNED_TO_OWNER")
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "OWNERSHIP_NOT_VERIFIED"
    cid = client.post(f"{API}/claims", headers=owner["h"],
                      json={"report_id": rid, "proof_text": "Scratch on the left earcup"}).json()["claim_id"]
    decided = client.patch(f"{API}/admin/claims/{cid}", headers=mod["h"], json={"status": "approved"})
    assert decided.status_code == 200 and decided.json()["report_status"] == "resolved"

    assert _move(client, j, rid, "RETURNED_TO_OWNER").status_code == 403       # finder cannot close it out
    done = _move(client, mod, rid, "RETURNED_TO_OWNER", note="ID checked at the desk")
    assert done.status_code == 200 and done.json()["state"] == "RETURNED_TO_OWNER" and done.json()["returned_at"]
    assert _move(client, mod, rid, "RECEIVED_BY_OFFICE").status_code == 409     # final state

    assert _events(rid) == [
        (None, "WITH_FINDER", "finder", j["id"]),
        ("WITH_FINDER", "HANDED_OVER", "finder", j["id"]),
        ("HANDED_OVER", "RECEIVED_BY_OFFICE", "moderator", mod["id"]),
        ("RECEIVED_BY_OFFICE", "RETURNED_TO_OWNER", "moderator", mod["id"]),
    ]
    full = client.get(f"{API}/custody/{rid}", headers=mod["h"]).json()
    assert [e["actor_user_id"] for e in full["history"]] == [j["id"], j["id"], mod["id"], mod["id"]]
    assert full["history"][2]["office"] == "Main L&F office" and full["history"][2]["note"] == "Shelf B-12"


def test_a_handover_declaration_is_not_proof_of_receipt(client, people):
    j, s, other, mod = people["janitor"], people["student"], people["other"], people["mod"]
    rid = _campus_report(client, j)
    assert _move(client, j, rid, "RECEIVED_BY_OFFICE").status_code == 403      # finder can't confirm receipt
    assert _move(client, j, rid, "HANDED_OVER").status_code == 200
    assert _move(client, j, rid, "RECEIVED_BY_OFFICE").status_code == 403
    assert _move(client, other, rid, "WITH_FINDER").status_code == 403         # unrelated user
    student_item = client.post(f"{API}/reports", headers=s["h"], json={
        "report_type": "found", "item_category": "keys", "location": "Gym"}).json()["report_id"]
    assert _move(client, j, student_item, "HANDED_OVER").status_code == 403    # campus staff: own items only
    # the office says it never arrived: back to the finder, with a reason
    assert _move(client, mod, rid, "WITH_FINDER").json()["detail"]["code"] == "NOTE_REQUIRED"
    back = _move(client, mod, rid, "WITH_FINDER", note="Not at the desk; please bring it in")
    assert back.status_code == 200 and back.json()["state"] == "WITH_FINDER" and back.json()["office"] is None
    # the finder can also retract their own declaration
    assert _move(client, j, rid, "HANDED_OVER").status_code == 200
    assert _move(client, j, rid, "WITH_FINDER").status_code == 200


def test_invalid_transitions_are_rejected(client, people):
    j, mod = people["janitor"], people["mod"]
    rid = _campus_report(client, j)
    r = _move(client, mod, rid, "RETURNED_TO_OWNER")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "INVALID_CUSTODY_TRANSITION"
    assert set(r.json()["detail"]["allowed"]) == {"HANDED_OVER", "RECEIVED_BY_OFFICE"}
    assert _move(client, mod, rid, "LOST_IN_SPACE").json()["detail"]["code"] == "UNKNOWN_CUSTODY_STATE"
    assert _move(client, j, rid, "WITH_FINDER").status_code == 409             # already there
    assert _move(client, mod, rid, "RECEIVED_BY_OFFICE").status_code == 200    # brought straight to the desk
    assert _move(client, j, rid, "HANDED_OVER").status_code == 409
    assert _move(client, mod, "rep_missing", "HANDED_OVER").status_code == 404
    assert _move(client, j, rid, "HANDED_OVER", note="x" * 600).status_code == 422


def test_custody_visibility(client, people):
    j, other, mod = people["janitor"], people["other"], people["mod"]
    rid = _campus_report(client, j, custody_state="HANDED_OVER", handover_note="Private desk note")
    assert client.get(f"{API}/custody/{rid}", headers=other["h"]).status_code == 403
    assert client.get(f"{API}/custody/{rid}").status_code == 401
    public = client.get(f"{API}/reports/{rid}").json()
    assert not any(k in public for k in ("custody", "state", "history", "office", "discovered_at"))
    assert "Private desk note" not in str(client.get(f"{API}/reports").json())
    mine = client.get(f"{API}/custody/mine", headers=j["h"]).json()
    assert [m["report"]["report_id"] for m in mine] == [rid] and mine[0]["custody"]["state"] == "HANDED_OVER"
    assert client.get(f"{API}/custody/mine", headers=other["h"]).json() == []
    queue = client.get(f"{API}/admin/custody?state=HANDED_OVER", headers=mod["h"]).json()
    assert rid in [q["report"]["report_id"] for q in queue]
    assert client.get(f"{API}/admin/custody?state=NOPE", headers=mod["h"]).status_code == 400


# ----------------------------------------------------------------------------- regressions
@pytest.mark.usefixtures("found_photo_blur_on")
def test_found_photo_privacy_still_applies_to_campus_reports(client, people):
    j, other, mod = people["janitor"], people["other"], people["mod"]
    rid = _campus_report(client, j)
    assert client.get(f"{API}/reports/{rid}", headers=j["h"]).json()["image_blurred"] is False   # the finder
    assert client.get(f"{API}/reports/{rid}", headers=mod["h"]).json()["image_blurred"] is False
    for h in (other["h"], {}):
        r = client.get(f"{API}/reports/{rid}", headers=h).json()
        assert r["image_blurred"] is True and r["image_reference"].startswith("BLURRED_")
        assert r.get("finder_email") is None
    # a campus employee is a finder of their own items only, not a viewer of everyone's originals
    s_item = client.post(f"{API}/reports", headers=people["student"]["h"], json={
        "report_type": "found", "item_category": "wallet", "image_reference": PNG, "location": "Cafe"}).json()["report_id"]
    assert client.get(f"{API}/reports/{s_item}", headers=j["h"]).json()["image_blurred"] is True


def test_campus_reports_are_auto_matched_like_any_found_report(client, people, env):
    owner, j = people["other"], people["janitor"]
    lost = client.post(f"{API}/reports", headers=owner["h"], json={
        "report_type": "lost", "item_category": "headphones", "image_reference": PNG,
        "description": "Black JBL over-ear headphones", "location": "Block C"}).json()["report_id"]
    rid = _campus_report(client, j)
    db = SessionLocal()
    try:
        m = db.query(models.CandidateMatch).filter(models.CandidateMatch.found_report_id == rid).all()
        assert any(x.lost_report_id == lost and x.status == "pending" for x in m)   # staff-reviewed suggestion
    finally:
        db.close()


def test_unsupported_items_still_get_no_matches(client, people, env):
    env.unsupported = True
    rid = _campus_report(client, people["janitor"], item_category="other", item_name="Water bottle")
    db = SessionLocal()
    try:
        assert db.query(models.CandidateMatch).filter(models.CandidateMatch.found_report_id == rid).count() == 0
        assert db.query(models.Report).filter(models.Report.report_id == rid).first().status == "open"
    finally:
        db.close()


def test_deleting_a_report_removes_its_custody_rows(client, people):
    j = people["janitor"]
    rid = _campus_report(client, j)
    assert client.delete(f"{API}/reports/{rid}", headers=j["h"]).status_code == 204
    db = SessionLocal()
    try:
        assert db.query(models.CustodyRecord).filter(models.CustodyRecord.report_id == rid).count() == 0
        assert db.query(models.CustodyEvent).filter(models.CustodyEvent.report_id == rid).count() == 0
    finally:
        db.close()


def test_unmigrated_database_keeps_working(client, people, monkeypatch):
    """Before the migration the new features answer 503 and everything else is unchanged."""
    monkeypatch.setattr(custody, "schema_ready", lambda db: False)
    s = people["student"]
    r = client.post(f"{API}/reports", headers=s["h"], json={"report_type": "found", "item_category": "keys",
                                                            "location": "Gym"})
    assert r.status_code == 201
    assert client.get(f"{API}/users/me", headers=s["h"]).json()["roles"]["campus_staff"] is False
    blocked = client.post(f"{API}/campus/found-reports", headers=people["janitor"]["h"], json=_campus_body())
    assert blocked.status_code == 503 and blocked.json()["detail"]["code"] == "MIGRATION_REQUIRED"
    assert client.get(f"{API}/custody/mine", headers=s["h"]).status_code == 503
    assert client.delete(f"{API}/reports/{r.json()['report_id']}", headers=s["h"]).status_code == 204


# ----------------------------------------------------------------------------- migration
def _alembic(db_path, *args):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)


def test_migration_is_additive_and_reversible(tmp_path):
    """Pre-milestone database (built like app.db: create_all, stamped) → upgrade → downgrade."""
    from sqlalchemy import create_engine
    db_path = tmp_path / "pre_milestone.db"
    engine = create_engine(f"sqlite:///{db_path}")
    old = [t for name, t in models.Base.metadata.tables.items() if name not in custody.TABLES]
    models.Base.metadata.create_all(engine, tables=old)
    engine.dispose()
    con = sqlite3.connect(db_path)
    con.execute("insert into users (id, firebase_uid, email, is_admin) values ('usr_1','uid1','a@example.com','false')")
    con.execute("insert into reports (report_id, report_type, image_reference, user_id, status) "
                "values ('rep_1','found','data:image/png;base64,AAAA','usr_1','open')")
    con.execute("insert into claims (claim_id, report_id, claimer_user_id, status, proof_text) "
                "values ('claim_1','rep_1','usr_1','pending','proof')")
    con.commit()
    snapshot = lambda: {t: con.execute(f"select * from {t} order by 1").fetchall() for t in ("users", "reports", "claims")}
    tables = lambda: {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    before = snapshot()

    for args in (("stamp", "d4424d4d608c"), ("upgrade", "b7c1a2e9f0d3")):
        r = _alembic(db_path, *args)
        assert r.returncode == 0, r.stderr[-800:]
    assert set(custody.TABLES) <= tables()
    assert snapshot() == before

    r = _alembic(db_path, "downgrade", "d4424d4d608c")
    assert r.returncode == 0, r.stderr[-800:]
    assert not (set(custody.TABLES) & tables())
    assert snapshot() == before
    con.close()
