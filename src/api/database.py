import logging
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from src.api.config import PROJECT_ROOT, settings, sqlite_path

log = logging.getLogger("back2u.db")

# Never create a new, empty database by accident (a typo in DATABASE_URL, or starting from an
# unexpected place, used to do exactly that silently: SQLite creates any missing file).
# A new database is created only deliberately: BACK2U_ALLOW_NEW_DATABASE=1 (the API test suite and
# first-time setup with `alembic upgrade head` set it). See docs/DATABASE.md.
DATABASE_FILE = sqlite_path(settings.DATABASE_URL)
if (DATABASE_FILE is not None and not DATABASE_FILE.exists()
        and os.environ.get("BACK2U_ALLOW_NEW_DATABASE") != "1"):
    raise RuntimeError(
        f"Database file not found: {DATABASE_FILE}. Refusing to create a new empty database. "
        "Check DATABASE_URL (environment or the project .env). To create a new database on purpose, "
        "set BACK2U_ALLOW_NEW_DATABASE=1 and run `alembic upgrade head`.")

connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(
    settings.DATABASE_URL, connect_args=connect_args
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def describe_database() -> dict:
    """Where the API's data lives and which schema revision it is at. No credentials, no rows."""
    from sqlalchemy import text
    info = {"backend": engine.url.get_backend_name(),
            "path": str(DATABASE_FILE) if DATABASE_FILE else None,
            "revision": None, "head": None}
    if DATABASE_FILE is None:  # a server database: show host/name only, never the password
        info["path"] = engine.url.render_as_string(hide_password=True)
    try:
        with engine.connect() as conn:
            info["revision"] = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        info["revision"] = None
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        info["head"] = ScriptDirectory.from_config(Config(str(PROJECT_ROOT / "alembic.ini"))).get_current_head()
    except Exception:
        pass
    return info
