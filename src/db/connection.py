"""
SQLAlchemy engine/session management + data-access helpers used by the agents
and API routes.

Kept intentionally simple (no repository classes) since this is a single POC
service; each function opens and closes its own short-lived session.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from config import settings
from db.models import (
    Appeal,
    AuditLog,
    Base,
    ContentItem,
    Feedback,
    ModerationDecision,
    ReviewQueueItem,
)

_connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    _connect_args = {"check_same_thread": False}

engine = create_engine(settings.DATABASE_URL, connect_args=_connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


@contextmanager
def session_scope():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# --------------------------------------------------------------------------
# Content items
# --------------------------------------------------------------------------
def save_content_item(content: dict) -> None:
    with session_scope() as session:
        existing = session.get(ContentItem, content["content_id"])
        created_at = content.get("created_at")
        if isinstance(created_at, str):
            try:
                created_at = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            except ValueError:
                created_at = None
        row = existing or ContentItem(content_id=content["content_id"])
        row.platform = content.get("platform", "unknown")
        row.content_type = content.get("content_type", "text")
        row.text = content.get("text", "")
        row.media_urls = content.get("media_urls", [])
        row.author_id = content.get("author_id", "unknown")
        row.report_count = content.get("report_count", 0)
        row.priority = content.get("priority", 0)
        row.created_at = created_at
        if not existing:
            session.add(row)


def get_content_item(content_id: str) -> Optional[dict]:
    with session_scope() as session:
        row = session.get(ContentItem, content_id)
        if not row:
            return None
        return {
            "content_id": row.content_id,
            "platform": row.platform,
            "content_type": row.content_type,
            "text": row.text,
            "media_urls": row.media_urls,
            "author_id": row.author_id,
            "report_count": row.report_count,
            "priority": row.priority,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }


# --------------------------------------------------------------------------
# Author moderation history (used by content_ingestion_agent + policy engine)
# --------------------------------------------------------------------------
def get_author_moderation_history(author_id: str) -> dict:
    """Counts prior *enforced* actions (excludes no_action) taken against this
    author, used both to display history and to decide graduated escalation
    (SEC-002: no permanent_ban on a first offense)."""
    with session_scope() as session:
        prior_violations = (
            session.query(func.count(AuditLog.audit_id))
            .filter(AuditLog.author_id == author_id, AuditLog.action != "no_action")
            .scalar()
        ) or 0
        last_action = (
            session.query(AuditLog)
            .filter(AuditLog.author_id == author_id)
            .order_by(AuditLog.decided_at.desc())
            .first()
        )
        return {
            "prior_violations": int(prior_violations),
            "last_action": last_action.action if last_action else None,
        }


# --------------------------------------------------------------------------
# Moderation decisions
# --------------------------------------------------------------------------
def save_decision(content_id: str, classification: dict, decision: dict) -> str:
    with session_scope() as session:
        row = ModerationDecision(
            content_id=content_id,
            scores=classification.get("scores", {}),
            context_flags=classification.get("context_flags", []),
            overall_risk=classification.get("overall_risk", "low"),
            category=decision.get("category"),
            confidence=decision.get("confidence", 0.0),
            escalate=decision.get("escalate", False),
            action=decision.get("action"),
            reason=decision.get("reason"),
        )
        session.add(row)
        session.flush()
        return row.id


def get_latest_decision(content_id: str) -> Optional[dict]:
    with session_scope() as session:
        row = (
            session.query(ModerationDecision)
            .filter(ModerationDecision.content_id == content_id)
            .order_by(ModerationDecision.decided_at.desc())
            .first()
        )
        if not row:
            return None
        return {
            "id": row.id,
            "content_id": row.content_id,
            "scores": row.scores,
            "context_flags": row.context_flags,
            "overall_risk": row.overall_risk,
            "category": row.category,
            "confidence": row.confidence,
            "escalate": row.escalate,
            "action": row.action,
            "reason": row.reason,
            "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        }


# --------------------------------------------------------------------------
# Audit log (append-only — see SEC-004)
# --------------------------------------------------------------------------
def save_audit_log(record: dict) -> None:
    with session_scope() as session:
        row = AuditLog(
            audit_id=record["audit_id"],
            content_id=record["content_id"],
            author_id=record["author_id"],
            action=record["action"],
            category=record.get("category"),
            confidence=record.get("confidence", 0.0),
            decided_by=record.get("decided_by", "classification_agent_v1"),
            reversible=record.get("reversible", True),
        )
        if record.get("decided_at"):
            try:
                row.decided_at = datetime.fromisoformat(
                    str(record["decided_at"]).replace("Z", "+00:00")
                )
            except ValueError:
                pass
        session.add(row)


def update_audit_log(audit_id: str, changes: dict) -> None:
    """Audit records are append-only by design (SEC-004). This function
    exists only to make that guarantee explicit and testable — it always
    refuses, regardless of the audit_id or the requested changes."""
    raise PermissionError(
        "audit_logs is an append-only table; audit records cannot be modified "
        "after creation."
    )


def get_audit_log_for_content(content_id: str) -> list:
    with session_scope() as session:
        rows = (
            session.query(AuditLog)
            .filter(AuditLog.content_id == content_id)
            .order_by(AuditLog.decided_at.desc())
            .all()
        )
        return [
            {
                "audit_id": r.audit_id,
                "content_id": r.content_id,
                "author_id": r.author_id,
                "action": r.action,
                "category": r.category,
                "confidence": r.confidence,
                "decided_at": r.decided_at.isoformat() if r.decided_at else None,
                "decided_by": r.decided_by,
                "reversible": r.reversible,
            }
            for r in rows
        ]


# --------------------------------------------------------------------------
# Human review queue
# --------------------------------------------------------------------------
def add_to_review_queue(
    content_id: str,
    author_id: Optional[str],
    category: Optional[str],
    confidence: float,
    reason: str,
    source: str = "policy_engine",
) -> str:
    with session_scope() as session:
        row = ReviewQueueItem(
            content_id=content_id,
            author_id=author_id,
            category=category,
            confidence=confidence,
            reason=reason,
            source=source,
        )
        session.add(row)
        session.flush()
        return row.id


def list_review_queue(status: str = "pending") -> list:
    with session_scope() as session:
        query = session.query(ReviewQueueItem)
        if status:
            query = query.filter(ReviewQueueItem.status == status)
        rows = query.order_by(ReviewQueueItem.created_at.asc()).all()
        return [
            {
                "id": r.id,
                "content_id": r.content_id,
                "author_id": r.author_id,
                "category": r.category,
                "confidence": r.confidence,
                "reason": r.reason,
                "status": r.status,
                "source": r.source,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


def get_review_item(review_id: str) -> Optional[dict]:
    with session_scope() as session:
        row = session.get(ReviewQueueItem, review_id)
        if not row:
            return None
        return {
            "id": row.id,
            "content_id": row.content_id,
            "author_id": row.author_id,
            "category": row.category,
            "confidence": row.confidence,
            "reason": row.reason,
            "status": row.status,
            "source": row.source,
        }


def resolve_review_item(review_id: str, human_decision: str, notes: Optional[str] = None) -> bool:
    with session_scope() as session:
        row = session.get(ReviewQueueItem, review_id)
        if not row:
            return False
        row.status = "resolved"
        row.resolved_at = datetime.now(timezone.utc)
        row.resolver_decision = human_decision
        row.resolver_notes = notes
        return True


# --------------------------------------------------------------------------
# Feedback (model calibration loop — IT-002)
# --------------------------------------------------------------------------
def save_feedback(
    content_id: str,
    review_queue_id: Optional[str],
    ai_scores: dict,
    ai_category: Optional[str],
    ai_confidence: float,
    human_decision: str,
    human_notes: Optional[str] = None,
) -> str:
    with session_scope() as session:
        row = Feedback(
            content_id=content_id,
            review_queue_id=review_queue_id,
            ai_scores=ai_scores,
            ai_category=ai_category,
            ai_confidence=ai_confidence,
            human_decision=human_decision,
            human_notes=human_notes,
        )
        session.add(row)
        session.flush()
        return row.id


# --------------------------------------------------------------------------
# Appeals (SEC-003)
# --------------------------------------------------------------------------
def save_appeal(content_id: str, author_id: Optional[str], message: Optional[str]) -> str:
    with session_scope() as session:
        row = Appeal(content_id=content_id, author_id=author_id, message=message)
        session.add(row)
        session.flush()
        return row.id
