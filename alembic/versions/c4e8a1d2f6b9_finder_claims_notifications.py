"""Finder-first claim review, shared contact details, notifications, email outbox, reminders.

Additive only:
- claims: three nullable columns (finder_user_id, lost_report_id, updated_at) and a partial unique
  index allowing at most one finder-accepted claim per found report. Existing claims keep their
  status ("pending" = staff review, "approved", "denied") and are not reinterpreted.
- new tables: claim_events, claim_contacts, notifications, email_outbox, report_reminders.
No existing row is changed. Found reports filed before this revision get no reminder.

Revision ID: c4e8a1d2f6b9
Revises: b7c1a2e9f0d3
Create Date: 2026-11-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4e8a1d2f6b9"
down_revision: Union[str, Sequence[str], None] = "b7c1a2e9f0d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ACCEPTED = "status IN ('finder_accepted', 'contact_shared')"


def upgrade() -> None:
    op.add_column("claims", sa.Column("finder_user_id", sa.String(), nullable=True))
    op.add_column("claims", sa.Column("lost_report_id", sa.String(), nullable=True))
    op.add_column("claims", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_claims_finder_user_id", "claims", ["finder_user_id"])
    op.create_index("uq_claims_one_finder_accepted", "claims", ["report_id"], unique=True,
                    sqlite_where=sa.text(ACCEPTED), postgresql_where=sa.text(ACCEPTED))

    op.create_table(
        "claim_events",
        sa.Column("event_id", sa.String(), primary_key=True),
        sa.Column("claim_id", sa.String(), sa.ForeignKey("claims.claim_id"), nullable=False),
        sa.Column("from_status", sa.String(), nullable=True),
        sa.Column("to_status", sa.String(), nullable=False),
        sa.Column("actor_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_role", sa.String(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_claim_events_claim_id", "claim_events", ["claim_id"])
    op.create_index("ix_claim_events_created_at", "claim_events", ["created_at"])

    op.create_table(
        "claim_contacts",
        sa.Column("claim_id", sa.String(), sa.ForeignKey("claims.claim_id"), primary_key=True),
        sa.Column("finder_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("contact_name", sa.String(), nullable=False),
        sa.Column("contact_email", sa.String(), nullable=True),
        sa.Column("contact_phone", sa.String(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("consent_text", sa.Text(), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "notifications",
        sa.Column("notification_id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("link", sa.String(), nullable=True),
        sa.Column("claim_id", sa.String(), nullable=True),
        sa.Column("report_id", sa.String(), nullable=True),
        sa.Column("dedupe_key", sa.String(), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index("ix_notifications_claim_id", "notifications", ["claim_id"])
    op.create_index("ix_notifications_report_id", "notifications", ["report_id"])
    op.create_index("ix_notifications_created_at", "notifications", ["created_at"])

    op.create_table(
        "email_outbox",
        sa.Column("email_id", sa.String(), primary_key=True),
        sa.Column("to_user_id", sa.String(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("to_address", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("report_id", sa.String(), nullable=True),
        sa.Column("claim_id", sa.String(), nullable=True),
        sa.Column("dedupe_key", sa.String(), nullable=False, unique=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_by", sa.String(), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_email_outbox_status", "email_outbox", ["status"])
    op.create_index("ix_email_outbox_next_attempt_at", "email_outbox", ["next_attempt_at"])
    op.create_index("ix_email_outbox_report_id", "email_outbox", ["report_id"])

    op.create_table(
        "report_reminders",
        sa.Column("reminder_id", sa.String(), primary_key=True),
        sa.Column("report_id", sa.String(), sa.ForeignKey("reports.report_id"), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("checks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_by", sa.String(), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("email_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_report_reminders_report_id", "report_reminders", ["report_id"])
    op.create_index("ix_report_reminders_due_at", "report_reminders", ["due_at"])
    op.create_index("ix_report_reminders_status", "report_reminders", ["status"])
    op.create_index("uq_report_reminders_report_kind", "report_reminders", ["report_id", "kind"], unique=True)


def downgrade() -> None:
    op.drop_table("report_reminders")
    op.drop_table("email_outbox")
    op.drop_table("notifications")
    op.drop_table("claim_contacts")
    op.drop_table("claim_events")
    op.drop_index("uq_claims_one_finder_accepted", table_name="claims")
    op.drop_index("ix_claims_finder_user_id", table_name="claims")
    with op.batch_alter_table("claims") as batch:
        batch.drop_column("updated_at")
        batch.drop_column("lost_report_id")
        batch.drop_column("finder_user_id")
