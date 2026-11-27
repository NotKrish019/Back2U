"""Authorise (or revoke) a campus staff reporter from the command line.

    python scripts/grant_campus_staff.py --list
    python scripts/grant_campus_staff.py <email> --note "Staff ID 1234 checked at the L&F desk" [--by <moderator email>]
    python scripts/grant_campus_staff.py <email> --revoke [--by <moderator email>]

Same rules as POST/DELETE /api/v1/admin/campus-staff (normally used from the Custody desk):
- the employee must already have signed in to Back2U once (so their account exists);
- a verification note is required (how you checked they are a university employee);
- only the campus_staff role is granted; moderator rights (is_admin) are never changed here.
Needs the Milestone 2 migration (alembic b7c1a2e9f0d3). Uses DATABASE_URL like the backend.
"""
import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.api import models  # noqa: E402
from src.api.database import SessionLocal  # noqa: E402
from src.api.services import custody  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("email", nargs="?")
    ap.add_argument("--note", help="how the employee was verified (required to grant)")
    ap.add_argument("--by", help="email of the moderator doing this (recorded as granted/revoked by)")
    ap.add_argument("--revoke", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    db = SessionLocal()
    try:
        if not custody.schema_ready(db):
            print("The Milestone 2 tables are missing. Apply the migration first (docs/CUSTODY.md).")
            return 2
        if args.list:
            rows = db.query(models.UserRole, models.User).join(models.User, models.User.id == models.UserRole.user_id) \
                .filter(models.UserRole.role == custody.CAMPUS_STAFF, models.UserRole.revoked_at.is_(None)).all()
            for role, user in rows:
                print(f"{user.id}  {user.email or '-':<32} since {role.granted_at}  {role.verification_note or ''}")
            print(f"{len(rows)} campus staff reporter(s)")
            return 0
        if not args.email:
            ap.error("email is required unless --list")
        user = db.query(models.User).filter(models.User.email == args.email.strip()).first()
        if user is None:
            print("No account with that email. Ask the employee to sign in to Back2U once, then retry.")
            return 1
        by = None
        if args.by:
            by = db.query(models.User).filter(models.User.email == args.by.strip()).first()
            if by is None or not custody.is_moderator(by):
                print("--by must be the email of an existing moderator account.")
                return 1
        if args.revoke:
            roles = db.query(models.UserRole).filter(models.UserRole.user_id == user.id,
                                                     models.UserRole.role == custody.CAMPUS_STAFF,
                                                     models.UserRole.revoked_at.is_(None)).all()
            for r in roles:
                r.revoked_at, r.revoked_by_user_id = datetime.now(timezone.utc), by.id if by else None
            db.commit()
            print(f"Revoked {len(roles)} active campus staff role(s) for {args.email}.")
            return 0
        if not (args.note or "").strip():
            ap.error("--note is required: record how you verified the employee")
        if custody.is_campus_staff(db, user):
            print(f"{args.email} is already a campus staff reporter.")
            return 0
        db.add(models.UserRole(user_id=user.id, role=custody.CAMPUS_STAFF, granted_by_user_id=by.id if by else None,
                               verification_note=args.note.strip()))
        db.commit()
        print(f"{args.email} can now use the campus found-item form. Moderator rights unchanged (is_admin={user.is_admin}).")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
