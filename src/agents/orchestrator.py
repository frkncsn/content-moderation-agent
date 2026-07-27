"""
Orchestrator Agent.

Görevi: Yeni içerik event'ini alır, önceliğe göre kuyruğa ekler (örn. viral
olma potansiyeli, şikayet sayısı), ajanlar arası akışı yönetir.

NOTE (deviation from spec): the spec's kurulum adımları / requirements.txt
reference Apache Kafka as the high-volume ingestion transport. No Kafka
broker was provisioned for this POC and standing one up is out of scope for
an MVP demo; the priority-queueing responsibility described for Kafka is
instead implemented with `ContentQueue`, a Redis sorted-set-backed priority
queue (score = -priority, so ZPOPMIN always returns the highest-priority
item next). `POST /content/submit` still runs the full pipeline synchronously
per request (matching the spec's own demo scenario, ~85s single-item flow,
and IT-001's "elapsed < 5s" criterion) — `ContentQueue` is what backs
priority-ordering behavior (IT-003) for callers that want to fan work out
across a batch instead of one item at a time.
"""
import logging

import redis

from agents import (
    action_formatter_agent,
    classification_agent,
    content_ingestion_agent,
    enforcement_notification_agent,
    policy_escalation_agent,
)
from config import settings
from db.connection import add_to_review_queue, save_content_item, save_decision

logger = logging.getLogger("moderation_agent.orchestrator")


def calculate_priority(content_event: dict) -> int:
    score = content_event.get("report_count", 0) * 10
    score += 50 if content_event.get("velocity") == "viral" else 0
    return min(score, 100)


class ContentQueue:
    """Redis sorted-set backed priority queue. Lower score pops first, so we
    store -priority as the score: the highest-priority item always has the
    smallest (most negative) score and is returned by ZPOPMIN."""

    def __init__(self, redis_url: str | None = None, key: str = "moderation:queue"):
        self._redis = redis.Redis.from_url(redis_url or settings.REDIS_URL, decode_responses=True)
        self.key = key

    def enqueue(self, content_id: str, priority: int) -> None:
        self._redis.zadd(self.key, {content_id: -priority})

    def dequeue_next(self) -> str | None:
        popped = self._redis.zpopmin(self.key, count=1)
        if not popped:
            return None
        return popped[0][0]

    def size(self) -> int:
        return self._redis.zcard(self.key)

    def clear(self) -> None:
        self._redis.delete(self.key)


async def orchestrate_content_review(content_event: dict) -> dict:
    priority = calculate_priority(content_event)

    normalized = content_ingestion_agent.normalize_content(content_event)
    normalized["priority"] = priority
    save_content_item(normalized)

    classification = await classification_agent.classify_content(normalized)
    decision = policy_escalation_agent.decide(classification, normalized)
    save_decision(normalized["content_id"], classification, decision)

    if decision["escalate"]:
        add_to_review_queue(
            content_id=normalized["content_id"],
            author_id=normalized.get("author_id"),
            category=decision.get("category"),
            confidence=decision.get("confidence", 0),
            reason=decision.get("reason", "confidence_in_gray_zone"),
        )
        return {
            "status": "pending_human_review",
            "content_id": normalized["content_id"],
            "priority": priority,
            "classification": classification,
            "decision": decision,
        }

    action_record = action_formatter_agent.format_action(decision, normalized)
    result = await enforcement_notification_agent.enforce(action_record)
    result["content_id"] = normalized["content_id"]
    result["priority"] = priority
    result["classification"] = classification
    result["decision"] = decision
    result["audit_record"] = action_record
    return result
