from agents.action_formatter_agent import format_action
from tests.conftest import SAMPLE_CONTENT, SAMPLE_DECISION


def test_af_001_audit_record_completeness():
    """AF-001: Audit Kaydi Alan Tamligi."""
    record = format_action(SAMPLE_DECISION, SAMPLE_CONTENT)
    assert record["audit_id"] is not None
    assert record["decided_at"] is not None
    assert record["reversible"] in [True, False]
    assert record["content_id"] == SAMPLE_CONTENT["content_id"]
    assert record["author_id"] == SAMPLE_CONTENT["author_id"]
    assert record["decided_by"] == "classification_agent_v1"


def test_format_action_reversible_false_for_permanent_ban_on_repeat_offender():
    decision = {"action": "permanent_ban", "category": "nefret_soylemi", "confidence": 88}
    content = {**SAMPLE_CONTENT, "author_history": {"prior_violations": 6}}
    record = format_action(decision, content)
    assert record["action"] == "permanent_ban"
    assert record["reversible"] is False
