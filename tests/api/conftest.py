import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

import os
# Ensure tests use a separate test database
os.environ["DATABASE_URL"] = "sqlite:///./test_app.db"   # resolved against the project root
# The test database is created fresh for every run (and only it: see the guard below).
os.environ["BACK2U_ALLOW_NEW_DATABASE"] = "1"
# Tests drive index sync explicitly; never start the background startup sync.
os.environ["BACKEND_INDEX_SYNC_ON_STARTUP"] = "0"
# Tests drive email delivery and reminders explicitly (with a fake clock and a fake transport).
os.environ["NOTIFICATIONS_WORKER"] = "0"

# Now we can safely import our app modules
from src.api.main import app
from src.api.database import Base, get_db, engine
from src.api.config import settings

# Bind the engine from database.py to our models
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    # Safety: this fixture drops every table at the end. If src.api.database was imported before
    # this conftest (e.g. pytest.main() called from a process that already imported the app),
    # the engine is bound to the REAL database. Refuse to run rather than wipe it.
    db_file = os.path.basename(engine.url.database or "")
    if engine.url.get_backend_name() != "sqlite" or db_file != "test_app.db":
        pytest.exit(f"Refusing to run API tests: database engine is bound to {engine.url!r}, "
                    "not test_app.db. Run pytest in a fresh process.", returncode=3)
    # Create all tables in the test database
    Base.metadata.create_all(bind=engine)
    yield
    # Drop all tables after all tests finish
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    # Remove the sqlite file (the resolved path, wherever pytest was started from)
    test_db = engine.url.database
    if test_db and os.path.basename(test_db) == "test_app.db" and os.path.exists(test_db):
        try:
            os.remove(test_db)
        except PermissionError:
            pass

@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def found_photo_blur_on(monkeypatch):
    """Blurring is switched off in the app (settings.FOUND_PHOTO_BLUR=False); tests of the blur
    mechanism itself turn it back on so it keeps working if the setting is re-enabled."""
    from src.api.config import settings as _settings
    monkeypatch.setattr(_settings, "FOUND_PHOTO_BLUR", True)
