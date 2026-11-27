# Campus Staff Reporter and item custody (Milestone 2)

University employees (cleaners, janitors, security, maintenance, faculty) report found belongings
through Back2U, and the Lost & Found office tracks and confirms who physically holds each item.
This extends the existing app: the same report creation, photo indexing, open-set gate, matching,
claim workflow and photo-privacy rules apply to every found report.

## Roles

| Capability | Student | Campus staff reporter | Moderator (L&F office) |
|---|:-:|:-:|:-:|
| File lost / found reports, search, claim others' found items | ✓ | ✓ | ✓ |
| Campus form (discovery time, custody at filing, handover notes) | – | ✓ | ✓ |
| See own found items' custody and history; record / undo own handover | ✓ | ✓ | ✓ |
| See the original photo of their **own** found reports | ✓ | ✓ | ✓ (all) |
| See other people's original found photos or contact details | – | – | ✓ |
| Confirm receipt at the office; reject a handover; record return | – | – | ✓ |
| Review matches; approve / deny claims | – | – | ✓ |
| Grant / revoke the campus staff role | – | – | ✓ |
| Become moderator | never via the app (`scripts/create_admin.py` only) | | |

- **Student:** any signed-in account.
- **Campus staff reporter:** an active `user_roles` row with `role = 'campus_staff'`. Only a moderator can create it, through `POST /api/v1/admin/campus-staff` or `scripts/grant_campus_staff.py`. There is no self-service path.
- **Moderator:** unchanged, `users.is_admin = 'true'`. Granting the campus role never touches `is_admin`.
- **Where roles are checked:** in backend dependencies (`custody.get_campus_reporter`, `auth.get_admin_user`) and in `custody.transition`. `GET /users/me` returns `roles` only so the UI knows what to show.

### Verifying employees (security requirements)
Initial support is **administrator-provisioned accounts**:
1. The employee signs in to Back2U once with Firebase (email or phone), which creates their account.
2. At the Lost & Found desk, a moderator checks their university staff ID **in person**.
3. The moderator grants the role and records how they checked, in the required verification note. Don't record ID numbers or other personal data beyond what is needed.
4. When employment ends, the moderator revokes the role. The grant and the revocation are both kept, with who did them and when.

**Employees without a university email** (common for contract cleaning or security staff) can use a personal email or phone sign-in. The in-person staff-ID check is what authorises them, not the email domain.

**Not implemented:** automatic verification through an HR or staff directory, email-domain rules, or expiry dates for contractors. These need a decision from the university before they're built.

## Custody states

Custody is tracked separately from the report's `status` (`open`, `resolved` or `closed`).

```
                 finder: "I handed it over"            moderator: confirm receipt
  WITH_FINDER  ───────────────────────────▶  HANDED_OVER  ─────────────────────────▶  RECEIVED_BY_OFFICE
      ▲   │   ◀──── finder: undo ─────────────    │                                          │
      │   │   ◀──── moderator: not received ──────┘ (note required)                          │ moderator,
      │   └──────────── moderator: received directly at the desk ──────────────────────────▶│ approved claim only
      │                                                                                       ▼
      └─ new found report (any role); the campus form may file straight as HANDED_OVER   RETURNED_TO_OWNER (final)
```

| From → To | Who | Conditions |
|---|---|---|
| (filing) → `WITH_FINDER` | the reporter | every new found report |
| `WITH_FINDER` → `HANDED_OVER` | the finder | optional office and note; also allowed at filing on the campus form |
| `HANDED_OVER` → `WITH_FINDER` | the finder (undo) or a moderator (not received) | the moderator must add a note |
| `HANDED_OVER` → `RECEIVED_BY_OFFICE` | moderator | records who received it, when, and at which office |
| `WITH_FINDER` → `RECEIVED_BY_OFFICE` | moderator | the finder brought it straight to the desk |
| `RECEIVED_BY_OFFICE` → `RETURNED_TO_OWNER` | moderator | the report must have an **approved** claim |
| anything else | — | `409 INVALID_CUSTODY_TRANSITION` |

- **Handover is not receipt.** A finder can only declare a handover. Only a moderator records receipt.
- **Ownership stays separate.** Approving a claim works exactly as before: it resolves the report, denies competing claims and removes the item from the index. Recording the physical return is a separate step that needs an approved claim.

## Audit trail
Every move appends a row to `custody_events`. Rows are never edited; they're deleted only when the report itself is deleted. Each row records:
- the report ID;
- the previous state and the new state;
- the acting user's ID and the role they acted in (`finder` or `moderator`);
- the timestamp;
- an optional note and the office.

**Who sees the history:** the finder sees their own item's history without actor IDs. Moderators see everything. Public report listings (`GET /reports`, `GET /reports/{id}`) contain no custody fields, notes or contact details.

## API (all under `/api/v1`)

| Method & path | Who |
|---|---|
| `POST /campus/found-reports` | campus staff reporter or moderator |
| `GET /campus/categories` | public |
| `GET /custody/mine` | any signed-in user (their own found items) |
| `GET /custody/{report_id}` | the finder or a moderator |
| `POST /custody/{report_id}/transitions` `{to_state, note?, office?}` | see the transition table |
| `GET /admin/custody?state=` | moderator |
| `GET /admin/campus-staff`, `POST /admin/campus-staff` `{email or user_id, verification_note}`, `DELETE /admin/campus-staff/{user_id}` | moderator |

**Item types on the campus form:** the 7 ML-supported categories plus `other`, which requires an item name and is stored without a category, like a free-text item on the student form. No model classes were added. Unsupported photos are still rejected by the open-set gate and get no matches.

**Frontend pages:**
- `/campus/report`: the campus form.
- `/custody`: "Hand-overs", the finder's items with status and actions.
- `/staff/custody`: the office desk and campus-staff account management. It's protected by the existing staff gate.
- Navigation adds role links taken from `/users/me`.

## Database migration

Revision `b7c1a2e9f0d3` (`alembic/versions/b7c1a2e9f0d3_campus_staff_custody.py`) **only adds tables:** `user_roles`, `custody_records` and `custody_events`.
- No existing table, column, index or row changes.
- Nothing is backfilled. Found reports filed before the migration have no custody record, and the UI shows "Hand-over tracking started after this report was filed".

**Before the migration,** the backend runs normally against an unmigrated database:
- report filing, search, claims and staff review are unchanged;
- the new endpoints answer `503 MIGRATION_REQUIRED`;
- `/users/me` reports `campus_staff: false`.

### Migrating `app.db` (needs review; not run automatically)
`app.db` was built with `create_all` and is stamped at `f6cccf8e6c68`, although it already contains everything from `d4424d4d608c`: the `claims`, `candidate_matches` and `report_embeddings` tables, `item_instances.resolved_at`, the foreign keys on `reports`, and the indexes. That was verified on 2026-11-27. `d4424d4d608c` itself can't run on SQLite (`create_foreign_key`), so the database must be stamped rather than upgraded through it.

```powershell
# 0. stop the backend (port 8000)
# 1. back up with SQLite's backup API (unique name; never overwrite a backup)
$ts = Get-Date -Format "yyyyMMdd-HHmmss"
.\.venv\Scripts\python.exe -c "import sqlite3,sys; s=sqlite3.connect('app.db'); d=sqlite3.connect(sys.argv[1]); s.backup(d); d.close()" "app.db.bak-$ts-pre-m2"
# 2. record the stamp that matches the real schema, then add the three tables
.\.venv\Scripts\python.exe -m alembic stamp d4424d4d608c
.\.venv\Scripts\python.exe -m alembic upgrade b7c1a2e9f0d3
# 3. start the backend; GET /users/me now includes roles.campus_staff
```

**Rollback:**
- `.\.venv\Scripts\python.exe -m alembic downgrade d4424d4d608c` drops only the 3 new tables, and with them all recorded roles and custody history.
- Everything else is untouched; the code falls back to the unmigrated behaviour.
- Restoring the step-1 backup is the alternative.

**Dry run done on 2026-11-27:**
- **Setup:** an isolated copy of `app.db`, stamped, then upgraded, downgraded and upgraded again.
- **Result:** all 7 existing tables kept identical row counts and content fingerprints throughout. `tests/api/test_custody.py::test_migration_is_additive_and_reversible` repeats this on every test run.

## Limitations (deliberately out of scope)
- **Existing found reports** have no custody record. A moderator can't yet start tracking one afterwards.
- **No notifications:** the finder sees "Received" on `/custody`; there's no email or push.
- **One office:** "office" is free text; there's no list of offices, shelves or storage locations.
- **Returns** are recorded only from `RECEIVED_BY_OFFICE`. Finder-to-owner handovers belong to Milestone 3 (contact coordination).
- **Staff verification** is manual (see above).
