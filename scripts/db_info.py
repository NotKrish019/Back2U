"""Which database does the API use? Read-only; prints no personal data.

    python scripts/db_info.py

Resolves DATABASE_URL exactly as the API does (environment > project .env > default, relative
SQLite paths against the project root), then reports the file, its size, its Alembic revision vs
the code's head revision, SQLite integrity / foreign-key checks and row counts per table.
"""
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.api.config import settings, sqlite_path  # noqa: E402


def main() -> int:
    path = sqlite_path(settings.DATABASE_URL)
    if path is None:
        print("Database is not a SQLite file; use your database server's tools.")
        return 0
    print(f"resolved database : {path}")
    if not path.exists():
        print("status            : MISSING (the API refuses to start rather than create an empty one)")
        return 2
    st = path.stat()
    print(f"size              : {st.st_size} bytes")
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rev = con.execute("select version_num from alembic_version").fetchone()
        rev = rev[0] if rev else None
    except sqlite3.Error:
        rev = None
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        head = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_current_head()
    except Exception:
        head = None
    print(f"alembic revision  : {rev}  (code head: {head}){'' if rev == head else '  <-- NOT AT HEAD'}")
    print(f"integrity_check   : {con.execute('pragma integrity_check').fetchone()[0]}")
    print(f"foreign_key_check : {len(con.execute('pragma foreign_key_check').fetchall())} violation(s)")
    for (t,) in con.execute("select name from sqlite_master where type='table' order by 1"):
        print(f"  {t:22s} {con.execute(f'select count(*) from \"{t}\"').fetchone()[0]}")
    return 0 if rev == head else 1


if __name__ == "__main__":
    sys.exit(main())
