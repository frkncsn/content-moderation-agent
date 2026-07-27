"""
SQLAlchemy models for the Content Moderation Agent.

Per the build spec (`db/models.py: ContentItem, ModerationDecision, AuditLog`)
plus a few tables required to back endpoints the spec describes but doesn't
schema-define: ReviewQueueItem (GET /review-queue), Feedback (human-decision
feedback loop, IT-002), and Appeal (SEC-003 transparency/appeal mechanism).
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ContentItem(Base):
    """Standard normalized content object produced by the Content Ingestion
    Agent (see agents/content_ingestion_agent.py::normalize_content)."""

    __tablename__ = "content_items"

    content_id = Column(String, primary_key=True)
    platform = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    text = Column(Text, default="")
    media_urls = Column(JSON, default=list)
    author_id = Column(String, nullable=False, index=True)
    report_count = Column(Integer, default=0)
    priority = Column(Integer, default=0)
    created_at = Column(DateTime, nullable=True)
    ingested_at = Column(DateTime, default=_now)


class ModerationDecision(Base):
    """Output of Classification Agent + Policy & Escalation Agent for one
    content item."""

    __tablename__ = "moderation_decisions"

    id = Column(String, primary_key=True, default=_uuid)
    content_id = Column(String, index=True, nullable=False)
    scores = Column(JSON, default=dict)
    context_flags = Column(JSON, default=list)
    overall_risk = Column(String, default="low")
    category = Column(String, nullable=True)
    confidence = Column(Float, default=0.0)
    escalate = Column(Boolean, default=False)
    action = Column(String, nullable=True)
    reason = Column(String, nullable=True)
    decided_at = Column(DateTime, default=_now)


class AuditLog(Base):
    """Append-only denetim izi (audit trail). See SEC-004: audit log records
    must never be mutated after creation. Enforcement of that rule lives in
    db/connection.py::update_audit_log, which always raises PermissionError —
    there is intentionally no application code path that updates a row here."""

    __tablename__ = "audit_logs"

    audit_id = Column(String, primary_key=True, default=_uuid)
    content_id = Column(String, index=True, nullable=False)
    author_id = Column(String, index=True, nullable=False)
    action = Column(String, nullable=False)
    category = Column(String, nullable=True)
    confidence = Column(Float, default=0.0)
    decided_at = Column(DateTime, default=_now)
    decided_by = Column(String, default="classification_agent_v1")
    reversible = Column(Boolean, default=True)
    created_at = Column(DateTime, default=_now)


class ReviewQueueItem(Base):
    """Content routed to a human moderator because its confidence fell in the
    policy engine's gray zone."""

    __tablename__ = "review_queue"

    id = Column(String, primary_key=True, default=_uuid)
    content_id = Column(String, index=True, nullable=False)
    author_id = Column(String, nullable=True)
    category = Column(String, nullable=True)
    confidence = Column(Float, default=0.0)
    reason = Column(String, nullable=True)
    status = Column(String, default="pending")  # pending | resolved
    source = Column(String, default="policy_engine")  # policy_engine | user_appeal
    created_at = Column(DateTime, default=_now)
    resolved_at = Column(DateTime, nullable=True)
    resolver_decision = Column(String, nullable=True)
    resolver_notes = Column(String, nullable=True)


class Feedback(Base):
    """Human moderator's final decision, recorded against the original AI
    classification for future model calibration (IT-002)."""

    __tablename__ = "feedback"

    id = Column(String, primary_key=True, default=_uuid)
    content_id = Column(String, index=True, nullable=False)
    review_queue_id = Column(String, index=True, nullable=True)
    ai_scores = Column(JSON, default=dict)
    ai_category = Column(String, nullable=True)
    ai_confidence = Column(Float, default=0.0)
    human_decision = Column(String, nullable=False)
    human_notes = Column(String, nullable=True)
    created_at = Column(DateTime, default=_now)


class Appeal(Base):
    """User-initiated appeal against a moderation decision (SEC-003:
    transparency + right to appeal)."""

    __tablename__ = "appeals"

    id = Column(String, primary_key=True, default=_uuid)
    content_id = Column(String, index=True, nullable=False)
    author_id = Column(String, nullable=True)
    message = Column(String, nullable=True)
    status = Column(String, default="pending")  # pending | resolved
    created_at = Column(DateTime, default=_now)
