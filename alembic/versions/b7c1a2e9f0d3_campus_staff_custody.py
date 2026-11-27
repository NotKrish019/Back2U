"""Milestone 2: campus staff reporter role + found-item custody tracking.

Additive only: three new tables. No existing table, column, index or row is changed, so
users, reports, claims, matches and image references are untouched. Downgrade drops only the
three new tables (and the custody/role data recorded in them).

NOTE for the existing app.db: it was built with ``create_all`` and is stamped at the first
revision even though it already contains the tables of d4424d4d608c. Before upgrading it,
verify that and stamp it (see docs/CUSTODY.md, "Migrating app.db"):

    alembic stamp d4424d4d608c
    alembic upgrade b7c1a2e9f0d3

Revision ID: b7c1a2e9f0d3
Revises: d4424d4d608c
Create Date: 2026-11-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7c1a2e9f0d3"
down_revision: Union[str, Sequence[str], None] = "d4424d4d608c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_roles",
        sa.Column("role_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("granted_by_user_id", sa.String(), nullable=True),
        sa.Column("verification_note", sa.Text(), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
        sa.Column("revoked_by_user_id", sa.String(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["granted_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("role_id"),
    )
    op.create_index(op.f("ix_user_roles_role_id"), "user_roles", ["role_id"], unique=False)
    op.create_index(op.f("ix_user_roles_user_id"), "user_roles", ["user_id"], unique=False)

    op.create_table(
        "custody_records",
        sa.Column("report_id", sa.String(), nullable=False),
        sa.Column("reporter_user_id", sa.String(), nullable=True),
        sa.Column("reporter_role", sa.String(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("office", sa.String(), nullable=True),
        sa.Column("received_by_user_id", sa.String(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("returned_by_user_id", sa.String(), nullable=True),
        sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
        sa.ForeignKeyConstraint(["report_id"], ["reports.report_id"]),
        sa.ForeignKeyConstraint(["reporter_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["received_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["returned_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("report_id"),
    )
    op.create_index(op.f("ix_custody_records_reporter_user_id"), "custody_records", ["reporter_user_id"], unique=False)
    op.create_index(op.f("ix_custody_records_state"), "custody_records", ["state"], unique=False)

    op.create_table(
        "custody_events",
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("report_id", sa.String(), nullable=False),
        sa.Column("from_state", sa.String(), nullable=True),
        sa.Column("to_state", sa.String(), nullable=False),
        sa.Column("actor_user_id", sa.String(), nullable=False),
        sa.Column("actor_role", sa.String(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("office", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=True),
        sa.ForeignKeyConstraint(["report_id"], ["reports.report_id"]),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(op.f("ix_custody_events_event_id"), "custody_events", ["event_id"], unique=False)
    op.create_index(op.f("ix_custody_events_report_id"), "custody_events", ["report_id"], unique=False)
    op.create_index(op.f("ix_custody_events_created_at"), "custody_events", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_custody_events_created_at"), table_name="custody_events")
    op.drop_index(op.f("ix_custody_events_report_id"), table_name="custody_events")
    op.drop_index(op.f("ix_custody_events_event_id"), table_name="custody_events")
    op.drop_table("custody_events")
    op.drop_index(op.f("ix_custody_records_state"), table_name="custody_records")
    op.drop_index(op.f("ix_custody_records_reporter_user_id"), table_name="custody_records")
    op.drop_table("custody_records")
    op.drop_index(op.f("ix_user_roles_user_id"), table_name="user_roles")
    op.drop_index(op.f("ix_user_roles_role_id"), table_name="user_roles")
    op.drop_table("user_roles")
