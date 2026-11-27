"""Firebase ID-token verification: only correctly signed, unexpired tokens for this project pass.

Tokens are signed with a throwaway RSA key generated here; ``_firebase_certs`` is patched to
return its public key, so no network access or real Firebase account is needed.
"""
import base64
import json
import time
import uuid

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

API = settings.API_V1_STR
PROJECT = "liveproject-12091"
KID = "test-key"
PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def _keypair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
    public_pem = key.public_key().public_bytes(serialization.Encoding.PEM,
                                               serialization.PublicFormat.SubjectPublicKeyInfo)
    return private_pem, public_pem


TRUSTED_PRIVATE, TRUSTED_PUBLIC = _keypair()
ROGUE_PRIVATE, _ = _keypair()


@pytest.fixture(autouse=True)
def firebase_env(monkeypatch):
    """Real verification path (no service account, no test env) with our key as Google's cert."""
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("FIREBASE_PROJECT_ID", PROJECT)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth, "_firebase_certs", lambda: {KID: TRUSTED_PUBLIC.decode()})
    # other test modules override auth dependencies; this module must exercise the real ones
    saved = {d: app.dependency_overrides.pop(d) for d in (get_current_user, get_optional_user)
             if d in app.dependency_overrides}
    yield
    app.dependency_overrides.update(saved)


def _claims(uid, **over):
    now = int(time.time())
    c = {"iss": f"https://securetoken.google.com/{PROJECT}", "aud": PROJECT, "sub": uid,
         "user_id": uid, "iat": now - 10, "exp": now + 3600, "email": f"{uid}@example.com"}
    c.update(over)
    return c


def _signed(claims, private_pem=TRUSTED_PRIVATE):
    return google_jwt.encode(crypt.RSASigner.from_string(private_pem, KID), claims).decode()


def _unsigned(claims):
    b64 = lambda o: base64.urlsafe_b64encode(json.dumps(o).encode()).decode().rstrip("=")
    return f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(claims)}."


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def staff_and_found():
    """An existing staff user and a found report with a photo, in the test database."""
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    staff = models.User(id=f"usr_staff_{tag}", firebase_uid=f"staff_{tag}", email=f"s_{tag}@example.com",
                        is_admin="true")
    finder = models.User(id=f"usr_finder_{tag}", firebase_uid=f"finder_{tag}", email=f"f_{tag}@example.com")
    db.add_all([staff, finder])
    db.flush()
    found = models.Report(report_id=f"FR_auth_{tag}", report_type="found", description="laptop",
                          user_id=finder.id, image_reference=PNG)
    db.add(found)
    db.commit()
    ids = {"staff_uid": staff.firebase_uid, "found": found.report_id}
    db.close()
    return ids


def test_valid_signed_token_authenticates(client):
    uid = f"user_{uuid.uuid4().hex[:6]}"
    r = client.get(f"{API}/users/me", headers=_bearer(_signed(_claims(uid))))
    assert r.status_code == 200
    assert r.json()["firebase_uid"] == uid


@pytest.mark.parametrize("label,token_fn", [
    ("unsigned alg=none", lambda uid: _unsigned(_claims(uid))),
    ("signed by another key", lambda uid: _signed(_claims(uid), ROGUE_PRIVATE)),
    ("expired", lambda uid: _signed(_claims(uid, iat=int(time.time()) - 7200, exp=int(time.time()) - 3600))),
    ("wrong audience", lambda uid: _signed(_claims(uid, aud="some-other-project"))),
    ("wrong issuer", lambda uid: _signed(_claims(uid, iss="https://securetoken.google.com/some-other-project"))),
    ("no subject", lambda uid: _signed(_claims("", user_id=None))),
    ("garbage", lambda uid: "abc.def.ghi"),
    ("test placeholder outside test env", lambda uid: "TEST_TOKEN_123"),
])
def test_bad_tokens_are_rejected(client, label, token_fn):
    uid = f"user_{uuid.uuid4().hex[:6]}"
    r = client.get(f"{API}/users/me", headers=_bearer(token_fn(uid)))
    assert r.status_code == 401, label
    db = SessionLocal()
    try:  # a rejected token must not auto-create an account
        assert db.query(models.User).filter(models.User.firebase_uid == uid).first() is None, label
    finally:
        db.close()


@pytest.mark.parametrize("environment", ["development", "production"])
def test_forged_staff_token_cannot_reach_admin_endpoints(client, staff_and_found, monkeypatch, environment):
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    forged = _unsigned(_claims(staff_and_found["staff_uid"]))
    for path in ("/admin/overview", "/admin/claims", "/admin/candidates", "/admin/reports"):
        assert client.get(f"{API}{path}", headers=_bearer(forged)).status_code == 401, path


def test_staff_endpoints_need_a_token_and_the_staff_role(client, staff_and_found):
    c = client
    assert c.get(f"{API}/admin/overview").status_code == 401
    normal = _signed(_claims(f"user_{uuid.uuid4().hex[:6]}"))
    assert c.get(f"{API}/admin/overview", headers=_bearer(normal)).status_code == 403
    staff = _signed(_claims(staff_and_found["staff_uid"]))
    assert c.get(f"{API}/admin/overview", headers=_bearer(staff)).status_code == 200


@pytest.mark.usefixtures("found_photo_blur_on")
def test_forged_token_gets_the_anonymous_blurred_photo(client, staff_and_found):
    c = client
    url = f"{API}/reports/{staff_and_found['found']}"
    anonymous = c.get(url).json()
    assert anonymous["image_blurred"] is True and anonymous["image_reference"].startswith("BLURRED_")
    forged = c.get(url, headers=_bearer(_unsigned(_claims(staff_and_found["staff_uid"])))).json()
    assert forged["image_blurred"] is True and forged["image_reference"].startswith("BLURRED_")
    genuine_staff = c.get(url, headers=_bearer(_signed(_claims(staff_and_found["staff_uid"])))).json()
    assert genuine_staff["image_blurred"] is False and genuine_staff["image_reference"] == PNG



def test_missing_token_is_rejected(client):
    for path in ("/users/me", "/claims", "/admin/overview", "/admin/claims"):
        r = client.get(f"{API}{path}")
        assert r.status_code == 401, path


# --- Claims through the real verifier: the messages the compare page shows come from here ---

@pytest.fixture
def claim_world():
    tag = uuid.uuid4().hex[:6]
    db = SessionLocal()
    finder = models.User(id=f"usr_cf_{tag}", firebase_uid=f"cfinder_{tag}", email=f"cf_{tag}@example.com")
    claimant = models.User(id=f"usr_cc_{tag}", firebase_uid=f"cclaim_{tag}", email=f"cc_{tag}@example.com")
    db.add_all([finder, claimant])
    db.flush()
    open_found = models.Report(report_id=f"FR_open_{tag}", report_type="found", description="wallet",
                               user_id=finder.id, image_reference=PNG, status="open")
    closed_found = models.Report(report_id=f"FR_closed_{tag}", report_type="found", description="keys",
                                 user_id=finder.id, image_reference=PNG, status="resolved")
    db.add_all([open_found, closed_found])
    db.commit()
    ids = {"finder": finder.firebase_uid, "claimant": claimant.firebase_uid,
           "open": open_found.report_id, "closed": closed_found.report_id}
    db.close()
    return ids


def _claim(client, uid, report_id, proof="Red sticker inside the flap"):
    headers = _bearer(_signed(_claims(uid))) if uid else {}
    return client.post(f"{API}/claims", json={"report_id": report_id, "proof_text": proof}, headers=headers)


def test_claim_validation_messages_through_real_auth(client, claim_world):
    w = claim_world
    r = _claim(client, None, w["open"])
    assert r.status_code == 401 and r.json()["detail"] == "Not authenticated"
    r = client.post(f"{API}/claims", json={"report_id": w["open"], "proof_text": "x"},
                    headers=_bearer(_unsigned(_claims(w["claimant"]))))
    assert r.status_code == 401 and r.json()["detail"] == "Invalid authentication credentials"

    r = _claim(client, w["finder"], w["open"])
    assert r.status_code == 400 and r.json()["detail"]["message"] == "You cannot claim your own found report."
    r = _claim(client, w["claimant"], w["open"], proof="   ")
    assert r.status_code == 400 and r.json()["detail"]["message"] == "Describe something only the owner would know."
    r = _claim(client, w["claimant"], w["closed"])
    assert r.status_code == 409 and r.json()["detail"]["message"] == "This item has already been returned or closed."

    ok = _claim(client, w["claimant"], w["open"])
    assert ok.status_code == 201 and ok.json()["status"] == "pending_finder"   # sent to the finder first
    r = _claim(client, w["claimant"], w["open"])
    assert r.status_code == 409 and r.json()["detail"]["message"] == "You already have a claim for this report."

    # the claimant sees their own claim status (what the compare page shows)
    mine = client.get(f"{API}/claims", headers=_bearer(_signed(_claims(w["claimant"])))).json()
    assert [(c["report_id"], c["status"]) for c in mine] == [(w["open"], "pending_finder")]
    # and nobody else's
    assert client.get(f"{API}/claims", headers=_bearer(_signed(_claims(w["finder"])))).json() == []


def test_normal_user_cannot_decide_claims(client, claim_world):
    w = claim_world
    claim_id = _claim(client, w["claimant"], w["open"]).json()["claim_id"]
    for uid in (w["claimant"], w["finder"]):
        r = client.patch(f"{API}/admin/claims/{claim_id}", json={"status": "approved"},
                         headers=_bearer(_signed(_claims(uid))))
        assert r.status_code == 403, uid
    r = client.patch(f"{API}/admin/claims/{claim_id}", json={"status": "approved"},
                     headers=_bearer(_unsigned(_claims(w["claimant"]))))
    assert r.status_code == 401
    mine = client.get(f"{API}/claims", headers=_bearer(_signed(_claims(w["claimant"])))).json()
    assert mine[0]["status"] == "pending_finder"
    db = SessionLocal()
    try:
        assert db.query(models.Report).filter(models.Report.report_id == w["open"]).one().status == "open"
    finally:
        db.close()


# --- The compare page's report lookup (GET /reports/{id}) and claim-status lookup (GET /claims) ---

@pytest.mark.usefixtures("found_photo_blur_on")
def test_compare_lookup_returns_the_requested_report_for_signed_in_viewers(client, claim_world):
    """The id in /item/<id>/compare is the id the backend returns; each report keeps its own data."""
    claimant = _bearer(_signed(_claims(claim_world["claimant"])))
    for rid, status in ((claim_world["open"], "open"), (claim_world["closed"], "resolved")):
        r = client.get(f"{API}/reports/{rid}", headers=claimant)
        assert r.status_code == 200, rid
        body = r.json()
        assert body["report_id"] == rid and body["status"] == status
        # unrelated signed-in user: blurred derivative only, no finder contact
        assert body["image_blurred"] is True and body["image_reference"].startswith("BLURRED_")
        assert body["finder_email"] is None and body["viewer_lost_report_id"] is None
    finder = client.get(f"{API}/reports/{claim_world['open']}",
                        headers=_bearer(_signed(_claims(claim_world["finder"])))).json()
    assert finder["image_blurred"] is False and finder["image_reference"] == PNG


def test_compare_lookup_missing_report_is_a_structured_404(client, claim_world):
    claimant = _bearer(_signed(_claims(claim_world["claimant"])))
    for headers in ({}, claimant):
        r = client.get(f"{API}/reports/rep_does_not_exist", headers=headers)
        assert r.status_code == 404
        assert r.json()["detail"]["code"] == "REPORT_NOT_FOUND"


@pytest.mark.usefixtures("found_photo_blur_on")
def test_compare_lookup_with_expired_session_is_anonymous_not_an_error(client, claim_world):
    """An expired/invalid token never turns an existing report into 401/404: it is served blurred."""
    expired = _bearer(_signed(_claims(claim_world["finder"], iat=int(time.time()) - 7200,
                                      exp=int(time.time()) - 3600)))
    r = client.get(f"{API}/reports/{claim_world['open']}", headers=expired)
    assert r.status_code == 200
    assert r.json()["image_blurred"] is True


def test_claim_from_compare_page_is_visible_to_its_claim_status_lookup(client, claim_world):
    created = _claim(client, claim_world["claimant"], claim_world["open"])
    assert created.status_code in (200, 201), created.text
    claim = created.json()
    assert claim["report_id"] == claim_world["open"] and claim["status"] == "pending_finder"
    mine = client.get(f"{API}/claims", headers=_bearer(_signed(_claims(claim_world["claimant"]))))
    assert mine.status_code == 200
    assert [c["claim_id"] for c in mine.json() if c["report_id"] == claim_world["open"]] == [claim["claim_id"]]
    # the finder's own claim list does not contain it
    other = client.get(f"{API}/claims", headers=_bearer(_signed(_claims(claim_world["finder"])))).json()
    assert all(c["claim_id"] != claim["claim_id"] for c in other)
