# The BACK2U database

**One database is the source of truth.** It holds reports, users, claims, matches and custody. The ML gallery (`data/gallery/`) is a derived search index, rebuilt from the database with `scripts/reindex_reports.py`. The frontend never touches the database: it goes through the API. The ML service never touches it either: it receives images and ids from the API.

## Which file

**How the path is decided:** the API, Alembic and every script resolve `DATABASE_URL` the same way (`src/api/config.py`):
1. The `DATABASE_URL` environment variable, if set.
2. Otherwise `DATABASE_URL` in the project's `.env`. That file is read from the **project root**, wherever the process was started.
3. Otherwise the default `sqlite:///./app.db`.

**Relative paths:** a relative SQLite path is resolved against the **project root**, never the current directory. `sqlite:///./app.db` always means `<repo>/app.db`, whether you start from the repo root, `frontend/`, `/tmp` or the Windows watchdog.

**Per machine:**

| Machine | Database | Set by |
|---|---|---|
| Anika's Mac (current) | `/Users/anika/Desktop/LiveProject/back2u_rundb/app_custody.db` | `.env` (absolute path) |
| Default / Windows watchdog | `<repo>/app.db` | default (`scripts/windows/keep_services_alive.ps1` starts the API in the repo root) |

**Check which file is in use:**
- `python scripts/db_info.py` (read-only, no personal data) prints the resolved file, its Alembic revision against the code head, the integrity and foreign-key checks, and row counts.
- At startup the API logs: `Database: <path> (sqlite) at alembic revision <rev>; code head <head>`.
- `lsof -p <api pid> | grep '\.db$'` (macOS) shows the file the API actually has open.

## No accidental second database

**Missing file:** if the configured SQLite file does not exist, the API, Alembic and scripts **refuse to start**. They no longer silently create an empty database.

**Creating a new database on purpose:**
```
BACK2U_ALLOW_NEW_DATABASE=1 alembic upgrade head
```

**Never on real data:**
- `scripts/init_db.py` drops every table. It now refuses to run on a database that holds any rows.
- Don't copy or rename database files while the API is running.

## Migrations

**Normal use:** `alembic upgrade head` targets the same resolved database.

**Drifted database:** an older database that was built with `create_all` and is stamped at the first revision (for example the repo `app.db`: revision `f6cccf8e6c68`, schema already at `d4424d4d608c`):
1. Back it up.
2. Run `alembic stamp d4424d4d608c`.
3. Run `alembic upgrade head`.

**Schema warning:** the API logs a warning at startup if the database is not at the code head.

## Tests

**Isolation:** `tests/api/conftest.py` sets `DATABASE_URL=sqlite:///./test_app.db` (that is, `<repo>/test_app.db`) before importing the app. It refuses to run if the engine is bound to anything else, and deletes `test_app.db` afterwards. The real database is never opened by the test suite.

**Where to run them:** from the repo root.

## Backups

**Current backups:** verified SQLite online backups (integrity-checked, content compared table by table) are in `/Users/anika/Desktop/LiveProject/back2u_db_backups/<timestamp>/`, with `SHA256SUMS.txt`.

**Taking a new one while the API runs:**
```
python -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d)" <db> <backup>
```

**After restoring a backup:** run `python scripts/reindex_reports.py --check`, then a sync if needed, so the ML gallery matches the database again.

## History (2026-11-27)

**What happened:**
1. Pulling the custody feature needed new tables.
2. To avoid altering the repo's git-tracked `app.db`, a byte-level SQLite backup of it was migrated (`stamp d4424d4d608c`, then `upgrade head`, additive only) to `back2u_rundb/app_custody.db`.
3. The API was started with `DATABASE_URL` pointing at that copy.
4. All writes since then went there: 3 reports created through the frontend, 1 report deleted by its owner, and 1 custody record.

**Comparison, read-only:**
- Every shared row is identical.
- The only differences are those writes; there are no conflicts.
- So the copy is authoritative, and `app.db` is a stale snapshot taken before those writes. Both are preserved; nothing was merged.
- The ML gallery was found in sync with the copy (7 open reports, 7 gallery items).

**Note:** `app.db` is tracked by git, so a `git pull` or checkout can change it (`stash@{0}` holds a local `app.db` saved before a pull). Keeping the live database outside the tracked file avoids that.
