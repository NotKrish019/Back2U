from sqlalchemy import Column, String, Float, DateTime, Text, ForeignKey, Integer, Index, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from src.api.database import Base

class User(Base):
    __tablename__ = "users"
    
    id = Column(String, primary_key=True, index=True, default=lambda: f"usr_{uuid.uuid4().hex[:8]}")
    firebase_uid = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, nullable=True)
    display_name = Column(String, nullable=True)
    is_admin = Column(String, default="false") # "true" or "false" to avoid boolean dialect issues with sqlite/postgres if we don't have migrations ready
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    reports = relationship("Report", back_populates="owner")
    claims = relationship("Claim", back_populates="claimer", foreign_keys="Claim.claimer_user_id")

class ItemInstance(Base):
    __tablename__ = "item_instances"
    
    item_instance_id = Column(String, primary_key=True, index=True, default=lambda: f"item_{uuid.uuid4().hex[:8]}")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    reports = relationship("Report", back_populates="item_instance")

class Report(Base):
    __tablename__ = "reports"

    report_id = Column(String, primary_key=True, index=True, default=lambda: f"rep_{uuid.uuid4().hex[:8]}")
    report_type = Column(String, index=True) # 'lost' or 'found'
    item_instance_id = Column(String, ForeignKey("item_instances.item_instance_id"), index=True, nullable=True)
    item_category = Column(String, index=True, nullable=True)
    description = Column(Text, nullable=True)
    image_reference = Column(String, nullable=True)
    attributes = Column(Text, nullable=True) # JSON string
    location = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=True)
    status = Column(String, default="open") # open, resolved, closed

    owner = relationship("User", back_populates="reports")
    item_instance = relationship("ItemInstance", back_populates="reports")
    claims = relationship("Claim", back_populates="report", cascade="all, delete-orphan",
                          foreign_keys="Claim.report_id")
    
    lost_matches = relationship("CandidateMatch", foreign_keys="CandidateMatch.lost_report_id", back_populates="lost_report")
    found_matches = relationship("CandidateMatch", foreign_keys="CandidateMatch.found_report_id", back_populates="found_report")

class CandidateMatch(Base):
    __tablename__ = "candidate_matches"

    match_id = Column(String, primary_key=True, index=True, default=lambda: f"match_{uuid.uuid4().hex[:8]}")
    lost_report_id = Column(String, ForeignKey("reports.report_id", ondelete="SET NULL"), index=True, nullable=True)
    found_report_id = Column(String, ForeignKey("reports.report_id", ondelete="SET NULL"), index=True, nullable=True)
    similarity_score = Column(Float, nullable=False)
    status = Column(String, default="pending") # pending, accepted, rejected
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    lost_report = relationship("Report", foreign_keys=[lost_report_id], back_populates="lost_matches")
    found_report = relationship("Report", foreign_keys=[found_report_id], back_populates="found_matches")

class Claim(Base):
    __tablename__ = "claims"

    claim_id = Column(String, primary_key=True, index=True, default=lambda: f"claim_{uuid.uuid4().hex[:8]}")
    report_id = Column(String, ForeignKey("reports.report_id"), index=True, nullable=False)
    claimer_user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    # Finder-first workflow (src/api/services/claim_flow.py):
    #   pending_finder -> finder_accepted -> contact_shared ; pending_finder -> finder_rejected -> staff_review
    #   staff: any active state -> approved | denied. "pending" = staff-first (claims made before
    #   finder review existed, or on a report with no finder account).
    status = Column(String, default="pending")
    proof_text = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    finder_user_id = Column(String, ForeignKey("users.id"), index=True, nullable=True)  # reviewer at claim time
    lost_report_id = Column(String, ForeignKey("reports.report_id"), nullable=True)      # claimant's own lost report
    updated_at = Column(DateTime(timezone=True), nullable=True)

    report = relationship("Report", back_populates="claims", foreign_keys=[report_id])
    claimer = relationship("User", back_populates="claims", foreign_keys=[claimer_user_id])

    # At most one claim per found report may be accepted by the finder at a time (DB-enforced,
    # so two simultaneous "accept" requests cannot both succeed).
    __table_args__ = (
        Index("uq_claims_one_finder_accepted", "report_id", unique=True,
              sqlite_where=text("status IN ('finder_accepted', 'contact_shared')"),
              postgresql_where=text("status IN ('finder_accepted', 'contact_shared')")),
    )


class ClaimEvent(Base):
    """Append-only audit trail of claim status changes (who, when, from, to, optional note)."""
    __tablename__ = "claim_events"

    event_id = Column(String, primary_key=True, default=lambda: f"clev_{uuid.uuid4().hex[:10]}")
    claim_id = Column(String, ForeignKey("claims.claim_id"), index=True, nullable=False)
    from_status = Column(String, nullable=True)
    to_status = Column(String, nullable=False)
    actor_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    actor_role = Column(String, nullable=False)  # claimant | finder | staff | system
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)


class ClaimContact(Base):
    """Contact details a finder explicitly agreed to share with ONE claimant. Never copied from
    or written back to the finder's account profile."""
    __tablename__ = "claim_contacts"

    claim_id = Column(String, ForeignKey("claims.claim_id"), primary_key=True)
    finder_user_id = Column(String, ForeignKey("users.id"), nullable=False)
    contact_name = Column(String, nullable=False)
    contact_email = Column(String, nullable=True)
    contact_phone = Column(String, nullable=True)
    instructions = Column(Text, nullable=True)
    consent_text = Column(Text, nullable=False)       # the exact statement the finder agreed to
    consented_at = Column(DateTime(timezone=True), nullable=False)


class Notification(Base):
    """In-app notification for one user. ``dedupe_key`` makes creating the same notice twice a no-op."""
    __tablename__ = "notifications"

    notification_id = Column(String, primary_key=True, default=lambda: f"ntf_{uuid.uuid4().hex[:10]}")
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    kind = Column(String, nullable=False)
    title = Column(String, nullable=False)
    body = Column(Text, nullable=False)
    link = Column(String, nullable=True)
    claim_id = Column(String, nullable=True, index=True)
    report_id = Column(String, nullable=True, index=True)
    dedupe_key = Column(String, unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)
    read_at = Column(DateTime(timezone=True), nullable=True)


class EmailOutbox(Base):
    """Transactional outbox: an email is written in the same transaction as the change that causes
    it and delivered later by src/api/services/mailer.py. status: queued | sending | sent | failed |
    cancelled. ``sent`` is set only after the mail server accepted the message."""
    __tablename__ = "email_outbox"

    email_id = Column(String, primary_key=True, default=lambda: f"eml_{uuid.uuid4().hex[:10]}")
    to_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    to_address = Column(String, nullable=False)
    subject = Column(String, nullable=False)
    body_text = Column(Text, nullable=False)
    kind = Column(String, nullable=False)
    report_id = Column(String, nullable=True, index=True)
    claim_id = Column(String, nullable=True)
    dedupe_key = Column(String, unique=True, nullable=False)
    status = Column(String, nullable=False, index=True)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False, index=True)
    locked_by = Column(String, nullable=True)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(String, nullable=True)   # exception class only; never addresses or content
    created_at = Column(DateTime(timezone=True), nullable=False)
    sent_at = Column(DateTime(timezone=True), nullable=True)


class ReportReminder(Base):
    """A durable, scheduled check for one found report (kind ``return_to_staff_14d``).
    status: scheduled | deferred | processing | emailed | cancelled."""
    __tablename__ = "report_reminders"

    reminder_id = Column(String, primary_key=True, default=lambda: f"rem_{uuid.uuid4().hex[:10]}")
    report_id = Column(String, ForeignKey("reports.report_id"), nullable=False, index=True)
    kind = Column(String, nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    reason = Column(String, nullable=True)
    checks = Column(Integer, nullable=False, default=0)
    locked_by = Column(String, nullable=True)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    email_id = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("uq_report_reminders_report_kind", "report_id", "kind", unique=True),)

class ReportEmbedding(Base):
    __tablename__ = "report_embeddings"
    
    embedding_id = Column(String, primary_key=True, index=True, default=lambda: f"emb_{uuid.uuid4().hex[:8]}")
    report_id = Column(String, ForeignKey("reports.report_id"), index=True, nullable=False)
    model_version = Column(String, nullable=False)
    # vector_data will be added via pgvector once ML dimension is finalized
    created_at = Column(DateTime(timezone=True), server_default=func.now())


# --------------------------------------------------------------------------- Milestone 2
# Campus Staff Reporter role and physical custody tracking. New tables only (alembic revision
# b7c1a2e9f0d3): existing tables are untouched, so nothing here changes how users, reports or
# claims are stored. See src/api/services/custody.py and docs/CUSTODY.md.

class UserRole(Base):
    """A role granted to a user by a moderator. Active while ``revoked_at`` is NULL.

    Moderator authority stays on ``User.is_admin`` and is never granted through this table.
    """
    __tablename__ = "user_roles"

    role_id = Column(String, primary_key=True, index=True, default=lambda: f"role_{uuid.uuid4().hex[:8]}")
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    role = Column(String, nullable=False)  # "campus_staff"
    granted_by_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    verification_note = Column(Text, nullable=True)  # how the moderator verified the employee
    granted_at = Column(DateTime(timezone=True), server_default=func.now())
    revoked_by_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)


class CustodyRecord(Base):
    """Current physical custody of a found item (one row per found report).

    Separate from ``Report.status`` (open / resolved / closed), which is about the report and the
    ownership decision, not about who is physically holding the item.
    """
    __tablename__ = "custody_records"

    report_id = Column(String, ForeignKey("reports.report_id"), primary_key=True)
    reporter_user_id = Column(String, ForeignKey("users.id"), index=True, nullable=True)
    reporter_role = Column(String, nullable=False)  # student | campus_staff | moderator (at filing time)
    discovered_at = Column(DateTime(timezone=True), nullable=True)
    state = Column(String, nullable=False, index=True)  # WITH_FINDER | HANDED_OVER | RECEIVED_BY_OFFICE | RETURNED_TO_OWNER
    office = Column(String, nullable=True)  # Lost & Found office named at handover / receipt
    received_by_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=True)
    returned_by_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    returned_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CustodyEvent(Base):
    """Append-only audit trail of custody transitions. Rows are never updated or deleted
    except when the report itself is purged."""
    __tablename__ = "custody_events"

    event_id = Column(String, primary_key=True, index=True, default=lambda: f"cev_{uuid.uuid4().hex[:10]}")
    report_id = Column(String, ForeignKey("reports.report_id"), index=True, nullable=False)
    from_state = Column(String, nullable=True)  # NULL for the first event
    to_state = Column(String, nullable=False)
    actor_user_id = Column(String, ForeignKey("users.id"), nullable=False)
    actor_role = Column(String, nullable=False)  # role the actor acted in: finder | moderator
    note = Column(Text, nullable=True)
    office = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
