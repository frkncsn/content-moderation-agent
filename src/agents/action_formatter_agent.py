"""
Action Formatter Agent.

Görevi: Moderasyon kararını ve gerekçesini denetim izi (audit trail)
formatında kaydeder.
"""
import uuid
from datetime import datetime, timezone


def format_action(decision: dict, content: dict) -> dict:
    """AF-001: builds the audit-trail record for an enforcement decision.

    SEC-002 safety net: a first-time offender (prior_violations == 0) must
    never receive a permanent_ban as their very first action — the policy
    engine's graduated-escalation logic already avoids this, but this
    function re-checks it independently (defense in depth) and downgrades to
    temporary_ban if it ever sees a permanent_ban paired with no prior
    violations.
    """
    action = decision["action"]
    prior_violations = (content.get("author_history") or {}).get("prior_violations", 0)
    if action == "permanent_ban" and prior_violations == 0:
        action = "temporary_ban"

    return {
        "audit_id": str(uuid.uuid4()),
        "content_id": content["content_id"],
        "author_id": content.get("author_id"),
        "action": action,
        "category": decision.get("category"),
        "confidence": decision.get("confidence", 0),
        "decided_at": datetime.now(timezone.utc).isoformat(),
        "decided_by": "classification_agent_v1",
        "reversible": action != "permanent_ban",
    }
