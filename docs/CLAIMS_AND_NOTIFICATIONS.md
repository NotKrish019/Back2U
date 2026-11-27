# Claims, contact sharing, notifications and reminders

Code:
- `src/api/services/claim_flow.py`: claim states and transitions.
- `src/api/routers/claims.py`: the claims API.
- `src/api/services/notify.py`: in-app notifications and queued emails.
- `src/api/services/mailer.py`: delivering queued emails.
- `src/api/services/reminders.py`: the 14-day reminder.
- `src/api/services/worker.py`: the background loop.
- Migration `c4e8a1d2f6b9`.

## Claim states

```
claimant submits ──▶ pending_finder ──finder accepts──▶ finder_accepted ──finder shares details + consents──▶ contact_shared
                          └──finder rejects (confirmed)──▶ finder_rejected ──claimant asks staff──▶ staff_review
staff: pending | pending_finder | finder_accepted | contact_shared | finder_rejected | staff_review ──▶ approved | denied
```

**Staff-first claims:** `pending` is used for claims made before this feature existed, and for found reports that have no finder account. These claims are not reinterpreted.

**Who acts:**
- **Finder:** only the account that filed the found report (`claims.finder_user_id` = `reports.user_id`).
- **Claimant:** sees their own claims only.
- **Everyone else:** gets 404.
- **Staff:** see everything and give the final decision.

**What each step means:**
- **Accepting a claim** or **sharing contact details** never resolves a report and never removes the item from search.
- **Staff approval** is still the step that records the item as returned. It resolves the report, closes competing open claims and cancels the reminder.

**Integrity:**
- **One accepted claim per item:** a partial unique index allows at most one finder-accepted claim per found report.
- **Atomic moves:** every transition is a conditional `UPDATE`, so double clicks and simultaneous requests can't both succeed.
- **Audit trail:** every move writes a `claim_events` row (from, to, actor role, actor, time, note).

**Contact details:**
- Stored per claim in `claim_contacts`, with the exact consent sentence and the time of consent.
- Never copied from, or written back to, the finder's account.
- Readable only by the claimant (after sharing), the finder and staff.

## Notifications and email

**In-app:** `notifications`. Endpoints: `GET /api/v1/notifications`, `POST /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all`.

**Email:** written to `email_outbox` in the **same transaction** as the change that causes it.
- **Delivery:** the API's background worker, or `python scripts/process_notifications.py` (cron / Task Scheduler) delivers it.
- **Parallel runs:** rows are leased atomically, so several runners can't send the same row twice.
- **Retries:** failed sends are retried with backoff and marked `failed` after 8 attempts.
- **When `sent` is set:** only after the SMTP server accepted the message.
- **No transport configured:** emails stay `queued`.
- **Duplicates:** idempotency keys stop the same notification or email from being created twice.
- **Content:** emails and notifications never contain claim proof, the other person's identity or contact details.

**Configuration** (`.env`, never committed):

| Setting | Meaning |
|---|---|
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS` / `SMTP_SSL` | Outgoing mail |
| `PUBLIC_APP_URL` | Base of the links in emails (sign-in required; no tokens in links) |
| `LOST_FOUND_OFFICE_NAME`, `LOST_FOUND_EMAIL`, `LOST_FOUND_PHONE`, `LOST_FOUND_URL`, `LOST_FOUND_HANDOVER_INSTRUCTIONS` | The university office (shown only when set) |
| `NOTIFICATIONS_WORKER`, `OUTBOX_POLL_SECONDS`, `REMINDER_POLL_SECONDS`, `FOUND_REMINDER_DAYS` | Worker settings |

## 14-day reminder

**Scheduling:** creating a found report writes a `report_reminders` row in the same transaction: `due_at = created_at + 14 days`, UTC. Reports filed before the migration have none.

**At the deadline,** the worker re-checks the current state:

| Situation | Result |
|---|---|
| Report deleted, not open, or no longer `WITH_FINDER` (handed over / at the office) | Cancelled. A custody handover also cancels it immediately. |
| An undecided claim, a live staff suggestion, or a qualifying potential match (same matching code; staff-rejected pairs excluded) | Deferred, rechecked daily |
| Matching service unavailable | Deferred, rechecked hourly. Never read as "no match". |
| Otherwise | One reminder email to the finder (dedupe key `reminder:return_to_staff_14d:<report>`) |

**Restarts:** nothing is held in memory, so a restart before or after the deadline loses nothing.
