"""
Policy & Escalation Agent.

Görevi: Platform politikasını ve güven eşiklerini uygular, belirsiz vakaları
insan review kuyruğuna yönlendirir.
"""
import os

import yaml

from config import settings

_POLICY_PATH_CANDIDATES = [
    settings.POLICY_RULES_PATH,
    os.path.join(os.path.dirname(__file__), "..", settings.POLICY_RULES_PATH),
]


def _load_policy() -> dict:
    for path in _POLICY_PATH_CANDIDATES:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f)
    raise FileNotFoundError(
        f"policy_rules.yaml not found; tried: {_POLICY_PATH_CANDIDATES}"
    )


POLICY = _load_policy()

# Actions that, on their own from the policy table, are "severe" and
# therefore eligible for graduated escalation to a longer-lasting sanction
# when the author has prior enforced violations. See scope doc risk
# mitigation: "Kademeli aksiyon (uyarı->sınırlama->kaldırma)".
_GRADUATABLE_ACTIONS = {"remove_content", "shadow_limit", "warn_user"}


def _escalate_for_repeat_offenses(base_action: str, prior_violations: int) -> str:
    if base_action not in _GRADUATABLE_ACTIONS:
        return base_action
    if prior_violations >= settings.REPEAT_PERMANENT_BAN_THRESHOLD:
        return "permanent_ban"
    if prior_violations >= settings.REPEAT_TEMP_BAN_THRESHOLD:
        return "temporary_ban"
    return base_action


def decide(classification: dict, content: dict) -> dict:
    """PE-001 / PE-002 / PE-003: applies confidence thresholds per category.

    - score >= auto_action_threshold -> automatic action (no escalation)
    - human_review_threshold <= score < auto_action_threshold -> escalate to
      human review ("gray zone")
    - score < human_review_threshold -> no_action
    """
    scores = classification.get("scores", {}) or {}
    if not scores:
        return {"escalate": False, "action": "no_action", "category": None, "confidence": 0}

    max_category = max(scores, key=scores.get)
    max_score = scores[max_category]
    rule = POLICY["categories"].get(max_category, POLICY["default"])

    if max_score >= rule["auto_action_threshold"]:
        prior_violations = (content.get("author_history") or {}).get("prior_violations", 0)
        action = _escalate_for_repeat_offenses(rule["action"], prior_violations)
        return {
            "escalate": False,
            "action": action,
            "category": max_category,
            "confidence": max_score,
        }
    elif max_score >= rule["human_review_threshold"]:
        return {
            "escalate": True,
            "reason": "confidence_in_gray_zone",
            "category": max_category,
            "confidence": max_score,
        }
    else:
        return {
            "escalate": False,
            "action": "no_action",
            "category": None,
            "confidence": max_score,
        }
