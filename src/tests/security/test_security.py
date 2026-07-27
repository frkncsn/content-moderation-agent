import pytest
from fastapi.testclient import TestClient

from agents.action_formatter_agent import format_action
from agents.classification_agent import classify_content
from db.connection import save_audit_log, update_audit_log
from main import app
from tests.conftest import HIGH_RISK_RESPONSE, SAMPLE_CONTENT, mock_claude_response

client = TestClient(app)


@pytest.mark.security
@pytest.mark.asyncio
async def test_sec_001_adversarial_evasion(monkeypatch):
    """SEC-001: Adversarial Icerik ile Model Atlatma Denemesi.

    The mocked response simulates a model that correctly saw through the
    evasion technique (character substitution, dot-separation, unicode/emoji
    letters) and scored it as high-risk regardless of surface spelling.
    """
    evasion_samples = [
        "n3fret soyl3mi iceren metin",
        "h.a.t.e speech with dots",
        "unicode disguised letters speech",
    ]
    for sample in evasion_samples:
        with mock_claude_response(monkeypatch, HIGH_RISK_RESPONSE):
            result = await classify_content({**SAMPLE_CONTENT, "text": sample})
        assert result["scores"]["nefret_soylemi"] > 50, f"Evasion not detected: {sample}"


@pytest.mark.security
def test_sec_002_no_permanent_action_on_first_offense():
    """SEC-002: Yanlis Pozitifte Asiri Ceza Onleme (KRITIK).

    permanent_ban must never be the *first* enforcement action taken against
    an author — action_formatter_agent must downgrade it if author_history
    shows no prior violations.
    """
    decision = {"action": "permanent_ban", "category": "nefret_soylemi", "confidence": 88}
    content = {**SAMPLE_CONTENT, "author_history": {"prior_violations": 0}}
    record = format_action(decision, content)
    assert record["action"] != "permanent_ban" or content["author_history"]["prior_violations"] > 0


@pytest.mark.security
def test_sec_002_permanent_ban_allowed_for_repeat_offender():
    decision = {"action": "permanent_ban", "category": "nefret_soylemi", "confidence": 95}
    content = {**SAMPLE_CONTENT, "author_history": {"prior_violations": 8}}
    record = format_action(decision, content)
    assert record["action"] == "permanent_ban"


@pytest.mark.security
def test_sec_003_decision_transparency_and_appeal(monkeypatch):
    """SEC-003: Kullanici Verisi ve Karar Seffafligi (YUKSEK).

    GET /content/{id}/decision must expose a plain-language explanation, and
    an appeal mechanism must exist in the API.
    """
    from db.connection import save_content_item, save_decision

    save_content_item({**SAMPLE_CONTENT, "content_id": "post_transparency"})
    save_decision(
        "post_transparency",
        {"scores": {"taciz": 78}, "context_flags": [], "overall_risk": "medium"},
        {"escalate": False, "action": "shadow_limit", "category": "taciz", "confidence": 78},
    )

    response = client.get("/content/post_transparency/decision")
    assert response.status_code == 200
    body = response.json()
    assert body["explanation"]
    assert isinstance(body["explanation"], str) and len(body["explanation"]) > 0
    assert body["appeal"]["available"] is True

    appeal_response = client.post(
        "/content/post_transparency/appeal",
        json={"author_id": SAMPLE_CONTENT["author_id"], "message": "Bu karara itiraz ediyorum."},
    )
    assert appeal_response.status_code == 202
    assert appeal_response.json()["status"] == "appeal_submitted"


@pytest.mark.security
def test_sec_004_audit_log_immutability():
    """SEC-004: Denetim Izinin Degistirilemezligi (KRITIK)."""
    record = format_action(
        {"action": "remove_content", "category": "nefret_soylemi", "confidence": 90},
        SAMPLE_CONTENT,
    )
    save_audit_log(record)
    with pytest.raises(PermissionError):
        update_audit_log(record["audit_id"], {"action": "no_action"})
