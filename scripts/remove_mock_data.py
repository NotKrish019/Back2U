"""Remove seeded mock accounts and their reports, and purge rows left behind by deletions.

    python scripts/remove_mock_data.py            # dry run: show what would be removed
    python scripts/remove_mock_data.py --apply    # back up app.db, then remove

Mock accounts are identified by an explicit list of the fake Firebase UIDs used by the seed
scripts (real Firebase UIDs are random 28-character strings). Their reports are removed with
the same purge used by the delete endpoint, so matches, claims, embeddings and item instances
go too. Afterwards run ``python scripts/reindex_reports.py`` to drop them from the ML gallery.
"""
import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.api import models  # noqa: E402
from src.api.database import SessionLocal  # noqa: E402
from src.api.services.report_cleanup import purge_orphans, purge_report  # noqa: E402

MOCK_FIREBASE_UIDS = {
    "DUMMY_UID_12345",  # student@university.edu   (scripts/seed_mock_data.py)
    "ADMIN_UID_999",    # admin@university.edu     (scripts/seed_mock_data.py)
    "UID_ALICE_101",    # alice@university.edu     (demo seed)
    "UID_BOB_102",      # bob@university.edu       (demo seed)
    "UID_ADMIN_999",    # campus_security@university.edu (demo seed)
}


def backup_db(db_path: Path) -> Path:
    dst = db_path.with_name(f"{db_path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
    with sqlite3.connect(db_path) as src, sqlite3.connect(dst) as out:
        src.backup(out)  # consistent copy even while the backend is running
    return dst


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="actually delete (default is a dry run)")
    args = ap.parse_args()

    db = SessionLocal()
    try:
        users = db.query(models.User).filter(models.User.firebase_uid.in_(MOCK_FIREBASE_UIDS)).all()
        user_ids = [u.id for u in users]
        reports = db.query(models.Report).filter(models.Report.user_id.in_(user_ids)).all() if user_ids else []
        # the seed script stored the claimer's firebase uid rather than the user id; cover both
        mock_claims = db.query(models.Claim).filter(
            models.Claim.claimer_user_id.in_(list(MOCK_FIREBASE_UIDS) + user_ids)
        ).all()

        print(f"mock users ({len(users)}):")
        for u in users:
            print(f"  {u.id}  {u.firebase_uid:<18} {u.email}")
        print(f"their reports ({len(reports)}):")
        for r in reports:
            print(f"  {r.report_id:<14} {r.report_type:<5} {r.status:<8} {(r.description or '')[:50]}")
        print(f"claims made by mock users: {len(mock_claims)}")

        if not args.apply:
            print("\nDry run only. Re-run with --apply to delete (app.db is backed up first).")
            return 0

        db_path = Path(db.get_bind().url.database)
        print(f"\nbacked up database to {backup_db(db_path)}")

        for r in reports:
            purge_report(db, r)
        for c in mock_claims:
            db.delete(c)
        db.flush()
        orphans = purge_orphans(db)
        for u in users:
            db.delete(u)
        db.commit()
        print(f"removed {len(reports)} reports, {len(mock_claims)} claims, {len(users)} users")
        print(f"removed leftovers from earlier deletions: {orphans}")
        print("next: python scripts/reindex_reports.py   # drop removed reports from the ML gallery")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
