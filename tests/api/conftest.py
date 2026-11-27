import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

import os
# Ensure tests use a separate test database
os.environ["DATABASE_URL"] = "sqlite:///./test_app.db"
# Tests drive index sync explicitly; never start the background startup sync.
os.environ["BACKEND_INDEX_SYNC_ON_STARTUP"] = "0"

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
    # Remove the sqlite file
    if os.path.exists("./test_app.db"):
        try:
            os.remove("./test_app.db")
        except PermissionError:
            pass

@pytest.fixture
def client():
    return TestClient(app)
