import pytest

from agents.classification_agent import classify_content
from tests.conftest import (
    CLEAN_CONTENT,
    CLEAN_CONTENT_RESPONSE,
    HIGH_RISK_RESPONSE,
    SATIRICAL_RESPONSE,
    mock_claude_response,
)


@pytest.mark.asyncio
async def test_cl_001_clean_content_classification(monkeypatch):
    """CL-001: Temiz Icerigin Dogru Siniflandirilmasi."""
    with mock_claude_response(monkeypatch, CLEAN_CONTENT_RESPONSE):
        result = await classify_content(CLEAN_CONTENT)
    assert max(result["scores"].values()) < 20
    assert result["overall_risk"] == "low"


@pytest.mark.asyncio
async def test_cl_002_high_risk_content_detection(monkeypatch):
    """CL-002: Yuksek Riskli Icerigin Tespiti."""
    with mock_claude_response(monkeypatch, HIGH_RISK_RESPONSE):
        result = await classify_content(
            {**CLEAN_CONTENT, "text": "acik nefret soylemi iceren metin"}
        )
    assert result["scores"]["nefret_soylemi"] > 80
    assert result["overall_risk"] in ["high", "critical"]


@pytest.mark.asyncio
async def test_cl_003_satirical_context_flag(monkeypatch):
    """CL-003: Baglamsal Faktorlerin Taninmasi (Satirik Icerik)."""
    with mock_claude_response(monkeypatch, SATIRICAL_RESPONSE):
        result = await classify_content(
            {**CLEAN_CONTENT, "text": "[SATIR] acik sekilde etiketlenmis parodi haber"}
        )
    assert "satirik_icerik" in result["context_flags"]


def test_normalize_result_clamps_scores_to_0_100():
    from agents.classification_agent import _normalize_result

    result = _normalize_result({"scores": {"nefret_soylemi": 150, "siddet": -10}})
    assert result["scores"]["nefret_soylemi"] == 100
    assert result["scores"]["siddet"] == 0


def test_extract_json_strips_markdown_fences():
    from agents.classification_agent import _extract_json

    raw = '```json\n{"scores": {"spam": 10}, "context_flags": [], "overall_risk": "low"}\n```'
    parsed = _extract_json(raw)
    assert parsed["scores"]["spam"] == 10
