"""Finder-first claims, consented contact sharing, notifications, email outbox, 14-day reminder.

Real HTTP API + real Firebase-token verification (tests/api/test_auth_tokens helpers). Email goes to
a recording transport (never a real mail server); time is injected (no waiting 14 days).
"""
import threading
import time
import uuid
from datetime import timedelta

import pytest

from src.api import models
from src.api.config import settings
from src.api.database import SessionLocal, engine
from src.api.routers import retrieval as retrieval_router
from src.api.services import claim_flow, mailer, reminders
from src.api.services.mailer import utcnow
from tests.api.test_auth_tokens import _bearer, _claims, _signed, firebase_env  # noqa: F401
from tests.api.test_bidirectional_matching import PHOTO_A, PHOTO_B, Recording, _item

pytestmark = pytest.mark.usefixtures("firebase_env")
API = settings.API_V1_STR
PROOF = "Inside the wallet there is a blue library card and a torn bus ticket from Pune."


class Outbox:
    """Recording transport: what would have been handed to the mail server."""
    def __init__(self, fail_times=0, delay=0.0, fail_if=None):
        self.sent, self.fail_times, self.delay, self.lock = [], fail_times, delay, threading.Lock()
        self.fail_if = fail_if          # only messages containing this text fail

    def send(self, to, subject, body):
        if self.delay:
            time.sleep(self.delay)
        with self.lock:
            if self.fail_times and (self.fail_if is None or self.fail_if in body):
                self.fail_times -= 1
                raise ConnectionError("smtp down")
            self.sent.append({"to": to, "subject": subject, "body": body})


@pytest.fixture
def ml(monkeypatch):
    svc = Recording(category="wallet")
    monkeypatch.setattr(retrieval_router, "_retrieval_service", svc)
    return svc


@pytest.fixture
def world(client, ml):
    """Owner A, finder B, two unrelated users C/D, staff S; B has filed a found wallet, A a lost one."""
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    db.add(models.User(id=f"usr_s_{tag}", firebase_uid=f"s_{tag}", email=f"staff_{tag}@example.com", is_admin="true"))
    db.commit()
    db.close()
    people = {k: _bearer(_signed(_claims(f"{k}_{tag}", email=f"{k.lower()}_{tag}@example.com")))
              for k in ("A", "B", "C", "D")}
    people["S"] = _bearer(_signed(_claims(f"s_{tag}")))
    for k in ("A", "B", "C", "D"):
        assert client.get(f"{API}/users/me", headers=people[k]).status_code == 200
    emails = {k: f"{k.lower()}_{tag}@example.com" for k in ("A", "B", "C", "D")}

    def file(who, kind, category="wallet", photo=PHOTO_B, description="black leather wallet"):
        r = client.post(f"{API}/reports", headers=people[who], json={
            "report_type": kind, "item_category": category, "description": description,
            "image_reference": photo, "location": "Library"})
        assert r.status_code == 201, r.text
        return r.json()

    found = file("B", "found")
    lost = file("A", "lost", photo=PHOTO_A)
    return {"p": people, "emails": emails, "found": found, "lost": lost, "file": file}


def _claim(client, w, who="A", report=None, lost=True):
    body = {"report_id": (report or w["found"])["report_id"], "proof_text": PROOF}
    if lost and who == "A":
        body["lost_report_id"] = w["lost"]["report_id"]
    return client.post(f"{API}/claims", headers=w["p"][who], json=body)


def _notes(client, who_headers):
    return client.get(f"{API}/notifications", headers=who_headers).json()


def _deliver(transport, now=None):
    return mailer.deliver_due(SessionLocal, now=now or utcnow(), transport=transport, worker_id="test")


def _mails_to(transport, address):
    return [m for m in transport.sent if m["to"] == address]


# A — submission ---------------------------------------------------------------------------------
def test_claim_goes_to_the_finder_with_in_app_and_email_notification(client, world):
    r = _claim(client, world)
    assert r.status_code == 201 and r.json()["status"] == "pending_finder"
    cid = r.json()["claim_id"]
    db = SessionLocal()
    c = db.get(models.Claim, cid)
    assert c.finder_user_id == db.query(models.Report).get(world["found"]["report_id"]).user_id
    assert c.lost_report_id == world["lost"]["report_id"]
    assert [e.to_status for e in db.query(models.ClaimEvent).filter_by(claim_id=cid)] == ["pending_finder"]
    db.close()

    inbox = _notes(client, world["p"]["B"])
    note = next(n for n in inbox["items"] if n["claim_id"] == cid)
    assert note["title"] == "Someone has claimed an item you reported finding." and not note["read"]
    assert note["link"] == f"/claims?claim={cid}" and inbox["unread"] >= 1
    assert PROOF not in note["body"]                                # proof is not put in notifications
    t = Outbox()
    _deliver(t)
    mail = _mails_to(t, world["emails"]["B"])
    assert len(mail) == 1 and "claimed an item you reported finding" in mail[0]["subject"]
    assert PROOF not in mail[0]["body"] and world["emails"]["A"] not in mail[0]["body"]
    assert "/claims?claim=" in mail[0]["body"]
    # nothing resolved
    assert client.get(f"{API}/reports/{world['found']['report_id']}").json()["status"] == "open"
    # the claimant tracks it; unrelated users cannot see it
    mine = client.get(f"{API}/claims", headers=world["p"]["A"]).json()
    assert [(x["claim_id"], x["status"]) for x in mine] == [(cid, "pending_finder")]
    for who in ("C", "D"):
        assert client.get(f"{API}/claims/{cid}", headers=world["p"][who]).status_code == 404


# B — accept + consented contact sharing ---------------------------------------------------------
def test_accept_then_explicit_consent_shares_contact_only_with_the_claimant(client, world):
    cid = _claim(client, world).json()["claim_id"]
    incoming = client.get(f"{API}/claims/incoming", headers=world["p"]["B"]).json()
    view = next(x for x in incoming if x["claim_id"] == cid)
    assert view["proof_text"] == PROOF and view["can_decide"] is True
    assert view["lost_report"]["report_id"] == world["lost"]["report_id"]
    assert "claimer_user_id" not in view and world["emails"]["A"] not in str(view)   # no claimant identity

    acc = client.post(f"{API}/claims/{cid}/accept", headers=world["p"]["B"])
    assert acc.status_code == 200 and acc.json()["status"] == "finder_accepted" and acc.json()["needs_contact"]
    # accepted is not yet shared: claimant sees no contact, and was not yet told
    assert client.get(f"{API}/claims/{cid}/contact", headers=world["p"]["A"]).status_code == 404
    details = {"name": "Riya (finder)", "email": "riya.finder@example.org", "phone": "+91 98765 43210",
               "instructions": "Library front desk, weekdays after 4 pm"}
    no_consent = client.post(f"{API}/claims/{cid}/contact", headers=world["p"]["B"], json={**details, "consent": False})
    assert no_consent.status_code == 422 and no_consent.json()["detail"]["code"] == "CONSENT_REQUIRED"
    bad = client.post(f"{API}/claims/{cid}/contact", headers=world["p"]["B"],
                      json={"name": "R", "email": "not-an-email", "consent": True})
    assert bad.status_code == 422
    none = client.post(f"{API}/claims/{cid}/contact", headers=world["p"]["B"], json={"name": "R", "consent": True})
    assert none.json()["detail"]["code"] == "CONTACT_METHOD_REQUIRED"

    shared = client.post(f"{API}/claims/{cid}/contact", headers=world["p"]["B"], json={**details, "consent": True})
    assert shared.status_code == 200 and shared.json()["status"] == "contact_shared"
    got = client.get(f"{API}/claims/{cid}/contact", headers=world["p"]["A"]).json()
    assert (got["name"], got["email"], got["phone"]) == (details["name"], details["email"], details["phone"])
    assert got["consent_text"] == claim_flow.CONSENT_TEXT
    for who in ("C", "D"):
        assert client.get(f"{API}/claims/{cid}/contact", headers=world["p"][who]).status_code == 404
    assert client.get(f"{API}/claims/{cid}/contact").status_code == 401
    assert client.get(f"{API}/claims/{cid}/contact", headers=world["p"]["S"]).status_code == 200   # staff oversight
    assert client.get(f"{API}/claims/{cid}/contact", headers=world["p"]["B"]).status_code == 200   # finder sees what they shared
    # the finder's account profile was not touched, and public pages carry none of it
    me_b = client.get(f"{API}/users/me", headers=world["p"]["B"]).json()
    assert details["phone"] not in str(me_b)
    public = client.get(f"{API}/reports/{world['found']['report_id']}").text
    assert details["email"] not in public and details["phone"] not in public

    note = next(n for n in _notes(client, world["p"]["A"])["items"] if n["claim_id"] == cid)
    assert note["title"] == "Good news! Your claim has been accepted."
    t = Outbox()
    _deliver(t)
    mail = _mails_to(t, world["emails"]["A"])
    assert len(mail) == 1 and "accepted" in mail[0]["subject"] and details["phone"] not in mail[0]["body"]
    # still not returned: report open, item still searchable, contact sharing is not resolution
    assert client.get(f"{API}/reports/{world['found']['report_id']}").json()["status"] == "open"
    # cannot share twice or go back
    again = client.post(f"{API}/claims/{cid}/contact", headers=world["p"]["B"], json={**details, "consent": True})
    assert again.status_code == 409
    assert client.post(f"{API}/claims/{cid}/accept", headers=world["p"]["B"]).status_code == 409


# C — reject ----------------------------------------------------------------------------------------
def test_reject_needs_confirmation_notifies_claimant_and_staff_can_review(client, world, monkeypatch):
    monkeypatch.setattr(settings, "LOST_FOUND_OFFICE_NAME", None)
    cid = _claim(client, world).json()["claim_id"]
    unconfirmed = client.post(f"{API}/claims/{cid}/reject", headers=world["p"]["B"], json={})
    assert unconfirmed.status_code == 422
    r = client.post(f"{API}/claims/{cid}/reject", headers=world["p"]["B"],
                    json={"confirm": True, "reason": "The card inside is a different colour."})
    assert r.status_code == 200 and r.json()["status"] == "finder_rejected"
    # cannot be accepted afterwards, nor rejected twice, nor re-submitted as a fresh claim
    assert client.post(f"{API}/claims/{cid}/accept", headers=world["p"]["B"]).status_code == 409
    assert client.post(f"{API}/claims/{cid}/reject", headers=world["p"]["B"], json={"confirm": True}).status_code == 409
    resub = _claim(client, world)
    assert resub.status_code == 409 and resub.json()["detail"]["code"] == "REJECTED_BY_FINDER"

    mine = client.get(f"{API}/claims/{cid}", headers=world["p"]["A"]).json()
    assert mine["status"] == "finder_rejected" and mine["can_ask_staff"] is True
    assert mine["finder_reason"] == "The card inside is a different colour."
    note = next(n for n in _notes(client, world["p"]["A"])["items"] if n["claim_id"] == cid)
    assert note["title"] == "Your claim was not accepted by the finder."
    assert "Lost and Found staff" in note["body"]
    t = Outbox()
    _deliver(t)
    mail = _mails_to(t, world["emails"]["A"])
    assert len(mail) == 1 and "not accepted" in mail[0]["subject"]
    assert "designated Lost and Found office" in mail[0]["body"]   # nothing invented when unconfigured
    # dispute -> staff review -> staff can override
    assert client.post(f"{API}/claims/{cid}/staff-review", headers=world["p"]["B"], json={}).status_code == 403
    sr = client.post(f"{API}/claims/{cid}/staff-review", headers=world["p"]["A"], json={"message": "Please check the card"})
    assert sr.status_code == 200 and sr.json()["status"] == "staff_review"
    staff_list = client.get(f"{API}/admin/claims", headers=world["p"]["S"]).json()
    row = next(x for x in staff_list if x["claim_id"] == cid)
    assert [h["to"] for h in row["history"]] == ["pending_finder", "finder_rejected", "staff_review"]
    assert [h["by"] for h in row["history"]] == ["claimant", "finder", "claimant"]
    assert client.get(f"{API}/admin/overview", headers=world["p"]["S"]).json()["pending_claims"] >= 1
    ok = client.patch(f"{API}/admin/claims/{cid}", headers=world["p"]["S"], json={"status": "approved"})
    assert ok.status_code == 200 and ok.json()["report_status"] == "resolved"


def test_configured_university_contact_is_used(client, world, monkeypatch):
    monkeypatch.setattr(settings, "LOST_FOUND_OFFICE_NAME", "Central Lost & Found")
    monkeypatch.setattr(settings, "LOST_FOUND_EMAIL", "lostfound@university.example")
    assert client.get(f"{API}/support-contact").json()["configured"] is True
    cid = _claim(client, world).json()["claim_id"]
    client.post(f"{API}/claims/{cid}/reject", headers=world["p"]["B"], json={"confirm": True})
    t = Outbox()
    _deliver(t)
    body = _mails_to(t, world["emails"]["A"])[0]["body"]
    assert "Central Lost & Found" in body and "lostfound@university.example" in body


# D — authorization ----------------------------------------------------------------------------------
def test_only_the_right_people_can_act(client, world):
    cid = _claim(client, world).json()["claim_id"]
    P = world["p"]
    for who in ("A", "C"):          # the claimant and an unrelated user are not the finder
        assert client.post(f"{API}/claims/{cid}/accept", headers=P[who]).status_code in (403, 404)
        assert client.post(f"{API}/claims/{cid}/reject", headers=P[who], json={"confirm": True}).status_code in (403, 404)
        assert client.post(f"{API}/claims/{cid}/contact", headers=P[who],
                           json={"name": "x", "email": "x@example.org", "consent": True}).status_code in (403, 404)
    assert client.get(f"{API}/claims/{cid}", headers=P["C"]).status_code == 404       # proof hidden
    assert cid not in str(client.get(f"{API}/claims/incoming", headers=P["C"]).json())
    assert cid not in str(client.get(f"{API}/claims", headers=P["C"]).json())
    for path in (f"/claims/{cid}", f"/claims/{cid}/contact", "/claims/incoming", "/notifications"):
        assert client.get(f"{API}{path}").status_code == 401
    assert client.post(f"{API}/claims/{cid}/accept").status_code == 401
    for who in ("A", "B", "C"):     # nobody but staff gives the final decision
        assert client.patch(f"{API}/admin/claims/{cid}", headers=P[who], json={"status": "approved"}).status_code == 403
        assert client.get(f"{API}/admin/claims", headers=P[who]).status_code == 403
    # another user's notification cannot be read or marked
    nid = _notes(client, P["B"])["items"][0]["notification_id"]
    assert client.post(f"{API}/notifications/{nid}/read", headers=P["C"]).status_code == 404
    assert client.post(f"{API}/notifications/{nid}/read", headers=P["B"]).json()["read"] is True


def test_finder_of_another_report_cannot_touch_this_claim(client, world):
    other_found = world["file"]("C", "found")
    assert other_found["report_id"] != world["found"]["report_id"]
    cid = _claim(client, world).json()["claim_id"]
    assert client.post(f"{API}/claims/{cid}/accept", headers=world["p"]["C"]).status_code == 404


# E — competing claims ------------------------------------------------------------------------------
def test_competing_claims_only_one_accepted_and_contact_only_to_that_claimant(client, world):
    a = _claim(client, world, "A").json()["claim_id"]
    d = _claim(client, world, "D").json()["claim_id"]
    assert a != d
    assert client.post(f"{API}/claims/{a}/accept", headers=world["p"]["B"]).status_code == 200
    second = client.post(f"{API}/claims/{d}/accept", headers=world["p"]["B"])
    assert second.status_code == 409 and second.json()["detail"]["code"] == "ANOTHER_CLAIM_ACCEPTED"
    client.post(f"{API}/claims/{a}/contact", headers=world["p"]["B"],
                json={"name": "Finder", "email": "finder@example.org", "consent": True})
    assert client.get(f"{API}/claims/{a}/contact", headers=world["p"]["A"]).status_code == 200
    assert client.get(f"{API}/claims/{d}/contact", headers=world["p"]["D"]).status_code == 404
    assert client.get(f"{API}/claims/{a}/contact", headers=world["p"]["D"]).status_code == 404
    # staff approve A: D is closed by the existing competing-claim safeguard, with an audit entry
    client.patch(f"{API}/admin/claims/{a}", headers=world["p"]["S"], json={"status": "approved"})
    assert client.get(f"{API}/claims/{d}", headers=world["p"]["D"]).json()["status"] == "denied"
    db = SessionLocal()
    ev = db.query(models.ClaimEvent).filter_by(claim_id=d, to_status="denied").one()
    assert ev.actor_role == "staff" and "Another claim" in ev.note
    db.close()


def test_simultaneous_accepts_cannot_both_win(client, world):
    ids = [_claim(client, world, who).json()["claim_id"] for who in ("A", "C", "D")]
    finder_id = SessionLocal().get(models.Claim, ids[0]).finder_user_id
    results, barrier = [], threading.Barrier(len(ids))

    def accept(cid):
        db = SessionLocal()
        try:
            finder = db.get(models.User, finder_id)
            barrier.wait()
            claim_flow.accept(db, db.get(models.Claim, cid), finder)
            db.commit()
            results.append("ok")
        except Exception as e:
            db.rollback()
            results.append(type(e).__name__)
        finally:
            db.close()

    threads = [threading.Thread(target=accept, args=(c,)) for c in ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 1, results
    db = SessionLocal()
    assert db.query(models.Claim).filter(models.Claim.report_id == world["found"]["report_id"],
                                         models.Claim.status == "finder_accepted").count() == 1
    db.close()


# legacy / fallback -----------------------------------------------------------------------------------
def test_report_without_a_finder_account_goes_to_staff_and_old_statuses_are_kept(client, world):
    db = SessionLocal()
    rep = models.Report(report_id=f"rep_nofinder_{uuid.uuid4().hex[:6]}", report_type="found",
                        item_category="wallet", status="open", user_id=None)
    old = models.Claim(report_id=world["found"]["report_id"], claimer_user_id=db.query(models.User).first().id,
                       proof_text="legacy", status="pending")
    db.add_all([rep, old])
    db.commit()
    rid, old_id = rep.report_id, old.claim_id
    db.close()
    r = client.post(f"{API}/claims", headers=world["p"]["C"], json={"report_id": rid, "proof_text": PROOF})
    assert r.json()["status"] == "pending"                                 # no finder account: staff-first
    # an existing claim stays as it is until the startup adoption moves it (see the test below)
    assert client.get(f"{API}/claims/{old_id}", headers=world["p"]["S"]).json()["status"] == "pending"


# F — 14-day reminder ---------------------------------------------------------------------------------
def _reminder(report_id):
    db = SessionLocal()
    try:
        return db.query(models.ReportReminder).filter_by(report_id=report_id, kind=reminders.KIND).one()
    finally:
        db.close()


def _created(report_id):
    db = SessionLocal()
    try:
        return mailer._aware(db.get(models.Report, report_id).created_at)
    finally:
        db.close()


def _process(ml, at, worker="w1"):
    return reminders.process_due(SessionLocal, now=at, service=ml, worker_id=worker)


def test_reminder_is_scheduled_14_days_after_submission_and_sent_once(client, world, ml):
    fid = world["found"]["report_id"]
    rem = _reminder(fid)
    t0 = _created(fid)
    assert mailer._aware(rem.due_at) == t0 + timedelta(days=14) and rem.status == "scheduled"
    ml.scores = {}                                    # no qualifying lost report
    _process(ml, t0 + timedelta(days=13))
    assert _reminder(fid).status == "scheduled"
    engine.dispose()                                  # "restart": nothing lives in memory
    _process(ml, t0 + timedelta(days=14, minutes=1))
    assert _reminder(fid).status == "emailed" and _reminder(fid).reason == "no_qualifying_match"
    _process(ml, t0 + timedelta(days=15), worker="w2")   # a second worker / a later pass
    t = Outbox()
    _deliver(t, t0 + timedelta(days=15))
    _deliver(t, t0 + timedelta(days=16))
    mails = [m for m in _mails_to(t, world["emails"]["B"]) if "Reminder" in m["subject"]]
    assert len(mails) == 1
    m = mails[0]
    assert m["subject"] == "BACK2U — Reminder: Please return the found item to university staff"
    assert fid in m["body"] and "wallet" in m["body"] and t0.strftime("%d %B %Y") in m["body"]
    assert "hand it over to the university's Lost and Found staff" in m["body"]


@pytest.mark.parametrize("situation", ["match", "pending_claim", "resolved", "handed_over", "deleted",
                                       "matching_down", "rejected_suggestion"])
def test_reminder_is_suppressed_or_deferred(client, world, ml, situation):
    fid = world["found"]["report_id"]
    t0 = _created(fid)
    at = t0 + timedelta(days=14, minutes=1)
    ml.scores = {}
    db = SessionLocal()
    if situation == "match":
        ml.scores = {_item(world["lost"]["report_id"]): 0.6}
    elif situation == "pending_claim":
        _claim(client, world)
    elif situation == "resolved":
        db.get(models.Report, fid).status = "resolved"
    elif situation == "handed_over":
        assert client.post(f"{API}/custody/{fid}/transitions", headers=world["p"]["B"],
                           json={"to_state": "HANDED_OVER", "office": "Library desk"}).status_code == 200
    elif situation == "deleted":
        assert client.delete(f"{API}/reports/{fid}", headers=world["p"]["B"]).status_code == 204
    elif situation == "matching_down":
        def down(query, allowed_ids=None):
            raise RuntimeError("ML service down")
        ml.search = down
    elif situation == "rejected_suggestion":
        # the only candidate was rejected by staff: no qualifying match remains -> reminder is sent
        ml.scores = {_item(world["lost"]["report_id"]): 0.6}
        db.add(models.CandidateMatch(lost_report_id=world["lost"]["report_id"], found_report_id=fid,
                                     similarity_score=0.6, status="rejected"))
    db.commit()
    db.close()
    _process(ml, at)
    if situation == "deleted":
        db = SessionLocal()
        assert db.query(models.ReportReminder).filter_by(report_id=fid).count() == 0
        db.close()
        return
    rem = _reminder(fid)
    expected = {"match": ("deferred", "potential_match"), "pending_claim": ("deferred", "claim_in_progress"),
                "resolved": ("cancelled", "report_resolved"), "handed_over": ("cancelled", "custody_handed_over"),
                "matching_down": ("deferred", "matching_unavailable"),
                "rejected_suggestion": ("emailed", "no_qualifying_match")}[situation]
    assert (rem.status, rem.reason) == expected
    if rem.status == "deferred":
        assert mailer._aware(rem.due_at) > at      # rechecked later, not dropped


def test_reminder_email_retries_after_provider_failure_and_is_sent_once(client, world, ml):
    fid = world["found"]["report_id"]
    t0 = _created(fid)
    ml.scores = {}
    _process(ml, t0 + timedelta(days=14, minutes=1))
    flaky = Outbox(fail_times=1, fail_if=fid)
    at = t0 + timedelta(days=14, minutes=2)
    _deliver(flaky, at)
    db = SessionLocal()
    row = db.query(models.EmailOutbox).filter(models.EmailOutbox.dedupe_key.like(f"%reminder%{fid}")).one()
    assert row.status == "queued" and row.attempts == 1 and row.last_error == "ConnectionError"
    assert mailer._aware(row.next_attempt_at) > at
    db.close()
    _deliver(flaky, at)                                   # too early: not retried yet
    _deliver(flaky, at + timedelta(hours=1))
    _deliver(flaky, at + timedelta(hours=2))
    assert len([m for m in flaky.sent if fid in m["body"]]) == 1
    db = SessionLocal()
    row = db.query(models.EmailOutbox).filter(models.EmailOutbox.dedupe_key.like(f"%reminder%{fid}")).one()
    assert row.status == "sent" and row.sent_at is not None
    db.close()


def test_two_workers_never_send_the_same_email_twice(client, world):
    _claim(client, world)                                 # queues the finder's email
    slow = Outbox(delay=0.3)
    threads = [threading.Thread(target=_deliver, args=(slow,)) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(_mails_to(slow, world["emails"]["B"])) == 1


def test_no_transport_configured_leaves_emails_queued_not_sent(client, world, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", None)
    mailer.set_transport(None)
    _claim(client, world)
    stats = mailer.deliver_due(SessionLocal, worker_id="t")
    assert stats["sent"] == 0 and stats["skipped_no_transport"] >= 1
    db = SessionLocal()
    assert db.query(models.EmailOutbox).filter(models.EmailOutbox.status == "sent",
                                               models.EmailOutbox.to_address == world["emails"]["B"]).count() == 0
    db.close()


def test_reports_filed_before_the_feature_get_no_retroactive_reminder(client, world):
    db = SessionLocal()
    old = models.Report(report_id=f"rep_old_{uuid.uuid4().hex[:6]}", report_type="found", status="open",
                        item_category="wallet")
    db.add(old)
    db.commit()
    assert db.query(models.ReportReminder).filter_by(report_id=old.report_id).count() == 0
    db.close()


# blurring switched off everywhere (settings.FOUND_PHOTO_BLUR = False) ------------------------------
def test_found_photos_are_shown_unblurred_everywhere_by_default(client, world, ml):
    fid = world["found"]["report_id"]
    for headers in ({}, world["p"]["C"]):                       # signed out, and an unrelated user
        r = client.get(f"{API}/reports/{fid}", headers=headers).json()
        assert r["image_blurred"] is False and not r["image_reference"].startswith("BLURRED_")
        listed = next(x for x in client.get(f"{API}/reports", headers=headers).json() if x["report_id"] == fid)
        assert listed["image_blurred"] is False
    ml.scores = {_item(fid): 0.6}
    hits = client.post(f"{API}/retrieval/search", json={"image": PHOTO_A, "item_category": "wallet"}).json()["results"]
    assert next(x for x in hits if x["report_id"] == fid)["image_blurred"] is False
    # contact details are NOT affected by the photo setting
    assert client.get(f"{API}/reports/{fid}", headers=world["p"]["C"]).json()["finder_email"] is None


# existing claims move to the new flow automatically ------------------------------------------------
def test_existing_staff_first_claims_are_moved_to_finder_review(client, world):
    db = SessionLocal()
    claimant = db.query(models.User).filter(models.User.email == world["emails"]["A"]).one()
    old = models.Claim(report_id=world["found"]["report_id"], claimer_user_id=claimant.id, proof_text="old proof",
                       status="pending")
    decided = models.Claim(report_id=world["found"]["report_id"], claimer_user_id=claimant.id, proof_text="x",
                           status="denied")
    nofinder_rep = models.Report(report_id=f"rep_nf_{uuid.uuid4().hex[:6]}", report_type="found", status="open")
    db.add_all([old, decided, nofinder_rep])
    db.flush()
    orphan = models.Claim(report_id=nofinder_rep.report_id, claimer_user_id=claimant.id, proof_text="y", status="pending")
    db.add(orphan)
    db.commit()
    ids = (old.claim_id, decided.claim_id, orphan.claim_id)
    assert claim_flow.adopt_legacy_claims(db) >= 1
    db.commit()
    assert claim_flow.adopt_legacy_claims(db) == 0          # idempotent: nothing left to move
    db.commit()
    got = {c: db.get(models.Claim, c).status for c in ids}
    assert got == {ids[0]: "pending_finder", ids[1]: "denied", ids[2]: "pending"}
    ev = db.query(models.ClaimEvent).filter_by(claim_id=ids[0]).one()
    assert (ev.from_status, ev.to_status, ev.actor_role) == ("pending", "pending_finder", "system")
    db.close()
    # the finder now sees it, can act on it, and was notified once
    incoming = client.get(f"{API}/claims/incoming", headers=world["p"]["B"]).json()
    assert next(x for x in incoming if x["claim_id"] == ids[0])["can_decide"] is True
    notes = [n for n in _notes(client, world["p"]["B"])["items"] if n["claim_id"] == ids[0]]
    assert len(notes) == 1
    assert client.post(f"{API}/claims/{ids[0]}/accept", headers=world["p"]["B"]).status_code == 200


# finder identity stays hidden until the finder accepts AND shares with consent ---------------------
def _everything_claimant_can_fetch(client, w, cid):
    """Every API response the claimant can see that relates to this item/claim, as one string."""
    h, fid, lid = w["p"]["A"], w["found"]["report_id"], w["lost"]["report_id"]
    out = [client.get(f"{API}/reports/{fid}", headers=h).text,
           client.get(f"{API}/reports", headers=h).text,
           client.get(f"{API}/claims", headers=h).text,
           client.get(f"{API}/claims/{cid}", headers=h).text,
           client.get(f"{API}/claims/{cid}/contact", headers=h).text,
           client.get(f"{API}/notifications", headers=h).text,
           client.get(f"{API}/reports/{lid}/potential-matches", headers=h).text,
           client.get(f"{API}/reports/{lid}/matches", headers=h).text,
           client.post(f"{API}/retrieval/search", headers=h, json={"image": PHOTO_A, "item_category": "wallet"}).text]
    return "\n".join(out)


def test_finder_identity_is_never_shown_before_consented_sharing(client, world, ml):
    db = SessionLocal()
    finder = db.query(models.User).filter(models.User.email == world["emails"]["B"]).one()
    finder.display_name = "Krish Finder"                  # the account name that leaked in the screenshot
    # the claimant's lost report is also system-matched to the found item (the screenshot case)
    db.add(models.CandidateMatch(lost_report_id=world["lost"]["report_id"], found_report_id=world["found"]["report_id"],
                                 similarity_score=0.9, status="pending"))
    db.commit()
    db.close()
    ml.scores = {_item(world["found"]["report_id"]): 0.9, _item(world["lost"]["report_id"]): 0.9}
    secrets = (world["emails"]["B"], "Krish Finder")
    cid = _claim(client, world).json()["claim_id"]

    def leaked():
        text = _everything_claimant_can_fetch(client, world, cid)
        return [s_ for s_ in secrets if s_ in text]

    # 1. pending: nothing
    assert client.get(f"{API}/claims/{cid}", headers=world["p"]["A"]).json()["status"] == "pending_finder"
    assert client.get(f"{API}/reports/{world['found']['report_id']}", headers=world["p"]["A"]).json()["finder_email"] is None
    assert leaked() == []
    # 2. accepted but nothing shared yet: still nothing
    client.post(f"{API}/claims/{cid}/accept", headers=world["p"]["B"])
    assert client.get(f"{API}/claims/{cid}", headers=world["p"]["A"]).json()["status"] == "finder_accepted"
    assert client.get(f"{API}/claims/{cid}/contact", headers=world["p"]["A"]).status_code == 404
    assert leaked() == []
    # 3. shared with consent: exactly what the finder typed, still never the account email/name
    shared = {"name": "Front desk volunteer", "email": "handover.point@example.org", "consent": True}
    client.post(f"{API}/claims/{cid}/contact", headers=world["p"]["B"], json=shared)
    got = client.get(f"{API}/claims/{cid}/contact", headers=world["p"]["A"]).json()
    assert (got["name"], got["email"], got["phone"]) == ("Front desk volunteer", "handover.point@example.org", None)
    assert leaked() == []
    # 5/6. unrelated and anonymous: nothing at all
    for h in (world["p"]["C"], {}):
        assert client.get(f"{API}/claims/{cid}/contact", headers=h).status_code in (401, 404)
        body = client.get(f"{API}/reports/{world['found']['report_id']}", headers=h).json()
        assert body["finder_email"] is None and body["finder_name"] is None
    # 7. staff keep their oversight: account details on the report, consented details on the claim
    staff_view = client.get(f"{API}/reports/{world['found']['report_id']}", headers=world["p"]["S"]).json()
    assert staff_view["finder_email"] == world["emails"]["B"]
    assert client.get(f"{API}/claims/{cid}/contact", headers=world["p"]["S"]).status_code == 200


def test_rejected_claim_shows_no_finder_identity(client, world, ml):
    db = SessionLocal()
    db.query(models.User).filter(models.User.email == world["emails"]["B"]).one().display_name = "Krish Finder"
    db.commit()
    db.close()
    cid = _claim(client, world).json()["claim_id"]
    client.post(f"{API}/claims/{cid}/reject", headers=world["p"]["B"], json={"confirm": True})
    view = client.get(f"{API}/claims/{cid}", headers=world["p"]["A"])
    assert view.json()["status"] == "finder_rejected" and view.json()["can_ask_staff"] is True
    text = _everything_claimant_can_fetch(client, world, cid)
    assert world["emails"]["B"] not in text and "Krish Finder" not in text
