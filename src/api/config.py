import os
from pathlib import Path
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings

# The repository root. Relative SQLite paths and the .env file are resolved against it, never
# against the process's current directory, so every way of starting the API (uvicorn from the
# repo root, the Windows watchdog, scripts, alembic, another directory) opens the same file.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

_SQLITE = "sqlite:///"


def resolve_sqlite_url(url: str, root: Path = PROJECT_ROOT) -> str:
    """``sqlite:///./app.db`` -> ``sqlite:////<project root>/app.db``. Other URLs are unchanged."""
    if not url.startswith(_SQLITE):
        return url
    raw = url[len(_SQLITE):]
    if raw in ("", ":memory:") or raw.startswith("file:"):
        return url
    is_windows_drive = len(raw) > 2 and raw[1] == ":" and raw[2] in "/\\"
    if raw.startswith("/") or is_windows_drive:
        return url
    return _SQLITE + str((root / raw).resolve()).replace("\\", "/")


def sqlite_path(url: str) -> Optional[Path]:
    """Absolute path of the SQLite file behind ``url`` (None for in-memory / non-SQLite)."""
    if not url.startswith(_SQLITE):
        return None
    raw = url[len(_SQLITE):]
    if raw in ("", ":memory:") or raw.startswith("file:"):
        return None
    return Path(raw)


class Settings(BaseSettings):
    PROJECT_NAME: str = "Multimodal Instance Retrieval"
    API_V1_STR: str = "/api/v1"
    # Precedence: environment variable > .env (project root) > default. See docs/DATABASE.md.
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./app.db")
    ML_SERVICE_URL: str = os.getenv("ML_SERVICE_URL", "http://127.0.0.1:8001")
    ENVIRONMENT: str = "production"
    # Match results ("Matches found", potential matches) show signed-in users the ORIGINAL found
    # photo instead of the blurred derivative (product decision, 2026-11-27). Signed-out requests
    # stay blurred. Item and compare pages keep the full privacy rule. Set to false to blur again.
    MATCH_RESULTS_ORIGINAL_PHOTOS: bool = True
    # Blur found-item photos for viewers who are not the finder / staff / a matched or approved owner.
    # OFF everywhere (product decision, 2026-11-27): every page shows the original photo. Set to
    # true to restore the server-side blurred derivative (services/privacy.py).
    FOUND_PHOTO_BLUR: bool = False

    # ---- links in emails (the frontend address people open; no tokens are ever put in links)
    PUBLIC_APP_URL: str = "http://localhost:3000"
    # ---- outgoing email (SMTP). Unset SMTP_HOST = emails stay queued in email_outbox, unsent.
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM: Optional[str] = None          # e.g. "BACK2U <lostfound-noreply@your-university.example>"
    SMTP_STARTTLS: bool = True
    SMTP_SSL: bool = False                   # implicit TLS (usually port 465)
    # ---- the university Lost & Found office, as shown to rejected claimants and in reminders.
    # Leave unset until the office's real details are confirmed: nothing is invented in their place.
    LOST_FOUND_OFFICE_NAME: Optional[str] = None
    LOST_FOUND_EMAIL: Optional[str] = None
    LOST_FOUND_PHONE: Optional[str] = None
    LOST_FOUND_URL: Optional[str] = None
    LOST_FOUND_HANDOVER_INSTRUCTIONS: Optional[str] = None
    # ---- background delivery of queued emails and due reminders (state lives in the database)
    NOTIFICATIONS_WORKER: bool = True
    OUTBOX_POLL_SECONDS: int = 30
    REMINDER_POLL_SECONDS: int = 600
    FOUND_REMINDER_DAYS: int = 14

    @field_validator("DATABASE_URL")
    @classmethod
    def _absolute_sqlite_path(cls, v: str) -> str:
        return resolve_sqlite_url(v)

    class Config:
        env_file = str(PROJECT_ROOT / ".env")

settings = Settings()
