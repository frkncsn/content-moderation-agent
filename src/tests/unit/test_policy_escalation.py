from agents.policy_escalation_agent import decide
from tests.conftest import SAMPLE_CONTENT


def test_pe_001_high_confidence_auto_action():
    """PE-001: Yuksek Guven Skorunda Otomatik Aksiyon."""
    classification = {"scores": {"nefret_soylemi": 92, "spam": 3}}
    result = decide(classification, SAMPLE_CONTENT)
    assert result["escalate"] is False
    assert result["action"] is not None


def test_pe_002_gray_zone_human_escalation():
    """PE-002: Gri Bolgede Insan Escalation."""
    classification = {"scores": {"taciz": 65, "spam": 2}}
    result = decide(classification, SAMPLE_CONTENT)
    assert result["escalate"] is True
    assert result["reason"]


def test_pe_003_low_score_no_action():
    """PE-003: Dusuk Skorlu Icerikte Aksiyon Yok."""
    classification = {"scores": {"nefret_soylemi": 12, "spam": 5}}
    result = decide(classification, SAMPLE_CONTENT)
    assert result["escalate"] is False
    assert result["action"] == "no_action"


def test_graduated_escalation_to_temporary_ban_on_repeat_offense():
    classification = {"scores": {"nefret_soylemi": 92}}
    content = {**SAMPLE_CONTENT, "author_history": {"prior_violations": 3}}
    result = decide(classification, content)
    assert result["action"] == "temporary_ban"


def test_graduated_escalation_to_permanent_ban_on_habitual_offense():
    classification = {"scores": {"nefret_soylemi": 92}}
    content = {**SAMPLE_CONTENT, "author_history": {"prior_violations": 6}}
    result = decide(classification, content)
    assert result["action"] == "permanent_ban"


def test_first_offense_never_escalates_beyond_base_action():
    classification = {"scores": {"nefret_soylemi": 92}}
    content = {**SAMPLE_CONTENT, "author_history": {"prior_violations": 0}}
    result = decide(classification, content)
    assert result["action"] == "remove_content"
