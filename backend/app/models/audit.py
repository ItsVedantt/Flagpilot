from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from app.database import Base


class ApprovalRequest(Base):
    """
    Controlled Release Safety Gate:
    Tracks change requests, human approvals, Flagsmith execution verification,
    previous/new states, and rollback metadata.
    """

    __tablename__ = "approval_requests"

    id = Column(Integer, primary_key=True, index=True)
    flag_name = Column(String(128), nullable=False, index=True)
    source_env = Column(String(32), nullable=False)
    target_env = Column(String(32), nullable=False)
    proposed_enabled = Column(Boolean, nullable=False)
    proposed_value = Column(Text, nullable=True)
    requester = Column(String(64), nullable=False, default="Developer")
    status = Column(
        String(32), nullable=False, default="PENDING"
    )  # PENDING, APPROVED, REJECTED, APPLIED, FAILED, ROLLED_BACK
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    # Deterministic risk & pre-change snapshot
    previous_present = Column(Boolean, nullable=True)
    previous_enabled = Column(Boolean, nullable=True)
    previous_value = Column(Text, nullable=True)
    risk_level = Column(String(16), nullable=True)
    risk_summary = Column(Text, nullable=True)

    # Human approval metadata
    reviewed_by = Column(String(64), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)

    # Verified Flagsmith execution metadata
    verified_enabled = Column(Boolean, nullable=True)
    verified_value = Column(Text, nullable=True)
    executed_at = Column(DateTime, nullable=True)
    execution_error = Column(Text, nullable=True)

    # Rollback metadata
    rolled_back_by = Column(String(64), nullable=True)
    rolled_back_at = Column(DateTime, nullable=True)
    rollback_notes = Column(Text, nullable=True)


class AuditLog(Base):
    """
    Immutable Audit Trail:
    Records actor, timestamp, environment, action, approval result,
    previous state, and new state for every operation.
    """

    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    action = Column(String(64), nullable=False)
    details = Column(Text, nullable=False)
    user = Column(String(64), nullable=False, default="System")
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    environment = Column(String(32), nullable=True)
    flag_name = Column(String(128), nullable=True)
    approval_result = Column(String(32), nullable=True)
    previous_state = Column(Text, nullable=True)
    new_state = Column(Text, nullable=True)
