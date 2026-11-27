import firebase_admin
from firebase_admin import credentials, auth as firebase_auth
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from src.api.database import get_db
from src.api.models import User
import os
import logging
from src.api.config import settings

logger = logging.getLogger(__name__)

# Initialize Firebase Admin
try:
    if not firebase_admin._apps:
        cred_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        project_id = os.getenv("FIREBASE_PROJECT_ID", "liveproject-12091")
        
        if cred_path and os.path.exists(cred_path):
            cred = credentials.Certificate(cred_path)
            firebase_admin.initialize_app(cred, {'projectId': project_id})
        else:
            logger.warning("No Firebase credentials found. Initializing with Project ID only for token verification.")
            firebase_admin.initialize_app(options={'projectId': project_id})
except Exception as e:
    logger.error(f"Error initializing Firebase Admin: {e}")

security = HTTPBearer()
optional_security = HTTPBearer(auto_error=False)

import jwt
import re
import threading
import time

import requests as _http
from google.auth import jwt as google_jwt

# Google's public keys for Firebase ID tokens. Fetched once and cached for as long as Google's
# Cache-Control allows (hours), with a short timeout. Fetching them on every request made each
# authenticated call wait on the network, and a flaky connection left pages (e.g. My Reports)
# stuck for up to two minutes.
_FIREBASE_CERTS_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
_CERT_FETCH_TIMEOUT_S = 5
_certs: dict = {}
_certs_expire_at = 0.0
_certs_lock = threading.Lock()


def _firebase_certs() -> dict:
    """Cached public certs; refreshed when expired. Falls back to the last good copy on failure."""
    global _certs, _certs_expire_at
    if _certs and time.time() < _certs_expire_at:
        return _certs
    with _certs_lock:
        if _certs and time.time() < _certs_expire_at:
            return _certs
        try:
            resp = _http.get(_FIREBASE_CERTS_URL, timeout=_CERT_FETCH_TIMEOUT_S)
            resp.raise_for_status()
            m = re.search(r"max-age=(\d+)", resp.headers.get("Cache-Control", ""))
            _certs = resp.json()
            _certs_expire_at = time.time() + (int(m.group(1)) if m else 3600)
        except Exception as e:
            if not _certs:
                raise
            # keep using the previous keys; retry in a minute instead of on every request
            logger.warning("Refreshing Firebase certs failed (%s); using cached keys", e)
            _certs_expire_at = time.time() + 60
        return _certs


def _verify_firebase_id_token(token: str, project_id: str) -> dict:
    """Signature (Google's keys), audience, issuer and expiry checks for a Firebase ID token."""
    claims = google_jwt.decode(token, certs=_firebase_certs(), audience=project_id, clock_skew_in_seconds=10)
    if claims.get("iss") != f"https://securetoken.google.com/{project_id}":
        raise ValueError("wrong token issuer")
    if not claims.get("sub"):
        raise ValueError("token has no subject")
    return claims


def prefetch_firebase_certs() -> None:
    """Warm the cert cache in the background at startup so the first login isn't slow."""
    def _run():
        try:
            _firebase_certs()
        except Exception as e:
            logger.warning("Could not prefetch Firebase certs (will retry on first login): %s", e)
    threading.Thread(target=_run, daemon=True).start()

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        # For our integration testing without real Firebase
        if token.startswith("TEST_TOKEN_") and settings.ENVIRONMENT == "test":
            return {"uid": token.replace("TEST_TOKEN_", "TEST_UID_"), "email": "test@example.com"}

        # If we have credentials, verify with Firebase
        if os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
            decoded_token = firebase_auth.verify_id_token(token)
            return decoded_token
        else:
            project_id = os.getenv("FIREBASE_PROJECT_ID", "liveproject-12091")
            if settings.ENVIRONMENT not in ["development", "test"]:
                # No service account: still fully verify the ID token (signature against Google's
                # public Firebase certs, audience, issuer, expiry). Needs only the project ID.
                return _verify_firebase_id_token(token, project_id)
            # Fallback for local development when GOOGLE_APPLICATION_CREDENTIALS is not set
            # Decode without signature verification for local testing ONLY
            decoded_token = jwt.decode(token, options={"verify_signature": False})
            project_id = os.getenv("FIREBASE_PROJECT_ID", "liveproject-12091")
            if decoded_token.get("aud") != project_id:
                logger.warning(f"Token audience {decoded_token.get('aud')} does not match project {project_id}")
            return decoded_token
            
    except Exception as e:
        logger.error(f"Firebase auth error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

def get_current_user(decoded_token: dict = Depends(verify_token), db: Session = Depends(get_db)) -> User:
    # firebase-admin verify_id_token gives us "uid". Raw JWT gives "user_id" or "sub".
    firebase_uid = decoded_token.get("uid") or decoded_token.get("user_id") or decoded_token.get("sub")
    if not firebase_uid:
        raise HTTPException(status_code=401, detail="Invalid token structure")
    
    user = db.query(User).filter(User.firebase_uid == firebase_uid).first()
    if not user:
        # Auto-create user in database if they don't exist yet but have a valid Firebase token
        user = User(
            firebase_uid=firebase_uid,
            email=decoded_token.get("email"),
            display_name=decoded_token.get("name")
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        
    return user

def get_admin_user(current_user: User = Depends(get_current_user)) -> User:
    if current_user.is_admin != "true":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return current_user



def get_optional_user(credentials: HTTPAuthorizationCredentials = Depends(optional_security),
                      db: Session = Depends(get_db)):
    """The signed-in user, or None for anonymous / invalid credentials (public endpoints).

    Used where the response differs by viewer (e.g. found-item photos), never to authorise writes.
    """
    if credentials is None:
        return None
    try:
        decoded = verify_token(credentials)
    except HTTPException:
        return None
    firebase_uid = decoded.get("uid") or decoded.get("user_id") or decoded.get("sub")
    if not firebase_uid:
        return None
    return db.query(User).filter(User.firebase_uid == firebase_uid).first()
